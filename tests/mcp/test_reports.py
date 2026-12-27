from __future__ import annotations

import dataclasses
import hashlib
import io
import json
import threading
import uuid
import zipfile
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError

from ecosemantic.compute.boundary import separate_of
from ecosemantic.compute.charts import DistributionChart, IntervalChart
from ecosemantic.compute.labels import row_key, short_label
from ecosemantic.compute.narrative import PROSE_RULE
from ecosemantic.compute.parameters import evaluate as evaluate_parameters
from ecosemantic.compute.presentation import GAP_LINES
from ecosemantic.compute.reports import (
    FigureRun,
    HydratedGate,
    HydratedGraph,
    HydratedHeadline,
    HydratedNarrative,
    HydratedTable,
)
from ecosemantic.compute.results import ImpactResult
from ecosemantic.compute.words import printed_number, printed_share, rendered, said
from ecosemantic.conformance.background import LOOP_DATABASE
from ecosemantic.conformance.data import (
    CODES as FIXTURE_CODES,
)
from ecosemantic.conformance.data import (
    FIXTURE_BIO,
    FIXTURE_DATABASE,
    FIXTURE_DB,
    FLOW_IDS,
    GWP,
    LOOP_GWP,
    WATER,
)
from ecosemantic.conformance.systems import fixture_system, frame_system, widget_linking
from ecosemantic.errors import Conflict, Invalid, NotFound
from ecosemantic.mcp import hydration, parameters, reports, systems
from ecosemantic.mcp.context import ServerContext
from ecosemantic.mcp.hydration import (
    Hydrating,
    fitting_run,
    hydrate_report,
    hydrate_source,
    narrative_values,
)
from ecosemantic.model.canonical import base_pin
from ecosemantic.model.entities import (
    Actor,
    Case,
    Exchange,
    ExchangeOverride,
    Method,
    Parameter,
    ParameterOverride,
    Process,
    ProductSystem,
    Scenario,
    method_id,
    state_of,
)
from ecosemantic.model.refs import (
    BackgroundRef,
    DemandItem,
    ElementaryFlowRef,
    ForegroundRef,
    SystemRef,
)
from ecosemantic.model.separate import Separate
from ecosemantic.model.stages import stage_of
from ecosemantic.ports.brand import Brand, LogoKind
from ecosemantic.ports.calculation import CalculationPort
from ecosemantic.ports.looks import LookSettings
from ecosemantic.ports.reports import (
    AttributionBlock,
    ComparisonBlock,
    ContributionBlock,
    GateBlock,
    KeyResultBlock,
    Language,
    ModelGraphBlock,
    NamedGroup,
    NarrativeBlock,
    ParameterTableBlock,
    ProductImageBlock,
    ReportDocument,
    ReportedSeparately,
    ReportLogEntry,
    ResultFact,
    RollupBlock,
    SensitivityBlock,
    SourceRef,
    SourceTableBlock,
    StageMatrixBlock,
    moved_report,
    report_deleted_already,
    report_is_deleted,
)
from ecosemantic.ports.templates import Outline, ReportTemplate, StoredTemplate
from ecosemantic.ports.types import (
    AvoidedPart,
    Drawn,
    DrawnCount,
    Factor,
    MonteCarloCategory,
    MonteCarloConfig,
    MonteCarloResult,
    MonteCarloSummary,
    OwnPart,
    OwnParts,
    ProductSystemSummary,
    Run,
    RunDraft,
    RunPatch,
    Score,
    factor_page,
)
from tests.memory_brand import MemoryBrand
from tests.memory_runs import MemoryRuns
from tests.memory_storage import MemoryStorage
from tests.ports.test_images import png, png_head
from tests.registered import registered

GWP_ID = method_id(" > ".join(GWP))
WATER_ID = method_id(" > ".join(WATER))
DEMAND = [DemandItem(ref=ForegroundRef(code="widget"), amount=1.0)]


class ReadBrand(MemoryBrand):
    """A memory brand that keeps what an export reads of it."""

    def __init__(self) -> None:
        super().__init__()
        self.reads: list[str] = []

    async def get(self) -> Brand:
        self.reads.append("get")
        return await super().get()

    async def logo(self) -> tuple[bytes, LogoKind]:
        self.reads.append("logo")
        return await super().logo()


@pytest.fixture(scope="module")
def server(context: ServerContext) -> FastMCP:
    return registered(context, reports)


async def stored(context: ServerContext, system: ProductSystem) -> ProductSystem:
    """The system as the store holds it, written as a new one under its own id."""
    await context.storage.put_product_system(
        system.model_copy(update={"hash": None}), context.actor, "created"
    )
    return await context.storage.get_product_system(system.id)


async def source_of(
    context: ServerContext, system: ProductSystem, alias: str = "w", **fields: object
) -> SourceRef:
    """A source pinning a system under an alias: at the state it was read at when it carries one,
    and at the state the store holds now otherwise."""
    held = await context.storage.get_product_system(system.id) if system.hash is None else system
    return SourceRef(alias=alias, product_system_id=held.id, content_hash=state_of(held), **fields)


async def report_of(
    context: ServerContext, *groups: NamedGroup, sources: list[SourceRef]
) -> ReportDocument:
    """A report holding these sources and groups, stored as the report port keeps it."""
    document = ReportDocument(id=uuid.uuid4(), title="Study", sources=sources, groups=list(groups))
    await context.reports.put_report(document, context.actor, "created", base=None)
    return document


def group_of(*blocks: object) -> NamedGroup:
    """One group holding these blocks."""
    return NamedGroup(id="findings", title="Findings", blocks=list(blocks))


def renamed(system: ProductSystem, name: str) -> ProductSystem:
    """The system under another id and name, so a store holds it beside the fixture's."""
    return system.model_copy(
        deep=True,
        update={"id": uuid.uuid5(system.id, name), "name": name, "hash": None},
    )


class CountingStorage(MemoryStorage):
    """The storage port over the doubles, counting each read of every product system."""

    def __init__(self) -> None:
        super().__init__()
        self.reads = 0

    async def list_product_systems(self) -> list[ProductSystemSummary]:
        self.reads += 1
        return await super().list_product_systems()


async def moved_variant(context: ServerContext) -> tuple[ProductSystem, ProductSystem]:
    """A system as it stood when its scenario was pinned, and as it stands once the steel moved."""
    system = renamed(fixture_system().product_system, "staling")
    steel = system.process("widget").exchanges[1]
    system.scenarios = [
        Scenario(
            name="double_steel",
            overrides=[ExchangeOverride(exchange_id=steel.id, multiplier=2.0)],
        )
    ]
    system.scenarios[0].base_hash = base_pin(system)
    first = await stored(context, system)
    changed = first.model_copy(deep=True, update={"hash": first.hash})
    changed.process("widget").exchanges[1].amount = 0.75
    await context.storage.put_product_system(changed, context.actor, "moved the steel")
    second = await context.storage.get_product_system(system.id)
    return first, second


def parametered(name: str | None = None) -> ProductSystem:
    """A system stating literal, formula and unitless parameters, one case and one scenario."""
    system = renamed(fixture_system().product_system, name or f"parametered_{uuid.uuid4().hex[:8]}")
    system.parameters = [
        Parameter(name="ore_grade", value=0.0069, unit="kg/kg"),
        Parameter(name="recovery", value=0.87, unit="-"),
        Parameter(name="mass", value=2.0, unit="kg"),
        Parameter(name="doubled", formula="mass * 2", unit="kg"),
    ]
    system.cases = [
        Case(
            name="set",
            description="sets the mass and the grade",
            values={"mass": 4.5, "ore_grade": 0.012},
        )
    ]
    system.scenarios = [
        Scenario(
            name="changed",
            overrides=[
                ParameterOverride(name="mass", value=7.0),
                ParameterOverride(name="ore_grade", value=0.02),
            ],
        )
    ]
    system.scenarios[0].base_hash = base_pin(system)
    return system


async def test_a_source_read_at_its_pin_answers_every_field_of_the_version(
    context: ServerContext, linked_stored: tuple[ProductSystem, ProductSystem]
) -> None:
    widget, frame = linked_stored
    source = await source_of(context, widget, role="baseline", quantity=2.0)
    hydrating = await hydrate_source(context, source, source.alias, "en")
    held = hydrating.source
    stored_widget = await context.storage.get_product_system(widget.id)
    assert (held.state, held.reason) == ("ok", None)
    assert (held.alias, held.name, held.role, held.quantity) == (
        "w",
        "widget_linking",
        "baseline",
        2.0,
    )
    assert held.label == "w"
    assert held.short_hash == f"{held.content_hash[:6]}…{held.content_hash[-4:]}"
    assert held.content_hash == held.current_hash == state_of(stored_widget)
    assert held.current is True
    assert (held.unit, held.reference_product) == ("unit", "widget")
    assert held.database is not None and held.database.name == FIXTURE_DB
    assert hydrating.base is not None and hydrating.base.name == "widget_linking"
    assert list(hydrating.linked) == [frame.id]
    assert hydrating.items == DEMAND
    assert GWP_ID in hydrating.methods


async def test_a_source_the_store_holds_no_system_for_answers_system_missing(
    context: ServerContext,
) -> None:
    source = SourceRef(alias="gone", product_system_id=uuid.uuid4(), content_hash="0" * 64)
    held = (await hydrate_source(context, source, source.alias, "en")).source
    assert (held.state, held.current, held.name) == ("system_missing", False, None)
    assert held.reason == f"the store holds no product system {source.product_system_id}"


async def test_a_source_pinning_a_hash_the_log_never_reached_answers_version_missing(
    context: ServerContext, linked_stored: tuple[ProductSystem, ProductSystem]
) -> None:
    widget, _frame = linked_stored
    stored_widget = await context.storage.get_product_system(widget.id)
    source = SourceRef(alias="w", product_system_id=widget.id, content_hash="0" * 64)
    held = (await hydrate_source(context, source, source.alias, "en")).source
    assert held.state == "version_missing"
    assert held.current_hash == state_of(stored_widget) and held.current is False
    assert (
        held.reason
        == f"widget_linking holds no version {'0' * 64}; it is at {state_of(stored_widget)}"
    )


async def test_a_source_naming_a_variant_the_version_lacks_answers_variant_missing(
    context: ServerContext, linked_stored: tuple[ProductSystem, ProductSystem]
) -> None:
    widget, _frame = linked_stored
    source = await source_of(context, widget, variant="ghost")
    held = (await hydrate_source(context, source, source.alias, "en")).source
    assert held.state == "variant_missing"
    assert held.reason is not None and "names no scenario or case 'ghost'" in held.reason


async def test_a_source_naming_a_scenario_pinned_to_a_moved_base_answers_variant_stale(
    context: ServerContext, moved: tuple[ProductSystem, ProductSystem]
) -> None:
    _first, system = moved
    source = await source_of(context, system, variant="double_steel")
    held = (await hydrate_source(context, source, source.alias, "en")).source
    assert held.state == "variant_stale"
    assert held.current is True
    assert held.reason is not None and "rebase_scenario" in held.reason


async def test_a_source_whose_link_the_store_holds_not_answers_link_missing(
    context: ServerContext,
) -> None:
    agent = Actor(kind="agent", id="claude")
    await context.storage.put_product_system(
        frame_system().model_copy(
            update={"hash": None, "id": uuid.uuid5(frame_system().id, "gone")}
        ),
        agent,
        "created",
    )
    frame = await context.storage.get_product_system(uuid.uuid5(frame_system().id, "gone"))
    widget = renamed(widget_linking(frame), "linked_to_gone")
    await context.storage.put_product_system(widget, agent, "created")
    held_system = await context.storage.get_product_system(widget.id)
    await context.storage.delete_product_system(frame.id, agent)
    source = SourceRef(alias="w", product_system_id=widget.id, content_hash=state_of(held_system))
    held = (await hydrate_source(context, source, source.alias, "en")).source
    assert held.state == "link_missing"
    assert held.reason == (
        f"linked_to_gone links {frame.id} at {state_of(frame)}, which the store does not hold"
    )


async def test_a_source_whose_linked_system_names_another_database_answers_link_invalid(
    context: ServerContext,
) -> None:
    agent = Actor(kind="agent", id="claude")
    frame = frame_system()
    elsewhere = renamed(
        frame.model_copy(
            update={"database": frame.database.model_copy(update={"name": "elsewhere"})}
        ),
        "elsewhere",
    )
    kept = await stored(context, elsewhere)
    widget = renamed(widget_linking(kept), "linked_elsewhere")
    await context.storage.put_product_system(widget, agent, "created")
    held_system = await context.storage.get_product_system(widget.id)
    source = SourceRef(alias="w", product_system_id=widget.id, content_hash=state_of(held_system))
    held = (await hydrate_source(context, source, source.alias, "en")).source
    assert held.state == "link_invalid"
    assert held.reason == (f"elsewhere is on 'elsewhere', the background is {FIXTURE_DB!r}")


async def test_a_source_on_a_database_the_server_serves_not_answers_database_missing(
    context: ServerContext,
) -> None:
    system = renamed(
        fixture_system().product_system.model_copy(
            update={
                "database": fixture_system().product_system.database.model_copy(
                    update={"name": "nowhere"}
                )
            }
        ),
        "unserved",
    )
    kept = await stored(context, system)
    source = SourceRef(alias="w", product_system_id=kept.id, content_hash=state_of(kept))
    held = (await hydrate_source(context, source, source.alias, "en")).source
    assert held.state == "database_missing"
    assert held.reason is not None and "serves no database 'nowhere'" in held.reason


async def test_a_source_on_a_build_other_than_the_installed_one_answers_other_build(
    context: ServerContext,
) -> None:
    whole = fixture_system().product_system
    system = renamed(
        whole.model_copy(
            update={"database": whole.database.model_copy(update={"fingerprint": "0" * 64})}
        ),
        "rebuilding",
    )
    kept = await stored(context, system)
    source = SourceRef(alias="w", product_system_id=kept.id, content_hash=state_of(kept))
    held = (await hydrate_source(context, source, source.alias, "en")).source
    assert held.state == "other_build"
    assert held.reason == (
        "rebuilding name a build of fixture other than the installed build 6566bbedcbeb"
    )


async def test_a_source_naming_no_reference_process_answers_no_reference_process(
    context: ServerContext,
) -> None:
    system = renamed(frame_system().model_copy(update={"reference_process": None}), "unitless")
    kept = await stored(context, system)
    source = SourceRef(alias="w", product_system_id=kept.id, content_hash=state_of(kept))
    held = (await hydrate_source(context, source, source.alias, "en")).source
    assert held.state == "no_reference_process"
    assert held.reason == (
        "w links unitless, which has no reference process; set one with update_product_system"
    )


@pytest.fixture(scope="module")
async def widget_and_frame(
    linked_stored: tuple[ProductSystem, ProductSystem], context: ServerContext
) -> tuple[SourceRef, SourceRef]:
    """The widget linking the frame and the frame alone, each pinned at the state it is stored
    at."""
    widget, frame = linked_stored
    return (
        await source_of(context, widget, "w", role="baseline"),
        await source_of(context, frame, "f", role="supplier"),
    )


@pytest.fixture(scope="module")
async def moved(
    context: ServerContext,
) -> tuple[ProductSystem, ProductSystem]:
    """A system as it stood when its scenario was pinned and as it stands after the steel moved."""
    return await moved_variant(context)


async def test_a_report_hydrates_a_comparison_a_source_table_prose_and_a_gate(
    context: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, frame = widget_and_frame
    gone = SourceRef(alias="gone", product_system_id=uuid.uuid4(), content_hash="0" * 64)
    document = await report_of(
        context,
        NamedGroup(
            id="compare",
            title="Compare",
            blocks=[
                ComparisonBlock(id="scores", aliases=["w", "f"], method_ids=[GWP_ID]),
                SourceTableBlock(id="pinned"),
            ],
        ),
        NamedGroup(
            id="prose",
            title="Prose",
            blocks=[
                NarrativeBlock(
                    id="read",
                    body=f"The widget scores {{{{score:w:{GWP_ID}}}}} against GWP.",
                ),
                GateBlock(id="gate", checks=["hash_currency", "source_states"]),
            ],
        ),
        NamedGroup(
            id="elsewhere",
            title="Elsewhere",
            blocks=[
                ComparisonBlock(id="sparse", aliases=["w", "gone"], method_ids=[GWP_ID]),
                ComparisonBlock(id="absent", aliases=["gone"], method_ids=[GWP_ID]),
            ],
        ),
        sources=[widget, frame, gone],
    )
    hydrated = await hydrate_report(context, await context.reports.get_report(document.id))
    assert [source.alias for source in hydrated.sources] == ["w", "f", "gone"]
    assert [source.state for source in hydrated.sources] == ["ok", "ok", "system_missing"]
    scores = hydrated.blocks["scores"]
    assert isinstance(scores, HydratedTable)
    assert (scores.state, scores.reason, scores.missing) == ("ok", None, [])
    assert [row.cells for row in scores.rows] == [
        [pytest.approx(4.158)],
        [pytest.approx(6.672)],
    ]
    assert [column.short_label for column in scores.columns] == ["Climate change"]
    assert [column.label for column in scores.columns] == ["gwp > climate change > GWP100"]
    pinned = hydrated.blocks["pinned"]
    assert isinstance(pinned, HydratedTable)
    assert pinned.state == "partial" and pinned.reason == "gone is system_missing"
    prose = hydrated.blocks["read"]
    assert isinstance(prose, HydratedNarrative)
    assert prose.check.missing == [] and prose.check.staleness == "none"
    assert prose.check.rendered == "The widget scores 4.16 kg CO2-Eq against GWP."
    gate = hydrated.blocks["gate"]
    assert isinstance(gate, HydratedGate)
    assert gate.passed is False
    assert {one.check: one.outcome for one in gate.findings} == {
        "hash_currency": "fail",
        "source_states": "fail",
    }
    sparse = hydrated.blocks["sparse"]
    assert isinstance(sparse, HydratedTable)
    assert (sparse.state, sparse.reason, sparse.missing) == (
        "partial",
        "gone is system_missing",
        [],
    )
    assert [row.cells for row in sparse.rows] == [[pytest.approx(4.158)], [None]]
    absent = hydrated.blocks["absent"]
    assert isinstance(absent, HydratedTable)
    assert (absent.state, absent.reason) == ("unavailable", "gone is system_missing")
    assert [row.cells for row in absent.rows] == [[None]]
    assert list(hydrated.blocks) == ["scores", "pinned", "read", "gate", "sparse", "absent"]


async def test_a_stored_comparison_answers_bars_without_a_base_and_points_with_one(
    context: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, frame = widget_and_frame
    gone = SourceRef(alias="gone", product_system_id=uuid.uuid4(), content_hash="0" * 64)
    document = await report_of(
        context,
        group_of(
            ComparisonBlock(id="bars", aliases=["w", "f"], method_ids=[GWP_ID], show_as="chart"),
            ComparisonBlock(
                id="points",
                aliases=["w", "f"],
                method_ids=[GWP_ID],
                show_as="chart",
                base="w",
            ),
            ComparisonBlock(
                id="partial",
                aliases=["w", "f", "gone"],
                method_ids=[GWP_ID],
                show_as="chart",
                base="w",
            ),
        ),
        sources=[widget, frame, gone],
    )
    hydrated = await hydrate_report(context, await context.reports.get_report(document.id))
    bars = hydrated.blocks["bars"]
    points = hydrated.blocks["points"]
    partial = hydrated.blocks["partial"]
    assert isinstance(bars, HydratedTable) and isinstance(points, HydratedTable)
    assert isinstance(partial, HydratedTable)
    assert [chart.form for chart in bars.drawn] == ["bars"]
    assert [chart.form for chart in points.drawn] == ["points"]
    assert partial.state == "partial"
    assert [chart.form for chart in partial.drawn] == ["points"]
    [chart] = partial.drawn
    [band] = chart.panels[0].bands
    gone_point = band.points[-1]
    assert gone_point.key == "gone" and gone_point.at is None
    assert gone_point.printed == "not calculated"


async def test_a_roll_up_splits_the_score_into_direct_linked_and_background_parts(
    context: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, frame = widget_and_frame
    document = await report_of(
        context,
        group_of(
            RollupBlock(
                id="parts",
                aliases=["w"],
                method_id=GWP_ID,
                by="direct_vs_upstream",
            ),
            RollupBlock(id="sources", aliases=["w", "f"], method_id=GWP_ID, by="source"),
        ),
        sources=[widget, frame],
    )
    hydrated = await hydrate_report(context, await context.reports.get_report(document.id))
    parts = hydrated.blocks["parts"]
    assert isinstance(parts, HydratedTable)
    assert parts.state == "ok" and parts.total == pytest.approx(4.158)
    assert [row.key for row in parts.rows] == ["direct", "linked", "background"]
    shares = [row.cells[1] for row in parts.rows]
    assert sum(cell for cell in shares if isinstance(cell, float)) == pytest.approx(100.0)
    assert sum(row.cells[0] for row in parts.rows) == pytest.approx(4.158)
    assert parts.rows[1].cells[0] > 0
    sources = hydrated.blocks["sources"]
    assert isinstance(sources, HydratedTable)
    assert {row.key: row.cells[0] for row in sources.rows} == {
        "w": pytest.approx(4.158),
        "f": pytest.approx(6.672),
    }
    assert sources.total == pytest.approx(10.83)


async def test_a_contribution_decomposes_into_processes_and_into_a_path(
    context: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, _frame = widget_and_frame
    document = await report_of(
        context,
        group_of(
            ContributionBlock(id="processes", alias="w", method_id=GWP_ID, by="process"),
            ContributionBlock(id="tree", alias="w", method_id=GWP_ID, by="path"),
            ContributionBlock(id="flows", alias="w", method_id=GWP_ID, by="sankey"),
        ),
        sources=[widget],
    )
    hydrated = await hydrate_report(context, await context.reports.get_report(document.id))
    processes = hydrated.blocks["processes"]
    assert isinstance(processes, HydratedTable)
    assert processes.state == "ok"
    assert "widget assembly [GLO]" in {row.label for row in processes.rows}
    assert processes.total == pytest.approx(4.158)
    assert sum(row.cells[0] for row in processes.rows) == pytest.approx(4.158)
    tree = hydrated.blocks["tree"]
    assert isinstance(tree, HydratedTable)
    assert [column.key for column in tree.columns] == ["score", "share", "level"]
    assert tree.rows[0].cells[2] == 0.0
    flows = hydrated.blocks["flows"]
    assert isinstance(flows, HydratedTable)
    assert (flows.state, flows.rows) == ("not_available", [])
    assert flows.causes == ["outside_the_engine"]
    assert flows.reason == ("a sankey view is a calculation the calculation port does not offer")


async def test_an_attribution_of_a_difference_is_a_state_the_port_does_not_offer(
    context: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, frame = widget_and_frame
    document = await report_of(
        context,
        group_of(AttributionBlock(id="why", base_alias="w", other_alias="f", method_id=GWP_ID)),
        sources=[widget, frame],
    )
    hydrated = await hydrate_report(context, await context.reports.get_report(document.id))
    why = hydrated.blocks["why"]
    assert isinstance(why, HydratedTable)
    assert (why.state, why.rows, why.total) == ("not_available", [], None)
    assert why.causes == ["outside_the_engine"]
    assert why.reason == (
        "attributing a difference to the matrices is a calculation the calculation port "
        "does not offer"
    )


async def test_an_attribution_by_stage_splits_the_difference_between_two_cases(
    context: ServerContext,
) -> None:
    system = renamed(fixture_system().product_system, "attributed_cases")
    widget = system.process("widget")
    widget.exchanges[1].formula = "steel_mass"
    system.parameters = [Parameter(name="steel_mass", value=0.5)]
    system.cases = [Case(name="small", description="small", values={"steel_mass": 0.25})]
    kept = await stored(context, system)
    base = await source_of(context, kept, "base")
    small = await source_of(context, kept, "small", variant="small")
    document = await report_of(
        context,
        group_of(
            AttributionBlock(
                id="why", base_alias="base", other_alias="small", method_id=GWP_ID, by="stage"
            )
        ),
        sources=[base, small],
    )
    hydrated = await hydrate_report(context, await context.reports.get_report(document.id))
    why = hydrated.blocks["why"]
    assert isinstance(why, HydratedTable)
    assert why.state == "ok" and why.causes == []
    assert why.total is not None and why.total != 0
    assert sum(float(row.cells[0]) for row in why.rows) == pytest.approx(float(why.total))
    assert [column.key for column in why.columns] == ["change", "share", "running"]
    assert [one.form for one in why.drawn] == ["waterfall"]


async def test_an_attribution_over_an_unread_source_answers_source_unread(
    context: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, _frame = widget_and_frame
    gone = SourceRef(alias="gone", product_system_id=uuid.uuid4(), content_hash="0" * 64)
    document = await report_of(
        context,
        group_of(
            AttributionBlock(
                id="why", base_alias="w", other_alias="gone", method_id=GWP_ID, by="stage"
            )
        ),
        sources=[widget, gone],
    )
    hydrated = await hydrate_report(context, await context.reports.get_report(document.id))
    why = hydrated.blocks["why"]
    assert isinstance(why, HydratedTable)
    assert (why.state, why.causes, why.rows) == ("unavailable", ["source_unread"], [])


async def test_an_attribution_under_a_method_the_database_lacks_answers_method_missing(
    context: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, frame = widget_and_frame
    document = await report_of(
        context,
        group_of(
            AttributionBlock(
                id="why",
                base_alias="w",
                other_alias="f",
                method_id="m_0000000000",
                by="stage",
            )
        ),
        sources=[widget, frame],
    )
    hydrated = await hydrate_report(context, await context.reports.get_report(document.id))
    why = hydrated.blocks["why"]
    assert isinstance(why, HydratedTable)
    assert (why.state, why.causes, why.rows) == ("unavailable", ["method_missing"], [])


async def test_an_attribution_of_a_source_against_itself_names_no_changing_stage(
    context: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, _frame = widget_and_frame
    document = await report_of(
        context,
        group_of(
            AttributionBlock(
                id="why", base_alias="w", other_alias="w", method_id=GWP_ID, by="stage"
            )
        ),
        sources=[widget],
    )
    hydrated = await hydrate_report(context, await context.reports.get_report(document.id))
    why = hydrated.blocks["why"]
    assert isinstance(why, HydratedTable)
    assert why.state == "ok" and why.total == pytest.approx(0.0)
    assert why.drawn == []
    assert why.notes == ["No stage changes."]


async def test_an_attribution_of_sources_of_quantities_one_and_two_differs_naming_quantity(
    context: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, frame = widget_and_frame
    twice = frame.model_copy(update={"quantity": 2.0})
    document = await report_of(
        context,
        group_of(
            AttributionBlock(
                id="why", base_alias="w", other_alias="f", method_id=GWP_ID, by="stage"
            )
        ),
        sources=[widget, twice],
    )
    hydrated = await hydrate_report(context, await context.reports.get_report(document.id))
    why = hydrated.blocks["why"]
    assert isinstance(why, HydratedTable)
    assert (why.state, why.causes, why.rows) == ("unavailable", ["sources_differ"], [])
    assert why.reason is not None and "quantity" in why.reason


async def test_a_split_by_stage_holds_every_input_at_no_cutoff(
    context: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, _frame = widget_and_frame
    held = await hydrate_source(context, widget, "w", "en")
    method = held.methods[GWP_ID]
    splits = hydration._Splits()
    split = await splits.split(context, "w", held, method, "en")
    assert await splits.split(context, "w", held, method, "en") is split
    assert all(
        one.kind == "process"
        for part in [*split.counted, *split.separate]
        for process in part.processes
        for one in process.inputs
    )


async def test_every_pair_of_a_system_s_cases_closes_its_attribution(
    context: ServerContext,
) -> None:
    system = renamed(fixture_system().product_system, "cases_closed")
    widget = system.process("widget")
    widget.exchanges[1].formula = "steel_mass"
    system.parameters = [Parameter(name="steel_mass", value=0.5)]
    system.cases = [
        Case(name="small", description="small", values={"steel_mass": 0.25}),
        Case(name="large", description="large", values={"steel_mass": 0.75}),
    ]
    kept = await stored(context, system)
    variants = [None, "small", "large"]
    pinned = {
        variant: await source_of(context, kept, variant or "base", variant=variant)
        for variant in variants
    }
    for left_index, left in enumerate(variants):
        for right in variants[left_index + 1 :]:
            document = await report_of(
                context,
                group_of(
                    AttributionBlock(
                        id="why",
                        base_alias=left or "base",
                        other_alias=right or "base",
                        method_id=GWP_ID,
                        by="stage",
                    )
                ),
                sources=[pinned[left], pinned[right]],
            )
            hydrated = await hydrate_report(context, await context.reports.get_report(document.id))
            why = hydrated.blocks["why"]
            assert isinstance(why, HydratedTable)
            assert why.state == "ok", (left, right, why.reason)
            assert sum(float(row.cells[0]) for row in why.rows) == pytest.approx(float(why.total))


@pytest.mark.parametrize("width", ["full", "half"])
@pytest.mark.parametrize("long_kind", ["source", "stage"])
async def test_a_long_label_in_an_attribution_draws_the_steps_form_through_hydration(
    context: ServerContext, width: str, long_kind: str
) -> None:
    system = renamed(fixture_system().product_system, f"long_{long_kind}_{width}")
    widget = system.process("widget")
    widget.exchanges[1].formula = "steel_mass"
    system.parameters = [Parameter(name="steel_mass", value=0.5)]
    system.cases = [Case(name="small", description="small", values={"steel_mass": 0.25})]
    if long_kind == "stage":
        widget.metadata["life_cycle_stage"] = "W" * 200
    kept = await stored(context, system)
    base = await source_of(context, kept, "base")
    small = await source_of(context, kept, "small", variant="small")
    if long_kind == "source":
        small = small.model_copy(update={"label": "L" * 400})
    document = await report_of(
        context,
        group_of(
            AttributionBlock(
                id="why",
                base_alias="base",
                other_alias="small",
                method_id=GWP_ID,
                by="stage",
                width=width,
            )
        ),
        sources=[base, small],
    )
    hydrated = await hydrate_report(context, await context.reports.get_report(document.id))
    why = hydrated.blocks["why"]
    assert isinstance(why, HydratedTable)
    assert why.state == "ok"
    assert [one.form for one in why.drawn] == ["steps"]
    assert all(one.form != "steps" or not hasattr(one, "lines") for one in why.drawn)


async def test_an_attribution_with_a_method_the_second_database_lacks_names_it(
    context: ServerContext,
) -> None:
    looped = ProductSystem(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "looped_attribution"),
        name="looped attribution",
        database=LOOP_DATABASE,
        processes=[
            Process(
                id=uuid.uuid5(uuid.NAMESPACE_DNS, "looped_attribution_process"),
                code="thing",
                name="thing",
                unit="kilogram",
                location="GLO",
                reference_product="thing",
                exchanges=[
                    Exchange(
                        id=uuid.uuid5(uuid.NAMESPACE_DNS, "looped_attribution_exchange"),
                        type="production",
                        name="thing",
                        amount=1.0,
                        unit="kilogram",
                    )
                ],
            )
        ],
        reference_process="thing",
    )
    kept = await stored(context, looped)
    widget = await stored(context, renamed(fixture_system().product_system, "attributed_base"))
    base = await source_of(context, widget, "base")
    other = await source_of(context, kept, "loop")
    document = await report_of(
        context,
        group_of(
            AttributionBlock(
                id="why", base_alias="base", other_alias="loop", method_id=GWP_ID, by="stage"
            )
        ),
        sources=[base, other],
    )
    hydrated = await hydrate_report(context, await context.reports.get_report(document.id))
    why = hydrated.blocks["why"]
    assert isinstance(why, HydratedTable)
    assert (why.state, why.causes) == ("unavailable", ["method_missing"])
    assert why.reason is not None and "loop" in why.reason


async def test_a_cited_score_no_table_shows_is_hydrated_from_the_engine(
    context: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, _frame = widget_and_frame
    document = await report_of(
        context,
        NamedGroup(
            id="prose",
            title="Prose",
            blocks=[
                NarrativeBlock(
                    id="read",
                    body=f"Its water use is {{{{score:w:{WATER_ID}}}}}.",
                )
            ],
        ),
        sources=[widget],
    )
    record = await context.reports.get_report(document.id)
    values = await narrative_values(context, record.document)
    assert f"score:w:{WATER_ID}" in values
    assert values[f"score:w:{WATER_ID}"].method_id == WATER_ID
    hydrated = await hydrate_report(context, record)
    prose = hydrated.blocks["read"]
    assert isinstance(prose, HydratedNarrative)
    assert prose.check.missing == [] and prose.check.rendered is not None
    assert prose.check.rendered.startswith("Its water use is ")


async def test_a_title_citing_a_score_no_block_asks_for_is_written_and_prints_it(
    context: ServerContext, widget_and_frame: tuple[SourceRef, SourceRef]
) -> None:
    widget, _frame = widget_and_frame
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Titles")
        await pinned(client, report_id, widget)
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        placed = await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "source_table",
                    "id": "pinned",
                    "title": f"Water {{{{score:w:{WATER_ID}}}}}",
                },
            },
        )
        read = await client.call_tool("get_report", {"report_id": report_id})
    assert placed.structured_content["value"]["block"]["id"] == "pinned"
    value = read.structured_content["value"]
    score = value["values"][f"score:w:{WATER_ID}"]
    printed = rendered(score["value"], score["unit"], 3, "en")
    assert value["blocks"]["pinned"]["title"] == f"Water {printed}"
    assert "{{" not in value["blocks"]["pinned"]["title"]


async def test_a_write_of_a_plain_block_never_reads_the_values(
    context: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    widget, _frame = widget_and_frame
    calls: list[uuid.UUID] = []
    original = reports.narrative_values

    async def counted(held: ServerContext, document: ReportDocument) -> dict:
        calls.append(document.id)
        return await original(held, document)

    monkeypatch.setattr(reports, "narrative_values", counted)
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Plain writes")
        await pinned(client, report_id, widget)
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {"kind": "source_table", "id": "pinned", "title": "Plain sources"},
            },
        )
        await client.call_tool(
            "update_report_block",
            {
                "report_id": report_id,
                "block": {"kind": "source_table", "id": "pinned", "title": "Plain again"},
            },
        )
    await reports.added_group(
        context,
        uuid.UUID(report_id),
        NamedGroup(
            id="extra",
            title="Extra",
            blocks=[SourceTableBlock(id="extra_table", title="Plain extra")],
        ),
        None,
        context.actor,
        None,
    )
    assert calls == []


async def test_a_group_of_two_citing_blocks_reads_the_values_once(
    context: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    widget, _frame = widget_and_frame
    document = await report_of(
        context,
        group_of(SourceTableBlock(id="sources")),
        sources=[widget],
    )
    calls: list[uuid.UUID] = []
    original = reports.narrative_values

    async def counted(held: ServerContext, report: ReportDocument) -> dict:
        calls.append(report.id)
        return await original(held, report)

    monkeypatch.setattr(reports, "narrative_values", counted)
    group = NamedGroup(
        id="citing",
        title="Citing",
        blocks=[
            RollupBlock(
                id="one",
                title="One {{total:one}}",
                aliases=["w"],
                method_id=GWP_ID,
                by="source",
            ),
            RollupBlock(
                id="two",
                title="Two {{total:two}}",
                aliases=["w"],
                method_id=GWP_ID,
                by="source",
            ),
        ],
    )
    await reports.added_group(context, document.id, group, None, context.actor, None)
    assert calls == [document.id]


async def test_a_title_citing_a_figure_prints_in_its_caption_table_and_figure_label(
    context: ServerContext, widget_and_frame: tuple[SourceRef, SourceRef]
) -> None:
    widget, _frame = widget_and_frame
    block = RollupBlock(
        id="parts",
        title="Total {{total:parts}}",
        aliases=["w"],
        method_id=GWP_ID,
        by="direct_vs_upstream",
    )
    document = await report_of(context, group_of(block), sources=[widget])
    hydrated = await hydrate_report(context, await context.reports.get_report(document.id))
    table = hydrated.blocks["parts"]
    assert isinstance(table, HydratedTable)
    assert table.title == "Total 4.16 kg CO2-Eq"
    [section] = hydrated.sections
    assert [item.caption for item in section.items] == ["Total 4.16 kg CO2-Eq"]
    labels = {figure.key: figure.label for figure in hydrated.figures}
    assert labels["total:parts"] == "total of Climate change by direct and upstream parts"
    assert hydrated.document.groups[0].blocks[0].title == "Total {{total:parts}}"


async def test_a_title_citing_its_own_block_resolves(
    context: ServerContext, widget_and_frame: tuple[SourceRef, SourceRef]
) -> None:
    widget, _frame = widget_and_frame
    block = RollupBlock(
        id="parts",
        title="Total {{total:parts}}",
        aliases=["w"],
        method_id=GWP_ID,
        by="direct_vs_upstream",
    )
    document = await report_of(context, group_of(block), sources=[widget])
    hydrated = await hydrate_report(context, await context.reports.get_report(document.id))
    table = hydrated.blocks["parts"]
    assert isinstance(table, HydratedTable)
    assert (table.title, hydrated.sections[0].items[0].caption) == (
        "Total 4.16 kg CO2-Eq",
        "Total 4.16 kg CO2-Eq",
    )


async def test_a_title_that_does_not_resolve_takes_the_untitled_caption(
    context: ServerContext, widget_and_frame: tuple[SourceRef, SourceRef]
) -> None:
    widget, _frame = widget_and_frame
    block = RollupBlock(
        id="parts",
        title="Total {{total:nope}}",
        aliases=["w"],
        method_id=GWP_ID,
        by="direct_vs_upstream",
    )
    document = await report_of(context, group_of(block), sources=[widget])
    hydrated = await hydrate_report(context, await context.reports.get_report(document.id))
    table = hydrated.blocks["parts"]
    assert isinstance(table, HydratedTable)
    assert table.title == ""
    assert hydrated.sections[0].items[0].caption == ("Climate change by direct and upstream parts")
    assert hydrated.document.groups[0].blocks[0].title == "Total {{total:nope}}"


async def test_a_title_citing_nothing_hydrates_as_the_baseline_did(
    context: ServerContext, widget_and_frame: tuple[SourceRef, SourceRef]
) -> None:
    widget, _frame = widget_and_frame
    block = RollupBlock(
        id="parts",
        title="Where the impact comes from",
        aliases=["w"],
        method_id=GWP_ID,
        by="direct_vs_upstream",
    )
    document = await report_of(context, group_of(block), sources=[widget])
    hydrated = await hydrate_report(context, await context.reports.get_report(document.id))
    table = hydrated.blocks["parts"]
    assert isinstance(table, HydratedTable)
    assert table.title == "Where the impact comes from"
    assert hydrated.sections[0].items[0].caption == "Where the impact comes from"
    labels = {figure.key: figure.label for figure in hydrated.figures}
    assert labels["total:parts"] == "total of Where the impact comes from"
    assert hydrated.document == document


def a_result(median: float, n: int = 3) -> MonteCarloResult:
    """A finished run's result: one category of three draws around this median."""
    return MonteCarloResult(
        database=FIXTURE_DATABASE,
        n=n,
        stopped="fixed",
        gating_method=None,
        constant=[],
        indistinguishable_from_zero=[],
        scope="full",
        drawn=Drawn(
            parameters=DrawnCount(there=0, carried=0, drawn=0),
            foreground=DrawnCount(there=1, carried=1, drawn=1),
            background=DrawnCount(there=0, carried=0, drawn=0),
        ),
        credit_loops=[],
        dropped_draws=[],
        dropped_loops=[],
        dropped_background=[],
        categories=[
            MonteCarloCategory(
                method_id=GWP_ID,
                summary=MonteCarloSummary(
                    n=n,
                    mean=median,
                    median=median,
                    median_ci95=(median - 0.1, median + 0.1),
                    percentiles=(median - 0.2, median + 0.2),
                    rel_se=0.01,
                ),
            )
        ],
    )


@pytest.fixture
async def running(context: ServerContext) -> ServerContext:
    """The session's context with runs of its own, so a report's runs neither wait on nor block a
    person's."""
    return dataclasses.replace(context, runs=MemoryRuns())


async def posted_run(
    context: ServerContext,
    held: Hydrating,
    *,
    at_hash: str | None = None,
    demand: list[DemandItem] | None = None,
    seed: int = 12345,
    separate: Separate | None = None,
) -> Run:
    """A run of the source's system, queued at the hash and demand given."""
    chosen = Separate() if separate is None else separate
    if held.holding is not None:
        chosen = separate_of(
            held.holding,
            ReportedSeparately(
                avoided_products=chosen.avoided_products, stages=list(chosen.stages)
            ),
        )
    return await context.runs.post_run(
        RunDraft(
            product_system_id=held.source.product_system_id,
            at_hash=at_hash if at_hash is not None else held.source.content_hash,
            demand=held.items if demand is None else demand,
            methods=[held.methods[GWP_ID]],
            config=MonteCarloConfig(n=3, seed=seed),
            separate=chosen,
        )
    )


async def finished_run(
    running: ServerContext,
    widget: SourceRef,
    *,
    median: float = 4.2,
    n: int = 3,
    seed: int = 12345,
) -> Run:
    """A finished Monte Carlo run of the source's system with one category."""
    held = await hydrate_source(running, widget, widget.alias, "en")
    posted = await posted_run(running, held, seed=seed)
    return await running.runs.update_run(
        posted.id, RunPatch(status="done", result=a_result(median, n))
    )


async def test_a_sensitivity_block_reads_the_categories_of_a_finished_run(
    running: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, _frame = widget_and_frame
    held = await hydrate_source(running, widget, widget.alias, "en")
    posted = await posted_run(running, held)
    run = await running.runs.update_run(posted.id, RunPatch(status="done", result=a_result(4.2)))
    document = await report_of(
        running,
        group_of(SensitivityBlock(id="spread", alias="w", mode="monte_carlo", run_id=run.id)),
        sources=[widget],
    )
    hydrated = await hydrate_report(running, await running.reports.get_report(document.id))
    spread = hydrated.blocks["spread"]
    assert isinstance(spread, HydratedTable)
    assert (spread.state, spread.reason) == ("ok", None)
    assert [column.key for column in spread.columns] == ["median", "p2_5", "p97_5", "n"]
    assert [row.key for row in spread.rows] == [GWP_ID]
    assert spread.rows[0].cells == [pytest.approx(4.2), pytest.approx(4.0), pytest.approx(4.4), 3.0]


async def test_a_sensitivity_block_answers_why_a_run_answers_nothing(
    running: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
    moved: tuple[ProductSystem, ProductSystem],
) -> None:
    widget, _frame = widget_and_frame
    first, _second = moved
    held = await hydrate_source(running, widget, widget.alias, "en")
    elsewhere = await posted_run(running, held, at_hash="0" * 64)
    queued = await posted_run(running, held)
    posted_unfed = await posted_run(running, held, demand=[])
    unfed = await running.runs.update_run(
        posted_unfed.id, RunPatch(status="done", result=a_result(4.2))
    )
    cased = await source_of(running, first, "v", variant="double_steel")
    document = await report_of(
        running,
        group_of(
            SensitivityBlock(id="nonesuch", alias="w", mode="monte_carlo", run_id=uuid.uuid4()),
            SensitivityBlock(id="elsewhere", alias="w", mode="monte_carlo", run_id=elsewhere.id),
            SensitivityBlock(id="queued", alias="w", mode="monte_carlo", run_id=queued.id),
            SensitivityBlock(id="unfed", alias="w", mode="monte_carlo", run_id=unfed.id),
            SensitivityBlock(id="variant", alias="v", mode="monte_carlo", run_id=queued.id),
            SensitivityBlock(id="tornado", alias="w", mode="tornado"),
            SensitivityBlock(id="curve", alias="w", mode="curve"),
            SensitivityBlock(id="breakeven", alias="w", mode="breakeven"),
        ),
        sources=[widget, cased],
    )
    hydrated = await hydrate_report(running, await running.reports.get_report(document.id))
    reasons = {
        block_id: (
            hydrated.blocks[block_id].state,
            hydrated.blocks[block_id].reason,
            hydrated.blocks[block_id].rows,
        )
        for block_id in ("nonesuch", "elsewhere", "queued", "unfed", "variant")
        if isinstance(hydrated.blocks[block_id], HydratedTable)
    }
    assert reasons["nonesuch"][0] == "unavailable"
    assert reasons["nonesuch"][1] is not None
    assert "the store lists no run" in reasons["nonesuch"][1]
    assert reasons["elsewhere"][1] == (
        f"run {elsewhere.id} was computed at {'0' * 64}, and the source pins {widget.content_hash}"
    )
    assert reasons["queued"][1] == f"run {queued.id} is queued with no result"
    assert reasons["unfed"][1] == (
        f"run {unfed.id} sampled nothing, not the demand the source pins"
    )
    assert reasons["variant"][1] == (
        "v is read under variant 'double_steel', which a run holds not"
    )
    for block_id, mode in (("tornado", "tornado"), ("curve", "curve"), ("breakeven", "breakeven")):
        block = hydrated.blocks[block_id]
        assert isinstance(block, HydratedTable)
        assert (block.state, block.rows) == ("not_available", [])
        assert block.reason == (
            f"a {mode} study is a calculation the calculation port does not offer"
        )
    causes = {
        block_id: hydrated.blocks[block_id].causes
        for block_id in (
            "nonesuch",
            "elsewhere",
            "queued",
            "unfed",
            "variant",
            "tornado",
            "curve",
            "breakeven",
        )
    }
    assert causes == {
        "nonesuch": ["run_missing"],
        "elsewhere": ["run_moved"],
        "queued": ["run_unfinished"],
        "unfed": ["run_other_demand"],
        "variant": ["variant_without_run"],
        "tornado": ["outside_the_engine"],
        "curve": ["outside_the_engine"],
        "breakeven": ["outside_the_engine"],
    }


async def test_fitting_run_answers_the_newer_of_two_finished_runs_that_fit(
    running: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, _frame = widget_and_frame
    held = await hydrate_source(running, widget, widget.alias, "en")
    older = await posted_run(running, held)
    await running.runs.update_run(older.id, RunPatch(status="done", result=a_result(4.2)))
    newer = await posted_run(running, held)
    await running.runs.update_run(newer.id, RunPatch(status="done", result=a_result(4.3)))
    assert await fitting_run(running, held) == newer.id


async def test_fitting_run_passes_over_a_newer_run_at_another_hash(
    running: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, _frame = widget_and_frame
    held = await hydrate_source(running, widget, widget.alias, "en")
    older = await posted_run(running, held)
    await running.runs.update_run(older.id, RunPatch(status="done", result=a_result(4.2)))
    moved = await posted_run(running, held, at_hash="0" * 64)
    await running.runs.update_run(moved.id, RunPatch(status="done", result=a_result(4.2)))
    assert await fitting_run(running, held) == older.id


async def test_fitting_run_passes_over_a_newer_unfinished_run(
    running: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, _frame = widget_and_frame
    held = await hydrate_source(running, widget, widget.alias, "en")
    older = await posted_run(running, held)
    await running.runs.update_run(older.id, RunPatch(status="done", result=a_result(4.2)))
    await posted_run(running, held)
    assert await fitting_run(running, held) == older.id


async def test_fitting_run_passes_over_a_newer_run_of_another_demand(
    running: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, _frame = widget_and_frame
    held = await hydrate_source(running, widget, widget.alias, "en")
    older = await posted_run(running, held)
    await running.runs.update_run(older.id, RunPatch(status="done", result=a_result(4.2)))
    unfed = await posted_run(running, held, demand=[])
    await running.runs.update_run(unfed.id, RunPatch(status="done", result=a_result(4.2)))
    assert await fitting_run(running, held) == older.id


async def test_fitting_run_passes_over_a_newer_run_of_another_boundary(
    running: ServerContext,
) -> None:
    system = await stored(running, staged_fixture("fitting_boundary"))
    source = await source_of(
        running, system, reported_separately=ReportedSeparately(stages=["materials"])
    )
    held = await hydrate_source(running, source, source.alias, "en")
    older = await posted_run(running, held, separate=Separate(stages=("materials",)))
    await running.runs.update_run(older.id, RunPatch(status="done", result=a_result(4.2)))
    other = await posted_run(running, held, separate=Separate())
    await running.runs.update_run(other.id, RunPatch(status="done", result=a_result(4.2)))
    assert await fitting_run(running, held) == older.id


async def test_fitting_run_answers_none_under_a_variant(
    running: ServerContext,
    moved: tuple[ProductSystem, ProductSystem],
) -> None:
    first, _second = moved
    source = await source_of(running, first, "v", variant="double_steel")
    held = await hydrate_source(running, source, source.alias, "en")
    run = await posted_run(running, held)
    await running.runs.update_run(run.id, RunPatch(status="done", result=a_result(4.2)))
    assert await fitting_run(running, held) is None


async def test_fitting_run_answers_none_with_no_run(
    running: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, _frame = widget_and_frame
    held = await hydrate_source(running, widget, widget.alias, "en")
    assert await fitting_run(running, held) is None


async def test_fitting_run_answers_none_for_a_source_with_no_base(
    running: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, _frame = widget_and_frame
    held = await hydrate_source(running, widget, widget.alias, "en")
    run = await posted_run(running, held)
    await running.runs.update_run(run.id, RunPatch(status="done", result=a_result(4.2)))
    assert await fitting_run(running, dataclasses.replace(held, base=None)) is None


async def test_a_sensitivity_block_reads_a_run_only_where_both_leave_the_same_stages_out(
    running: ServerContext,
) -> None:
    system = await stored(running, staged_fixture("run_boundary"))
    source = await source_of(
        running, system, reported_separately=ReportedSeparately(stages=["materials"])
    )
    held = await hydrate_source(running, source, source.alias, "en")
    posted = await posted_run(running, held, separate=Separate())
    run = await running.runs.update_run(posted.id, RunPatch(status="done", result=a_result(4.2)))
    document = await report_of(
        running,
        group_of(SensitivityBlock(id="spread", alias="w", mode="monte_carlo", run_id=run.id)),
        sources=[source],
    )
    hydrated = await hydrate_report(running, await running.reports.get_report(document.id))
    spread = hydrated.blocks["spread"]
    assert isinstance(spread, HydratedTable)
    assert (spread.state, spread.causes, spread.rows) == ("unavailable", ["run_other_boundary"], [])
    empty = json.dumps(Separate().model_dump())
    materials = json.dumps(Separate(stages=("materials",)).model_dump())
    assert spread.reason == (
        f"run {run.id} reports {empty} separately, and the source {materials}; "
        f"start_monte_carlo with reported_separately={materials}"
    )


async def test_a_sensitivity_block_reads_a_run_leaving_the_same_stages_in_another_order(
    running: ServerContext,
) -> None:
    system = staged_fixture("run_boundary_order")
    extra = system.process("frame").model_copy(
        deep=True,
        update={
            "id": uuid.uuid4(),
            "code": "packaging",
            "name": "packaging",
            "metadata": {**system.process("frame").metadata, "life_cycle_stage": "packaging"},
        },
    )
    extra.exchanges = [
        exchange.model_copy(update={"id": uuid.uuid4()}) for exchange in extra.exchanges
    ]
    system = system.model_copy(update={"processes": [*system.processes, extra]})
    system = await stored(running, system)
    source = await source_of(
        running, system, reported_separately=ReportedSeparately(stages=["materials", "assembly"])
    )
    held = await hydrate_source(running, source, source.alias, "en")
    posted = await posted_run(running, held, separate=Separate(stages=("assembly", "materials")))
    run = await running.runs.update_run(posted.id, RunPatch(status="done", result=a_result(4.2)))
    document = await report_of(
        running,
        group_of(SensitivityBlock(id="spread", alias="w", mode="monte_carlo", run_id=run.id)),
        sources=[source],
    )
    hydrated = await hydrate_report(running, await running.reports.get_report(document.id))
    spread = hydrated.blocks["spread"]
    assert isinstance(spread, HydratedTable)
    assert spread.state == "ok" and [row.key for row in spread.rows] == [row_key(GWP_ID)]


async def test_a_run_citation_over_a_block_with_another_boundary_is_refused_by_its_cause(
    running: ServerContext,
) -> None:
    system = await stored(running, staged_fixture("run_boundary_citation"))
    source = await source_of(
        running, system, reported_separately=ReportedSeparately(stages=["materials"])
    )
    held = await hydrate_source(running, source, source.alias, "en")
    posted = await posted_run(running, held, separate=Separate())
    run = await running.runs.update_run(posted.id, RunPatch(status="done", result=a_result(4.2)))
    row = row_key(GWP_ID)
    reference = f"run:spread:{row}:median"
    block = SensitivityBlock(id="spread", alias="w", mode="monte_carlo", run_id=run.id)
    server = registered(running, reports)
    async with Client(server) as client:
        report_id = await created(client, "Other boundary")
        await pinned(client, report_id, source)
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": block.model_dump(mode="json"),
            },
        )
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "create_report_block",
                {
                    "report_id": report_id,
                    "group_id": "findings",
                    "block": {
                        "kind": "narrative",
                        "id": "read",
                        "body": f"Median {{{{{reference}}}}}.",
                    },
                },
            )
    refused = json.loads(str(caught.value))
    assert refused["error"] == "invalid"
    empty = json.dumps(Separate().model_dump())
    materials = json.dumps(Separate(stages=("materials",)).model_dump())
    assert refused["message"].startswith(f"{reference}: run {run.id} reports {empty} separately")
    assert f"start_monte_carlo with reported_separately={materials}" in refused["message"]
    stored_id = (
        await report_of(
            running,
            group_of(
                block,
                NarrativeBlock(id="read", body=f"Median {{{{{reference}}}}}."),
            ),
            sources=[source],
        )
    ).id
    async with Client(server) as client:
        answer = (
            await client.call_tool("get_report", {"report_id": str(stored_id)})
        ).structured_content["value"]
    narrative = answer["blocks"]["read"]
    assert narrative["runs"] is None
    assert narrative["check"]["rendered"] is None
    assert narrative["check"]["causes"] == ["run_other_boundary"]


async def test_a_run_citation_prints_its_blocks_cell_and_a_title_cites_it(
    running: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, _frame = widget_and_frame
    run = await finished_run(running, widget)
    row = row_key(GWP_ID)
    reference = f"run:spread:{row}:median"
    server = registered(running, reports)
    async with Client(server) as client:
        report_id = await created(client, "Run median")
        await pinned(client, report_id, widget)
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "sensitivity",
                    "id": "spread",
                    "alias": "w",
                    "mode": "monte_carlo",
                    "run_id": str(run.id),
                },
            },
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "narrative",
                    "id": "read",
                    "title": f"Median {{{{{reference}|4}}}}",
                    "body": f"The median is {{{{{reference}|4}}}}.",
                },
            },
        )
        answer = (
            await client.call_tool("get_report", {"report_id": report_id})
        ).structured_content["value"]
    block = answer["blocks"]["read"]
    assert block["title"] == "Median 4.200 kg CO2-Eq"
    assert [run["text"] for run in block["runs"] if run["kind"] == "figure"] == ["4.200 kg CO2-Eq"]
    labels = {figure["key"]: figure["label"] for figure in answer["figures"]}
    assert labels[reference] == "median of Climate change, widget_linking"
    assert answer["blocks"]["spread"]["rows"][0]["terms"][0] == reference


@pytest.mark.parametrize(
    ("language", "tail"),
    [
        ("en", ", with materials reported separately"),
        ("es", ", con materials informado por separado"),
    ],
)
async def test_a_run_figure_label_names_the_stages_its_source_leaves_out(
    running: ServerContext, language: str, tail: str
) -> None:
    system = await stored(running, staged_fixture(f"run_label_{language}"))
    source = await source_of(
        running, system, reported_separately=ReportedSeparately(stages=["materials"])
    )
    held = await hydrate_source(running, source, source.alias, "en")
    posted = await posted_run(running, held, separate=Separate(stages=("materials",)))
    run = await running.runs.update_run(posted.id, RunPatch(status="done", result=a_result(4.2)))
    row = row_key(GWP_ID)
    reference = f"run:spread:{row}:median"
    server = registered(running, reports)
    async with Client(server) as client:
        made = await client.call_tool(
            "create_report", {"title": "Apart label", "language": language}
        )
        report_id = str(made.structured_content["value"]["id"])
        await pinned(client, report_id, source)
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "sensitivity",
                    "id": "spread",
                    "alias": "w",
                    "mode": "monte_carlo",
                    "run_id": str(run.id),
                },
            },
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "narrative",
                    "id": "read",
                    "body": f"Median {{{{{reference}}}}}.",
                },
            },
        )
        answer = (
            await client.call_tool("get_report", {"report_id": report_id})
        ).structured_content["value"]
    labels = {figure["key"]: figure["label"] for figure in answer["figures"]}
    assert labels[reference].endswith(tail)


@pytest.mark.parametrize("language", ["en", "es"])
async def test_a_run_draw_citation_prints_whole_in_both_languages(
    running: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
    language: str,
) -> None:
    widget, _frame = widget_and_frame
    run = await finished_run(running, widget, n=1000)
    row = row_key(GWP_ID)
    reference = f"run:spread:{row}:n"
    server = registered(running, reports)
    async with Client(server) as client:
        made = await client.call_tool("create_report", {"title": "Draws", "language": language})
        report_id = str(made.structured_content["value"]["id"])
        await pinned(client, report_id, widget)
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "sensitivity",
                    "id": "spread",
                    "alias": "w",
                    "mode": "monte_carlo",
                    "run_id": str(run.id),
                },
            },
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "narrative",
                    "id": "read",
                    "body": f"Draws {{{{{reference}}}}}.",
                },
            },
        )
        answer = (
            await client.call_tool("get_report", {"report_id": report_id})
        ).structured_content["value"]
    block = answer["blocks"]["read"]
    assert [run["text"] for run in block["runs"] if run["kind"] == "figure"] == ["1000"]


async def test_a_run_ref_that_answers_no_figure_refuses_a_write_and_leaves_prose_undrawn(
    running: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, _frame = widget_and_frame
    held = await hydrate_source(running, widget, widget.alias, "en")
    valid = await finished_run(running, widget)
    queued = await posted_run(running, held)
    moved_posted = await posted_run(running, held, at_hash="0" * 64)
    moved = await running.runs.update_run(
        moved_posted.id, RunPatch(status="done", result=a_result(4.2))
    )
    missing = uuid.uuid4()
    row = row_key(GWP_ID)
    bad = {
        "contribution": f"run:parts:{row}:median",
        "missing_row": "run:spread:nonesuch:median",
        "absent_block": f"run:nope:{row}:median",
        "unfinished": f"run:queued:{row}:median",
        "moved": f"run:elsewhere:{row}:median",
        "missing": f"run:nonesuch:{row}:median",
    }
    expected = {
        "contribution": (
            "figure_missing",
            f"the report holds no value for {bad['contribution']}",
        ),
        "missing_row": ("figure_missing", f"the report holds no value for {bad['missing_row']}"),
        "absent_block": (
            "figure_missing",
            f"the report holds no value for {bad['absent_block']}",
        ),
        "unfinished": ("run_unfinished", f"run {queued.id} is queued with no result"),
        "moved": (
            "run_moved",
            f"run {moved.id} was computed at {'0' * 64}, and the source pins {widget.content_hash}",
        ),
        "missing": (
            "run_missing",
            f"the store lists no run {missing} of {widget.product_system_id}",
        ),
    }
    sensitivity = [
        SensitivityBlock(id="spread", alias="w", mode="monte_carlo", run_id=valid.id),
        SensitivityBlock(id="queued", alias="w", mode="monte_carlo", run_id=queued.id),
        SensitivityBlock(id="elsewhere", alias="w", mode="monte_carlo", run_id=moved.id),
        SensitivityBlock(id="nonesuch", alias="w", mode="monte_carlo", run_id=missing),
    ]
    contribution = ContributionBlock(id="parts", alias="w", method_id=GWP_ID, by="process")
    server = registered(running, reports)
    async with Client(server) as client:
        report_id = await created(client, "Refused runs")
        await pinned(client, report_id, widget)
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        for block in [*sensitivity, contribution]:
            await client.call_tool(
                "create_report_block",
                {
                    "report_id": report_id,
                    "group_id": "findings",
                    "block": block.model_dump(mode="json"),
                },
            )
        for named, reference in bad.items():
            with pytest.raises(ToolError) as caught:
                await client.call_tool(
                    "create_report_block",
                    {
                        "report_id": report_id,
                        "group_id": "findings",
                        "block": {
                            "kind": "narrative",
                            "id": f"refused_{named}",
                            "body": f"Value {{{{{reference}}}}}.",
                        },
                    },
                )
            refused = json.loads(str(caught.value))
            assert refused["error"] == "invalid"
            assert refused["message"] == f"{reference}: {expected[named][1]}"
        stored_id = (
            await report_of(
                running,
                group_of(
                    *sensitivity,
                    contribution,
                    *(
                        NarrativeBlock(id=f"stored_{named}", body=f"Value {{{{{reference}}}}}.")
                        for named, reference in bad.items()
                    ),
                ),
                sources=[widget],
            )
        ).id
        answer = (
            await client.call_tool("get_report", {"report_id": str(stored_id)})
        ).structured_content["value"]
    for named, reference in bad.items():
        block = answer["blocks"][f"stored_{named}"]
        cause, reason = expected[named]
        assert block["runs"] is None
        assert block["check"]["rendered"] is None
        assert block["check"]["causes"] == [cause]
        assert f"{reference}: {reason}" in block["check"]["missing"]


@pytest.mark.parametrize("operator", ["sum", "percent"])
async def test_no_operator_takes_a_run_figure(
    running: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
    operator: str,
) -> None:
    widget, _frame = widget_and_frame
    run = await finished_run(running, widget)
    row = row_key(GWP_ID)
    reference = f"run:spread:{row}:median"
    server = registered(running, reports)
    async with Client(server) as client:
        report_id = await created(client, "Refused operator")
        await pinned(client, report_id, widget)
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "sensitivity",
                    "id": "spread",
                    "alias": "w",
                    "mode": "monte_carlo",
                    "run_id": str(run.id),
                },
            },
        )
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "create_report_block",
                {
                    "report_id": report_id,
                    "group_id": "findings",
                    "block": {
                        "kind": "narrative",
                        "id": "read",
                        "body": (f"Value {{{{{operator}({reference},{reference})}}}}."),
                    },
                },
            )
    refused = json.loads(str(caught.value))
    assert refused["message"] == (
        f"{reference} is a run's figure, which is read, not calculated with"
    )


async def test_a_run_deleted_and_run_again_with_another_seed_grades_the_narrative(
    running: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, _frame = widget_and_frame
    first = await finished_run(running, widget, median=4.2)
    row = row_key(GWP_ID)
    reference = f"run:spread:{row}:median"
    server = registered(running, reports)
    async with Client(server) as client:
        report_id = await created(client, "Re-run")
        await pinned(client, report_id, widget)
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        sensitivity = {
            "kind": "sensitivity",
            "id": "spread",
            "alias": "w",
            "mode": "monte_carlo",
            "run_id": str(first.id),
        }
        await client.call_tool(
            "create_report_block",
            {"report_id": report_id, "group_id": "findings", "block": sensitivity},
        )
        placed = await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "narrative",
                    "id": "read",
                    "body": f"Median {{{{{reference}}}}}.",
                },
            },
        )
        assert placed.structured_content["value"]["block"]["pinned"] == {
            reference: pytest.approx(4.2)
        }
        await running.runs.delete_runs(widget.product_system_id)
        second = await finished_run(running, widget, median=5.0, seed=999)
        assert second.config.seed == 999
        await client.call_tool(
            "update_report_block",
            {
                "report_id": report_id,
                "block": sensitivity | {"run_id": str(second.id)},
            },
        )
        answer = (
            await client.call_tool("get_report", {"report_id": report_id})
        ).structured_content["value"]
        checked = (
            await client.call_tool("check_report", {"report_id": report_id})
        ).structured_content["value"]
    block = answer["blocks"]["read"]
    assert block["check"]["staleness"] == "rewrite"
    [figure] = block["check"]["moved"]
    assert figure["key"] == reference
    assert figure["pinned"] == pytest.approx(4.2)
    assert figure["current"] == pytest.approx(5.0)
    assert figure["unit"] == "kg CO2-Eq"
    [status] = checked["narratives"]
    assert (status["block_id"], status["staleness"]) == ("read", "rewrite")


async def test_a_block_over_a_source_that_was_not_read_answers_unavailable_naming_why(
    context: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, _frame = widget_and_frame
    gone = SourceRef(alias="gone", product_system_id=uuid.uuid4(), content_hash="0" * 64)
    document = await report_of(
        context,
        group_of(
            RollupBlock(id="roll", aliases=["gone"], method_id=GWP_ID, by="source"),
            ContributionBlock(id="parts", alias="gone", method_id=GWP_ID, by="process"),
            RollupBlock(id="unknown", aliases=["w"], method_id="m_0000000000", by="source"),
            ContributionBlock(id="naming", alias="w", method_id="m_0000000000", by="process"),
        ),
        sources=[widget, gone],
    )
    hydrated = await hydrate_report(context, await context.reports.get_report(document.id))
    roll = hydrated.blocks["roll"]
    assert isinstance(roll, HydratedTable)
    assert roll.state == "unavailable" and roll.rows == []
    assert roll.causes == ["method_missing", "source_unread"]
    assert roll.reason == f"gone is system_missing; the database holds no method {GWP_ID}"
    parts = hydrated.blocks["parts"]
    assert isinstance(parts, HydratedTable)
    assert parts.state == "unavailable" and parts.rows == []
    assert parts.causes == ["source_unread"]
    assert parts.reason == (
        f"gone is system_missing: the store holds no product system {gone.product_system_id}"
    )
    unknown = hydrated.blocks["unknown"]
    assert isinstance(unknown, HydratedTable)
    assert unknown.state == "unavailable" and unknown.rows == []
    assert unknown.causes == ["method_missing"]
    assert unknown.reason == "w is ok; the database holds no method m_0000000000"
    naming = hydrated.blocks["naming"]
    assert isinstance(naming, HydratedTable)
    assert naming.causes == ["method_missing"]


async def test_get_report_answers_the_hydrated_report_and_its_page(
    context: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, _frame = widget_and_frame
    document = await report_of(
        context,
        group_of(ComparisonBlock(id="scores", aliases=["w"], method_ids=[GWP_ID])),
        sources=[widget],
    )
    bound = dataclasses.replace(context, view_url="http://192.0.2.86:39029?token=abc")
    async with Client(registered(bound, reports)) as client:
        answer = await client.call_tool("get_report", {"report_id": str(document.id)})
    assert answer.structured_content["view_url"] == (
        f"http://192.0.2.86:39029/reports/{document.id}?token=abc"
    )
    value = answer.structured_content["value"]
    assert (value["document"]["id"], value["seq"]) == (str(document.id), 1)
    assert [source["alias"] for source in value["sources"]] == ["w"]
    assert value["blocks"]["scores"]["rows"][0]["cells"][0] == pytest.approx(4.158)
    assert f"score:w:{GWP_ID}" in value["values"]


async def test_get_report_answers_the_page_the_history_and_the_pdf(
    context: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, _frame = widget_and_frame
    document = await report_of(
        context,
        group_of(SourceTableBlock(id="pinned")),
        sources=[widget],
    )
    bound = dataclasses.replace(context, view_url="http://127.0.0.1:1?token=abc")
    async with Client(registered(bound, reports)) as client:
        served = (
            await client.call_tool("get_report", {"report_id": str(document.id)})
        ).structured_content
    assert served["view_url"] == f"http://127.0.0.1:1/reports/{document.id}?token=abc"
    assert served["history_url"] == f"http://127.0.0.1:1/reports/{document.id}/history?token=abc"
    assert served["pdf_url"] == (
        f"http://127.0.0.1:1/api/reports/{document.id}/export?format=pdf&token=abc"
    )
    async with Client(registered(context, reports)) as client:
        unserved = (
            await client.call_tool("get_report", {"report_id": str(document.id)})
        ).structured_content
    assert [unserved["view_url"], unserved["history_url"], unserved["pdf_url"]] == [
        None,
        None,
        None,
    ]


async def test_list_reports_names_the_report_a_person_just_wrote(
    context: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, _frame = widget_and_frame
    document = await report_of(
        context,
        group_of(SourceTableBlock(id="pinned")),
        sources=[widget],
    )
    server = registered(context, reports)
    async with Client(server) as client:
        listed = await client.call_tool("list_reports", {})
        one = await client.call_tool("get_report", {"report_id": str(document.id)})
    first = listed.structured_content["value"][0]
    assert first["id"] == str(document.id)
    assert (first["title"], first["seq"], first["block_count"]) == ("Study", 1, 1)
    assert [group["id"] for group in first["groups"]] == ["findings"]
    assert [source["alias"] for source in first["sources"]] == ["w"]
    assert one.structured_content["view_url"] is None


async def test_a_listing_names_a_source_whose_system_moved_past_its_pin(
    context: ServerContext,
) -> None:
    kept = await stored(context, renamed(fixture_system().product_system, "listed"))
    source = await source_of(context, kept, "w")
    document = await report_of(context, group_of(SourceTableBlock(id="pinned")), sources=[source])
    server = registered(context, reports, parameters)
    async with Client(server) as client:
        pinned = (await client.call_tool("list_reports", {})).structured_content["value"]
        await client.call_tool(
            "set_parameters",
            {"product_system_id": str(kept.id), "parameters": [{"name": "mass", "value": 3.0}]},
        )
        after = (await client.call_tool("list_reports", {})).structured_content["value"]
    before = next(one for one in pinned if one["id"] == str(document.id))
    assert before["moved"] == []
    assert [group["number"] for group in before["groups"]] == ["1"]
    changed = next(one for one in after if one["id"] == str(document.id))
    assert changed["moved"] == ["w"]


async def test_the_listing_reads_every_product_system_once_for_two_reports(
    ports_only: ServerContext,
) -> None:
    counting = CountingStorage()
    listing = dataclasses.replace(ports_only, storage=counting)
    async with Client(registered(listing, systems)) as client:
        for name in ("one", "two"):
            await client.call_tool("create_product_system", {"name": name, "database": FIXTURE_DB})
    held = await counting.list_product_systems()
    source = SourceRef(alias="w", product_system_id=held[0].id, content_hash=held[0].hash)
    for title in ("One", "Two"):
        await listing.reports.put_report(
            ReportDocument(id=uuid.uuid4(), title=title, sources=[source]),
            listing.actor,
            "created",
            base=None,
        )
    counting.reads = 0
    async with Client(registered(listing, reports)) as client:
        answered = await client.call_tool("list_reports", {})
    assert len(answered.structured_content["value"]) == 2
    assert counting.reads == 1


async def test_check_report_answers_currency_prose_and_gates(
    context: ServerContext,
    moved: tuple[ProductSystem, ProductSystem],
) -> None:
    first, _second = moved
    source = await source_of(context, first)
    document = await report_of(
        context,
        NamedGroup(
            id="checks",
            title="Checks",
            blocks=[
                NarrativeBlock(
                    id="read",
                    body=f"The score is {{{{score:w:{GWP_ID}}}}}.",
                    pinned={f"score:w:{GWP_ID}": 1.0},
                ),
                GateBlock(id="gate", checks=["hash_currency", "narrative_staleness"]),
                GateBlock(id="builds", checks=["database_consistency"]),
            ],
        ),
        sources=[source],
    )
    server = registered(context, reports)
    async with Client(server) as client:
        answer = await client.call_tool("check_report", {"report_id": str(document.id)})
    value = answer.structured_content["value"]
    assert (value["id"], value["seq"], value["passed"]) == (str(document.id), 1, False)
    [stated] = value["sources"]
    assert (stated["state"], stated["current"]) == ("ok", False)
    [narrative] = value["narratives"]
    assert (narrative["block_id"], narrative["staleness"]) == ("read", "rewrite")
    gates = {gate["id"]: gate for gate in value["gates"]}
    assert gates["gate"]["passed"] is False
    assert {one["check"]: one["outcome"] for one in gates["gate"]["findings"]} == {
        "hash_currency": "fail",
        "narrative_staleness": "fail",
    }
    assert gates["builds"]["passed"] is True


async def test_check_report_names_a_block_that_draws_nothing_and_its_cause(
    running: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, _frame = widget_and_frame
    run_id = uuid.uuid4()
    document = await report_of(
        running,
        group_of(
            SensitivityBlock(id="mc_base", alias="w", mode="monte_carlo", run_id=run_id),
            GateBlock(id="gate", checks=["hash_currency"]),
        ),
        sources=[widget],
    )
    server = registered(running, reports)
    async with Client(server) as client:
        answer = await client.call_tool("check_report", {"report_id": str(document.id)})
    value = answer.structured_content["value"]
    assert [gate["passed"] for gate in value["gates"]] == [True]
    assert value["passed"] is False
    assert value["incomplete"] == [
        {
            "block_id": "mc_base",
            "kind": "sensitivity",
            "state": "unavailable",
            "causes": ["run_missing"],
            "reason": f"the store lists no run {run_id} of {widget.product_system_id}",
        }
    ]


async def test_a_report_answers_its_sections_its_about_line_and_its_check(
    context: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, frame = widget_and_frame
    document = await report_of(
        context,
        NamedGroup(
            id="compare",
            title="Compare",
            description="What each source scores",
            blocks=[
                ComparisonBlock(id="scores", aliases=["w", "f"], method_ids=[GWP_ID]),
                GateBlock(id="gate", checks=["hash_currency", "source_states"]),
            ],
        ),
        sources=[widget, frame],
    )
    server = registered(context, reports)
    async with Client(server) as client:
        answered = await client.call_tool("get_report", {"report_id": str(document.id)})
        checked = await client.call_tool("check_report", {"report_id": str(document.id)})
    value = answered.structured_content["value"]
    assert value["about"] == "fixture · gwp · 2 sources"
    [section] = value["sections"]
    assert (section["id"], section["number"], section["title"], section["description"]) == (
        "compare",
        "1",
        "Compare",
        "What each source scores",
    )
    assert section["items"] == [
        {
            "id": "scores",
            "number": "1.1",
            "label": "table",
            "caption": "Scores of each source",
            "footnote": "gwp · fixture",
            "chart": None,
            "table": True,
            "width": "full",
            "layout": {"transposed": False, "wide": False, "parts": [[0]]},
            "gap": None,
        },
        {
            "id": "gate",
            "number": None,
            "label": None,
            "caption": "Consistency check",
            "footnote": None,
            "chart": None,
            "table": False,
            "width": "full",
            "layout": None,
            "gap": None,
        },
    ]
    check = value["check"]
    assert (check["passed"], check["sources_current"]) == (True, 2)
    assert [gate["id"] for gate in check["gates"]] == ["gate"]
    assert checked.structured_content["value"] == check


async def test_a_spanish_report_prepares_spanish_words_and_numbers(
    context: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, frame = widget_and_frame
    document = ReportDocument(
        id=uuid.uuid4(),
        title="Estudio",
        description="Dos sistemas, una puntuacion",
        language="es",
        sources=[widget, frame],
        groups=[
            NamedGroup(
                id="lectura",
                title="Lectura",
                blocks=[
                    ComparisonBlock(id="scores", aliases=["w", "f"], method_ids=[GWP_ID]),
                    ContributionBlock(id="parts", alias="w", method_id=GWP_ID, by="stage"),
                    SourceTableBlock(id="pinned"),
                    GateBlock(id="gate", checks=["hash_currency", "source_states"]),
                    NarrativeBlock(
                        id="read",
                        body=f"La puntuacion es {{{{score:w:{GWP_ID}}}}}.",
                    ),
                    SensitivityBlock(id="spread", alias="w", mode="tornado"),
                ],
            )
        ],
    )
    await context.reports.put_report(document, context.actor, "created", base=None)
    server = registered(context, reports)
    async with Client(server) as client:
        answered = await client.call_tool("get_report", {"report_id": str(document.id)})
    value = answered.structured_content["value"]
    assert value["words"]["table"] == "Tabla"
    assert "fuentes" in value["about"]
    [section] = value["sections"]
    items = {item["id"]: item for item in section["items"]}
    assert items["scores"]["caption"] == "Resultados de cada fuente"
    assert items["parts"]["caption"].endswith(" de widget_linking, por etapa del ciclo de vida")
    assert items["pinned"]["caption"] == "Fuentes"
    assert items["gate"]["caption"] == "Control de coherencia"
    assert items["spread"]["gap"] == "EcoSemantic no calcula este tipo de figura."
    assert value["draft"]["heading"] == "Borrador · incompleto"
    assert any(
        "EcoSemantic no calcula este tipo de figura." in line["text"]
        for line in value["draft"]["lines"]
    )
    assert value["draft"]["groups"] == [
        {
            "text": "EcoSemantic no calcula este tipo de figura.",
            "count": "1 parte",
            "parts": [
                {
                    "section_id": "lectura",
                    "block_id": "spread",
                    "name": "1 Lectura — Tornado de widget_linking",
                    "reason": (
                        "a tornado study is a calculation the calculation port does not offer"
                    ),
                }
            ],
        }
    ]
    assert value["draft"]["next"] == "review"
    tables = [block for block in value["blocks"].values() if block["form"] == "table"]
    assert any("," in cell for table in tables for row in table["rows"] for cell in row["printed"])
    source_block = value["blocks"]["pinned"]
    labels = {column["key"]: column["label"] for column in source_block["columns"]}
    assert labels["label"] == "Fuente"
    assert labels["system"] == "Sistema de producto"
    assert labels["variant"] == "Caso"
    assert labels["role"] == "Rol"
    assert "current" not in labels and "state" not in labels
    lead = "".join(run["text"] for run in source_block["lead"])
    assert lead.startswith("Las 2 fuentes leen ")
    assert "Todas están calculadas y vigentes." in lead
    [gate] = [block for block in value["blocks"].values() if block["form"] == "gate"]
    finding = gate["findings"][0]
    assert (finding["check"], finding["outcome"]) == ("hash_currency", "pass")
    assert finding["check_label"] == "Vigencia del hash"
    assert finding["outcome_label"] == "cumple"
    assert finding["detail"] == "cada fuente está en su hash vigente"
    cleaned = json.loads(json.dumps(value, ensure_ascii=False))
    cleaned.pop("document")
    for block in cleaned["blocks"].values():
        if block["form"] == "prose":
            block.pop("check")

    def strings(node: object) -> list[str]:
        if isinstance(node, dict):
            return [text for value in node.values() for text in strings(value)]
        if isinstance(node, list):
            return [text for value in node for text in strings(value)]
        return [node] if isinstance(node, str) else []

    written = strings(cleaned)
    for word in (
        "Table",
        "sources",
        "Scores of each source",
        "by life-cycle stage",
        "every source",
        "no stage",
        "product system",
        "Draft",
    ):
        found = [text for text in written if word in text]
        assert found == [], (word, found)


async def test_an_english_report_prepares_what_it_prepared(
    context: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, frame = widget_and_frame
    document = ReportDocument(
        id=uuid.uuid4(),
        title="Study",
        description="Two systems, one score",
        sources=[widget, frame],
        groups=[
            NamedGroup(
                id="reading",
                title="Reading",
                blocks=[
                    ComparisonBlock(id="scores", aliases=["w", "f"], method_ids=[GWP_ID]),
                    SourceTableBlock(id="sources"),
                    GateBlock(id="gate", checks=["hash_currency", "source_states"]),
                    SensitivityBlock(id="spread", alias="w", mode="tornado"),
                ],
            )
        ],
    )
    await context.reports.put_report(document, context.actor, "created", base=None)
    server = registered(context, reports)
    async with Client(server) as client:
        answered = await client.call_tool("get_report", {"report_id": str(document.id)})
    value = answered.structured_content["value"]
    assert value["words"]["table"] == "Table"
    assert value["about"].endswith("2 sources")
    [section] = value["sections"]
    items = {item["id"]: item for item in section["items"]}
    assert items["scores"]["caption"] == "Scores of each source"
    assert items["sources"]["caption"] == "Sources"
    assert items["gate"]["caption"] == "Consistency check"
    assert items["spread"]["gap"] == "EcoSemantic does not compute this kind of figure."
    assert value["draft"]["heading"] == "Draft · incomplete"
    assert value["draft"]["groups"] == [
        {
            "text": "EcoSemantic does not compute this kind of figure.",
            "count": "1 part",
            "parts": [
                {
                    "section_id": "reading",
                    "block_id": "spread",
                    "name": "1 Reading — Tornado of widget_linking",
                    "reason": (
                        "a tornado study is a calculation the calculation port does not offer"
                    ),
                }
            ],
        }
    ]
    assert value["draft"]["next"] == "review"
    source_block = value["blocks"]["sources"]
    labels = {column["key"]: column["label"] for column in source_block["columns"]}
    assert labels["label"] == "Source"
    assert labels["system"] == "Product system"
    assert labels["variant"] == "Case"
    assert labels["role"] == "Role"
    assert "current" not in labels and "state" not in labels
    lead = "".join(run["text"] for run in source_block["lead"])
    assert lead.startswith("The 2 sources read ")
    assert "All are read and current." in lead
    [gate] = [block for block in value["blocks"].values() if block["form"] == "gate"]
    finding = gate["findings"][0]
    assert finding["check_label"] == "Hash currency"
    assert finding["outcome_label"] == "passes"
    assert finding["detail"] == "every source is at its current hash"


async def test_a_narrative_s_findings_stay_english_in_a_spanish_report(
    context: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, _frame = widget_and_frame
    document = ReportDocument(
        id=uuid.uuid4(),
        title="Estudio",
        description="Una narrativa",
        language="es",
        sources=[widget],
        groups=[
            NamedGroup(
                id="lectura",
                title="Lectura",
                blocks=[
                    NarrativeBlock(
                        id="read",
                        body=(f"El puntaje es {{{{score:w:{GWP_ID}}}}} y 4.2 kg CO2-Eq."),
                        pinned={f"score:w:{GWP_ID}": 1.0},
                    )
                ],
            )
        ],
    )
    await context.reports.put_report(document, context.actor, "created", base=None)
    server = registered(context, reports)
    async with Client(server) as client:
        answered = await client.call_tool("get_report", {"report_id": str(document.id)})
    block = answered.structured_content["value"]["blocks"]["read"]
    check = block["check"]
    assert check["staleness"] == "rewrite"
    assert check["bare_numbers"][0]["text"] == "4.2"
    assert any("typed, not cited" in point for point in check["open_points"])
    assert block["moved"] == [f"score:w:{GWP_ID} 1.00 kg CO2-Eq → 4.16 kg CO2-Eq"]
    assert block["runs"][1]["text"] == "4,16 kg CO2-Eq"


async def test_compare_product_systems_scores_several_systems_over_several_methods(
    context: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, frame = widget_and_frame
    unpinned = frame.model_copy(update={"content_hash": None})
    server = registered(context, reports)
    async with Client(server) as client:
        answer = await client.call_tool(
            "compare_product_systems",
            {
                "sources": [widget.model_dump(mode="json"), unpinned.model_dump(mode="json")],
                "method_ids": [GWP_ID, WATER_ID],
            },
        )
    value = answer.structured_content["value"]
    assert [source["alias"] for source in value["sources"]] == ["w", "f"]
    assert [source["state"] for source in value["sources"]] == ["ok", "ok"]
    assert value["sources"][1]["content_hash"] == frame.content_hash
    table = value["table"]
    assert (table["kind"], table["id"], table["state"]) == ("comparison_matrix", "comparison", "ok")
    assert [column["key"] for column in table["columns"]] == [GWP_ID, WATER_ID]
    assert [row["key"] for row in table["rows"]] == ["w", "f"]
    assert table["rows"][0]["cells"][0] == pytest.approx(4.158)
    assert table["rows"][1]["cells"][0] == pytest.approx(6.672)


async def test_a_comparison_says_which_source_is_scored_for_one_of_what_its_process_makes(
    context: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
    fixture_system_stored: ProductSystem,
) -> None:
    system = fixture_system_stored.model_copy(deep=True, update={"hash": None, "id": uuid.uuid4()})
    system.process("widget").exchanges[0].amount = 2.0
    await context.storage.put_product_system(system, context.actor, "created")
    pair = {"alias": "pair", "label": "A pair", "product_system_id": str(system.id)}
    whole = widget_and_frame[0].model_dump(mode="json")
    server = registered(context, reports)
    async with Client(server) as client:

        async def hint(*sources: dict[str, object]) -> str | None:
            answer = await client.call_tool(
                "compare_product_systems", {"sources": list(sources), "method_ids": [GWP_ID]}
            )
            return answer.structured_content["hint"]

        assert await hint(whole, pair) == (
            "A pair: this is for 1 unit of widget, and its process 'widget' makes 2: "
            "a quantity of 2 answers for all of it"
        )
        assert await hint(whole, {**pair, "quantity": 1.0}) is None
        assert await hint(whole, {**pair, "quantity": 2.0}) is None


async def test_a_comparison_of_one_alias_twice_is_refused(
    context: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, _frame = widget_and_frame
    server = registered(context, reports)
    async with Client(server) as client:
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "compare_product_systems",
                {
                    "sources": [widget.model_dump(mode="json"), widget.model_dump(mode="json")],
                    "method_ids": [GWP_ID],
                },
            )
    refused = json.loads(str(caught.value))
    assert (refused["error"], refused["message"]) == ("invalid", "a comparison names w twice")


async def test_a_report_the_store_holds_not_is_not_found(context: ServerContext) -> None:
    server = registered(context, reports)
    missing = uuid.uuid4()
    async with Client(server) as client:
        for tool in ("get_report", "check_report"):
            with pytest.raises(ToolError) as caught:
                await client.call_tool(tool, {"report_id": str(missing)})
            assert json.loads(str(caught.value))["error"] == "not_found", tool


async def created(client: Client, title: str = "Portfolio") -> str:
    """The id of a report the tools started."""
    made = await client.call_tool("create_report", {"title": title, "description": "two systems"})
    return str(made.structured_content["value"]["id"])


NO_SETTINGS = {
    "text_size": None,
    "margins": None,
    "spacing": None,
    "paper": None,
    "primary": None,
    "accent": None,
    "contents": None,
    "section_page": None,
    "appendix": None,
}


async def pinned(client: Client, report_id: str, source: SourceRef, alias: str = "w") -> None:
    """A source the tools pinned into the report under this alias."""
    await client.call_tool(
        "create_report_source",
        {
            "report_id": report_id,
            "alias": alias,
            "product_system_id": str(source.product_system_id),
            "reported_separately": (
                None
                if source.reported_separately is None
                else source.reported_separately.model_dump()
            ),
        },
    )


async def committed_template(
    context: ServerContext,
    *,
    template_id: uuid.UUID | None = None,
    name: str = "Firm",
    language: Language = "en",
    look: str = "editorial",
    settings: LookSettings | None = None,
    revision: int = 1,
    retired: bool = False,
) -> StoredTemplate:
    """A template kept at this revision over the one before it."""
    ident = uuid.uuid4() if template_id is None else template_id
    document = ReportTemplate(
        id=ident,
        name=name,
        language=language,
        look=look,
        settings=LookSettings() if settings is None else settings,
        outline=Outline(),
    )
    record = StoredTemplate(
        document=document,
        log=[
            ReportLogEntry(
                seq=seq,
                timestamp=datetime(2026, 1, 1, tzinfo=UTC),
                actor=context.actor,
                message="created the template",
            )
            for seq in range(1, revision + 1)
        ],
        retired=retired,
    )
    await context.templates.commit(record, base=None if revision == 1 else revision - 1)
    return record


async def test_create_report_takes_a_template_for_its_look_language_and_settings(
    context: ServerContext,
) -> None:
    settings = LookSettings(text_size="large", paper="letter")
    template = await committed_template(
        context, name="Informe", language="es", look="editorial", settings=settings
    )
    server = registered(context, reports)
    async with Client(server) as client:
        made = await client.call_tool(
            "create_report", {"title": "Estudio", "template": str(template.document.id)}
        )
        stated = await client.call_tool(
            "create_report",
            {"title": "Study", "language": "en", "template": str(template.document.id)},
        )
        read = await client.call_tool(
            "get_report", {"report_id": made.structured_content["value"]["id"]}
        )
    value = made.structured_content["value"]
    assert value["template"] == {
        "id": str(template.document.id),
        "revision": 1,
        "name": "Informe",
        "look": "editorial",
        "settings": settings.model_dump(mode="json"),
    }
    assert value["language"] == "es"
    assert made.structured_content["logged"]["message"] == (
        "created the report from the template Informe"
    )
    look = read.structured_content["value"]["look"]
    assert (look["name"], look["held"], look["settings"]) == (
        "editorial",
        True,
        settings.model_dump(mode="json"),
    )
    assert stated.structured_content["value"]["language"] == "en"


async def test_update_report_takes_a_template_clears_the_own_and_restore_brings_back(
    context: ServerContext,
) -> None:
    template = await committed_template(context, name="Firm", look="editorial")
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client)
        await client.call_tool(
            "update_report",
            {
                "report_id": report_id,
                "look": "technical",
                "settings": {"text_size": "large", "margins": "wide"},
            },
        )
        before = await client.call_tool("get_report", {"report_id": report_id})
        taken = await client.call_tool(
            "update_report",
            {"report_id": report_id, "template": str(template.document.id)},
        )
        restored = await client.call_tool(
            "restore_report",
            {
                "report_id": report_id,
                "seq": before.structured_content["value"]["seq"],
            },
        )
    value = taken.structured_content["value"]
    assert (value["look"], value["settings"]) == (None, NO_SETTINGS)
    assert value["template"]["revision"] == 1
    assert taken.structured_content["logged"]["message"] == ("took the template Firm, revision 1")
    back = restored.structured_content["value"]
    assert (back["look"], back["template"]) == ("technical", None)
    assert (back["settings"]["text_size"], back["settings"]["margins"]) == (
        "large",
        "wide",
    )


async def test_update_report_takes_a_template_keeping_stated_settings_and_an_empty_one_off(
    context: ServerContext,
) -> None:
    template = await committed_template(context, name="Firm", look="editorial")
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client)
        await client.call_tool(
            "update_report",
            {"report_id": report_id, "look": "technical", "settings": {"margins": "wide"}},
        )
        taken = await client.call_tool(
            "update_report",
            {
                "report_id": report_id,
                "template": str(template.document.id),
                "settings": {"text_size": "small"},
            },
        )
        off = await client.call_tool("update_report", {"report_id": report_id, "template": ""})
        relooked = await client.call_tool(
            "update_report",
            {
                "report_id": report_id,
                "template": str(template.document.id),
                "look": "technical",
            },
        )
    value = taken.structured_content["value"]
    assert value["look"] is None
    assert (value["settings"]["text_size"], value["settings"]["margins"]) == ("small", None)
    assert value["template"]["revision"] == 1
    dropped = off.structured_content["value"]
    assert (dropped["template"], dropped["look"]) == (None, None)
    assert dropped["settings"]["text_size"] == "small"
    assert off.structured_content["logged"]["message"] == "took the template off"
    kept_look = relooked.structured_content["value"]
    assert (kept_look["look"], kept_look["settings"]) == ("technical", NO_SETTINGS)


async def test_taking_a_template_keeps_figures_sources_and_groups(
    context: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, _frame = widget_and_frame
    document = await report_of(
        context,
        group_of(ComparisonBlock(id="scores", aliases=["w"], method_ids=[GWP_ID])),
        sources=[widget],
    )
    template = await committed_template(
        context, name="Firm", look="editorial", settings=LookSettings(text_size="large")
    )
    before = await hydrate_report(context, await context.reports.get_report(document.id))
    server = registered(context, reports)
    async with Client(server) as client:
        await client.call_tool(
            "update_report", {"report_id": str(document.id), "template": str(template.document.id)}
        )
    after = await hydrate_report(context, await context.reports.get_report(document.id))
    assert after.figures == before.figures
    assert after.sources == before.sources
    assert after.document.groups == before.document.groups


async def test_a_later_template_revision_leaves_the_report_and_its_pdf_until_taken(
    context: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, _frame = widget_and_frame
    template = await committed_template(
        context, name="Firm", look="technical", settings=LookSettings(text_size="small")
    )
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Templated")
        await client.call_tool(
            "update_report", {"report_id": report_id, "template": str(template.document.id)}
        )
        await pinned(client, report_id, widget)
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "comparison_matrix",
                    "id": "scores",
                    "aliases": ["w"],
                    "method_ids": [GWP_ID],
                },
            },
        )
    first = await reports.report_file(context, uuid.UUID(report_id), "pdf")
    await committed_template(
        context,
        template_id=template.document.id,
        name="Firm",
        look="editorial",
        settings=LookSettings(text_size="large"),
        revision=2,
    )
    held = await context.reports.get_report(uuid.UUID(report_id))
    assert held.document.template is not None
    assert held.document.template.revision == 1
    second = await reports.report_file(context, uuid.UUID(report_id), "pdf")
    assert second.content == first.content
    async with Client(server) as client:
        taken = await client.call_tool(
            "update_report",
            {"report_id": report_id, "template": str(template.document.id)},
        )
    third = await reports.report_file(context, uuid.UUID(report_id), "pdf")
    assert taken.structured_content["value"]["template"]["revision"] == 2
    assert taken.structured_content["value"]["template"]["look"] == "editorial"
    assert third.content != second.content


async def test_a_retired_template_and_an_unknown_one_are_refused_with_their_words(
    context: ServerContext,
) -> None:
    retired = await committed_template(context, name="Old", retired=True)
    unknown = uuid.uuid4()
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client)
        for tool, arguments in (
            ("create_report", {"title": "Study", "template": str(retired.document.id)}),
            ("update_report", {"report_id": report_id, "template": str(retired.document.id)}),
        ):
            with pytest.raises(ToolError) as caught:
                await client.call_tool(tool, arguments)
            refused = json.loads(str(caught.value))
            assert (refused["error"], refused["message"]) == (
                "invalid",
                "the template Old is retired; update_report_template with retired false brings "
                "it back",
            )
        for tool, arguments in (
            ("create_report", {"title": "Study", "template": str(unknown)}),
            ("update_report", {"report_id": report_id, "template": str(unknown)}),
        ):
            with pytest.raises(ToolError) as caught:
                await client.call_tool(tool, arguments)
            refused = json.loads(str(caught.value))
            assert (refused["error"], refused["message"]) == (
                "not_found",
                f"no report template {unknown}",
            )


async def test_previewed_report_answers_the_pdf_of_the_stated_look_and_writes_nothing(
    context: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, _frame = widget_and_frame
    template = await committed_template(
        context, name="Firm", look="technical", settings=LookSettings(margins="wide")
    )
    group = group_of(ComparisonBlock(id="scores", aliases=["w"], method_ids=[GWP_ID]))
    templated = await report_of(context, group, sources=[widget])
    stated = await report_of(
        context,
        group_of(ComparisonBlock(id="scores", aliases=["w"], method_ids=[GWP_ID])),
        sources=[widget],
    )
    look = "editorial"
    settings = LookSettings(text_size="large")
    server = registered(context, reports)
    async with Client(server) as client:
        await client.call_tool(
            "update_report",
            {"report_id": str(templated.id), "template": str(template.document.id)},
        )
        await client.call_tool(
            "update_report",
            {
                "report_id": str(stated.id),
                "look": look,
                "settings": settings.model_dump(mode="json"),
            },
        )
        before = await context.reports.get_report(templated.id)
        preview = await reports.previewed_report(context, templated.id, look, settings)
        after = await context.reports.get_report(templated.id)
        actual = await reports.report_file(context, stated.id, "pdf")
    assert after.log == before.log
    assert preview.content == actual.content
    with pytest.raises(NotFound) as caught:
        await reports.previewed_report(context, templated.id, "sepia", settings)
    assert str(caught.value) == (
        "no look sepia; this server holds briefing, declaration, editorial, plain, sheet, technical"
    )
    with pytest.raises(NotFound) as missing:
        await reports.previewed_report(context, uuid.uuid4(), "sepia", settings)
    assert str(missing.value) == (
        "no look sepia; this server holds briefing, declaration, editorial, plain, sheet, technical"
    )


async def test_create_report_and_update_report_descriptions_name_the_template(
    context: ServerContext,
) -> None:
    server = registered(context, reports)
    async with Client(server) as client:
        tools = {tool.name: tool.description for tool in await client.list_tools()}
    assert (
        "template, an id list_report_templates answers, gives the report that template's look, "
        "settings and language; add_template_sections then fills its sections"
    ) in tools["create_report"]
    assert (
        "template takes the last revision of a template, clearing the report's own look and "
        "settings, and an empty one takes it off"
    ) in tools["update_report"]


async def test_a_report_is_created_in_the_language_named(context: ServerContext) -> None:
    server = registered(context, reports)
    async with Client(server) as client:
        made = await client.call_tool("create_report", {"title": "Informe", "language": "es"})
    assert made.structured_content["value"]["language"] == "es"


async def test_a_report_names_english_when_it_names_no_language(context: ServerContext) -> None:
    server = registered(context, reports)
    async with Client(server) as client:
        made = await client.call_tool("create_report", {"title": "Portfolio"})
    assert made.structured_content["value"]["language"] == "en"


async def test_update_report_changes_the_language_alone(context: ServerContext) -> None:
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client)
        started = await client.call_tool("get_report", {"report_id": report_id})
        changed = await client.call_tool(
            "update_report", {"report_id": report_id, "language": "es"}
        )
        held = await client.call_tool("get_report", {"report_id": report_id})
    document = changed.structured_content["value"]
    before = started.structured_content["value"]["document"]
    assert document["language"] == "es"
    assert (document["title"], document["description"], document["look"], document["cover"]) == (
        before["title"],
        before["description"],
        before["look"],
        before["cover"],
    )
    log = held.structured_content["value"]["log"]
    assert len(log) == len(started.structured_content["value"]["log"]) + 1
    assert changed.structured_content["logged"]["seq"] == log[-1]["seq"]


async def test_a_language_outside_english_and_spanish_is_refused(full_server: FastMCP) -> None:
    async with Client(full_server) as client:
        with pytest.raises(ToolError) as caught:
            await client.call_tool("create_report", {"title": "Portfolio", "language": "fr"})
    refused = json.loads(str(caught.value))
    assert refused["error"] == "invalid"
    assert "does not take" not in refused["message"]
    assert "language" in refused["message"]
    assert "'en' or 'es'" in refused["message"]


async def test_a_source_takes_a_label_and_an_empty_text_clears_it(
    context: ServerContext, linked_stored: tuple[ProductSystem, ProductSystem]
) -> None:
    widget, _frame = linked_stored
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client)
        added = await client.call_tool(
            "create_report_source",
            {
                "report_id": report_id,
                "alias": "w",
                "product_system_id": str(widget.id),
                "label": "Caso base",
            },
        )
        [source] = added.structured_content["value"]["sources"]
        assert source["label"] == "Caso base"
        changed = await client.call_tool(
            "update_report_source", {"report_id": report_id, "alias": "w", "label": ""}
        )
        [held] = changed.structured_content["value"]["sources"]
    assert held["label"] == ""


async def test_a_report_is_created_pinned_and_arranged_through_the_tools(
    context: ServerContext, linked_stored: tuple[ProductSystem, ProductSystem]
) -> None:
    widget, _frame = linked_stored
    held = await context.storage.get_product_system(widget.id)
    server = registered(context, reports)
    async with Client(server) as client:
        made = await client.call_tool(
            "create_report", {"title": "Portfolio", "description": "two systems"}
        )
        created_report = made.structured_content
        report_id = created_report["value"]["id"]
        assert (created_report["value"]["title"], created_report["logged"]["seq"]) == (
            "Portfolio",
            1,
        )
        assert created_report["logged"]["message"] == "created the report"
        assert created_report["value"]["sources"] == []
        added = await client.call_tool(
            "create_report_source",
            {
                "report_id": report_id,
                "alias": "w",
                "product_system_id": str(widget.id),
                "role": "baseline",
                "quantity": 2.0,
            },
        )
        [source] = added.structured_content["value"]["sources"]
        assert (source["alias"], source["content_hash"], source["quantity"]) == (
            "w",
            state_of(held),
            2.0,
        )
        grouped = await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        assert [group["id"] for group in grouped.structured_content["value"]["groups"]] == [
            "findings"
        ]
        placed = await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "comparison_matrix",
                    "id": "scores",
                    "aliases": ["w"],
                    "method_ids": [GWP_ID],
                },
            },
        )
        block = placed.structured_content["value"]
        assert (block["group_id"], block["block"]["id"], block["check"]) == (
            "findings",
            "scores",
            None,
        )
        rearranged = await client.call_tool(
            "update_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Result figures"},
        )
        assert rearranged.structured_content["value"]["groups"][0]["title"] == "Result figures"
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "prose", "title": "Prose"},
        )
        moved = await client.call_tool(
            "move_report_block",
            {"report_id": report_id, "block_id": "scores", "group_id": "prose"},
        )
        assert [len(group["blocks"]) for group in moved.structured_content["value"]["groups"]] == [
            0,
            1,
        ]
        dropped = await client.call_tool(
            "delete_report_block", {"report_id": report_id, "block_id": "scores"}
        )
        assert [
            len(group["blocks"]) for group in dropped.structured_content["value"]["groups"]
        ] == [
            0,
            0,
        ]
        ungrouped = await client.call_tool(
            "delete_report_group", {"report_id": report_id, "group_id": "prose"}
        )
        assert [group["id"] for group in ungrouped.structured_content["value"]["groups"]] == [
            "findings"
        ]
        read = await client.call_tool("get_report", {"report_id": report_id})
    assert read.structured_content["value"]["seq"] == 9
    assert [one["alias"] for one in read.structured_content["value"]["sources"]] == ["w"]


async def test_a_group_tool_refuses_a_layout_it_does_not_read(context: ServerContext) -> None:
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client)
        for tool, arguments in (
            ("create_report_group", {"group_id": "findings", "title": "Findings"}),
            ("update_report_group", {"group_id": "findings", "title": "Findings"}),
        ):
            with pytest.raises(ToolError, match="layout"):
                await client.call_tool(
                    tool, {"report_id": report_id, **arguments, "layout": "grid"}
                )


async def test_a_group_created_as_the_opening_lands_first_and_takes_no_number(
    context: ServerContext, widget_and_frame: tuple[SourceRef, SourceRef]
) -> None:
    widget, _frame = widget_and_frame
    document = await report_of(
        context,
        NamedGroup(id="first", title="First"),
        NamedGroup(id="second", title="Second"),
        sources=[widget],
    )
    server = registered(context, reports)
    async with Client(server) as client:
        made = await client.call_tool(
            "create_report_group",
            {
                "report_id": str(document.id),
                "group_id": "front",
                "title": "Page 1",
                "place": "opening",
            },
        )
        read = await client.call_tool("get_report", {"report_id": str(document.id)})
        listed = await client.call_tool("list_reports", {})
    assert [
        (group["id"], group["place"]) for group in made.structured_content["value"]["groups"]
    ] == [("front", "opening"), ("first", "section"), ("second", "section")]
    value = read.structured_content["value"]
    assert (value["opening"]["id"], value["opening"]["number"]) == ("front", None)
    assert [section["number"] for section in value["sections"]] == ["1", "2"]
    summary = next(
        one for one in listed.structured_content["value"] if one["id"] == str(document.id)
    )
    assert [group["number"] for group in summary["groups"]] == [None, "1", "2"]


async def test_a_second_opening_and_an_opening_out_of_place_are_refused(
    context: ServerContext, widget_and_frame: tuple[SourceRef, SourceRef]
) -> None:
    widget, _frame = widget_and_frame
    document = await report_of(
        context,
        NamedGroup(id="front", title="Page 1", place="opening"),
        NamedGroup(id="first", title="First"),
        sources=[widget],
    )
    server = registered(context, reports)
    async with Client(server) as client:
        with pytest.raises(ToolError, match="the opening front stands first"):
            await client.call_tool(
                "update_report_group",
                {"report_id": str(document.id), "group_id": "front", "position": 1},
            )
        with pytest.raises(ToolError, match="the report holds two openings, first and front"):
            await client.call_tool(
                "update_report_group",
                {"report_id": str(document.id), "group_id": "first", "place": "opening"},
            )
        read = await client.call_tool("get_report", {"report_id": str(document.id)})
    assert [group["place"] for group in read.structured_content["value"]["document"]["groups"]] == [
        "opening",
        "section",
    ]


async def test_a_block_moves_into_and_out_of_the_opening(
    context: ServerContext, widget_and_frame: tuple[SourceRef, SourceRef]
) -> None:
    widget, _frame = widget_and_frame
    document = await report_of(
        context,
        NamedGroup(id="front", title="Page 1", place="opening"),
        group_of(SourceTableBlock(id="pinned")),
        sources=[widget],
    )
    server = registered(context, reports)
    async with Client(server) as client:
        placed = await client.call_tool(
            "move_report_block",
            {
                "report_id": str(document.id),
                "block_id": "pinned",
                "group_id": "front",
                "position": 0,
            },
        )
        back = await client.call_tool(
            "move_report_block",
            {"report_id": str(document.id), "block_id": "pinned", "group_id": "findings"},
        )
    assert [
        [block["id"] for block in group["blocks"]]
        for group in placed.structured_content["value"]["groups"]
    ] == [["pinned"], []]
    assert [
        [block["id"] for block in group["blocks"]]
        for group in back.structured_content["value"]["groups"]
    ] == [[], ["pinned"]]


async def test_a_block_reads_back_the_show_as_and_width_it_was_placed_with(
    context: ServerContext, widget_and_frame: tuple[SourceRef, SourceRef]
) -> None:
    widget, _frame = widget_and_frame
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client)
        await pinned(client, report_id, widget)
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        placed = await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "comparison_matrix",
                    "id": "scores",
                    "aliases": ["w"],
                    "method_ids": [GWP_ID],
                    "show_as": "both",
                    "width": "half",
                },
            },
        )
    block = placed.structured_content["value"]["block"]
    assert (block["show_as"], block["width"]) == ("both", "half")


async def test_a_report_is_changed_and_deleted_through_the_tools(
    context: ServerContext, linked_stored: tuple[ProductSystem, ProductSystem]
) -> None:
    widget, _frame = linked_stored
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client)
        held = await context.storage.get_product_system(widget.id)
        await client.call_tool(
            "create_report_source",
            {
                "report_id": report_id,
                "alias": "w",
                "product_system_id": str(widget.id),
                "content_hash": state_of(held),
            },
        )
        renamed = await client.call_tool(
            "update_report", {"report_id": report_id, "title": "Portfolio 2027"}
        )
        assert renamed.structured_content["value"]["title"] == "Portfolio 2027"
        changed = await client.call_tool(
            "update_report_source",
            {"report_id": report_id, "alias": "w", "quantity": 0.5, "role": ""},
        )
        [source] = changed.structured_content["value"]["sources"]
        assert (source["quantity"], source["role"]) == (0.5, None)
        removed = await client.call_tool(
            "delete_report_source", {"report_id": report_id, "alias": "w"}
        )
        assert removed.structured_content["value"]["sources"] == []
        deleted = await client.call_tool("delete_report", {"report_id": report_id})
        summary = deleted.structured_content["value"]
        assert (summary["id"], summary["title"], summary["seq"]) == (
            report_id,
            "Portfolio 2027",
            6,
        )
        with pytest.raises(ToolError) as caught:
            await client.call_tool("get_report", {"report_id": report_id})
    assert json.loads(str(caught.value))["error"] == "not_found"


async def test_a_removed_group_comes_back_through_restore_report(
    context: ServerContext, widget_and_frame: tuple[SourceRef, SourceRef]
) -> None:
    widget, _frame = widget_and_frame
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "History")
        await pinned(client, report_id, widget)
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "narrative",
                    "id": "one",
                    "body": f"The score is {{{{score:w:{GWP_ID}}}}}.",
                },
            },
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {"kind": "source_table", "id": "two"},
            },
        )
        await client.call_tool(
            "delete_report_group", {"report_id": report_id, "group_id": "findings"}
        )
        restored = await client.call_tool("restore_report", {"report_id": report_id, "seq": 5})
        held = await client.call_tool("get_report", {"report_id": report_id})
        version = await client.call_tool("get_report", {"report_id": report_id, "seq": 5})
        with pytest.raises(ToolError) as caught:
            await client.call_tool("restore_report", {"report_id": report_id, "seq": 5, "base": 6})
    assert restored.structured_content["logged"]["message"] == "restored seq 5"
    [group] = held.structured_content["value"]["document"]["groups"]
    assert [block["id"] for block in group["blocks"]] == ["one", "two"]
    assert (
        held.structured_content["value"]["document"]
        == version.structured_content["value"]["document"]
    )
    assert json.loads(str(caught.value))["error"] == "conflict"
    assert json.loads(str(caught.value))["message"] == str(moved_report(uuid.UUID(report_id)))


async def test_get_report_reads_a_version_and_answers_the_log(context: ServerContext) -> None:
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client)
        await client.call_tool("update_report", {"report_id": report_id, "title": "Second"})
        await client.call_tool("update_report", {"report_id": report_id, "description": "third"})
        version = await client.call_tool("get_report", {"report_id": report_id, "seq": 2})
        whole = await client.call_tool("get_report", {"report_id": report_id})
    assert version.structured_content["value"]["seq"] == 2
    assert version.structured_content["value"]["document"]["title"] == "Second"
    assert version.structured_content["value"]["document"]["description"] == "two systems"
    log = whole.structured_content["value"]["log"]
    assert [entry["seq"] for entry in log] == [1, 2, 3]
    assert [entry["message"] for entry in log] == [
        "created the report",
        "changed the report",
        "changed the report",
    ]


async def test_get_report_refuses_a_seq_outside_the_log(context: ServerContext) -> None:
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client)
        for seq in (0, 2):
            with pytest.raises(ToolError) as caught:
                await client.call_tool("get_report", {"report_id": report_id, "seq": seq})
            refused = json.loads(str(caught.value))
            assert refused["error"] == "not_found", seq
            assert refused["message"] == f"no version {seq} of report {report_id}", seq


async def test_a_deleted_report_is_listed_restored_and_removed_only_for_good(
    context: ServerContext,
) -> None:
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Removable")
        await client.call_tool("delete_report", {"report_id": report_id})
        held = await client.call_tool("list_reports", {})
        removed = await client.call_tool("list_reports", {"deleted": True})
        assert report_id not in [one["id"] for one in held.structured_content["value"]]
        assert report_id in [one["id"] for one in removed.structured_content["value"]]
        ident = uuid.UUID(report_id)
        with pytest.raises(ToolError) as caught:
            await client.call_tool("get_report", {"report_id": report_id})
        assert json.loads(str(caught.value))["message"] == str(report_is_deleted(ident))
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "create_report_group",
                {"report_id": report_id, "group_id": "findings", "title": "Findings"},
            )
        assert json.loads(str(caught.value))["message"] == str(report_is_deleted(ident))
        with pytest.raises(ToolError) as caught:
            await client.call_tool("delete_report", {"report_id": report_id})
        refused = json.loads(str(caught.value))
        assert (refused["error"], refused["message"]) == (
            "invalid",
            str(report_deleted_already(ident)),
        )
        restored = await client.call_tool("restore_report", {"report_id": report_id})
        assert restored.structured_content["value"]["id"] == report_id
        back = await client.call_tool("list_reports", {})
        assert report_id in [one["id"] for one in back.structured_content["value"]]
        await client.call_tool("delete_report", {"report_id": report_id})
        gone = await client.call_tool("delete_report", {"report_id": report_id, "for_good": True})
        kept = await client.call_tool("list_reports", {})
        every = await client.call_tool("list_reports", {"deleted": True})
    assert gone.structured_content["value"]["id"] == report_id
    assert report_id not in [one["id"] for one in kept.structured_content["value"]]
    assert report_id not in [one["id"] for one in every.structured_content["value"]]


async def test_a_deleted_report_comes_back_at_a_version(context: ServerContext) -> None:
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Before")
        await client.call_tool("update_report", {"report_id": report_id, "title": "After"})
        await client.call_tool("delete_report", {"report_id": report_id})
        restored = await client.call_tool("restore_report", {"report_id": report_id, "seq": 1})
        listed = await client.call_tool("list_reports", {})
    assert restored.structured_content["value"]["title"] == "Before"
    assert restored.structured_content["logged"]["message"] == "restored seq 1"
    assert report_id in [one["id"] for one in listed.structured_content["value"]]


async def test_a_narrative_block_is_checked_and_pins_the_figures_it_cites(
    context: ServerContext, widget_and_frame: tuple[SourceRef, SourceRef]
) -> None:
    widget, _frame = widget_and_frame
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Narrative")
        await pinned(client, report_id, widget)
        await client.call_tool(
            "create_report_group",
            {
                "report_id": report_id,
                "group_id": "findings",
                "title": "Findings",
            },
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {"kind": "source_table", "id": "pinned"},
            },
        )
        placed = await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "narrative",
                    "id": "read",
                    "body": f"The widget scores {{{{score:w:{GWP_ID}}}}} at 4.16 kg CO2-Eq.",
                },
            },
        )
        written = placed.structured_content["value"]
        assert written["check"]["missing"] == []
        assert written["check"]["staleness"] == "none"
        assert [found["text"] for found in written["check"]["bare_numbers"]] == ["4.16"]
        assert written["check"]["open_points"][0].startswith("the number 4.16 at ")
        assert written["block"]["pinned"] == {f"score:w:{GWP_ID}": pytest.approx(4.158)}
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "update_report_block",
                {
                    "report_id": report_id,
                    "block": {
                        "kind": "narrative",
                        "id": "read",
                        "body": "The water use is {{score:w:m_0000000000}}.",
                    },
                },
            )
        refused = json.loads(str(caught.value))
        assert refused["error"] == "invalid"
        assert refused["message"] == (
            "score:w:m_0000000000: the report holds no value for score:w:m_0000000000"
        )
        read = await client.call_tool("get_report", {"report_id": report_id})
    narrative = read.structured_content["value"]["blocks"]["read"]
    assert narrative["check"]["missing"] == []
    assert narrative["check"]["rendered"] == ("The widget scores 4.16 kg CO2-Eq at 4.16 kg CO2-Eq.")


async def test_a_prompt_lands_as_a_draft_and_a_body_makes_the_report_pass(
    context: ServerContext,
) -> None:
    prompt = "Write the findings about the mix."
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Prompt")
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        placed = await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {"kind": "narrative", "id": "read", "prompt": prompt},
            },
        )
        block = placed.structured_content["value"]["block"]
        assert (block["body"], block["prompt"]) == ("", prompt)
        assert placed.structured_content["value"]["check"]["missing"] == [
            f"the text is still to be written: {prompt}"
        ]
        assert placed.structured_content["value"]["check"]["causes"] == ["prompt_unanswered"]
        read = await client.call_tool("get_report", {"report_id": report_id})
        checked = await client.call_tool("check_report", {"report_id": report_id})
        value = read.structured_content["value"]
        assert value["check"]["passed"] is False
        assert value["check"]["incomplete"] == [
            {
                "block_id": "read",
                "kind": "narrative",
                "state": "unavailable",
                "causes": ["prompt_unanswered"],
                "reason": f"the text is still to be written: {prompt}",
            }
        ]
        hydrated = value["blocks"]["read"]
        assert (hydrated["prompt"], hydrated["runs"]) == (prompt, None)
        assert value["sections"][0]["items"][0]["gap"] == "This text is not written yet."
        assert checked.structured_content["value"]["passed"] is False
        updated = await client.call_tool(
            "update_report_block",
            {
                "report_id": report_id,
                "block": {"kind": "narrative", "id": "read", "body": "The findings stand."},
            },
        )
        assert updated.structured_content["value"]["block"]["prompt"] == ""
        after = await client.call_tool("check_report", {"report_id": report_id})
        assert after.structured_content["value"]["passed"] is True
        assert after.structured_content["value"]["incomplete"] == []
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "update_report_block",
                {
                    "report_id": report_id,
                    "block": {
                        "kind": "narrative",
                        "id": "read",
                        "body": "The findings stand.",
                        "prompt": "Write more.",
                    },
                },
            )
        assert "a narrative holds a body or a prompt, never both" in str(caught.value)


async def test_a_gate_over_a_prompt_answers_as_over_no_narratives(
    context: ServerContext,
) -> None:
    prompt = "Write the findings about the mix."
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Prompt gate")
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {"kind": "narrative", "id": "read", "prompt": prompt},
            },
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "compliance_gate",
                    "id": "gate",
                    "checks": ["prose_bindings", "narrative_staleness"],
                },
            },
        )
        checked = await client.call_tool("check_report", {"report_id": report_id})
    [gate] = checked.structured_content["value"]["gates"]
    assert gate["passed"] is True
    assert [
        (finding["check"], finding["outcome"], finding["detail"]) for finding in gate["findings"]
    ] == [
        (
            "prose_bindings",
            "pass",
            "every narrative cites figures alone and holds its claims",
        ),
        ("narrative_staleness", "pass", "every narrative holds its pinned figures"),
    ]
    assert prompt not in json.dumps(gate)


async def test_a_write_of_a_prompt_never_reads_the_values(
    context: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    widget, _frame = widget_and_frame
    calls: list[uuid.UUID] = []
    original = reports.narrative_values

    async def counted(held: ServerContext, document: ReportDocument) -> dict:
        calls.append(document.id)
        return await original(held, document)

    monkeypatch.setattr(reports, "narrative_values", counted)
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Prompt writes")
        await pinned(client, report_id, widget)
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {"kind": "narrative", "id": "read", "prompt": "Write the mix."},
            },
        )
        await client.call_tool(
            "update_report_block",
            {
                "report_id": report_id,
                "block": {"kind": "narrative", "id": "read", "prompt": "Write it again."},
            },
        )
    assert calls == []


async def test_a_written_narrative_pins_the_hashes_of_the_sources_it_cites_alone(
    context: ServerContext, widget_and_frame: tuple[SourceRef, SourceRef]
) -> None:
    widget, frame = widget_and_frame
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Pinned hashes")
        await pinned(client, report_id, widget)
        await pinned(client, report_id, frame, alias="f")
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        placed = await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "narrative",
                    "id": "read",
                    "body": f"The widget scores {{{{score:w:{GWP_ID}}}}}.",
                },
            },
        )
        written = placed.structured_content["value"]
        read = await client.call_tool("get_report", {"report_id": report_id})
    hashes = {
        source["alias"]: source["content_hash"]
        for source in read.structured_content["value"]["document"]["sources"]
    }
    assert written["block"]["pinned_hashes"] == {"w": hashes["w"]}
    assert written["check"]["moved_sources"] == []


async def test_a_source_setting_moved_regrades_a_narrative_and_a_title(
    context: ServerContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    method = family_method("IPCC 2021", "climate change: fossil")
    fixed_scores(monkeypatch, context, [method], {method.id: 500.0})
    system = await stored(context, staged_fixture("pinned_setting_move"))
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Settings moved")
        await client.call_tool(
            "create_report_source",
            {
                "report_id": report_id,
                "alias": "w",
                "product_system_id": str(system.id),
                "reported_separately": {"stages": []},
            },
        )
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        term = f"score:w:{method.id}"
        for block in (
            {
                "kind": "narrative",
                "id": "read",
                "title": f"Score {{{{{term}}}}}",
                "body": f"Score {{{{{term}}}}}.",
            },
            {"kind": "compliance_gate", "id": "gate", "checks": ["narrative_staleness"]},
        ):
            await client.call_tool(
                "create_report_block",
                {"report_id": report_id, "group_id": "findings", "block": block},
            )
        before = (
            await client.call_tool("get_report", {"report_id": report_id})
        ).structured_content["value"]
        pinned = before["document"]["groups"][0]["blocks"][0]["pinned_sources"]
        assert pinned == {"w": {"avoided_products": False, "stages": [], "label": ""}}
        assert before["document"]["title_pins"]["read"]["sources"] == pinned
        await client.call_tool(
            "update_report_source",
            {
                "report_id": report_id,
                "alias": "w",
                "reported_separately": {"stages": ["materials"]},
            },
        )
        moved = (await client.call_tool("get_report", {"report_id": report_id})).structured_content[
            "value"
        ]
        read = moved["blocks"]["read"]
        assert read["check"]["staleness"] == "review"
        assert read["moved"] == ["w counts other stages"]
        [finding] = moved["blocks"]["gate"]["findings"]
        assert finding["outcome"] == "warn"
        assert "w counts other stages" in finding["detail"]
        await client.call_tool(
            "update_report_source",
            {"report_id": report_id, "alias": "w", "reported_separately": {"stages": []}},
        )
        back = (await client.call_tool("get_report", {"report_id": report_id})).structured_content[
            "value"
        ]
        assert back["blocks"]["read"]["check"]["staleness"] == "none"
        assert back["blocks"]["read"]["moved"] == []
        [finding] = back["blocks"]["gate"]["findings"]
        assert finding["outcome"] == "pass"


async def test_a_narrative_holding_markdown_is_refused_with_its_rule(
    context: ServerContext,
) -> None:
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Plain prose")
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "create_report_block",
                {
                    "report_id": report_id,
                    "group_id": "findings",
                    "block": {"kind": "narrative", "id": "read", "body": "**bold** text"},
                },
            )
    refused = json.loads(str(caught.value))
    assert refused["error"] == "invalid"
    assert refused["message"] == f"line 1, column 1: an asterisk. {PROSE_RULE}"


async def test_a_restore_writes_back_a_narrative_holding_markdown(
    context: ServerContext,
) -> None:
    document = await report_of(
        context,
        group_of(NarrativeBlock(id="read", body="The **widget** score is the whole of it.")),
        sources=[],
    )
    server = registered(context, reports)
    async with Client(server) as client:
        restored = await client.call_tool(
            "restore_report", {"report_id": str(document.id), "seq": 1}
        )
        read = await client.call_tool("get_report", {"report_id": str(document.id)})
    body = restored.structured_content["value"]["groups"][0]["blocks"][0]["body"]
    assert body == "The **widget** score is the whole of it."
    assert read.structured_content["value"]["document"]["groups"][0]["blocks"][0]["body"] == body


def titled_parts(title: str = "Total {{total:parts}}") -> dict[str, object]:
    return {
        "kind": "portfolio_rollup",
        "id": "parts",
        "title": title,
        "aliases": ["w"],
        "method_id": GWP_ID,
        "by": "direct_vs_upstream",
    }


async def test_a_written_block_pins_the_figures_its_title_cites(
    context: ServerContext, widget_and_frame: tuple[SourceRef, SourceRef]
) -> None:
    widget, _frame = widget_and_frame
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Titles")
        await pinned(client, report_id, widget)
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        await client.call_tool(
            "create_report_block",
            {"report_id": report_id, "group_id": "findings", "block": titled_parts()},
        )
        read = await client.call_tool("get_report", {"report_id": report_id})
    pins = read.structured_content["value"]["document"]["title_pins"]["parts"]
    assert pins["figures"] == {"total:parts": pytest.approx(4.158)}
    assert list(pins["hashes"]) == ["w"]


async def test_an_agents_rewrite_pins_the_title_again_at_the_new_figures(
    context: ServerContext, widget_and_frame: tuple[SourceRef, SourceRef]
) -> None:
    widget, _frame = widget_and_frame
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Titles")
        await pinned(client, report_id, widget)
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        await client.call_tool(
            "create_report_block",
            {"report_id": report_id, "group_id": "findings", "block": titled_parts()},
        )
        await client.call_tool(
            "update_report_source", {"report_id": report_id, "alias": "w", "quantity": 2.0}
        )
        await client.call_tool(
            "update_report_block",
            {"report_id": report_id, "block": titled_parts("Total {{total:parts}}")},
        )
        read = await client.call_tool("get_report", {"report_id": report_id})
    pins = read.structured_content["value"]["document"]["title_pins"]["parts"]
    assert pins["figures"] == {"total:parts": pytest.approx(8.316)}


async def test_a_rewrite_whose_title_cites_nothing_clears_its_pins(
    context: ServerContext, widget_and_frame: tuple[SourceRef, SourceRef]
) -> None:
    widget, _frame = widget_and_frame
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Titles")
        await pinned(client, report_id, widget)
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        await client.call_tool(
            "create_report_block",
            {"report_id": report_id, "group_id": "findings", "block": titled_parts()},
        )
        await client.call_tool(
            "update_report_block",
            {"report_id": report_id, "block": titled_parts("Resultados 2024")},
        )
        read = await client.call_tool("get_report", {"report_id": report_id})
    assert read.structured_content["value"]["document"]["title_pins"] == {}


async def test_a_refused_title_write_names_the_term_and_changes_nothing(
    context: ServerContext, widget_and_frame: tuple[SourceRef, SourceRef]
) -> None:
    widget, _frame = widget_and_frame
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Titles")
        await pinned(client, report_id, widget)
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        await client.call_tool(
            "create_report_block",
            {"report_id": report_id, "group_id": "findings", "block": titled_parts()},
        )
        before = (
            await client.call_tool("get_report", {"report_id": report_id})
        ).structured_content["value"]["document"]
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "update_report_block",
                {"report_id": report_id, "block": titled_parts("Total {{total:nope}}")},
            )
        after = (await client.call_tool("get_report", {"report_id": report_id})).structured_content[
            "value"
        ]["document"]
        with pytest.raises(ToolError) as fresh:
            await client.call_tool(
                "create_report_block",
                {
                    "report_id": report_id,
                    "group_id": "findings",
                    "block": {**titled_parts("Total {{total:otro}}"), "id": "other"},
                },
            )
    refused = json.loads(str(caught.value))
    assert refused["error"] == "invalid"
    assert refused["message"] == "total:nope: the report holds no value for total:nope"
    assert after == before
    assert json.loads(str(fresh.value))["message"] == (
        "total:otro: the report holds no value for total:otro"
    )


async def test_a_deleted_block_leaves_no_title_pin(
    context: ServerContext, widget_and_frame: tuple[SourceRef, SourceRef]
) -> None:
    widget, _frame = widget_and_frame
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Titles")
        await pinned(client, report_id, widget)
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        await client.call_tool(
            "create_report_block",
            {"report_id": report_id, "group_id": "findings", "block": titled_parts()},
        )
        await client.call_tool("delete_report_block", {"report_id": report_id, "block_id": "parts"})
        read = await client.call_tool("get_report", {"report_id": report_id})
    assert read.structured_content["value"]["document"]["title_pins"] == {}


async def test_a_restored_version_brings_back_the_title_pins_of_its_version(
    context: ServerContext, widget_and_frame: tuple[SourceRef, SourceRef]
) -> None:
    widget, _frame = widget_and_frame
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Titles")
        await pinned(client, report_id, widget)
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        placed = await client.call_tool(
            "create_report_block",
            {"report_id": report_id, "group_id": "findings", "block": titled_parts()},
        )
        seq = placed.structured_content["logged"]["seq"]
        await client.call_tool(
            "update_report_source", {"report_id": report_id, "alias": "w", "quantity": 2.0}
        )
        await client.call_tool(
            "update_report_block",
            {"report_id": report_id, "block": titled_parts()},
        )
        restored = await client.call_tool("restore_report", {"report_id": report_id, "seq": seq})
        read = await client.call_tool("get_report", {"report_id": report_id})
    pins = read.structured_content["value"]["document"]["title_pins"]["parts"]
    assert pins["figures"] == {"total:parts": pytest.approx(4.158)}
    assert restored.structured_content["value"]["title_pins"]["parts"]["figures"] == {
        "total:parts": pytest.approx(4.158)
    }


async def test_each_report_write_refuses_what_the_report_cannot_hold(
    context: ServerContext, widget_and_frame: tuple[SourceRef, SourceRef]
) -> None:
    widget, _frame = widget_and_frame
    server = registered(context, reports)
    async with Client(server) as client:
        with pytest.raises(ToolError) as caught:
            await client.call_tool("create_report", {"title": "  "})
        assert json.loads(str(caught.value))["error"] == "invalid"
        report_id = await created(client, "Refusals")
        await pinned(client, report_id, widget)
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "create_report_source",
                {
                    "report_id": report_id,
                    "alias": "w",
                    "product_system_id": str(widget.product_system_id),
                },
            )
        assert json.loads(str(caught.value))["message"] == (
            f"report {report_id} holds a source 'w' already"
        )
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "create_report_group",
                {"report_id": report_id, "group_id": "findings", "title": "Again"},
            )
        assert "holds a group 'findings' already" in json.loads(str(caught.value))["message"]
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "create_report_block",
                {
                    "report_id": report_id,
                    "group_id": "findings",
                    "block": {
                        "kind": "comparison_matrix",
                        "id": "scores",
                        "aliases": ["gone"],
                        "method_ids": [GWP_ID],
                    },
                },
            )
        assert json.loads(str(caught.value))["message"] == (
            "block scores names source gone, which the report holds not"
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "comparison_matrix",
                    "id": "scores",
                    "aliases": ["w"],
                    "method_ids": [GWP_ID],
                },
            },
        )
        with pytest.raises(ToolError) as caught:
            await client.call_tool("delete_report_source", {"report_id": report_id, "alias": "w"})
        assert json.loads(str(caught.value))["message"] == (
            "blocks ['scores'] name source 'w'; change those first"
        )
        with pytest.raises(ToolError) as caught:
            await client.call_tool("update_report", {"report_id": report_id})
        assert json.loads(str(caught.value))["message"] == (
            "name at least one of title, description, look, cover, language, settings or template"
        )


async def test_update_report_names_a_look_and_holds_its_cover(context: ServerContext) -> None:
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client)
        started = await client.call_tool("get_report", {"report_id": report_id})
        written = await client.call_tool(
            "update_report",
            {
                "report_id": report_id,
                "look": "technical",
                "cover": {
                    "client": "Acme",
                    "author": "Carlos",
                    "version": "1.0",
                    "date": "2026-01-01",
                },
            },
        )
        held = await client.call_tool("get_report", {"report_id": report_id})
    assert started.structured_content["value"]["document"]["look"] is None
    assert started.structured_content["value"]["document"]["cover"] == {
        "client": "",
        "author": "",
        "version": "",
        "date": "",
    }
    document = written.structured_content["value"]
    assert (document["look"], document["cover"]["client"]) == ("technical", "Acme")
    assert document["cover"]["date"] == "2026-01-01"
    assert held.structured_content["value"]["document"] == document
    assert held.structured_content["value"]["look"] == {
        "name": "technical",
        "held": True,
        "looks": ["briefing", "declaration", "editorial", "plain", "sheet", "technical"],
        "under": "plain",
        "settings": NO_SETTINGS,
    }


async def test_update_report_writes_a_look_alone_and_a_cover_alone_whole(
    context: ServerContext,
) -> None:
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client)
        looked = await client.call_tool(
            "update_report", {"report_id": report_id, "look": "technical"}
        )
        await client.call_tool(
            "update_report",
            {"report_id": report_id, "cover": {"client": "Acme", "author": "Carlos"}},
        )
        covered = await client.call_tool(
            "update_report", {"report_id": report_id, "cover": {"client": "Beta"}}
        )
    looked_document = looked.structured_content["value"]
    assert (looked_document["title"], looked_document["look"]) == ("Portfolio", "technical")
    assert looked_document["cover"]["client"] == ""
    covered_document = covered.structured_content["value"]
    assert (covered_document["title"], covered_document["look"]) == ("Portfolio", "technical")
    # the author the earlier cover named is emptied: a cover replaces the cover whole
    assert covered_document["cover"] == {"client": "Beta", "author": "", "version": "", "date": ""}


async def test_update_report_refuses_a_look_this_server_holds_not(
    context: ServerContext,
) -> None:
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client)
        with pytest.raises(ToolError) as caught:
            await client.call_tool("update_report", {"report_id": report_id, "look": "sepia"})
        held = await client.call_tool("get_report", {"report_id": report_id})
    refused = json.loads(str(caught.value))
    assert refused["error"] == "not_found"
    assert refused["message"] == (
        "no look sepia; this server holds briefing, declaration, editorial, plain, sheet, technical"
    )
    assert held.structured_content["value"]["document"]["look"] is None
    assert held.structured_content["value"]["log"][-1]["seq"] == 1


async def test_a_report_holding_a_look_this_server_holds_not_hydrates_as_unheld(
    context: ServerContext,
) -> None:
    document = ReportDocument(id=uuid.uuid4(), title="Study", look="sepia")
    await context.reports.put_report(document, context.actor, "created", base=None)
    server = registered(context, reports)
    async with Client(server) as client:
        held = await client.call_tool("get_report", {"report_id": str(document.id)})
        rewritten = await client.call_tool(
            "update_report",
            {"report_id": str(document.id), "cover": {"client": "Acme"}},
        )
    assert held.structured_content["value"]["look"] == {
        "name": "sepia",
        "held": False,
        "looks": ["briefing", "declaration", "editorial", "plain", "sheet", "technical"],
        "under": "plain",
        "settings": NO_SETTINGS,
    }
    assert rewritten.structured_content["value"]["look"] == "sepia"


async def test_create_report_states_no_look_and_draws_plain(context: ServerContext) -> None:
    server = registered(context, reports)
    async with Client(server) as client:
        made = await client.call_tool("create_report", {"title": "Portfolio"})
        report_id = str(made.structured_content["value"]["id"])
        held = await client.call_tool("get_report", {"report_id": report_id})
    assert made.structured_content["value"]["look"] is None
    look = held.structured_content["value"]["look"]
    assert (look["name"], look["held"]) == ("plain", True)


async def test_update_report_writes_the_whole_settings_and_restore_answers_the_earlier(
    context: ServerContext,
) -> None:
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client)
        first = await client.call_tool(
            "update_report",
            {"report_id": report_id, "settings": {"paper": "letter", "primary": "#5b3fa0"}},
        )
        first_settings = first.structured_content["value"]["settings"]
        first_seq = first.structured_content["logged"]["seq"]
        second = await client.call_tool(
            "update_report",
            {"report_id": report_id, "settings": {"text_size": "large"}},
        )
        restored = await client.call_tool(
            "restore_report", {"report_id": report_id, "seq": first_seq}
        )
    assert first_settings["paper"] == "letter"
    assert first_settings["primary"] == "#5b3fa0"
    second_settings = second.structured_content["value"]["settings"]
    assert second_settings["text_size"] == "large"
    assert second_settings["paper"] is None
    assert second_settings["primary"] is None
    assert restored.structured_content["value"]["settings"] == first_settings


async def test_update_report_clears_the_look_and_draws_plain(context: ServerContext) -> None:
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client)
        await client.call_tool("update_report", {"report_id": report_id, "look": "technical"})
        cleared = await client.call_tool("update_report", {"report_id": report_id, "look": ""})
        held = await client.call_tool("get_report", {"report_id": report_id})
    assert cleared.structured_content["value"]["look"] is None
    look = held.structured_content["value"]["look"]
    assert (look["name"], look["held"]) == ("plain", True)


async def test_update_report_refuses_bad_settings_and_a_call_naming_nothing(
    context: ServerContext,
) -> None:
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client)
        with pytest.raises(ToolError, match="primary"):
            await client.call_tool(
                "update_report", {"report_id": report_id, "settings": {"primary": "red"}}
            )
        with pytest.raises(ToolError) as empty:
            await client.call_tool("update_report", {"report_id": report_id})
    assert json.loads(str(empty.value))["message"] == (
        "name at least one of title, description, look, cover, language, settings or template"
    )


async def test_each_report_write_names_a_report_the_store_holds(context: ServerContext) -> None:
    missing = str(uuid.uuid4())
    group = {"report_id": missing, "group_id": "findings", "title": "Findings"}
    block = {"kind": "source_table", "id": "pinned"}
    writes: dict[str, dict[str, object]] = {
        "update_report": {"report_id": missing, "title": "Renamed"},
        "delete_report": {"report_id": missing},
        "restore_report": {"report_id": missing},
        "create_report_source": {
            "report_id": missing,
            "alias": "w",
            "product_system_id": str(uuid.uuid4()),
        },
        "update_report_source": {"report_id": missing, "alias": "w", "quantity": 2.0},
        "delete_report_source": {"report_id": missing, "alias": "w"},
        "rebase_report_sources": {"report_id": missing},
        "create_report_group": group,
        "update_report_group": {"report_id": missing, "group_id": "findings", "title": "Other"},
        "delete_report_group": {"report_id": missing, "group_id": "findings"},
        "create_report_block": {"report_id": missing, "group_id": "findings", "block": block},
        "update_report_block": {"report_id": missing, "block": block},
        "move_report_block": {"report_id": missing, "block_id": "pinned", "group_id": "findings"},
        "delete_report_block": {"report_id": missing, "block_id": "pinned"},
    }
    server = registered(context, reports)
    async with Client(server) as client:
        for tool, arguments in writes.items():
            with pytest.raises(ToolError) as caught:
                await client.call_tool(tool, arguments)
            assert json.loads(str(caught.value))["error"] == "not_found", tool


async def test_a_write_against_a_base_the_store_has_moved_past_is_refused(
    context: ServerContext,
) -> None:
    document = ReportDocument(id=uuid.uuid4(), title="Bases")
    await context.reports.put_report(document, context.actor, "created", base=None)

    async def unchanged(held: ReportDocument) -> ReportDocument:
        return held

    written = await reports.write_report(
        context, document.id, unchanged, context.actor, "touched", base=1
    )
    assert written.logged.seq == 2
    with pytest.raises(Conflict) as caught:
        await reports.write_report(context, document.id, unchanged, context.actor, "again", base=1)
    assert str(caught.value) == str(moved_report(document.id))
    with pytest.raises(Conflict) as caught:
        await reports.deleted_report(context, document.id, context.actor, 99, False)
    assert str(caught.value) == str(moved_report(document.id))
    deleted = await reports.deleted_report(context, document.id, context.actor, None, False)
    assert deleted.seq == 3


async def test_rebase_report_sources_moves_a_pin_once_its_system_changes(
    context: ServerContext, moved: tuple[ProductSystem, ProductSystem]
) -> None:
    first, second = moved
    document = await report_of(
        context,
        group_of(SourceTableBlock(id="pinned")),
        sources=[await source_of(context, first)],
    )
    server = registered(context, reports)
    async with Client(server) as client:
        rebased = await client.call_tool(
            "rebase_report_sources", {"report_id": str(document.id), "alias": "w"}
        )
        [pinned_source] = rebased.structured_content["value"]["sources"]
        assert pinned_source["content_hash"] == state_of(second)
        every = await client.call_tool("rebase_report_sources", {"report_id": str(document.id)})
        assert [one["content_hash"] for one in every.structured_content["value"]["sources"]] == [
            state_of(second)
        ]
        checked = await client.call_tool("check_report", {"report_id": str(document.id)})
    [checked_source] = checked.structured_content["value"]["sources"]
    assert (checked_source["state"], checked_source["current"]) == ("ok", True)


async def test_a_narrative_names_the_source_rebased_under_it_with_both_hashes(
    context: ServerContext, moved: tuple[ProductSystem, ProductSystem]
) -> None:
    first, second = moved
    document = await report_of(
        context,
        group_of(
            NarrativeBlock(
                id="prose",
                body=f"The score is {{{{score:w:{GWP_ID}}}}}.",
                pinned_hashes={"w": state_of(first)},
            ),
            GateBlock(id="gate", checks=["narrative_staleness"]),
        ),
        sources=[await source_of(context, first)],
    )
    server = registered(context, reports)
    async with Client(server) as client:
        await client.call_tool(
            "rebase_report_sources", {"report_id": str(document.id), "alias": "w"}
        )
        checked = await client.call_tool("check_report", {"report_id": str(document.id)})
    value = checked.structured_content["value"]
    [narrative] = value["narratives"]
    assert narrative["moved_sources"] == [
        {
            "alias": "w",
            "pinned_hash": state_of(first),
            "current_hash": state_of(second),
            "counts_other_stages": False,
        }
    ]
    [gate] = value["gates"]
    assert gate["findings"][0]["outcome"] == "warn"
    assert gate["findings"][0]["detail"] == (
        f"prose is none: w {state_of(first)[:12]} → {state_of(second)[:12]}"
    )


async def test_a_narrative_answers_the_line_of_each_figure_it_has_moved_past(
    context: ServerContext, moved: tuple[ProductSystem, ProductSystem]
) -> None:
    first, second = moved
    document = await report_of(
        context,
        group_of(
            NarrativeBlock(
                id="read",
                body=f"The score is {{{{score:w:{GWP_ID}}}}}.",
                pinned={f"score:w:{GWP_ID}": 4.158},
            ),
            GateBlock(id="gate", checks=["narrative_staleness"]),
        ),
        sources=[await source_of(context, first)],
    )
    server = registered(context, reports)
    async with Client(server) as client:
        await client.call_tool(
            "rebase_report_sources", {"report_id": str(document.id), "alias": "w"}
        )
        read = await client.call_tool("get_report", {"report_id": str(document.id)})
        checked = await client.call_tool("check_report", {"report_id": str(document.id)})
    narrative = read.structured_content["value"]["blocks"]["read"]
    [figure] = narrative["check"]["moved"]
    [line] = narrative["moved"]
    assert figure["key"] == f"score:w:{GWP_ID}"
    assert figure["pinned"] != figure["current"]
    assert line.startswith(f"score:w:{GWP_ID} ")
    assert " → " in line and not line.endswith("does not resolve")
    [gate] = checked.structured_content["value"]["gates"]
    assert gate["findings"][0]["detail"] == f"read is {narrative['check']['staleness']}: {line}"


async def test_export_report_writes_pdf_xlsx_and_json_and_refuses_to_overwrite(
    context: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
    tmp_path: Path,
) -> None:
    widget, _frame = widget_and_frame
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Portfolio export")
        await pinned(client, report_id, widget)
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "comparison_matrix",
                    "id": "scores",
                    "aliases": ["w"],
                    "method_ids": [GWP_ID],
                },
            },
        )
        written: dict[str, bytes] = {}
        for format in ("pdf", "xlsx", "json"):
            target = tmp_path / f"report.{format}"
            answer = await client.call_tool(
                "export_report",
                {"report_id": report_id, "path": str(target), "format": format},
            )
            value = answer.structured_content["value"]
            assert (value["path"], value["format"], value["seq"]) == (str(target), format, 4)
            written[format] = target.read_bytes()
        assert written["pdf"].startswith(b"%PDF-")
        assert zipfile.is_zipfile(io.BytesIO(written["xlsx"]))
        assert json.loads(written["json"])["schema"] == 2
        held = tmp_path / "report.pdf"
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "export_report",
                {"report_id": report_id, "path": str(held), "format": "pdf"},
            )
        refused = json.loads(str(caught.value))
        assert (refused["error"], refused["message"]) == (
            "conflict",
            f"{str(held)!r} exists; pass replace to write over it",
        )
        for path, said in (
            (tmp_path, "is a directory; name the file to write"),
            (tmp_path / "missing" / "report.json", "does not exist"),
        ):
            with pytest.raises(ToolError) as caught:
                await client.call_tool(
                    "export_report",
                    {"report_id": report_id, "path": str(path), "format": "json"},
                )
            refused = json.loads(str(caught.value))
            assert refused["error"] == "invalid" and said in refused["message"]
        await client.call_tool(
            "export_report",
            {"report_id": report_id, "path": str(held), "format": "pdf", "replace": True},
        )
    assert held.read_bytes().startswith(b"%PDF-")


async def test_export_report_refuses_a_format_that_is_not_pdf_xlsx_or_json(
    context: ServerContext, tmp_path: Path
) -> None:
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Portfolio export")
        with pytest.raises(ToolError):
            await client.call_tool(
                "export_report",
                {
                    "report_id": report_id,
                    "path": str(tmp_path / "report.html"),
                    "format": "html",
                },
            )


async def test_export_report_as_pdf_of_a_report_whose_look_is_held_not_names_the_looks_held(
    context: ServerContext, tmp_path: Path
) -> None:
    document = ReportDocument(id=uuid.uuid4(), title="Study", look="sepia")
    await context.reports.put_report(document, context.actor, "created", base=None)
    server = registered(context, reports)
    async with Client(server) as client:
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "export_report",
                {
                    "report_id": str(document.id),
                    "path": str(tmp_path / "study.pdf"),
                    "format": "pdf",
                },
            )
    refused = json.loads(str(caught.value))
    assert refused["error"] == "not_found"
    assert refused["message"] == (
        "no look sepia; this server holds briefing, declaration, editorial, plain, sheet, technical"
    )
    assert not (tmp_path / "study.pdf").exists()


async def test_an_export_reads_the_brand_for_a_pdf_alone(
    context: ServerContext, tmp_path: Path
) -> None:
    brand = ReadBrand()
    server = registered(dataclasses.replace(context, brand=brand), reports)
    async with Client(server) as client:
        report_id = await created(client, "Branded export")
        for suffix in ("xlsx", "json"):
            await client.call_tool(
                "export_report",
                {
                    "report_id": report_id,
                    "path": str(tmp_path / f"report.{suffix}"),
                    "format": suffix,
                },
            )
        assert brand.reads == []
        await client.call_tool(
            "export_report",
            {"report_id": report_id, "path": str(tmp_path / "report.pdf"), "format": "pdf"},
        )
    assert brand.reads == ["get"]


async def test_a_narrative_answers_its_prose_as_runs_of_text_and_a_cited_figure(
    context: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, _frame = widget_and_frame
    document = await report_of(
        context,
        group_of(
            ComparisonBlock(id="scores", aliases=["w"], method_ids=[GWP_ID]),
            NarrativeBlock(
                id="read",
                body=f"The widget scores {{{{score:w:{GWP_ID}}}}} under GWP.",
            ),
        ),
        sources=[widget],
    )
    hydrated = await hydrate_report(context, await context.reports.get_report(document.id))
    prose = hydrated.blocks["read"]
    assert isinstance(prose, HydratedNarrative)
    assert prose.runs is not None
    assert [run.kind for run in prose.runs] == ["text", "figure", "text"]
    assert "".join(run.text for run in prose.runs) == prose.check.rendered
    assert prose.check.rendered == "The widget scores 4.16 kg CO2-Eq under GWP."
    figure = prose.runs[1]
    assert isinstance(figure, FigureRun)
    assert figure.text == "4.16 kg CO2-Eq"
    label = hydrated.sources[0].label
    assert figure.derivation == f"{label}, Climate change 4.16 kg CO2-Eq"
    [cite] = figure.cites
    assert (cite.label, cite.printed, cite.block_id, cite.alias) == (
        f"{label}, Climate change",
        "4.16 kg CO2-Eq",
        None,
        "w",
    )
    assert (cite.content_hash, cite.short_hash) == (
        hydrated.sources[0].content_hash,
        hydrated.sources[0].short_hash,
    )


async def test_a_narrative_with_a_term_that_does_not_resolve_answers_no_runs(
    context: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, _frame = widget_and_frame
    document = await report_of(
        context,
        group_of(NarrativeBlock(id="read", body="The water use is {{score:w:m_0000000000}}.")),
        sources=[widget],
    )
    hydrated = await hydrate_report(context, await context.reports.get_report(document.id))
    prose = hydrated.blocks["read"]
    assert isinstance(prose, HydratedNarrative)
    assert (prose.runs, prose.check.rendered) == (None, None)


async def test_every_row_answered_carries_a_term_per_column(
    context: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, frame = widget_and_frame
    document = await report_of(
        context,
        group_of(
            ComparisonBlock(id="scores", aliases=["w", "f"], method_ids=[GWP_ID, WATER_ID]),
            ContributionBlock(id="parts", alias="w", method_id=GWP_ID, by="process"),
            RollupBlock(id="roll", aliases=["w"], method_id=GWP_ID, by="stage"),
            SourceTableBlock(id="pinned"),
        ),
        sources=[widget, frame],
    )
    server = registered(context, reports)
    async with Client(server) as client:
        answer = await client.call_tool("get_report", {"report_id": str(document.id)})
        compared = await client.call_tool(
            "compare_product_systems",
            {
                "sources": [widget.model_dump(mode="json"), frame.model_dump(mode="json")],
                "method_ids": [GWP_ID],
            },
        )
    tables = [
        block
        for block in answer.structured_content["value"]["blocks"].values()
        if block["form"] == "table"
    ]
    tables.append(compared.structured_content["value"]["table"])
    scored = {table["id"]: table for table in tables}
    assert sorted(scored) == ["comparison", "parts", "pinned", "roll", "scores"]
    for table in tables:
        for row in table["rows"]:
            assert len(row["terms"]) == len(table["columns"])
    assert all(term is None for row in scored["pinned"]["rows"] for term in row["terms"])
    for name in ("comparison", "parts", "roll", "scores"):
        for row in scored[name]["rows"]:
            for cell, term in zip(row["cells"], row["terms"], strict=True):
                assert (term is None) == (not isinstance(cell, int | float))
    assert [row["terms"] for row in scored["scores"]["rows"]] == [
        [f"score:w:{GWP_ID}", f"score:w:{WATER_ID}"],
        [f"score:f:{GWP_ID}", f"score:f:{WATER_ID}"],
    ]
    assert [row["terms"][:2] for row in scored["parts"]["rows"]] == [
        [f"part:parts:{row['key']}", f"share:parts:{row['key']}"] for row in scored["parts"]["rows"]
    ]
    assert scored["comparison"]["rows"][0]["terms"] == [f"score:w:{GWP_ID}"]


async def test_get_report_answers_the_placeholders_terms_and_body_parts(
    context: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, _frame = widget_and_frame
    body = f"The widget scores {{{{score:w:{GWP_ID}}}}} under GWP."
    document = await report_of(
        context,
        group_of(
            ComparisonBlock(id="scores", aliases=["w"], method_ids=[GWP_ID]),
            NarrativeBlock(id="read", body=body),
        ),
        sources=[widget],
    )
    server = registered(context, reports)
    async with Client(server) as client:
        answer = (
            await client.call_tool("get_report", {"report_id": str(document.id)})
        ).structured_content["value"]
    assert [figure["key"] for figure in answer["figures"]] == list(answer["values"])
    assert [figure["placeholder"] for figure in answer["figures"]] == [
        "{{" + key + "}}" for key in answer["values"]
    ]
    assert [
        (method["id"], method["short_label"], method["label"], method["unit"], method["family"])
        for method in answer["methods"]
    ] == [(GWP_ID, "Climate change", "gwp > climate change > GWP100", "kg CO2-Eq", "gwp")]
    [prose] = [block for block in answer["blocks"].values() if block["form"] == "prose"]
    assert [part["kind"] for part in prose["parts"]] == ["text", "placeholder", "text"]
    [placed] = [part for part in prose["parts"] if part["kind"] == "placeholder"]
    assert (placed["source"], placed["term"], placed["printed"]) == (
        f"{{{{score:w:{GWP_ID}}}}}",
        f"score:w:{GWP_ID}",
        "4.16 kg CO2-Eq",
    )
    assert (
        "".join(
            part["text"] if part["kind"] == "text" else part["source"] for part in prose["parts"]
        )
        == body
    )
    assert answer["blocks"]["scores"]["rows"][0]["terms"] == [f"score:w:{GWP_ID}"]


DECLARED = "un kilogramo de cátodo de cobre Grado A en la puerta de la refinería"
HEADLINE_RULE = (
    "A key_result block states one source's score per the quantity its metadata or its demand "
    "names."
)


def headline(
    alias: str = "w", facts: list[ResultFact] | None = None, **fields: object
) -> KeyResultBlock:
    """A headline result of this source under GWP, holding these facts."""
    held: dict[str, object] = {
        "id": "result",
        "title": "Result",
        "alias": alias,
        "method_id": GWP_ID,
        "facts": facts or [],
    }
    return KeyResultBlock(**(held | fields))


async def test_get_report_answers_the_headline_result_of_its_source(
    context: ServerContext, widget_and_frame: tuple[SourceRef, SourceRef]
) -> None:
    widget, _frame = widget_and_frame
    held = widget.model_copy(
        update={
            "quantity": 3.0,
            "label": "Caso base: red SEN 2024",
            "metadata": {"declared_unit": DECLARED, "system_boundary": "de la cuna a la puerta"},
        }
    )
    block = headline(per="declared_unit", facts=[ResultFact(label="Límite", key="system_boundary")])
    document = await report_of(
        context,
        group_of(block, ComparisonBlock(id="scores", aliases=["w"], method_ids=[GWP_ID])),
        sources=[held],
    )
    server = registered(context, reports)
    async with Client(server) as client:
        answer = (
            await client.call_tool("get_report", {"report_id": str(document.id)})
        ).structured_content["value"]
    answered = answer["blocks"]["result"]
    scores = answer["blocks"]["scores"]
    [row] = scores["rows"]
    assert (answered["form"], answered["kind"], answered["state"]) == (
        "headline",
        "key_result",
        "ok",
    )
    assert answered["value"] == row["cells"][0]
    assert answered["unit"] == scores["columns"][0]["unit"] == "kg CO2-Eq"
    assert answered["printed"] == printed_number(row["cells"][0], 4, "en")
    assert answered["per"] == f"per 3 × {DECLARED}"
    assert answered["case"] == "Caso base: red SEN 2024"
    assert answered["method"] == "gwp: Climate change"
    assert answered["facts"] == [{"label": "Límite", "value": "de la cuna a la puerta"}]
    assert answer["check"]["passed"] is True


async def test_a_headline_naming_a_key_its_source_lacks_makes_the_report_a_draft(
    context: ServerContext, widget_and_frame: tuple[SourceRef, SourceRef]
) -> None:
    widget, _frame = widget_and_frame
    block = headline(per="declared_unit", facts=[ResultFact(label="Límite", key="system_boundary")])
    document = await report_of(context, group_of(block), sources=[widget])
    server = registered(context, reports)
    async with Client(server) as client:
        answer = (
            await client.call_tool("get_report", {"report_id": str(document.id)})
        ).structured_content["value"]
        checked = (
            await client.call_tool("check_report", {"report_id": str(document.id)})
        ).structured_content["value"]
    answered = answer["blocks"]["result"]
    assert (answered["state"], answered["causes"]) == ("partial", ["metadata_missing"])
    assert "declared_unit" in answered["reason"]
    assert answered["value"] is not None and answered["printed"] != ""
    assert answer["check"]["passed"] is False
    assert checked["incomplete"] == [
        {
            "block_id": "result",
            "kind": "key_result",
            "state": "partial",
            "causes": ["metadata_missing"],
            "reason": answered["reason"],
        }
    ]
    [line] = answer["draft"]["lines"]
    assert (line["block_id"], line["section_id"]) == ("result", "findings")
    assert line["text"] == f"1 Findings — Result: {GAP_LINES['metadata_missing']}"
    [item] = answer["sections"][0]["items"]
    assert (item["label"], item["number"], item["table"], item["layout"]) == (
        None,
        None,
        False,
        None,
    )
    assert item["gap"] == GAP_LINES["metadata_missing"]
    assert item["footnote"] == "gwp: Climate change · fixture"
    assert answer["about"] == "fixture · gwp · 1 source"


async def test_the_block_tools_say_what_a_headline_is_for(
    context: ServerContext,
) -> None:
    server = registered(context, reports)
    async with Client(server) as client:
        tools = {tool.name: tool.description for tool in await client.list_tools()}
    for name in ("create_report_block", "update_report_block"):
        assert HEADLINE_RULE in tools[name]


async def test_the_report_tools_name_their_boundaries_and_open_points(
    context: ServerContext,
) -> None:
    server = registered(context, reports)
    async with Client(server) as client:
        tools = {tool.name: tool.description for tool in await client.list_tools()}
    for name in ("get_report", "check_report"):
        assert "boundaries" in tools[name]
        assert "open" in tools[name]
    for held in ("alias", "block_id", "its text"):
        assert held in tools["check_report"]


async def test_a_headline_of_four_facts_is_refused_through_the_tool(
    context: ServerContext, widget_and_frame: tuple[SourceRef, SourceRef]
) -> None:
    widget, _frame = widget_and_frame
    document = await report_of(context, group_of(), sources=[widget])
    server = registered(context, reports)
    async with Client(server) as client:
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "create_report_block",
                {
                    "report_id": str(document.id),
                    "group_id": "findings",
                    "block": {
                        "kind": "key_result",
                        "id": "result",
                        "alias": "w",
                        "method_id": GWP_ID,
                        "facts": [
                            {"label": f"Fact {index}", "key": f"key_{index}"} for index in range(4)
                        ],
                    },
                },
            )
    assert "at most 3 items" in str(caught.value)


async def test_a_headline_names_a_source_the_report_pins(
    context: ServerContext, widget_and_frame: tuple[SourceRef, SourceRef]
) -> None:
    widget, _frame = widget_and_frame
    document = await report_of(context, group_of(), sources=[widget])
    server = registered(context, reports)
    async with Client(server) as client:
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "create_report_block",
                {
                    "report_id": str(document.id),
                    "group_id": "findings",
                    "block": {
                        "kind": "key_result",
                        "id": "result",
                        "alias": "gone",
                        "method_id": GWP_ID,
                    },
                },
            )
    assert json.loads(str(caught.value))["message"] == (
        "block result names source gone, which the report holds not"
    )


async def test_an_opening_holds_a_headline_result_unnumbered(
    context: ServerContext, widget_and_frame: tuple[SourceRef, SourceRef]
) -> None:
    widget, _frame = widget_and_frame
    document = await report_of(
        context,
        NamedGroup(id="front", title="Page 1", place="opening", blocks=[headline()]),
        sources=[widget],
    )
    server = registered(context, reports)
    async with Client(server) as client:
        answer = (
            await client.call_tool("get_report", {"report_id": str(document.id)})
        ).structured_content["value"]
    opening = answer["opening"]
    assert (opening["id"], opening["number"], answer["sections"]) == ("front", None, [])
    [item] = opening["items"]
    assert (item["id"], item["number"], item["label"], item["gap"]) == (
        "result",
        None,
        None,
        None,
    )
    answered = answer["blocks"]["result"]
    assert (answered["form"], answered["state"], answered["per"]) == (
        "headline",
        "ok",
        "per 1 unit widget",
    )


PNG = png(4)


def picture(title: str = "", alt: str = "a red square", **fields: object) -> ProductImageBlock:
    """A product image block of this caption and these words, where the report holds it."""
    return ProductImageBlock(id="shot", title=title, alt=alt, **fields)


def property_names(schema: object) -> set[str]:
    """Every property a JSON schema names, however deeply it nests them."""
    if isinstance(schema, dict):
        found: set[str] = set()
        held = schema.get("properties")
        if isinstance(held, dict):
            found |= set(held)
        for value in schema.values():
            found |= property_names(value)
        return found
    if isinstance(schema, list):
        return {name for one in schema for name in property_names(one)}
    return set()


async def test_an_image_put_is_recorded_against_the_block_that_holds_it(
    context: ServerContext, widget_and_frame: tuple[SourceRef, SourceRef]
) -> None:
    widget, _frame = widget_and_frame
    document = await report_of(context, group_of(picture()), sources=[widget])
    written = await reports.placed_image(context, document.id, "shot", PNG, context.actor, 1)
    assert written.logged.message == "set the image of block shot"
    image = written.value.images["shot"]
    assert (image.kind, image.width, image.height) == ("png", 4, 4)
    assert await context.reports.image(document.id, image.sha256) == PNG
    answered = (await reports.get_report(context, str(document.id))).value.blocks["shot"]
    assert (answered.form, answered.kind, answered.awaiting) == ("image", "product_image", False)
    assert answered.image == image
    assert (answered.title, answered.alt, answered.credit) == ("", "a red square", "")


async def test_a_block_with_no_image_waits_and_leaves_the_report_passing(
    context: ServerContext, widget_and_frame: tuple[SourceRef, SourceRef]
) -> None:
    widget, _frame = widget_and_frame
    document = await report_of(context, group_of(picture()), sources=[widget])
    answer = await reports.get_report(context, str(document.id))
    answered = answer.value.blocks["shot"]
    assert (answered.awaiting, answered.image) == (True, None)
    assert answer.value.check.passed is True and answer.value.draft is None
    assert answer.value.check.incomplete == []


async def test_an_upload_on_a_base_the_report_moved_past_is_a_conflict(
    context: ServerContext, widget_and_frame: tuple[SourceRef, SourceRef]
) -> None:
    widget, _frame = widget_and_frame
    document = await report_of(context, group_of(picture()), sources=[widget])
    with pytest.raises(Conflict) as raised:
        await reports.placed_image(context, document.id, "shot", PNG, context.actor, 5)
    assert str(raised.value) == str(moved_report(document.id))
    assert (await context.reports.get_report(document.id)).document.images == {}
    with pytest.raises(NotFound):
        await context.reports.image(document.id, hashlib.sha256(PNG).hexdigest())


async def no_image_kept(context: ServerContext, report_id: uuid.UUID) -> None:
    """Whether the store holds none of these bytes under the report."""
    with pytest.raises(NotFound):
        await context.reports.image(report_id, hashlib.sha256(PNG).hexdigest())


async def test_an_upload_at_a_block_the_report_lacks_keeps_no_image(
    context: ServerContext, widget_and_frame: tuple[SourceRef, SourceRef]
) -> None:
    widget, _frame = widget_and_frame
    document = await report_of(context, group_of(picture()), sources=[widget])
    with pytest.raises(NotFound) as raised:
        await reports.placed_image(context, document.id, "missing", PNG, context.actor, 1)
    assert str(raised.value) == f"report {document.id} holds no block missing"
    await no_image_kept(context, document.id)
    assert (await context.reports.get_report(document.id)).document.images == {}


async def test_an_upload_at_a_narrative_block_keeps_no_image(
    context: ServerContext, widget_and_frame: tuple[SourceRef, SourceRef]
) -> None:
    widget, _frame = widget_and_frame
    prose = NarrativeBlock(id="prose", title="Prose", body="The score moved.")
    document = await report_of(context, group_of(picture(), prose), sources=[widget])
    with pytest.raises(Invalid) as raised:
        await reports.placed_image(context, document.id, "prose", PNG, context.actor, 1)
    assert str(raised.value) == "block 'prose' is a narrative block, not a product_image one"
    await no_image_kept(context, document.id)
    assert (await context.reports.get_report(document.id)).document.images == {}


async def test_an_upload_of_an_image_typst_refuses_keeps_no_image(
    context: ServerContext, widget_and_frame: tuple[SourceRef, SourceRef]
) -> None:
    widget, _frame = widget_and_frame
    document = await report_of(context, group_of(picture()), sources=[widget])
    broken = bytearray(PNG)
    broken[29] ^= 0xFF
    with pytest.raises(Invalid, match="^the image does not decode: "):
        await reports.placed_image(context, document.id, "shot", bytes(broken), context.actor, 1)
    await no_image_kept(context, document.id)
    assert (await context.reports.get_report(document.id)).document.images == {}


@pytest.mark.parametrize(
    ("content", "words"),
    [
        (png_head(60_000, 60_000), "past the 50000000 pixels"),
        (PNG + bytes(10_000_000), "longer than the 10000000 bytes"),
    ],
    ids=["pixels", "bytes"],
)
async def test_an_upload_past_a_limit_is_refused_before_it_is_decoded(
    context: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
    monkeypatch: pytest.MonkeyPatch,
    content: bytes,
    words: str,
) -> None:
    widget, _frame = widget_and_frame
    document = await report_of(context, group_of(picture()), sources=[widget])
    decoded: list[bytes] = []
    monkeypatch.setattr(reports, "image_decodes", lambda held, _kind: decoded.append(held))
    with pytest.raises(Invalid, match=words):
        await reports.placed_image(context, document.id, "shot", content, context.actor, 1)
    assert decoded == []
    await no_image_kept(context, document.id)


async def test_an_upload_is_decoded_off_the_event_loop(
    context: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    widget, _frame = widget_and_frame
    document = await report_of(context, group_of(picture()), sources=[widget])
    ran_on: list[int] = []
    monkeypatch.setattr(
        reports, "image_decodes", lambda _held, _kind: ran_on.append(threading.get_ident())
    )
    await reports.placed_image(context, document.id, "shot", PNG, context.actor, 1)
    assert len(ran_on) == 1 and ran_on[0] != threading.get_ident()


async def test_a_picture_rewritten_with_another_caption_keeps_its_image(
    context: ServerContext, widget_and_frame: tuple[SourceRef, SourceRef]
) -> None:
    widget, _frame = widget_and_frame
    document = await report_of(context, group_of(picture()), sources=[widget])
    await reports.placed_image(context, document.id, "shot", PNG, context.actor, 1)
    await reports.update_report_block(
        context,
        str(document.id),
        picture(title="The product", alt="another square", credit="Carlos"),
    )
    held = await context.reports.get_report(document.id)
    assert list(held.document.images) == ["shot"]
    assert held.document.block("shot")[1].alt == "another square"


async def test_no_report_tool_takes_the_bytes_or_the_record_of_an_image(
    server: FastMCP,
) -> None:
    async with Client(server) as client:
        tools = await client.list_tools()
    assert len(tools) == 20
    for tool in tools:
        named = property_names(tool.input_schema)
        assert "images" not in named, tool.name
        assert "image" not in named, tool.name


STAGED = {"widget": "assembly", "frame": "materials"}


def staged_fixture(name: str = "staged") -> ProductSystem:
    """The fixture's widget and its frame, each process stating a life-cycle stage."""
    system = renamed(fixture_system().product_system, name)
    processes = [
        one.model_copy(update={"metadata": {**one.metadata, "life_cycle_stage": STAGED[one.code]}})
        for one in system.processes
    ]
    return system.model_copy(update={"processes": processes})


def doubled(system: ProductSystem) -> ProductSystem:
    """The system under a scenario doubling the steel its widget takes."""
    steel = system.process("widget").exchanges[1]
    scenario = Scenario(
        name="double_steel", overrides=[ExchangeOverride(exchange_id=steel.id, multiplier=2.0)]
    )
    scenario.base_hash = base_pin(system)
    return system.model_copy(deep=True, update={"scenarios": [scenario]})


def avoided_fixture(name: str = "avoided_model") -> ProductSystem:
    """A C3 incineration taking electricity and two avoided products, and a D credit holding one
    avoided product alone: whole 5.55, counted 10.0 under GWP."""
    wood = BackgroundRef(database=FIXTURE_DB, id=FIXTURE_CODES["wood"])
    elec = BackgroundRef(database=FIXTURE_DB, id=FIXTURE_CODES["elec"])

    def exchange(
        code: str,
        n: int,
        type_: str,
        exchange_name: str,
        amount: float,
        unit: str,
        input_: BackgroundRef | ForegroundRef | SystemRef | None = None,
        avoided: bool = False,
        formula: str | None = None,
    ) -> Exchange:
        return Exchange(
            id=uuid.uuid5(uuid.NAMESPACE_DNS, f"{name}|{code}|{exchange_name}|{n}"),
            type=type_,
            name=exchange_name,
            amount=amount,
            unit=unit,
            input=input_,
            avoided=avoided,
            formula=formula,
        )

    incineration = Process(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, f"{name}|incineration"),
        code="incineration",
        name="incineration",
        unit="unit",
        location="GLO",
        reference_product="incineration",
        metadata={"life_cycle_stage": "C3"},
        exchanges=[
            exchange("incineration", 0, "production", "incineration", 1.0, "unit"),
            exchange("incineration", 1, "product", "electricity", 10.0, "kilowatt hour", elec),
            exchange(
                "incineration",
                2,
                "product",
                "heat from natural gas",
                2.0,
                "kilogram",
                wood,
                avoided=True,
            ),
            exchange(
                "incineration",
                3,
                "product",
                "electricity at medium voltage",
                4.0,
                "kilowatt hour",
                elec,
                avoided=True,
            ),
            exchange(
                "incineration",
                4,
                "product",
                "credit",
                1.0,
                "unit",
                ForegroundRef(code="credit"),
            ),
            *(
                exchange(
                    "incineration",
                    index,
                    "product",
                    code,
                    1.0,
                    "unit",
                    ForegroundRef(code=code),
                )
                for index, code in enumerate(("a1_a3", "a4", "c1", "c2", "c4"), start=5)
            ),
        ],
    )
    credit = Process(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, f"{name}|credit"),
        code="credit",
        name="credit",
        unit="unit",
        location="GLO",
        reference_product="credit",
        metadata={"life_cycle_stage": "D"},
        exchanges=[
            exchange("credit", 0, "production", "credit", 1.0, "unit"),
            exchange(
                "credit",
                1,
                "product",
                "steam from biomass",
                1.0,
                "kilogram",
                wood,
                avoided=True,
                formula="steam_from_biomass",
            ),
        ],
    )
    stages = {
        "a1_a3": "A1-A3",
        "a4": "A4",
        "c1": "C1",
        "c2": "C2",
        "c4": "C4",
    }
    carriers = [
        Process(
            id=uuid.uuid5(uuid.NAMESPACE_DNS, f"{name}|{code}"),
            code=code,
            name=code,
            unit="unit",
            location="GLO",
            reference_product=code,
            metadata={"life_cycle_stage": stage},
            exchanges=[exchange(code, 0, "production", code, 1.0, "unit")],
        )
        for code, stage in stages.items()
    ]
    return ProductSystem(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, f"{name}|system"),
        name=name,
        database=FIXTURE_DATABASE,
        processes=[incineration, credit, *carriers],
        parameters=[
            Parameter(
                name="steam_from_biomass",
                value=1.0,
                unit="kilogram",
            )
        ],
        cases=[Case(name="burden", values={"steam_from_biomass": -1.0})],
        reference_process="incineration",
    )


def linked_taker(
    inner: ProductSystem,
    name: str,
    stage: str | None,
    code: str = "taker",
) -> ProductSystem:
    """A one-process system taking the inner linked system, stating a stage or none."""
    ref = SystemRef(product_system_id=inner.id, at_hash=state_of(inner))
    taker = Process(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, f"{name}|{code}"),
        code=code,
        name=code,
        unit="kilogram",
        location="GLO",
        reference_product=code,
        metadata={"life_cycle_stage": stage},
        exchanges=[
            Exchange(
                id=uuid.uuid5(uuid.NAMESPACE_DNS, f"{name}|{code}|production"),
                type="production",
                name=code,
                amount=1.0,
                unit="kilogram",
            ),
            Exchange(
                id=uuid.uuid5(uuid.NAMESPACE_DNS, f"{name}|{code}|link"),
                type="product",
                name=inner.process(inner.reference_process or "").reference_product,
                amount=1.0,
                unit="unit",
                input=ref,
            ),
        ],
    )
    return ProductSystem(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, f"{name}|system"),
        name=name,
        database=FIXTURE_DATABASE,
        processes=[taker],
        reference_process=code,
    )


def model_graph(alias: str = "w", **fields: object) -> ModelGraphBlock:
    """A model graph of this source under GWP."""
    held: dict[str, object] = {
        "id": "model",
        "title": "The model",
        "alias": alias,
        "method_id": GWP_ID,
    }
    return ModelGraphBlock(**(held | fields))


async def answered(context: ServerContext, document: ReportDocument) -> dict:
    """The report as get_report answers it."""
    server = registered(context, reports)
    async with Client(server) as client:
        return (
            await client.call_tool("get_report", {"report_id": str(document.id)})
        ).structured_content["value"]


async def test_a_model_graph_answers_the_shares_of_the_contribution_by_stage(
    context: ServerContext,
) -> None:
    system = await stored(context, staged_fixture())
    source = await source_of(context, system)
    parts = ContributionBlock(id="parts", alias="w", method_id=GWP_ID, by="stage")
    document = await report_of(context, group_of(parts, model_graph()), sources=[source])
    answer = await answered(context, document)
    answered_graph = answer["blocks"]["model"]
    table = answer["blocks"]["parts"]
    assert (answered_graph["form"], answered_graph["kind"], answered_graph["state"]) == (
        "graph",
        "model_graph",
        "ok",
    )
    nodes = {node["key"]: node for node in answered_graph["graph"]["nodes"]}
    rows = {row["key"]: row for row in table["rows"]}
    assert set(nodes) == {"assembly", "materials"}
    for key, node in nodes.items():
        assert round(100 * node["share"], 9) == round(rows[key]["cells"][1], 9)
        assert node["printed"] == printed_share(node["share"], "en")
    assert answered_graph["counts"] == "2 processes · 2 stages · 1 link"
    assert answered_graph["note"] == (
        "Each percentage is the stage's part of the total. "
        "The arrows show who supplies whom, not how much."
    )
    assert answered_graph["supplies"] == {"assembly": "", "materials": "assembly"}
    assert answer["check"]["passed"] is True


async def test_a_model_graph_reads_the_variant_its_source_names(context: ServerContext) -> None:
    system = await stored(context, doubled(staged_fixture("staged_variant")))
    base = await source_of(context, system)
    variant = await source_of(context, system, alias="v", variant="double_steel")
    base_graph = model_graph()
    variant_graph = model_graph(alias="v", id="variant")
    document = await report_of(
        context, group_of(base_graph, variant_graph), sources=[base, variant]
    )
    answer = await answered(context, document)
    held = answer["blocks"]["model"]
    other = answer["blocks"]["variant"]
    assert held["graph"]["total"] != other["graph"]["total"]
    assert held["note"] == other["note"]
    assembly = {node["key"]: node for node in other["graph"]["nodes"]}["assembly"]
    assert assembly["score"] > 0
    assert round(other["graph"]["total"], 9) == round(
        sum(node["score"] for node in other["graph"]["nodes"]), 9
    )


async def test_a_model_graph_of_a_system_stating_no_stage_is_unavailable(
    context: ServerContext,
) -> None:
    system = await stored(context, renamed(fixture_system().product_system, "unstaged"))
    source = await source_of(context, system)
    document = await report_of(context, group_of(model_graph()), sources=[source])
    answer = await answered(context, document)
    held = answer["blocks"]["model"]
    assert (held["form"], held["kind"], held["state"]) == ("graph", "model_graph", "unavailable")
    assert held["causes"] == ["no_stages"]
    assert "life_cycle_stage" in held["reason"]
    assert held["graph"] is None and held["layout"] is None
    assert (held["counts"], held["note"], held["supplies"]) == ("", "", {})
    assert answer["check"]["passed"] is False
    assert answer["check"]["incomplete"] == [
        {
            "block_id": "model",
            "kind": "model_graph",
            "state": "unavailable",
            "causes": ["no_stages"],
            "reason": held["reason"],
        }
    ]
    [line] = answer["draft"]["lines"]
    assert line["text"] == f"1 Findings — The model: {GAP_LINES['no_stages']}"


async def test_a_model_graph_counts_the_linked_systems_it_draws_from(
    context: ServerContext, linked_stored: tuple[ProductSystem, ProductSystem]
) -> None:
    widget, _frame = linked_stored
    process = widget.process("widget").model_copy(
        deep=True,
        update={"metadata": {**widget.process("widget").metadata, "life_cycle_stage": "assembly"}},
    )
    staged = widget.model_copy(deep=True, update={"processes": [process], "hash": None})
    system = await stored(context, renamed(staged, "linked_and_staged"))
    document = await report_of(
        context, group_of(model_graph()), sources=[await source_of(context, system)]
    )
    held = (await answered(context, document))["blocks"]["model"]
    assert held["counts"] == "1 process · 1 stage · 0 links · 1 linked system"


async def test_a_model_graph_counts_a_linked_system_a_stage_reported_separately_takes(
    context: ServerContext, linked_stored: tuple[ProductSystem, ProductSystem]
) -> None:
    widget, _frame = linked_stored
    process = widget.process("widget").model_copy(
        deep=True,
        update={"metadata": {**widget.process("widget").metadata, "life_cycle_stage": "assembly"}},
    )
    use = Process(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "linked_apart_use"),
        code="use",
        name="use",
        unit="unit",
        location="GLO",
        reference_product="use",
        metadata={"life_cycle_stage": "use"},
        exchanges=[
            Exchange(
                id=uuid.uuid5(uuid.NAMESPACE_DNS, "linked_apart_use_production"),
                type="production",
                name="use",
                amount=1.0,
                unit="unit",
            )
        ],
    )
    staged = widget.model_copy(deep=True, update={"processes": [process, use], "hash": None})
    system = await stored(context, renamed(staged, "linked_apart"))
    source = await source_of(
        context, system, reported_separately=ReportedSeparately(stages=["assembly"])
    )
    document = await report_of(context, group_of(model_graph()), sources=[source])
    held = (await answered(context, document))["blocks"]["model"]
    assert held["state"] == "ok"
    assert held["counts"] == "2 processes · 2 stages · 0 links · 1 linked system"


async def test_two_model_graphs_of_one_source_compute_its_split_once(
    context: ServerContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    system = await stored(context, staged_fixture("staged_twice"))
    source = await source_of(context, system)
    calls: list[int] = []
    split = context.calculation.own_parts

    async def counted(*args: object, **fields: object) -> object:
        calls.append(1)
        return await split(*args, **fields)

    monkeypatch.setattr(context.calculation, "own_parts", counted)
    document = await report_of(
        context,
        group_of(
            model_graph(),
            model_graph(id="again", title="Again"),
            ContributionBlock(id="parts", alias="w", method_id=GWP_ID, by="stage"),
        ),
        sources=[source],
    )
    answer = await answered(context, document)
    assert answer["blocks"]["model"]["graph"] == answer["blocks"]["again"]["graph"]
    assert calls == [1]


async def test_each_stage_block_lists_rows_that_sum_to_its_row_of_the_contribution_by_stage(
    context: ServerContext,
) -> None:
    system = await stored(context, staged_fixture("staged_inputs"))
    source = await source_of(context, system)
    stages = ["assembly", "materials"]
    parts = ContributionBlock(id="parts", alias="w", method_id=GWP_ID, by="stage")
    inputs = [
        ContributionBlock(
            id=f"inputs_{row_key(stage)}",
            alias="w",
            method_id=GWP_ID,
            by="process",
            stage=stage,
        )
        for stage in stages
    ]
    document = await report_of(context, group_of(parts, *inputs), sources=[source])
    answer = await answered(context, document)
    rows = {row["key"]: row for row in answer["blocks"]["parts"]["rows"]}
    for stage in stages:
        block_id = f"inputs_{row_key(stage)}"
        held = answer["blocks"][block_id]
        assert held["state"] == "ok"
        stage_row = rows[row_key(stage)]
        assert sum(row["cells"][0] for row in held["rows"]) == pytest.approx(
            stage_row["cells"][0], abs=1e-9
        )
        assert held["total"] == pytest.approx(stage_row["cells"][0])
        for row in held["rows"]:
            part_key = f"part:{block_id}:{row['key']}"
            share_key = f"share:{block_id}:{row['key']}"
            assert row["terms"][:2] == [part_key, share_key]
            assert answer["values"][part_key]["value"] == pytest.approx(row["cells"][0])
            assert answer["values"][share_key]["value"] == pytest.approx(row["cells"][1])
        total = answer["values"][f"total:{block_id}"]
        assert total["value"] == pytest.approx(stage_row["cells"][0])


async def test_a_stage_inputs_block_naming_a_missing_stage_is_drawn_as_a_gap(
    context: ServerContext,
) -> None:
    system = await stored(context, staged_fixture("staged_missing"))
    source = await source_of(context, system)
    block = ContributionBlock(
        id="inputs",
        title="Mine",
        alias="w",
        method_id=GWP_ID,
        by="process",
        stage="Mine",
    )
    document = await report_of(context, group_of(block), sources=[source])
    answer = await answered(context, document)
    held = answer["blocks"]["inputs"]
    assert (held["form"], held["state"], held["causes"]) == (
        "table",
        "unavailable",
        ["stage_missing"],
    )
    assert held["reason"].startswith("the model of w holds no stage 'Mine'; it holds ")
    assert all(stage in held["reason"] for stage in STAGED.values())
    [item] = answer["sections"][0]["items"]
    assert item["gap"] == GAP_LINES["stage_missing"]
    assert any(GAP_LINES["stage_missing"] in line["text"] for line in answer["draft"]["lines"])


async def test_one_hydration_of_stage_blocks_computes_the_split_once(
    context: ServerContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    system = await stored(context, staged_fixture("staged_once_all"))
    source = await source_of(context, system)
    calls: list[int] = []
    split = context.calculation.own_parts

    async def counted(*args: object, **fields: object) -> object:
        calls.append(1)
        return await split(*args, **fields)

    monkeypatch.setattr(context.calculation, "own_parts", counted)
    document = await report_of(
        context,
        group_of(
            ContributionBlock(id="parts", alias="w", method_id=GWP_ID, by="stage"),
            model_graph(),
            AttributionBlock(
                id="why", base_alias="w", other_alias="w", method_id=GWP_ID, by="stage"
            ),
            ContributionBlock(
                id="inputs",
                alias="w",
                method_id=GWP_ID,
                by="process",
                stage="assembly",
            ),
        ),
        sources=[source],
    )
    answer = await answered(context, document)
    assert answer["blocks"]["inputs"]["state"] == "ok"
    assert answer["blocks"]["model"]["state"] == "ok"
    assert answer["blocks"]["why"]["state"] == "ok"
    assert calls == [1]


async def test_every_stage_block_of_one_method_asks_the_engine_once(
    context: ServerContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    system = await stored(context, staged_fixture("staged_zero_cutoff"))
    source = await source_of(context, system)
    calls: list[int] = []
    split = context.calculation.own_parts

    async def counted(*args: object, **fields: object) -> object:
        calls.append(1)
        return await split(*args, **fields)

    monkeypatch.setattr(context.calculation, "own_parts", counted)
    document = await report_of(
        context,
        group_of(
            ContributionBlock(id="parts", alias="w", method_id=GWP_ID, by="stage", cutoff=0.05),
            model_graph(),
            AttributionBlock(
                id="why", base_alias="w", other_alias="w", method_id=GWP_ID, by="stage"
            ),
            RollupBlock(id="roll", aliases=["w"], method_id=GWP_ID, by="stage"),
            ContributionBlock(
                id="inputs",
                alias="w",
                method_id=GWP_ID,
                by="process",
                stage="assembly",
            ),
        ),
        sources=[source],
    )
    answer = await answered(context, document)
    for block_id in ("parts", "roll", "inputs"):
        assert answer["blocks"][block_id]["state"] == "ok"
    assert answer["blocks"]["model"]["state"] == "ok"
    assert answer["blocks"]["why"]["state"] == "ok"
    assert calls == [1]


async def test_a_model_graph_names_a_source_the_report_pins(
    context: ServerContext, widget_and_frame: tuple[SourceRef, SourceRef]
) -> None:
    widget, _frame = widget_and_frame
    document = await report_of(context, group_of(), sources=[widget])
    server = registered(context, reports)
    async with Client(server) as client:
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "create_report_block",
                {
                    "report_id": str(document.id),
                    "group_id": "findings",
                    "block": {
                        "kind": "model_graph",
                        "id": "model",
                        "alias": "gone",
                        "method_id": GWP_ID,
                    },
                },
            )
    assert json.loads(str(caught.value))["message"] == (
        "block model names source gone, which the report holds not"
    )


def a_sampled_result(
    samples: list[float],
    *,
    method_id: str = GWP_ID,
    median: float | None = None,
    low: float | None = None,
    high: float | None = None,
) -> MonteCarloResult:
    ordered = sorted(samples)
    middle = ordered[len(ordered) // 2] if median is None else median
    lower = ordered[0] if low is None else low
    upper = ordered[-1] if high is None else high
    result = a_result(middle)
    summary = MonteCarloSummary(
        n=len(samples),
        mean=middle,
        median=middle,
        median_ci95=(lower, upper),
        percentiles=(lower, upper),
        rel_se=0.01,
    )
    return result.model_copy(
        update={
            "n": len(samples),
            "categories": [
                MonteCarloCategory(method_id=method_id, summary=summary, samples=list(samples))
            ],
        }
    )


async def test_a_distribution_block_draws_the_run_s_draws_and_reported_score_in_one_calculation(
    running: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    widget, _frame = widget_and_frame
    held = await hydrate_source(running, widget, widget.alias, "en")
    posted = await posted_run(running, held)
    run = await running.runs.update_run(
        posted.id, RunPatch(status="done", result=a_sampled_result([1.0, 2.0, 3.0, 4.0]))
    )
    block = SensitivityBlock(
        id="spread",
        alias="w",
        mode="monte_carlo",
        run_id=run.id,
        draw="distribution",
        digits=3,
    )
    document = await report_of(running, group_of(block), sources=[widget])
    original = hydration.impact_of
    calls: list[list[str]] = []

    async def counted(
        calculation: CalculationPort,
        base: ProductSystem,
        methods: list[Method],
        *,
        demand: list[DemandItem] | None = None,
        linked: dict[uuid.UUID, ProductSystem] | None = None,
    ) -> ImpactResult:
        calls.append([method.id for method in methods])
        return await original(
            calculation,
            base,
            methods,
            demand=demand,
            linked=linked,
        )

    monkeypatch.setattr(hydration, "impact_of", counted)
    hydrated = await hydrate_report(running, await running.reports.get_report(document.id))
    spread = hydrated.blocks["spread"]
    assert isinstance(spread, HydratedTable)
    assert spread.state == "ok" and spread.causes == []
    [chart] = spread.drawn
    assert isinstance(chart, DistributionChart)
    [panel] = chart.panels
    assert panel.reported is not None
    assert panel.reported.printed == "4.16"
    assert panel.median.printed == printed_number(3.0, 3, "en")
    assert calls == [[GWP_ID]]


async def test_a_distribution_block_scales_its_draws_and_reported_score_by_the_source_quantity(
    running: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, _frame = widget_and_frame
    doubled = widget.model_copy(update={"quantity": 2.0})
    held = await hydrate_source(running, doubled, doubled.alias, "en")
    posted = await posted_run(running, held)
    run = await running.runs.update_run(
        posted.id, RunPatch(status="done", result=a_sampled_result([1.0, 2.0, 3.0, 4.0]))
    )
    block = SensitivityBlock(
        id="spread",
        alias="w",
        mode="monte_carlo",
        run_id=run.id,
        draw="distribution",
        digits=3,
    )
    document = await report_of(running, group_of(block), sources=[doubled])
    hydrated = await hydrate_report(running, await running.reports.get_report(document.id))
    spread = hydrated.blocks["spread"]
    assert isinstance(spread, HydratedTable)
    [chart] = spread.drawn
    assert isinstance(chart, DistributionChart)
    [panel] = chart.panels
    assert panel.reported is not None
    assert panel.reported.printed == "8.32"
    assert panel.median.printed == printed_number(6.0, 3, "en")


async def test_a_distribution_block_over_a_stripped_run_draws_the_interval_and_says_why(
    running: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, _frame = widget_and_frame
    held = await hydrate_source(running, widget, widget.alias, "en")
    posted = await posted_run(running, held)
    stripped = a_sampled_result([1.0, 2.0, 3.0]).without_samples()
    run = await running.runs.update_run(posted.id, RunPatch(status="done", result=stripped))
    block = SensitivityBlock(
        id="spread",
        alias="w",
        mode="monte_carlo",
        run_id=run.id,
        draw="distribution",
    )
    document = await report_of(running, group_of(block), sources=[widget])
    hydrated = await hydrate_report(running, await running.reports.get_report(document.id))
    spread = hydrated.blocks["spread"]
    assert isinstance(spread, HydratedTable)
    assert (spread.state, spread.causes) == ("ok", [])
    assert said("samples_missing", "en") in spread.notes
    [chart] = spread.drawn
    assert isinstance(chart, IntervalChart)
    [section] = hydrated.sections
    [item] = section.items
    assert item.chart == "interval"


async def test_a_stored_sensitivity_block_with_no_draw_draws_its_interval(
    running: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, _frame = widget_and_frame
    held = await hydrate_source(running, widget, widget.alias, "en")
    posted = await posted_run(running, held)
    run = await running.runs.update_run(
        posted.id, RunPatch(status="done", result=a_sampled_result([1.0, 2.0, 3.0]))
    )
    block = SensitivityBlock(id="spread", alias="w", mode="monte_carlo", run_id=run.id)
    document = await report_of(running, group_of(block), sources=[widget])
    hydrated = await hydrate_report(running, await running.reports.get_report(document.id))
    spread = hydrated.blocks["spread"]
    assert isinstance(spread, HydratedTable)
    assert block.draw == "interval"
    [chart] = spread.drawn
    assert isinstance(chart, IntervalChart)
    assert said("samples_missing", "en") not in spread.notes


async def test_a_distribution_whose_method_database_no_longer_holds_has_no_reported_value(
    running: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, _frame = widget_and_frame
    held = await hydrate_source(running, widget, widget.alias, "en")
    orphan = Method.of(
        (FIXTURE_DATABASE.name, "orphan family", "orphan category", "orphan indicator"),
        "kg CO2 eq",
        direction=None,
        caveat=None,
    )
    posted = await running.runs.post_run(
        RunDraft(
            product_system_id=held.source.product_system_id,
            at_hash=held.source.content_hash,
            demand=held.items,
            methods=[orphan],
            config=MonteCarloConfig(n=3),
        )
    )
    run = await running.runs.update_run(
        posted.id,
        RunPatch(status="done", result=a_sampled_result([1.0, 2.0, 3.0], method_id=orphan.id)),
    )
    block = SensitivityBlock(
        id="spread",
        alias="w",
        mode="monte_carlo",
        run_id=run.id,
        draw="distribution",
    )
    document = await report_of(running, group_of(block), sources=[widget])
    hydrated = await hydrate_report(running, await running.reports.get_report(document.id))
    spread = hydrated.blocks["spread"]
    assert isinstance(spread, HydratedTable)
    assert spread.state == "ok" and spread.causes == []
    [chart] = spread.drawn
    assert isinstance(chart, DistributionChart)
    [panel] = chart.panels
    assert panel.reported is None
    assert panel.note == "Frequency per interval of 0.1 kg CO2 eq."


async def test_two_distributions_and_one_interval_over_one_system_list_its_runs_once(
    running: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    widget, _frame = widget_and_frame
    held = await hydrate_source(running, widget, widget.alias, "en")
    posted = await posted_run(running, held)
    run = await running.runs.update_run(
        posted.id, RunPatch(status="done", result=a_sampled_result([1.0, 2.0, 3.0]))
    )
    document = await report_of(
        running,
        group_of(
            SensitivityBlock(
                id="first",
                alias="w",
                mode="monte_carlo",
                run_id=run.id,
                draw="distribution",
            ),
            SensitivityBlock(
                id="second",
                alias="w",
                mode="monte_carlo",
                run_id=run.id,
                draw="distribution",
            ),
            SensitivityBlock(id="interval", alias="w", mode="monte_carlo", run_id=run.id),
        ),
        sources=[widget],
    )
    calls: list[uuid.UUID | None] = []
    original = running.runs.list_runs

    async def counted(product_system_id: uuid.UUID | None = None) -> list[Run]:
        calls.append(product_system_id)
        return await original(product_system_id)

    monkeypatch.setattr(running.runs, "list_runs", counted)
    hydrated = await hydrate_report(running, await running.reports.get_report(document.id))
    assert calls == [held.source.product_system_id]
    first = hydrated.blocks["first"]
    second = hydrated.blocks["second"]
    interval = hydrated.blocks["interval"]
    assert isinstance(first, HydratedTable) and isinstance(first.drawn[0], DistributionChart)
    assert isinstance(second, HydratedTable) and isinstance(second.drawn[0], DistributionChart)
    assert isinstance(interval, HydratedTable) and isinstance(interval.drawn[0], IntervalChart)


async def test_an_unresolved_title_makes_the_report_a_draft_naming_its_caption(
    context: ServerContext, widget_and_frame: tuple[SourceRef, SourceRef]
) -> None:
    widget, _frame = widget_and_frame
    block = RollupBlock(
        id="parts",
        title="Total {{total:nope}}",
        aliases=["w"],
        method_id=GWP_ID,
        by="direct_vs_upstream",
    )
    document = await report_of(context, group_of(block), sources=[widget])
    server = registered(context, reports)
    async with Client(server) as client:
        read = await client.call_tool("get_report", {"report_id": str(document.id)})
        checked = await client.call_tool("check_report", {"report_id": str(document.id)})
    value = read.structured_content["value"]
    check = checked.structured_content["value"]
    assert check["passed"] is False
    assert check["incomplete"] == [
        {
            "block_id": "parts",
            "kind": "portfolio_rollup",
            "state": "ok",
            "causes": ["figure_missing"],
            "reason": "total:nope: the report holds no value for total:nope",
        }
    ]
    [item] = value["sections"][0]["items"]
    assert item["caption"] == "Climate change by direct and upstream parts"
    assert item["gap"] == said("gap_title_missing", "en")
    [line] = value["draft"]["lines"]
    assert (line["section_id"], line["block_id"]) == ("findings", "parts")
    assert line["text"] == (f"1 Findings — {item['caption']}: {said('gap_title_missing', 'en')}")


async def test_a_moved_title_is_graded_in_the_check_and_by_the_staleness_gate(
    context: ServerContext, widget_and_frame: tuple[SourceRef, SourceRef]
) -> None:
    widget, _frame = widget_and_frame
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Titles")
        await pinned(client, report_id, widget)
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        for block in (
            {
                "kind": "portfolio_rollup",
                "id": "parts",
                "title": "Total {{total:parts}}",
                "aliases": ["w"],
                "method_id": GWP_ID,
                "by": "direct_vs_upstream",
            },
            {
                "kind": "portfolio_rollup",
                "id": "plain",
                "title": "Resultados 2024",
                "aliases": ["w"],
                "method_id": GWP_ID,
                "by": "direct_vs_upstream",
            },
            {"kind": "compliance_gate", "id": "gate", "checks": ["narrative_staleness"]},
        ):
            await client.call_tool(
                "create_report_block",
                {"report_id": report_id, "group_id": "findings", "block": block},
            )
        await client.call_tool(
            "update_report_source", {"report_id": report_id, "alias": "w", "quantity": 1.05}
        )
        reviewed = (
            await client.call_tool("check_report", {"report_id": report_id})
        ).structured_content["value"]
        await client.call_tool(
            "update_report_source", {"report_id": report_id, "alias": "w", "quantity": 1.5}
        )
        rewritten = (
            await client.call_tool("check_report", {"report_id": report_id})
        ).structured_content["value"]
    [status] = reviewed["narratives"]
    assert (status["block_id"], status["staleness"]) == ("parts", "review")
    assert [moved["key"] for moved in status["moved"]] == ["total:parts"]
    [gate] = reviewed["gates"]
    [finding] = gate["findings"]
    assert finding["outcome"] == "warn"
    assert finding["detail"].startswith("parts is review: total:parts ")
    [rewritten_status] = rewritten["narratives"]
    assert (rewritten_status["block_id"], rewritten_status["staleness"]) == ("parts", "rewrite")
    [rewritten_gate] = rewritten["gates"]
    [rewritten_finding] = rewritten_gate["findings"]
    assert rewritten_finding["outcome"] == "fail"
    assert rewritten_finding["detail"].startswith("parts is rewrite: total:parts ")


async def test_a_source_rebased_under_a_still_title_warns_with_its_grade_none(
    context: ServerContext, moved: tuple[ProductSystem, ProductSystem]
) -> None:
    first, second = moved
    widget = await source_of(context, first)
    document = await report_of(context, group_of(SourceTableBlock(id="sources")), sources=[widget])
    server = registered(context, reports)
    async with Client(server) as client:
        await client.call_tool(
            "create_report_block",
            {
                "report_id": str(document.id),
                "group_id": "findings",
                "block": {
                    "kind": "portfolio_rollup",
                    "id": "roll",
                    "title": "Share {{share:roll:w}}",
                    "aliases": ["w"],
                    "method_id": GWP_ID,
                    "by": "source",
                },
            },
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": str(document.id),
                "group_id": "findings",
                "block": {
                    "kind": "compliance_gate",
                    "id": "gate",
                    "checks": ["narrative_staleness"],
                },
            },
        )
        await client.call_tool(
            "rebase_report_sources", {"report_id": str(document.id), "alias": "w"}
        )
        read = await client.call_tool("get_report", {"report_id": str(document.id)})
        checked = await client.call_tool("check_report", {"report_id": str(document.id)})
    value = read.structured_content["value"]
    check = checked.structured_content["value"]
    assert value["blocks"]["roll"]["title"] == "Share 100\u202f%"
    [status] = check["narratives"]
    assert (status["block_id"], status["staleness"], status["moved"]) == ("roll", "none", [])
    assert status["moved_sources"] == [
        {
            "alias": "w",
            "pinned_hash": state_of(first),
            "current_hash": state_of(second),
            "counts_other_stages": False,
        }
    ]
    [gate] = check["gates"]
    [finding] = gate["findings"]
    assert finding["outcome"] == "warn"
    assert finding["detail"] == (
        f"roll is none: w {state_of(first)[:12]} → {state_of(second)[:12]}"
    )


async def test_a_meta_citation_prints_the_source_metadata_in_prose_title_and_caption(
    context: ServerContext, widget_and_frame: tuple[SourceRef, SourceRef]
) -> None:
    widget, _frame = widget_and_frame
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Metadata")
        await client.call_tool(
            "create_report_source",
            {
                "report_id": report_id,
                "alias": "base",
                "product_system_id": str(widget.product_system_id),
                "metadata": {"norma": "ISO 14067:2018"},
            },
        )
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "narrative",
                    "id": "read",
                    "title": "Norma {{meta:base:norma}}",
                    "body": "La norma es {{meta:base:norma}}.",
                },
            },
        )
        answer = (
            await client.call_tool("get_report", {"report_id": report_id})
        ).structured_content["value"]
    block = answer["blocks"]["read"]
    assert [run["text"] for run in block["runs"] if run["kind"] == "figure"] == ["ISO 14067:2018"]
    assert block["title"] == "Norma ISO 14067:2018"
    assert answer["sections"][0]["items"][0]["caption"] == "Norma ISO 14067:2018"


@pytest.mark.parametrize("language", ["en", "es"])
async def test_metadata_numbers_print_in_the_report_language_in_both_languages(
    context: ServerContext, widget_and_frame: tuple[SourceRef, SourceRef], language: str
) -> None:
    widget, _frame = widget_and_frame
    server = registered(context, reports)
    async with Client(server) as client:
        made = await client.call_tool("create_report", {"title": "Numbers", "language": language})
        report_id = str(made.structured_content["value"]["id"])
        await client.call_tool(
            "create_report_source",
            {
                "report_id": report_id,
                "alias": "base",
                "product_system_id": str(widget.product_system_id),
                "metadata": {"year": 2018, "grade": 1.5},
            },
        )
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "narrative",
                    "id": "read",
                    "body": "{{meta:base:year}} y {{meta:base:grade}}.",
                },
            },
        )
        answer = (
            await client.call_tool("get_report", {"report_id": report_id})
        ).structured_content["value"]
    block = answer["blocks"]["read"]
    assert [run["text"] for run in block["runs"] if run["kind"] == "figure"] == [
        "2018",
        "1.5" if language == "en" else "1,5",
    ]


async def test_a_metadata_number_pinned_under_en_grades_none_when_the_report_reads_under_es(
    context: ServerContext, widget_and_frame: tuple[SourceRef, SourceRef]
) -> None:
    widget, _frame = widget_and_frame
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Language moved")
        await client.call_tool(
            "create_report_source",
            {
                "report_id": report_id,
                "alias": "base",
                "product_system_id": str(widget.product_system_id),
                "metadata": {"grade": 1.5},
            },
        )
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "narrative",
                    "id": "read",
                    "body": "The grade is {{meta:base:grade}}.",
                },
            },
        )
        await client.call_tool("update_report", {"report_id": report_id, "language": "es"})
        answer = (
            await client.call_tool("get_report", {"report_id": report_id})
        ).structured_content["value"]
    block = answer["blocks"]["read"]
    assert [run["text"] for run in block["runs"] if run["kind"] == "figure"] == ["1,5"]
    assert block["check"]["staleness"] == "none"
    assert block["check"]["terms"]["meta:base:grade"]["text"] == "1.5"
    assert block["check"]["terms"]["meta:base:grade"]["number"] == 1.5


async def test_a_changed_metadata_text_grades_review_and_warns_naming_both_texts(
    context: ServerContext, widget_and_frame: tuple[SourceRef, SourceRef]
) -> None:
    widget, _frame = widget_and_frame
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Changed metadata")
        await client.call_tool(
            "create_report_source",
            {
                "report_id": report_id,
                "alias": "base",
                "product_system_id": str(widget.product_system_id),
                "metadata": {"norma": "ISO 14067:2018"},
            },
        )
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        for block in (
            {
                "kind": "narrative",
                "id": "read",
                "title": "Norma {{meta:base:norma}}",
                "body": "La norma es {{meta:base:norma}}.",
            },
            {
                "kind": "compliance_gate",
                "id": "gate",
                "checks": ["narrative_staleness"],
            },
        ):
            await client.call_tool(
                "create_report_block",
                {"report_id": report_id, "group_id": "findings", "block": block},
            )
        await client.call_tool(
            "update_report_source",
            {
                "report_id": report_id,
                "alias": "base",
                "metadata": {"norma": "ISO 14067:2025"},
            },
        )
        checked = (
            await client.call_tool("check_report", {"report_id": report_id})
        ).structured_content["value"]
        answer = (
            await client.call_tool("get_report", {"report_id": report_id})
        ).structured_content["value"]
    statuses = [one for one in checked["narratives"] if one["block_id"] == "read"]
    assert [one["staleness"] for one in statuses] == ["review", "review"]
    assert all(moved["key"] == "meta:base:norma" for one in statuses for moved in one["moved"])
    [gate] = checked["gates"]
    [finding] = gate["findings"]
    assert finding["outcome"] == "warn"
    assert "ISO 14067:2018" in finding["detail"]
    assert "ISO 14067:2025" in finding["detail"]
    assert answer["blocks"]["read"]["check"]["staleness"] == "review"


@pytest.mark.parametrize(
    ("metadata", "reason", "cause"),
    [
        (
            {"norma": ""},
            "base metadata norma holds no character other than space",
            "figure_unstated",
        ),
        (
            {"norma": "  "},
            "base metadata norma holds no character other than space",
            "figure_unstated",
        ),
        (
            {"norma": "\t"},
            "base metadata norma holds no character other than space",
            "figure_unstated",
        ),
        (
            {"norma": "\u00a0"},
            "base metadata norma holds no character other than space",
            "figure_unstated",
        ),
        ({"norma": "a\nb"}, "base metadata norma holds a line break", "figure_unstated"),
        ({"norma": "a\n"}, "base metadata norma holds a line break", "figure_unstated"),
        ({"norma": "a {{b"}, "base metadata norma holds {{", "figure_unstated"),
        ({"norma": ["a"]}, "base metadata norma holds no text and no number", "figure_unstated"),
        ({"norma": {"a": 1}}, "base metadata norma holds no text and no number", "figure_unstated"),
        ({"norma": True}, "base metadata norma holds no text and no number", "figure_unstated"),
        ({"norma": None}, "base metadata norma holds no text and no number", "figure_unstated"),
        ({}, "base holds no metadata norma", "metadata_missing"),
    ],
)
async def test_a_refused_metadata_value_refuses_a_write_and_leaves_a_stored_prose_undrawn(
    context: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
    metadata: dict[str, object],
    reason: str,
    cause: str,
) -> None:
    widget, _frame = widget_and_frame
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Refused metadata")
        await client.call_tool(
            "create_report_source",
            {
                "report_id": report_id,
                "alias": "base",
                "product_system_id": str(widget.product_system_id),
                "metadata": metadata,
            },
        )
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "create_report_block",
                {
                    "report_id": report_id,
                    "group_id": "findings",
                    "block": {
                        "kind": "narrative",
                        "id": "read",
                        "body": "La norma es {{meta:base:norma}}.",
                    },
                },
            )
        refused = json.loads(str(caught.value))
        assert reason in refused["message"]
        stored_source = widget.model_copy(update={"alias": "base", "metadata": metadata})
        document = await report_of(
            context,
            group_of(NarrativeBlock(id="stored", body="La norma es {{meta:base:norma}}.")),
            sources=[stored_source],
        )
        answer = (
            await client.call_tool("get_report", {"report_id": str(document.id)})
        ).structured_content["value"]
    block = answer["blocks"]["stored"]
    assert block["runs"] is None
    assert block["check"]["rendered"] is None
    assert block["check"]["causes"] == [cause]
    assert any(reason in missing for missing in block["check"]["missing"])
    assert "meta:base:norma" not in answer["values"]


async def test_values_hold_the_cited_text_and_no_metadata_that_is_not_cited(
    context: ServerContext, widget_and_frame: tuple[SourceRef, SourceRef]
) -> None:
    widget, _frame = widget_and_frame
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Cited values")
        await client.call_tool(
            "create_report_source",
            {
                "report_id": report_id,
                "alias": "base",
                "product_system_id": str(widget.product_system_id),
                "metadata": {"norma": "ISO 14067:2018", "other": "not cited"},
            },
        )
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "narrative",
                    "id": "read",
                    "body": "La norma es {{meta:base:norma}}.",
                },
            },
        )
        answer = (
            await client.call_tool("get_report", {"report_id": report_id})
        ).structured_content["value"]
    assert set(answer["values"]) == {"meta:base:norma"}
    assert answer["values"]["meta:base:norma"]["text"] == "ISO 14067:2018"
    assert "meta:base:other" not in answer["values"]


@pytest.mark.parametrize(
    ("language", "figures"),
    [
        ("en", ["0.0069 kg/kg", "0.870"]),
        ("es", ["0,0069 kg/kg", "0,870"]),
    ],
)
async def test_a_param_citation_prints_its_value_and_unit_in_each_language(
    context: ServerContext, language: str, figures: list[str]
) -> None:
    kept = await stored(context, parametered())
    server = registered(context, reports)
    async with Client(server) as client:
        made = await client.call_tool("create_report", {"title": "Params", "language": language})
        report_id = str(made.structured_content["value"]["id"])
        await client.call_tool(
            "create_report_source",
            {
                "report_id": report_id,
                "alias": "base",
                "product_system_id": str(kept.id),
            },
        )
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "narrative",
                    "id": "read",
                    "body": (
                        "Grade {{param:base:ore_grade|2}} and recovery {{param:base:recovery|3}}."
                    ),
                },
            },
        )
        answer = (
            await client.call_tool("get_report", {"report_id": report_id})
        ).structured_content["value"]
    block = answer["blocks"]["read"]
    assert [run["text"] for run in block["runs"] if run["kind"] == "figure"] == figures


@pytest.mark.parametrize(
    ("variant", "expected"),
    [(None, "4.0 kg"), ("set", "9.0 kg")],
)
async def test_a_formula_parameter_prints_what_it_resolves_to(
    context: ServerContext, variant: str | None, expected: str
) -> None:
    kept = await stored(context, parametered())
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Formula")
        fields: dict[str, object] = {
            "report_id": report_id,
            "alias": "base",
            "product_system_id": str(kept.id),
        }
        if variant is not None:
            fields["variant"] = variant
        await client.call_tool("create_report_source", fields)
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "narrative",
                    "id": "read",
                    "body": "Doubled {{param:base:doubled|2}}.",
                },
            },
        )
        answer = (
            await client.call_tool("get_report", {"report_id": report_id})
        ).structured_content["value"]
    block = answer["blocks"]["read"]
    assert [run["text"] for run in block["runs"] if run["kind"] == "figure"] == [expected]


@pytest.mark.parametrize(
    ("variant", "expected"),
    [("set", "4.5 kg"), ("changed", "7.0 kg")],
)
async def test_a_param_citation_reads_the_variant_s_value(
    context: ServerContext, variant: str, expected: str
) -> None:
    kept = await stored(context, parametered())
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Variant")
        await client.call_tool(
            "create_report_source",
            {
                "report_id": report_id,
                "alias": "base",
                "product_system_id": str(kept.id),
                "variant": variant,
            },
        )
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "narrative",
                    "id": "read",
                    "body": "Mass {{param:base:mass|2}}.",
                },
            },
        )
        answer = (
            await client.call_tool("get_report", {"report_id": report_id})
        ).structured_content["value"]
    block = answer["blocks"]["read"]
    assert [run["text"] for run in block["runs"] if run["kind"] == "figure"] == [expected]


async def test_a_param_citation_is_not_scaled_by_the_source_quantity(
    context: ServerContext,
) -> None:
    kept = await stored(context, parametered())
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Quantity")
        await client.call_tool(
            "create_report_source",
            {
                "report_id": report_id,
                "alias": "base",
                "product_system_id": str(kept.id),
                "quantity": 2.0,
            },
        )
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "narrative",
                    "id": "read",
                    "body": "Grade {{param:base:ore_grade|2}}.",
                },
            },
        )
        answer = (
            await client.call_tool("get_report", {"report_id": report_id})
        ).structured_content["value"]
    block = answer["blocks"]["read"]
    assert [run["text"] for run in block["runs"] if run["kind"] == "figure"] == ["0.0069 kg/kg"]


async def test_a_missing_parameter_refuses_a_write_and_leaves_stored_prose_undrawn(
    context: ServerContext,
) -> None:
    kept = await stored(context, parametered())
    source = await source_of(context, kept, "base")
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Missing parameter")
        await client.call_tool(
            "create_report_source",
            {
                "report_id": report_id,
                "alias": "base",
                "product_system_id": str(kept.id),
            },
        )
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "create_report_block",
                {
                    "report_id": report_id,
                    "group_id": "findings",
                    "block": {
                        "kind": "narrative",
                        "id": "read",
                        "body": "Grade {{param:base:nonesuch}}.",
                    },
                },
            )
        refused = json.loads(str(caught.value))
        assert f"{kept.name} holds no parameter nonesuch" in refused["message"]
        document = await report_of(
            context,
            group_of(NarrativeBlock(id="stored", body="Grade {{param:base:nonesuch}}.")),
            sources=[source],
        )
        answer = (
            await client.call_tool("get_report", {"report_id": str(document.id)})
        ).structured_content["value"]
    block = answer["blocks"]["stored"]
    assert block["runs"] is None
    assert block["check"]["rendered"] is None
    assert block["check"]["causes"] == ["figure_missing"]
    assert any(
        f"{kept.name} holds no parameter nonesuch" in missing
        for missing in block["check"]["missing"]
    )
    assert "param:base:nonesuch" not in answer["values"]


async def test_a_param_citation_from_an_unread_source_answers_source_unread(
    context: ServerContext,
) -> None:
    kept = await stored(context, parametered())
    source = SourceRef(alias="base", product_system_id=kept.id, content_hash="0" * 64)
    document = await report_of(
        context,
        group_of(NarrativeBlock(id="stored", body="Grade {{param:base:ore_grade}}.")),
        sources=[source],
    )
    server = registered(context, reports)
    async with Client(server) as client:
        answer = (
            await client.call_tool("get_report", {"report_id": str(document.id)})
        ).structured_content["value"]
    block = answer["blocks"]["stored"]
    assert block["runs"] is None
    assert block["check"]["causes"] == ["source_unread"]
    assert any("base is version_missing:" in missing for missing in block["check"]["missing"])
    assert "param:base:ore_grade" not in answer["values"]


async def test_values_hold_the_cited_parameter_and_no_other(context: ServerContext) -> None:
    kept = await stored(context, parametered())
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Cited parameter")
        await client.call_tool(
            "create_report_source",
            {
                "report_id": report_id,
                "alias": "base",
                "product_system_id": str(kept.id),
            },
        )
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "narrative",
                    "id": "read",
                    "body": "Grade {{param:base:ore_grade|2}}.",
                },
            },
        )
        answer = (
            await client.call_tool("get_report", {"report_id": report_id})
        ).structured_content["value"]
    assert set(answer["values"]) == {"param:base:ore_grade"}
    held = answer["values"]["param:base:ore_grade"]
    assert held["value"] == pytest.approx(0.0069)
    assert (held["unit"], held["method_id"], held["family"]) == ("kg/kg", None, None)


async def test_a_title_cites_a_parameter(context: ServerContext) -> None:
    kept = await stored(context, parametered())
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Parameter title")
        await client.call_tool(
            "create_report_source",
            {
                "report_id": report_id,
                "alias": "base",
                "product_system_id": str(kept.id),
            },
        )
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "source_table",
                    "id": "pinned",
                    "title": "Grade {{param:base:ore_grade|2}}",
                },
            },
        )
        answer = (
            await client.call_tool("get_report", {"report_id": report_id})
        ).structured_content["value"]
    assert answer["blocks"]["pinned"]["title"] == "Grade 0.0069 kg/kg"
    assert answer["sections"][0]["items"][0]["caption"] == "Grade 0.0069 kg/kg"


async def test_a_parameter_table_reads_a_case_s_value_under_the_case(
    context: ServerContext,
) -> None:
    kept = await stored(context, parametered())
    source = await source_of(context, kept, "base", variant="set")
    block = ParameterTableBlock(id="params", alias="base", names=["mass", "ore_grade", "doubled"])
    document = await report_of(context, group_of(block), sources=[source])
    hydrated = await hydrate_report(context, await context.reports.get_report(document.id))
    table = hydrated.blocks["params"]
    assert isinstance(table, HydratedTable)
    values = {row.label: row.cells[1] for row in table.rows}
    assert values["mass"] == pytest.approx(4.5)
    assert values["ore_grade"] == pytest.approx(0.012)
    assert values["doubled"] == pytest.approx(9.0)


async def test_a_parameter_table_names_a_missing_parameter(context: ServerContext) -> None:
    kept = await stored(context, parametered())
    source = await source_of(context, kept, "base")
    block = ParameterTableBlock(id="params", alias="base", names=["ore_grade", "nonesuch"])
    document = await report_of(context, group_of(block), sources=[source])
    hydrated = await hydrate_report(context, await context.reports.get_report(document.id))
    table = hydrated.blocks["params"]
    assert isinstance(table, HydratedTable)
    assert (table.state, table.causes) == ("partial", ["parameter_missing"])
    assert table.missing == ["nonesuch"]
    assert kept.name in (table.reason or "") and "nonesuch" in (table.reason or "")
    assert [row.label for row in table.rows] == ["ore_grade"]


async def test_a_parameter_table_row_cites_its_value_and_values_hold_shown_and_cited(
    context: ServerContext,
) -> None:
    kept = await stored(context, parametered())
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Parameter table")
        await client.call_tool(
            "create_report_source",
            {"report_id": report_id, "alias": "base", "product_system_id": str(kept.id)},
        )
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "parameter_table",
                    "id": "params",
                    "alias": "base",
                    "names": ["ore_grade", "doubled"],
                    "title": "Grade {{param:base:ore_grade}}",
                },
            },
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "narrative",
                    "id": "read",
                    "body": (
                        "Grade {{param:base:ore_grade}}, mass {{param:base:mass}}, "
                        "double {{param:base:doubled}}."
                    ),
                },
            },
        )
        answer = (
            await client.call_tool("get_report", {"report_id": report_id})
        ).structured_content["value"]
    table = answer["blocks"]["params"]
    rows = {row["label"]: row for row in table["rows"]}
    assert rows["ore_grade"]["terms"] == [None, "param:base:ore_grade", None, None, None]
    grade = rendered(0.0069, "kg/kg", 3, "en")
    mass = rendered(2.0, "kg", 3, "en")
    doubled = rendered(4.0, "kg", 3, "en")
    assert answer["blocks"]["read"]["check"]["rendered"] == (
        f"Grade {grade}, mass {mass}, double {doubled}."
    )
    assert table["title"] == f"Grade {grade}"
    assert set(answer["values"]) == {
        "param:base:ore_grade",
        "param:base:doubled",
        "param:base:mass",
    }


async def test_a_parameter_table_and_prose_evaluate_the_source_once(
    context: ServerContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    kept = await stored(context, parametered())
    calls: list[int] = []

    def counted(
        values: list[Parameter], formulas: Mapping[str, str]
    ) -> tuple[dict[str, float], dict[str, float]]:
        calls.append(1)
        return evaluate_parameters(values, formulas)

    monkeypatch.setattr(hydration, "evaluate", counted)
    source = await source_of(context, kept, "base")
    blocks = (
        ParameterTableBlock(id="params", alias="base", names=["mass"]),
        NarrativeBlock(id="read", body="Mass {{param:base:mass}}."),
    )
    document = await report_of(context, group_of(*blocks), sources=[source])
    await hydrate_report(context, await context.reports.get_report(document.id))
    assert calls == [1]


async def test_a_parameter_that_moved_with_the_pinned_hash_grades_as_a_figure(
    context: ServerContext,
) -> None:
    kept = await stored(context, parametered())
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Moved parameter")
        await client.call_tool(
            "create_report_source",
            {
                "report_id": report_id,
                "alias": "base",
                "product_system_id": str(kept.id),
            },
        )
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "narrative",
                    "id": "read",
                    "body": "Grade {{param:base:ore_grade|2}}.",
                },
            },
        )
        changed = kept.model_copy(deep=True, update={"hash": kept.hash})
        for parameter in changed.parameters:
            if parameter.name == "ore_grade":
                parameter.value = 0.0073
        await context.storage.put_product_system(changed, context.actor, "moved ore grade")
        await client.call_tool("rebase_report_sources", {"report_id": report_id, "alias": "base"})
        answer = (
            await client.call_tool("get_report", {"report_id": report_id})
        ).structured_content["value"]
        checked = (
            await client.call_tool("check_report", {"report_id": report_id})
        ).structured_content["value"]
    block = answer["blocks"]["read"]
    assert block["check"]["staleness"] == "review"
    [figure] = block["check"]["moved"]
    assert figure["key"] == "param:base:ore_grade"
    assert figure["pinned"] == pytest.approx(0.0069)
    assert figure["current"] == pytest.approx(0.0073)
    assert figure["unit"] == "kg/kg"
    [status] = checked["narratives"]
    assert (status["block_id"], status["staleness"]) == ("read", "review")


async def test_a_table_with_a_plain_title_evaluates_no_parameter(
    context: ServerContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    kept = await stored(context, parametered())
    calls: list[list[Parameter]] = []

    def counted(
        values: list[Parameter], formulas: Mapping[str, str]
    ) -> tuple[dict[str, float], dict[str, float]]:
        calls.append(values)
        return evaluate_parameters(values, formulas)

    monkeypatch.setattr(hydration, "evaluate", counted)
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Plain table")
        await client.call_tool(
            "create_report_source",
            {
                "report_id": report_id,
                "alias": "base",
                "product_system_id": str(kept.id),
            },
        )
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "source_table",
                    "id": "pinned",
                    "title": "Plain sources",
                },
            },
        )
    assert calls == []


async def test_three_refs_to_one_source_evaluate_it_once(
    context: ServerContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    kept = await stored(context, parametered())
    calls: list[int] = []

    def counted(
        values: list[Parameter], formulas: Mapping[str, str]
    ) -> tuple[dict[str, float], dict[str, float]]:
        calls.append(1)
        return evaluate_parameters(values, formulas)

    monkeypatch.setattr(hydration, "evaluate", counted)
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Once")
        await client.call_tool(
            "create_report_source",
            {
                "report_id": report_id,
                "alias": "base",
                "product_system_id": str(kept.id),
            },
        )
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "narrative",
                    "id": "read",
                    "body": (
                        "{{param:base:ore_grade|2}}, {{param:base:recovery|2}} and "
                        "{{param:base:doubled|2}}."
                    ),
                },
            },
        )
    assert calls == [1]


async def test_a_report_citing_a_score_and_metadata_evaluates_no_parameter(
    context: ServerContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    kept = await stored(context, parametered())
    source = await source_of(context, kept, "base", metadata={"norma": "ISO 14067:2018"})
    body = f"Score {{{{score:base:{GWP_ID}}}}} and standard {{{{meta:base:norma}}}}."
    document = await report_of(
        context,
        group_of(NarrativeBlock(id="read", body=body)),
        sources=[source],
    )
    calls: list[list[Parameter]] = []

    def counted(
        values: list[Parameter], formulas: Mapping[str, str]
    ) -> tuple[dict[str, float], dict[str, float]]:
        calls.append(values)
        return evaluate_parameters(values, formulas)

    monkeypatch.setattr(hydration, "evaluate", counted)
    server = registered(context, reports)
    async with Client(server) as client:
        answer = (
            await client.call_tool("get_report", {"report_id": str(document.id)})
        ).structured_content["value"]
    block = answer["blocks"]["read"]
    assert block["check"]["rendered"] is not None
    assert "ISO 14067:2018" in block["check"]["rendered"]
    assert calls == []


def family_method(family: str, category: str, unit: str = "kg CO2-Eq") -> Method:
    """One method of a family under the fixture database."""
    return Method.of(
        (FIXTURE_DB, family, category, "global warming potential (GWP100)"),
        unit,
        direction=None,
        caveat=None,
    )


def fixed_scores(
    monkeypatch: pytest.MonkeyPatch,
    context: ServerContext,
    methods: list[Method],
    values: dict[str, float],
) -> None:
    """Answer these methods from the fixture database and these scores for them."""
    original_methods = context.inventory.list_methods

    async def list_methods(database: str, impact_method: str | None = None) -> list[Method]:
        if database == FIXTURE_DB:
            return methods
        return await original_methods(database, impact_method)

    async def scores(system: object, demand: object, scored: list[Method]) -> list[Score]:
        return [
            Score(value=values[method.id], unit=method.unit, method_id=method.id)
            for method in scored
        ]

    monkeypatch.setattr(context.inventory, "list_methods", list_methods)
    monkeypatch.setattr(context.calculation, "scores", scores)


def direction_method(category: str, direction: str) -> Method:
    """One category of a direction under a family of its own in the fixture database."""
    return Method.of(
        (FIXTURE_DB, "direction family", category, "GWP100"),
        "kg CO2 eq",
        direction=direction,
        caveat=None,
    )


def directed_inventory(
    monkeypatch: pytest.MonkeyPatch,
    context: ServerContext,
    methods: list[Method],
    factor_values: dict[str, dict[str, float]],
    values: dict[str, float],
    calls: list[str],
    *,
    totals: bool = False,
) -> None:
    """Answer these methods from the fixture database, their factors and scores from these maps."""
    original_methods = context.inventory.list_methods
    original_factors = context.inventory.factors

    async def list_methods(database: str, impact_method: str | None = None) -> list[Method]:
        if database == FIXTURE_DB:
            return methods
        return await original_methods(database, impact_method)

    async def factors(
        database: str,
        method_id: str,
        query: str | None = None,
        limit: int = 20,
        cursor: str | None = None,
    ):
        if database != FIXTURE_DB:
            return await original_factors(database, method_id, query, limit, cursor)
        calls.append(method_id)
        items = [
            Factor(
                flow=ElementaryFlowRef(database=FIXTURE_BIO, id=FLOW_IDS[flow]),
                name=flow,
                compartment="air",
                sub_compartment=None,
                unit="kilogram",
                factor=value,
                published=value,
            )
            for flow, value in factor_values[method_id].items()
        ]
        return factor_page(items, query, limit, cursor)

    async def scores(system: object, demand: object, scored: list[Method]) -> list[Score]:
        return [
            Score(value=values[method.id], unit=method.unit, method_id=method.id)
            for method in scored
        ]

    monkeypatch.setattr(context.inventory, "list_methods", list_methods)
    monkeypatch.setattr(context.inventory, "factors", factors)
    monkeypatch.setattr(context.calculation, "scores", scores)
    if totals:

        async def own_parts(
            system: object, demand: object, method: Method, separate: object
        ) -> OwnParts:
            whole = system.product_system
            total = values[method.id]
            share = total / len(whole.processes)
            return OwnParts(
                total=Score(value=total, unit=method.unit, method_id=method.id),
                counted=Score(value=total, unit=method.unit, method_id=method.id),
                parts=[
                    OwnPart(
                        ref=ForegroundRef(code=process.code),
                        stage=stage_of(process),
                        name=process.name,
                        location=process.location,
                        direct=share,
                        inputs=[],
                        score=share,
                    )
                    for process in whole.processes
                ],
                separate=[],
                avoided=[],
            )

        monkeypatch.setattr(context.calculation, "own_parts", own_parts)


@pytest.mark.parametrize("order", ["input_first", "output_first"])
async def test_a_sum_of_categories_of_two_directions_is_refused_both_ways(
    context: ServerContext,
    monkeypatch: pytest.MonkeyPatch,
    order: str,
) -> None:
    removals = direction_method("biogenic removals", "input")
    emissions = direction_method("biogenic emissions", "output")
    factor_values = {
        removals.id: {"co2": -1.0, "ch4": -28.0},
        emissions.id: {"co2": 1.0, "ch4": 28.0},
    }
    directed_inventory(
        monkeypatch,
        context,
        [removals, emissions],
        factor_values,
        {removals.id: 10.0, emissions.id: 20.0},
        [],
    )
    kept = await stored(
        context, renamed(fixture_system().product_system, f"directions_{uuid.uuid4().hex[:8]}")
    )
    source = await source_of(context, kept, reported_separately=ReportedSeparately(stages=[]))
    refs = [f"score:w:{removals.id}", f"score:w:{emissions.id}"]
    if order == "output_first":
        refs.reverse()
    term = f"sum({refs[0]},{refs[1]})"
    peer = short_label(emissions)
    reason = (
        f"{term} adds score:w:{removals.id}, which states what is taken up and which {peer} "
        f"counts as negative; take the difference of the two, or cite {peer}"
    )
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Directions")
        await pinned(client, report_id, source)
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "create_report_block",
                {
                    "report_id": report_id,
                    "group_id": "findings",
                    "block": {
                        "kind": "narrative",
                        "id": "read",
                        "body": "The net is {{" + term + "}}.",
                    },
                },
            )
    refused = json.loads(str(caught.value))
    assert refused["error"] == "invalid"
    assert refused["message"] == f"{term}: {reason}"


async def test_a_sum_of_a_table_s_totals_of_two_directions_is_refused(
    context: ServerContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    removals = direction_method("biogenic removals", "input")
    emissions = direction_method("biogenic emissions", "output")
    factor_values = {
        removals.id: {"co2": -1.0, "ch4": -28.0},
        emissions.id: {"co2": 1.0, "ch4": 28.0},
    }
    directed_inventory(
        monkeypatch,
        context,
        [removals, emissions],
        factor_values,
        {removals.id: 10.0, emissions.id: 20.0},
        [],
        totals=True,
    )
    kept = await stored(context, staged_fixture(f"direction_totals_{uuid.uuid4().hex[:8]}"))
    source = await source_of(context, kept, reported_separately=ReportedSeparately(stages=[]))
    term = f"sum(total:matrix:{removals.id},total:matrix:{emissions.id})"
    peer = short_label(emissions)
    reason = (
        f"{term} adds total:matrix:{removals.id}, which states what is taken up and which "
        f"{peer} counts as negative; take the difference of the two, or cite {peer}"
    )
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Direction totals")
        await pinned(client, report_id, source)
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "stage_matrix",
                    "id": "matrix",
                    "alias": "w",
                    "method_ids": [removals.id, emissions.id],
                },
            },
        )
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "create_report_block",
                {
                    "report_id": report_id,
                    "group_id": "findings",
                    "block": {
                        "kind": "narrative",
                        "id": "read",
                        "body": "The net is {{" + term + "}}.",
                    },
                },
            )
    refused = json.loads(str(caught.value))
    assert refused["error"] == "invalid"
    assert refused["message"] == f"{term}: {reason}"


async def test_no_factors_are_read_where_no_sum_of_two_directions_is_cited(
    context: ServerContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    removals = direction_method("biogenic removals", "input")
    emissions = direction_method("biogenic emissions", "output")
    factor_values = {
        removals.id: {"co2": -1.0, "ch4": -28.0},
        emissions.id: {"co2": 1.0, "ch4": 28.0},
    }
    calls: list[str] = []
    directed_inventory(
        monkeypatch,
        context,
        [removals, emissions],
        factor_values,
        {removals.id: 10.0, emissions.id: 20.0},
        calls,
    )
    kept = await stored(
        context, renamed(fixture_system().product_system, f"nodirections_{uuid.uuid4().hex[:8]}")
    )
    source = await source_of(context, kept)
    body = f"The difference is {{{{difference(score:w:{removals.id},score:w:{emissions.id})}}}}."
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "No directions")
        await pinned(client, report_id, source)
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {"kind": "narrative", "id": "read", "body": body},
            },
        )
        answer = (
            await client.call_tool("get_report", {"report_id": report_id})
        ).structured_content["value"]
    assert answer["blocks"]["read"]["check"]["rendered"] is not None
    assert calls == []


async def test_a_sum_of_categories_of_one_direction_is_answered_without_reading_factors(
    context: ServerContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    input_one = direction_method("input one", "input")
    input_two = direction_method("input two", "input")
    output_one = direction_method("output one", "output")
    output_two = direction_method("output two", "output")
    methods = [input_one, input_two, output_one, output_two]
    factor_values = {method.id: {"co2": 1.0} for method in methods}
    values = {input_one.id: 2.0, input_two.id: 3.0, output_one.id: 4.0, output_two.id: 5.0}
    for pair, expected in (
        ((input_one, input_two), 5.0),
        ((output_one, output_two), 9.0),
    ):
        calls: list[str] = []
        directed_inventory(monkeypatch, context, methods, factor_values, values, calls)
        kept = await stored(
            context,
            renamed(fixture_system().product_system, f"onedirection_{uuid.uuid4().hex[:8]}"),
        )
        source = await source_of(context, kept)
        term = f"sum(score:w:{pair[0].id},score:w:{pair[1].id})"
        server = registered(context, reports)
        async with Client(server) as client:
            report_id = await created(client, "One direction")
            await pinned(client, report_id, source)
            await client.call_tool(
                "create_report_group",
                {"report_id": report_id, "group_id": "findings", "title": "Findings"},
            )
            await client.call_tool(
                "create_report_block",
                {
                    "report_id": report_id,
                    "group_id": "findings",
                    "block": {
                        "kind": "narrative",
                        "id": "read",
                        "body": "The sum is {{" + term + "}}.",
                    },
                },
            )
            answer = (
                await client.call_tool("get_report", {"report_id": report_id})
            ).structured_content["value"]
        block = answer["blocks"]["read"]
        assert block["check"]["rendered"] is not None
        assert block["check"]["terms"][term]["value"] == pytest.approx(expected)
        assert calls == []


async def test_a_sum_of_three_categories_of_one_family_equals_the_sum_of_its_cells(
    context: ServerContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    methods = [
        family_method("IPCC 2021", "climate change: fossil"),
        family_method("IPCC 2021", "climate change: biogenic"),
        family_method("IPCC 2021", "climate change: land use"),
    ]
    values = {method.id: (1.25, 2.5, 3.75)[index] for index, method in enumerate(methods)}
    fixed_scores(monkeypatch, context, methods, values)
    system = renamed(fixture_system().product_system, f"summed_{uuid.uuid4().hex[:8]}")
    kept = await stored(context, system)
    source = await source_of(context, kept, "w")
    term = f"sum(score:w:{methods[0].id},score:w:{methods[1].id},score:w:{methods[2].id})"
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Summed categories")
        await pinned(client, report_id, source, "w")
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "comparison_matrix",
                    "id": "scores",
                    "aliases": ["w"],
                    "method_ids": [method.id for method in methods],
                },
            },
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "narrative",
                    "id": "read",
                    "body": "The total is {{" + term + "}}.",
                },
            },
        )
        answer = (
            await client.call_tool("get_report", {"report_id": report_id})
        ).structured_content["value"]
    cells = answer["blocks"]["scores"]["rows"][0]["cells"]
    summed = answer["blocks"]["read"]["check"]["terms"][term]["value"]
    assert summed == pytest.approx(sum(cells), abs=1e-9)
    assert summed == pytest.approx(7.5, abs=1e-9)


def panel_system(unit: str, density: float) -> ProductSystem:
    """A panel of one cubic metre with a density parameter and a case that thickens it."""
    identifier = uuid.uuid5(uuid.NAMESPACE_DNS, f"panel_{uuid.uuid4().hex}")
    return ProductSystem(
        id=identifier,
        name="panel",
        database=FIXTURE_DATABASE,
        processes=[
            Process(
                id=uuid.uuid5(identifier, "process"),
                code="panel",
                name="panel",
                unit=unit,
                location="GLO",
                reference_product="panel",
                exchanges=[
                    Exchange(
                        id=uuid.uuid5(identifier, "production"),
                        type="production",
                        name="panel",
                        amount=1.0,
                        unit=unit,
                    )
                ],
            )
        ],
        parameters=[Parameter(name="density", value=density, unit="kg/m3")],
        cases=[Case(name="dense", description="dense", values={"density": 2 * density})],
        reference_process="panel",
    )


async def test_a_sum_of_two_families_from_two_databases_is_refused_naming_both(
    context: ServerContext,
) -> None:
    fixture = renamed(fixture_system().product_system, f"family_{uuid.uuid4().hex[:8]}")
    kept_fixture = await stored(context, fixture)
    looped = ProductSystem(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, f"looped_{uuid.uuid4().hex}"),
        name="looped thing",
        database=LOOP_DATABASE,
        processes=[
            Process(
                id=uuid.uuid5(uuid.NAMESPACE_DNS, f"looped_process_{uuid.uuid4().hex}"),
                code="thing",
                name="thing",
                unit="unit",
                location="GLO",
                reference_product="thing",
                exchanges=[
                    Exchange(
                        id=uuid.uuid5(uuid.NAMESPACE_DNS, f"looped_ex_{uuid.uuid4().hex}"),
                        type="production",
                        name="thing",
                        amount=1.0,
                        unit="unit",
                    )
                ],
            )
        ],
        reference_process="thing",
    )
    kept_loop = await stored(context, looped)
    widget = await source_of(context, kept_fixture, "w")
    other = await source_of(context, kept_loop, "loop")
    loop_id = method_id(" > ".join(LOOP_GWP))
    term = f"sum(score:w:{GWP_ID},score:loop:{loop_id})"
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Two families")
        await pinned(client, report_id, widget, "w")
        await pinned(client, report_id, other, "loop")
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "create_report_block",
                {
                    "report_id": report_id,
                    "group_id": "findings",
                    "block": {
                        "kind": "narrative",
                        "id": "read",
                        "body": "The total is {{" + term + "}}.",
                    },
                },
            )
    refused = json.loads(str(caught.value))
    assert refused["error"] == "invalid"
    assert refused["message"] == (
        f"{term}: {term} joins operands of two families: fixture, gwp and looped, gwp"
    )


async def test_a_headline_a_contribution_and_a_difference_agree_with_one_stage_reported_separately(
    context: ServerContext,
) -> None:
    system = await stored(context, staged_fixture("staged_apart_agreement"))
    source = await source_of(
        context, system, reported_separately=ReportedSeparately(stages=["materials"])
    )
    blocks = (
        ContributionBlock(id="parts", alias="w", method_id=GWP_ID, by="stage"),
        headline(),
        AttributionBlock(
            id="why",
            base_alias="w",
            other_alias="w",
            method_id=GWP_ID,
            by="stage",
        ),
    )
    document = await report_of(context, group_of(*blocks), sources=[source])
    hydrated = await hydrate_report(context, await context.reports.get_report(document.id))
    parts = hydrated.blocks["parts"]
    result = hydrated.blocks["result"]
    why = hydrated.blocks["why"]
    assert isinstance(parts, HydratedTable)
    assert isinstance(result, HydratedHeadline)
    assert isinstance(why, HydratedTable)
    assert result.value is not None and parts.total is not None
    assert result.separate.startswith("Reported separately: materials (")
    assert abs(result.value - parts.total) <= 1e-12
    assert why.rows
    base_side = float(why.rows[0].cells[2]) - float(why.rows[0].cells[0])
    other_side = float(why.rows[-1].cells[2])
    assert abs(base_side - parts.total) <= 1e-12
    assert abs(other_side - parts.total) <= 1e-12


async def test_a_headline_naming_no_stage_reported_separately_reads_the_split_once(
    context: ServerContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    system = await stored(context, staged_fixture("staged_headline_no_split"))
    source = await source_of(context, system, reported_separately=ReportedSeparately(stages=[]))
    calls: list[int] = []
    split = context.calculation.own_parts

    async def counted(*args: object, **fields: object) -> object:
        calls.append(1)
        return await split(*args, **fields)

    monkeypatch.setattr(context.calculation, "own_parts", counted)
    document = await report_of(context, group_of(headline()), sources=[source])
    hydrated = await hydrate_report(context, await context.reports.get_report(document.id))
    result = hydrated.blocks["result"]
    assert isinstance(result, HydratedHeadline)
    assert result.state == "ok"
    assert calls == [1]


async def test_a_headline_with_a_stage_reported_separately_shares_the_split_computed_once(
    context: ServerContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    system = await stored(context, staged_fixture("staged_headline_shares_split"))
    source = await source_of(
        context, system, reported_separately=ReportedSeparately(stages=["materials"])
    )
    calls: list[int] = []
    split = context.calculation.own_parts

    async def counted(*args: object, **fields: object) -> object:
        calls.append(1)
        return await split(*args, **fields)

    monkeypatch.setattr(context.calculation, "own_parts", counted)
    document = await report_of(
        context,
        group_of(
            ContributionBlock(id="parts", alias="w", method_id=GWP_ID, by="stage"),
            headline(),
        ),
        sources=[source],
    )
    hydrated = await hydrate_report(context, await context.reports.get_report(document.id))
    result = hydrated.blocks["result"]
    assert isinstance(result, HydratedHeadline)
    assert result.state == "ok"
    assert calls == [1]


async def test_a_model_graph_with_a_stage_reported_separately_agrees_with_the_headline(
    context: ServerContext,
) -> None:
    system = await stored(context, staged_fixture("staged_graph_apart"))
    source = await source_of(
        context, system, reported_separately=ReportedSeparately(stages=["materials"])
    )
    document = await report_of(
        context,
        group_of(model_graph(), headline()),
        sources=[source],
    )
    hydrated = await hydrate_report(context, await context.reports.get_report(document.id))
    graph = hydrated.blocks["model"]
    result = hydrated.blocks["result"]
    assert isinstance(graph, HydratedGraph)
    assert isinstance(result, HydratedHeadline)
    assert (graph.state, graph.causes) == ("ok", [])
    assert graph.graph is not None and result.value is not None
    assert abs(graph.graph.total - result.value) <= 1e-12
    nodes = {node.key: node for node in graph.graph.nodes}
    assert nodes["materials"].separate is True
    assert nodes["materials"].share is None
    assert nodes["materials"].label == "materials (reported separately)"
    assert nodes["assembly"].separate is False and nodes["assembly"].share is not None
    assert "Reported separately: materials (" in graph.note
    assert str(graph.graph.unit) in graph.note


async def test_a_stage_matrix_answers_each_cell_as_the_contribution_by_stage(
    context: ServerContext,
) -> None:
    system = await stored(context, staged_fixture("staged_matrix"))
    source = await source_of(
        context, system, reported_separately=ReportedSeparately(stages=["materials"])
    )
    blocks = (
        StageMatrixBlock(id="matrix", alias="w", method_ids=[GWP_ID, WATER_ID]),
        ContributionBlock(id="gwp_parts", alias="w", method_id=GWP_ID, by="stage"),
        ContributionBlock(id="water_parts", alias="w", method_id=WATER_ID, by="stage"),
    )
    document = await report_of(context, group_of(*blocks), sources=[source])
    hydrated = await hydrate_report(context, await context.reports.get_report(document.id))
    matrix = hydrated.blocks["matrix"]
    gwp = hydrated.blocks["gwp_parts"]
    water = hydrated.blocks["water_parts"]
    assert isinstance(matrix, HydratedTable)
    assert isinstance(gwp, HydratedTable) and isinstance(water, HydratedTable)
    assert [column.key for column in matrix.columns] == [
        "unit",
        "assembly",
        "total",
        "materials",
    ]
    assert matrix.columns[-1].label == "materials (reported separately)"
    by_method = {row.key: row for row in matrix.rows}
    for scored_method, contribution in ((GWP_ID, gwp), (WATER_ID, water)):
        row = by_method[scored_method]
        parts = {one.key: one for one in contribution.rows}
        assert row.unit is not None
        for index, stage in ((1, "assembly"), (3, "materials")):
            assert abs(row.cells[index] - parts[stage].cells[0]) <= 1e-9
        assert abs(row.cells[2] - contribution.total) <= 1e-9
        assert abs(row.cells[2] - row.cells[1]) <= 1e-9


async def test_a_cell_and_a_total_of_a_stage_matrix_are_cited_in_prose_and_title(
    context: ServerContext,
) -> None:
    system = await stored(context, staged_fixture("staged_matrix_cited"))
    source = await source_of(context, system, reported_separately=ReportedSeparately(stages=[]))
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Matrix")
        await pinned(client, report_id, source)
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "stage_matrix",
                    "id": "matrix",
                    "alias": "w",
                    "method_ids": [GWP_ID],
                    "title": f"Total {{{{total:matrix:{GWP_ID}}}}}",
                },
            },
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "narrative",
                    "id": "read",
                    "body": (
                        f"Assembly {{{{part:matrix:{GWP_ID}:assembly}}}}, "
                        f"total {{{{total:matrix:{GWP_ID}}}}}."
                    ),
                },
            },
        )
        read = await client.call_tool("get_report", {"report_id": report_id})
    value = read.structured_content["value"]
    part = value["values"][f"part:matrix:{GWP_ID}:assembly"]
    total = value["values"][f"total:matrix:{GWP_ID}"]
    assert part["unit"] == total["unit"] == value["blocks"]["matrix"]["rows"][0]["unit"]
    assert part["unit"] == "kg CO2-Eq"
    assert value["blocks"]["matrix"]["title"] == (
        f"Total {rendered(total['value'], total['unit'], 3, 'en')}"
    )
    assert value["blocks"]["read"]["check"]["rendered"] == (
        f"Assembly {rendered(part['value'], part['unit'], 3, 'en')}, "
        f"total {rendered(total['value'], total['unit'], 3, 'en')}."
    )


async def test_a_stage_matrix_and_a_contribution_of_one_method_compute_the_split_once(
    context: ServerContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    system = await stored(context, staged_fixture("staged_matrix_once"))
    source = await source_of(context, system)
    calls: list[int] = []
    split = context.calculation.own_parts

    async def counted(*args: object, **fields: object) -> object:
        calls.append(1)
        return await split(*args, **fields)

    monkeypatch.setattr(context.calculation, "own_parts", counted)
    document = await report_of(
        context,
        group_of(
            StageMatrixBlock(id="matrix", alias="w", method_ids=[GWP_ID]),
            ContributionBlock(id="parts", alias="w", method_id=GWP_ID, by="stage"),
        ),
        sources=[source],
    )
    hydrated = await hydrate_report(context, await context.reports.get_report(document.id))
    assert isinstance(hydrated.blocks["matrix"], HydratedTable)
    assert calls == [1]


async def test_a_cell_of_a_stage_not_declared_is_refused_naming_no_value(
    context: ServerContext,
) -> None:
    system = await stored(context, staged_fixture("staged_matrix_undeclared"))
    source = await source_of(context, system, reported_separately=ReportedSeparately(stages=[]))
    server = registered(context, reports)
    reference = f"part:matrix:{GWP_ID}:materials"
    async with Client(server) as client:
        report_id = await created(client, "Matrix")
        await pinned(client, report_id, source)
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        await client.call_tool(
            "create_report_block",
            {
                "report_id": report_id,
                "group_id": "findings",
                "block": {
                    "kind": "stage_matrix",
                    "id": "matrix",
                    "alias": "w",
                    "method_ids": [GWP_ID],
                    "stages": ["assembly"],
                },
            },
        )
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "create_report_block",
                {
                    "report_id": report_id,
                    "group_id": "findings",
                    "block": {
                        "kind": "narrative",
                        "id": "read",
                        "body": f"Materials {{{{ {reference} }}}}.".replace(" ", ""),
                    },
                },
            )
    refused = json.loads(str(caught.value))
    assert refused["error"] == "invalid"
    assert refused["message"] == f"{reference}: the report holds no value for {reference}"


async def test_three_matrix_totals_of_one_family_sum_and_per_over_a_total_is_refused(
    context: ServerContext,
) -> None:
    system = await stored(context, staged_fixture("staged_matrix_sum"))
    source = await source_of(context, system)
    blocks = (
        StageMatrixBlock(id="m1", alias="w", method_ids=[GWP_ID]),
        StageMatrixBlock(id="m2", alias="w", method_ids=[GWP_ID]),
        StageMatrixBlock(id="m3", alias="w", method_ids=[GWP_ID]),
    )
    document = await report_of(
        context,
        group_of(
            *blocks,
            NarrativeBlock(
                id="read",
                body=f"{{{{sum(total:m1:{GWP_ID},total:m2:{GWP_ID},total:m3:{GWP_ID})}}}}",
            ),
        ),
        sources=[source],
    )
    hydrated = await hydrate_report(context, await context.reports.get_report(document.id))
    prose = hydrated.blocks["read"]
    assert isinstance(prose, HydratedNarrative)
    assert prose.check.missing == [] and prose.check.rendered is not None
    total = hydrated.blocks["m1"]
    assert isinstance(total, HydratedTable)
    assert total.rows[0].cells[-1] is not None
    assert prose.check.rendered.startswith("3.00") or "kg CO2-Eq" in prose.check.rendered
    with pytest.raises(Invalid) as refused:
        from ecosemantic.compute.narrative import parse_term

        parse_term(f"per(total:m1:{GWP_ID},param:w:density)")
    assert str(refused.value).startswith("per(total:m1:")
    assert "names no operator; it takes one of sum, difference, percent, change, factor" in str(
        refused.value
    )


async def test_a_source_counts_all_but_the_stages_reported_separately_in_every_calculation(
    context: ServerContext,
) -> None:
    system = await stored(context, staged_fixture("apart_base"))
    source = await source_of(
        context, system, reported_separately=ReportedSeparately(stages=["materials"])
    )
    document = await report_of(
        context,
        group_of(
            ComparisonBlock(id="scores", aliases=["w"], method_ids=[GWP_ID]),
            NarrativeBlock(id="read", body=f"Score {{{{score:w:{GWP_ID}}}}}."),
            ContributionBlock(id="processes", alias="w", method_id=GWP_ID, by="process"),
            ContributionBlock(id="flows", alias="w", method_id=GWP_ID, by="flow"),
            ContributionBlock(id="paths", alias="w", method_id=GWP_ID, by="path"),
            ContributionBlock(id="stages", alias="w", method_id=GWP_ID, by="stage"),
        ),
        sources=[source],
    )
    answer = await answered(context, document)
    stages = answer["blocks"]["stages"]["rows"]
    expected = sum(row["cells"][0] for row in stages if row["key"] != row_key("materials"))
    assert expected == pytest.approx(4.158 - 1.668, abs=1e-9)
    assert answer["values"][f"score:w:{GWP_ID}"]["value"] == pytest.approx(expected, abs=1e-9)
    assert answer["blocks"]["scores"]["rows"][0]["cells"][0] == pytest.approx(expected, abs=1e-9)
    for block_id in ("processes", "flows", "paths"):
        assert answer["blocks"][block_id]["total"] == pytest.approx(expected, abs=1e-9)
    held = answer["sources"][0]
    assert (held["stages_out"], held["counted"], held["decided"]) == (
        ["materials"],
        ["assembly"],
        True,
    )


async def test_a_source_read_under_a_case_still_counts_all_but_the_stages_reported_separately(
    context: ServerContext,
) -> None:
    system = staged_fixture("apart_case")
    widget = system.process("widget")
    widget.exchanges[1].formula = "steel_mass"
    system.parameters = [Parameter(name="steel_mass", value=0.5)]
    system.cases = [Case(name="small", description="small", values={"steel_mass": 0.25})]
    kept = await stored(context, system)
    source = await source_of(
        context, kept, reported_separately=ReportedSeparately(stages=["materials"]), variant="small"
    )
    document = await report_of(
        context,
        group_of(
            ComparisonBlock(id="scores", aliases=["w"], method_ids=[GWP_ID]),
            NarrativeBlock(id="read", body=f"Score {{{{score:w:{GWP_ID}}}}}."),
            ContributionBlock(id="processes", alias="w", method_id=GWP_ID, by="process"),
            ContributionBlock(id="flows", alias="w", method_id=GWP_ID, by="flow"),
            ContributionBlock(id="paths", alias="w", method_id=GWP_ID, by="path"),
            ContributionBlock(id="stages", alias="w", method_id=GWP_ID, by="stage"),
        ),
        sources=[source],
    )
    answer = await answered(context, document)
    stages = answer["blocks"]["stages"]["rows"]
    expected = sum(row["cells"][0] for row in stages if row["key"] != row_key("materials"))
    assert answer["values"][f"score:w:{GWP_ID}"]["value"] == pytest.approx(expected, abs=1e-9)
    assert answer["blocks"]["scores"]["rows"][0]["cells"][0] == pytest.approx(expected, abs=1e-9)
    for block_id in ("processes", "flows", "paths"):
        assert answer["blocks"][block_id]["total"] == pytest.approx(expected, abs=1e-9)


async def test_a_source_naming_a_stage_the_version_holds_not_is_stage_missing(
    context: ServerContext,
) -> None:
    system = await stored(context, staged_fixture("apart_unknown"))
    source = await source_of(
        context, system, reported_separately=ReportedSeparately(stages=["mining"])
    )
    document = await report_of(
        context,
        group_of(
            SourceTableBlock(id="pinned"),
            ContributionBlock(id="parts", alias="w", method_id=GWP_ID, by="process"),
        ),
        sources=[source],
    )
    answer = await answered(context, document)
    held = answer["sources"][0]
    assert held["state"] == "stage_missing"
    assert "mining" in held["reason"]
    assert all(stage in held["reason"] for stage in STAGED.values())
    assert (held["stages_out"], held["counted"], held["decided"]) == (["mining"], [], True)
    assert (answer["blocks"]["parts"]["state"], answer["blocks"]["parts"]["causes"]) == (
        "unavailable",
        ["source_unread"],
    )
    assert answer["blocks"]["parts"]["total"] is None
    pinned = answer["blocks"]["pinned"]
    assert "stage_missing" in pinned["rows"][0]["cells"]


async def test_a_spanish_source_naming_a_missing_stage_answers_its_reason_in_spanish(
    context: ServerContext,
) -> None:
    system = await stored(context, staged_fixture("apart_unknown_es"))
    source = await source_of(
        context, system, reported_separately=ReportedSeparately(stages=["mining"])
    )
    document = ReportDocument(
        id=uuid.uuid4(),
        title="Estudio",
        language="es",
        sources=[source],
        groups=[
            group_of(
                SourceTableBlock(id="pinned"),
                ContributionBlock(id="parts", alias="w", method_id=GWP_ID, by="process"),
            )
        ],
    )
    await context.reports.put_report(document, context.actor, "created", base=None)
    answer = await answered(context, document)
    held = answer["sources"][0]
    assert held["state"] == "stage_missing"
    assert held["reason"].startswith(f"{system.name} no tiene la etapa 'mining'; tiene ")
    assert all(stage in held["reason"] for stage in STAGED.values())
    assert " holds no stage " not in held["reason"]
    assert held["reason"] in answer["blocks"]["parts"]["reason"]


async def test_a_source_putting_every_stated_stage_reported_separately_counts_nothing(
    context: ServerContext,
) -> None:
    system = await stored(context, staged_fixture("apart_all"))
    source = await source_of(
        context, system, reported_separately=ReportedSeparately(stages=["assembly", "materials"])
    )
    document = await report_of(
        context,
        group_of(
            SourceTableBlock(id="pinned"),
            ContributionBlock(id="parts", alias="w", method_id=GWP_ID, by="process"),
        ),
        sources=[source],
    )
    answer = await answered(context, document)
    held = answer["sources"][0]
    assert held["state"] == "nothing_counted"
    assert held["reason"] is not None
    assert (held["stages_out"], held["counted"], held["decided"]) == (
        ["assembly", "materials"],
        [],
        True,
    )
    assert (answer["blocks"]["parts"]["state"], answer["blocks"]["parts"]["causes"]) == (
        "unavailable",
        ["source_unread"],
    )
    assert answer["blocks"]["parts"]["total"] is None
    pinned = answer["blocks"]["pinned"]
    assert "nothing_counted" in pinned["rows"][0]["cells"]


async def test_every_contribution_view_over_a_source_with_stages_reported_separately_rows_them(
    context: ServerContext,
) -> None:
    system = await stored(context, staged_fixture("apart_views"))
    source = await source_of(
        context, system, reported_separately=ReportedSeparately(stages=["materials"])
    )
    document = await report_of(
        context,
        group_of(
            ContributionBlock(id="processes", alias="w", method_id=GWP_ID, by="process"),
            ContributionBlock(id="flows", alias="w", method_id=GWP_ID, by="flow"),
            ContributionBlock(id="paths", alias="w", method_id=GWP_ID, by="path"),
            ContributionBlock(
                id="inputs", alias="w", method_id=GWP_ID, by="process", stage="materials"
            ),
        ),
        sources=[source],
    )
    answer = await answered(context, document)
    for block_id in ("processes", "flows", "paths"):
        held = answer["blocks"][block_id]
        assert held["separate"] == ["materials"]
        assert held["rows"][-1]["label"] == "materials (reported separately)"
        assert held["rows"][-1]["cells"][1] is None
        assert not any("Reported separately" in note for note in held["notes"])
    inputs = answer["blocks"]["inputs"]
    assert inputs["state"] == "ok"
    caption = next(
        item["caption"] for item in answer["sections"][0]["items"] if item["id"] == "inputs"
    )
    assert caption.endswith("what materials takes in (reported separately)")
    assert all(row["cells"][0] is not None for row in inputs["rows"])


async def test_a_cited_score_of_a_source_with_stages_reported_separately_names_them(
    context: ServerContext,
) -> None:
    system = await stored(context, staged_fixture("apart_score_label"))
    source = await source_of(
        context, system, reported_separately=ReportedSeparately(stages=["materials"])
    )
    document = await report_of(
        context,
        group_of(NarrativeBlock(id="read", body=f"Score {{{{score:w:{GWP_ID}}}}}.")),
        sources=[source],
    )
    answer = await answered(context, document)
    [figure] = answer["figures"]
    assert figure["label"].endswith(", with materials reported separately")


async def test_pinning_a_staged_system_without_separate_is_refused_naming_its_stages(
    context: ServerContext,
) -> None:
    system = await stored(context, staged_fixture("staged_pin_refused"))
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Pin refused")
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "create_report_source",
                {
                    "report_id": report_id,
                    "alias": "w",
                    "product_system_id": str(system.id),
                },
            )
    refused = json.loads(str(caught.value))
    assert refused["error"] == "invalid"
    assert refused["message"] == (
        "the model of staged_pin_refused states the stages materials, assembly. "
        "Say which of them are reported separately, as "
        'reported_separately={"stages": ["<stage>"]}, or reported_separately={"stages": []} '
        "where every one counts."
    )


async def test_source_holding_reads_the_version_and_its_links_and_answers_none_when_unread(
    context: ServerContext,
) -> None:
    system = await stored(context, avoided_fixture("holding_reads"))
    shown = await reports.source_holding(context, system.id, state_of(system))
    assert shown is not None
    assert shown.avoided == [
        "heat from natural gas",
        "electricity at medium voltage",
        "steam from biomass",
    ]
    assert set(shown.stages) == {"A1-A3", "A4", "C1", "C2", "C3", "C4", "D"}
    assert shown.only_avoided == ["D"]
    assert await reports.source_holding(context, system.id, "0" * 64) is None
    inner = await stored(context, avoided_fixture("holding_unheld"))
    taker = await stored(context, linked_taker(inner, "holding_unheld_taker", "materials"))
    await context.storage.delete_product_system(inner.id, context.actor)
    assert await reports.source_holding(context, taker.id, state_of(taker)) is None


async def test_a_source_tool_sets_and_changes_separate_and_refuses_an_unknown_or_empty_stage(
    context: ServerContext,
) -> None:
    system = await stored(context, staged_fixture("staged_tool_apart"))
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Apart source")
        made = await client.call_tool(
            "create_report_source",
            {
                "report_id": report_id,
                "alias": "w",
                "product_system_id": str(system.id),
                "reported_separately": {"stages": ["materials"]},
            },
        )
        source = made.structured_content["value"]["sources"][0]
        assert source["reported_separately"]["stages"] == ["materials"]
        labelled = await client.call_tool(
            "update_report_source",
            {"report_id": report_id, "alias": "w", "label": "Without materials"},
        )
        assert labelled.structured_content["value"]["sources"][0]["reported_separately"][
            "stages"
        ] == ["materials"]
        cleared = await client.call_tool(
            "update_report_source",
            {"report_id": report_id, "alias": "w", "reported_separately": {"stages": []}},
        )
        assert (
            cleared.structured_content["value"]["sources"][0]["reported_separately"]["stages"] == []
        )
        with pytest.raises(ToolError) as unknown:
            await client.call_tool(
                "update_report_source",
                {
                    "report_id": report_id,
                    "alias": "w",
                    "reported_separately": {"stages": ["mining"]},
                },
            )
        assert json.loads(str(unknown.value))["message"] == (
            "staged_tool_apart holds no stage 'mining'; it holds materials, assembly"
        )
        with pytest.raises(ToolError) as everything:
            await client.call_tool(
                "update_report_source",
                {
                    "report_id": report_id,
                    "alias": "w",
                    "reported_separately": {"stages": ["materials", "assembly"]},
                },
            )
        assert json.loads(str(everything.value))["message"] == (
            "staged_tool_apart reports every process's stage separately; nothing is counted"
        )


async def test_an_unstaged_system_pins_with_no_separate_decided(
    context: ServerContext,
) -> None:
    system = await stored(context, renamed(fixture_system().product_system, "unstaged_pin"))
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Unstaged")
        made = await client.call_tool(
            "create_report_source",
            {
                "report_id": report_id,
                "alias": "w",
                "product_system_id": str(system.id),
            },
        )
    assert made.structured_content["value"]["sources"][0]["reported_separately"] is None


async def test_a_comparison_and_a_rollup_note_what_each_source_leaves_out(
    context: ServerContext,
) -> None:
    system = await stored(context, staged_fixture("staged_source_notes"))
    every = await source_of(
        context,
        system,
        alias="all",
        label="All stages",
        reported_separately=ReportedSeparately(stages=[]),
    )
    fewer = await source_of(
        context,
        system,
        alias="fewer",
        label="Fewer stages",
        reported_separately=ReportedSeparately(stages=["materials"]),
    )
    document = await report_of(
        context,
        group_of(
            ComparisonBlock(id="compare", aliases=["all", "fewer"], method_ids=[GWP_ID]),
            RollupBlock(id="roll", aliases=["all", "fewer"], method_id=GWP_ID, by="source"),
        ),
        sources=[every, fewer],
    )
    answer = await answered(context, document)
    expected = [
        said("counts_every_stage", "en", source="All stages"),
        said("separate_note_source", "en", source="Fewer stages", stages="materials"),
    ]
    assert answer["blocks"]["compare"]["notes"] == expected
    assert answer["blocks"]["roll"]["notes"][-2:] == expected


async def test_an_attribution_and_operator_refuse_counting_beside_reported_stage(
    context: ServerContext,
) -> None:
    system = await stored(context, staged_fixture("staged_mixed_boundaries"))
    every = await source_of(
        context,
        system,
        alias="all",
        label="All stages",
        reported_separately=ReportedSeparately(stages=[]),
    )
    fewer = await source_of(
        context,
        system,
        alias="fewer",
        label="Fewer stages",
        reported_separately=ReportedSeparately(stages=["materials"]),
    )
    document = await report_of(
        context,
        group_of(
            AttributionBlock(
                id="why",
                base_alias="all",
                other_alias="fewer",
                method_id=GWP_ID,
                by="stage",
            ),
            ContributionBlock(id="all_parts", alias="all", method_id=GWP_ID, by="stage"),
            ContributionBlock(id="fewer_parts", alias="fewer", method_id=GWP_ID, by="stage"),
            NarrativeBlock(
                id="read",
                body=(
                    f"{{{{sum(score:all:{GWP_ID},score:fewer:{GWP_ID})}}}} "
                    "{{sum(total:all_parts,total:fewer_parts)}} "
                    "{{sum(part:all_parts:assembly,part:fewer_parts:assembly)}}"
                ),
            ),
        ),
        sources=[every, fewer],
    )
    answer = await answered(context, document)
    why = answer["blocks"]["why"]
    assert (why["state"], why["causes"]) == ("unavailable", ["sources_differ"])
    assert why["reason"] == said(
        "attribution_differs_separate",
        "en",
        base="none",
        other="materials",
    )
    read = answer["blocks"]["read"]
    assert read["check"]["causes"] == ["figure_unstated"]
    assert len(read["check"]["missing"]) == 3
    assert all(
        "joins two sources that count differently" in line for line in read["check"]["missing"]
    )
    assert all("counts every stage" in line for line in read["check"]["missing"])
    assert all(
        "fewer" in line and "leaves out materials" in line for line in read["check"]["missing"]
    )


async def test_two_sources_each_counting_what_the_other_leaves_out_differ_through_the_tools(
    context: ServerContext,
) -> None:
    system = await stored(context, staged_fixture("staged_two_apart"))
    first = await source_of(
        context,
        system,
        alias="one",
        label="One",
        reported_separately=ReportedSeparately(stages=["materials"]),
    )
    second = await source_of(
        context,
        system,
        alias="two",
        label="Two",
        reported_separately=ReportedSeparately(stages=["assembly"]),
    )
    term = f"difference(score:one:{GWP_ID},score:two:{GWP_ID})"
    document = await report_of(
        context,
        group_of(
            AttributionBlock(
                id="why",
                base_alias="one",
                other_alias="two",
                method_id=GWP_ID,
                by="stage",
            ),
            RollupBlock(id="roll", aliases=["one", "two"], method_id=GWP_ID, by="source"),
            NarrativeBlock(id="read", body=f"{{{{{term}}}}}"),
        ),
        sources=[first, second],
    )
    answer = await answered(context, document)
    why = answer["blocks"]["why"]
    assert (why["state"], why["causes"]) == ("unavailable", ["sources_differ"])
    assert why["reason"] == said(
        "attribution_differs_separate",
        "en",
        base="materials",
        other="assembly",
    )
    read = answer["blocks"]["read"]["check"]
    assert read["causes"] == ["figure_unstated"]
    assert read["missing"] == [
        f"{term}: {term} joins two sources that count differently: "
        "one leaves out materials, two leaves out assembly"
    ]
    roll = answer["blocks"]["roll"]
    assert roll["separate"] == []
    notes = " ".join(roll["notes"])
    assert "Reported separately for One: materials." in notes
    assert "Reported separately for Two: assembly." in notes


async def test_a_cited_figure_carries_what_its_source_leaves_out(
    context: ServerContext,
) -> None:
    system = await stored(context, staged_fixture("staged_cited_boundaries"))
    v = await source_of(
        context,
        system,
        alias="v",
        label="V",
        reported_separately=ReportedSeparately(stages=["materials"]),
    )
    todo = await source_of(
        context,
        system,
        alias="todo",
        label="Todo",
        reported_separately=ReportedSeparately(stages=[]),
    )
    first = f"percent(total:a13,score:v:{GWP_ID})"
    second = f"percent(total:few:{GWP_ID},score:v:{GWP_ID})"
    third = "difference(part:rs:v,part:rs:todo)"
    document = await report_of(
        context,
        group_of(
            ComparisonBlock(id="scores", aliases=["v", "todo"], method_ids=[GWP_ID]),
            ContributionBlock(
                id="a13", alias="v", method_id=GWP_ID, by="process", stage="assembly"
            ),
            StageMatrixBlock(id="few", alias="v", method_ids=[GWP_ID], stages=["assembly"]),
            RollupBlock(id="rs", aliases=["v", "todo"], method_id=GWP_ID, by="source"),
            NarrativeBlock(id="taken", body=f"{{{{{first}}}}} {{{{{second}}}}}"),
            NarrativeBlock(id="refused", body=f"{{{{{third}}}}}"),
        ),
        sources=[v, todo],
    )
    answer = await answered(context, document)
    taken = answer["blocks"]["taken"]["check"]
    assert taken["causes"] == []
    assert taken["terms"][first]["value"] == pytest.approx(100.0, abs=1e-9)
    assert taken["terms"][second]["value"] == pytest.approx(100.0, abs=1e-9)
    refused = answer["blocks"]["refused"]["check"]
    assert refused["causes"] == ["figure_unstated"]
    assert refused["missing"] == [
        f"{third}: {third} joins two sources that count differently: "
        "v leaves out materials, todo counts every stage"
    ]


async def test_a_stage_joins_its_own_source_total_through_the_tools(
    context: ServerContext,
) -> None:
    system = await stored(context, staged_fixture("own_total"))
    w = await source_of(
        context, system, alias="w", reported_separately=ReportedSeparately(stages=[])
    )
    term = "difference(part:parts:assembly,total:parts)"
    document = await report_of(
        context,
        group_of(
            ContributionBlock(id="parts", alias="w", method_id=GWP_ID, by="stage"),
            NarrativeBlock(id="read", body=f"{{{{{term}}}}}"),
        ),
        sources=[w],
    )
    answer = await answered(context, document)
    check = answer["blocks"]["read"]["check"]
    assert (check["causes"], check["missing"]) == ([], [])
    rows = {row["key"]: row for row in answer["blocks"]["parts"]["rows"]}
    assert check["terms"][term]["value"] == pytest.approx(
        rows["assembly"]["cells"][0] - answer["blocks"]["parts"]["total"], abs=1e-9
    )


async def test_a_portfolio_of_two_products_of_two_units_joins_through_the_tools(
    context: ServerContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    method = family_method("IPCC 2021", "climate change: fossil")
    fixed_scores(monkeypatch, context, [method], {method.id: 520.0})
    cube = await stored(context, panel_system("cubic meter", 481.6))
    kilo = await stored(context, panel_system("kilogram", 10.0))
    c = await source_of(context, cube, alias="c", reported_separately=ReportedSeparately(stages=[]))
    k = await source_of(context, kilo, alias="k", reported_separately=ReportedSeparately(stages=[]))
    term = f"sum(score:c:{method.id},score:k:{method.id})"
    document = await report_of(
        context,
        group_of(NarrativeBlock(id="read", body=f"{{{{{term}}}}}")),
        sources=[c, k],
    )
    answer = await answered(context, document)
    check = answer["blocks"]["read"]["check"]
    assert (check["causes"], check["missing"]) == ([], [])
    assert check["terms"][term]["value"] == pytest.approx(1040.0, abs=1e-9)


async def test_a_declared_rank_over_sources_counting_assembly_separate_is_refused_through_the_tools(
    context: ServerContext,
) -> None:
    system = await stored(context, staged_fixture("rank_boundary"))
    fewer = await source_of(
        context, system, alias="fewer", reported_separately=ReportedSeparately(stages=["assembly"])
    )
    every = await source_of(
        context, system, alias="every", reported_separately=ReportedSeparately(stages=[])
    )
    first = f"score:fewer:{GWP_ID}"
    second = f"score:every:{GWP_ID}"
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Rank boundary")
        await pinned(client, report_id, fewer, "fewer")
        await pinned(client, report_id, every, "every")
        await client.call_tool(
            "create_report_group",
            {"report_id": report_id, "group_id": "findings", "title": "Findings"},
        )
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "create_report_block",
                {
                    "report_id": report_id,
                    "group_id": "findings",
                    "block": {
                        "kind": "narrative",
                        "id": "read",
                        "body": f"{{{{{first}}}}} and {{{{{second}}}}}",
                        "declared_ranks": [{"order": "ascending", "terms": [first, second]}],
                    },
                },
            )
    refused = json.loads(str(caught.value))
    assert refused["error"] == "invalid"
    assert refused["message"] == (
        f"the declared ascending order of {first}, {second} joins two sources that count "
        "differently: fewer leaves out assembly, every counts every stage"
    )


async def test_a_sensitivity_block_scales_a_double_quantity_source_over_matching_separate(
    running: ServerContext,
) -> None:
    system = await stored(running, staged_fixture("run_scaled_boundary"))
    source = await source_of(
        running,
        system,
        alias="w",
        reported_separately=ReportedSeparately(stages=["materials"]),
        quantity=2.0,
    )
    held = await hydrate_source(running, source, source.alias, "en")
    posted = await posted_run(running, held, separate=Separate(stages=("materials",)))
    run = await running.runs.update_run(
        posted.id, RunPatch(status="done", result=a_sampled_result([1.0, 2.0, 3.0, 4.0]))
    )
    block = SensitivityBlock(
        id="spread",
        alias="w",
        mode="monte_carlo",
        run_id=run.id,
        draw="distribution",
        digits=3,
    )
    document = await report_of(
        running,
        group_of(ComparisonBlock(id="scores", aliases=["w"], method_ids=[GWP_ID]), block),
        sources=[source],
    )
    hydrated = await hydrate_report(running, await running.reports.get_report(document.id))
    scores = hydrated.blocks["scores"]
    spread = hydrated.blocks["spread"]
    assert isinstance(scores, HydratedTable) and isinstance(spread, HydratedTable)
    assert spread.state == "ok"
    assert spread.rows[0].cells == [
        pytest.approx(6.0),
        pytest.approx(2.0),
        pytest.approx(8.0),
        4.0,
    ]
    [source_score] = scores.rows[0].cells
    assert source_score is not None and not isinstance(source_score, str)
    [chart] = spread.drawn
    assert isinstance(chart, DistributionChart)
    [panel] = chart.panels
    assert panel.reported is not None
    assert panel.reported.printed == printed_number(source_score, 3, "en")


async def test_a_rollups_total_holds_the_sides_of_the_sources_it_read(
    context: ServerContext,
) -> None:
    system = await stored(context, staged_fixture("rollup_read_only"))
    read = await source_of(
        context, system, alias="w", reported_separately=ReportedSeparately(stages=["assembly"])
    )
    gone = SourceRef(alias="gone", product_system_id=uuid.uuid4(), content_hash="0" * 64)
    term = f"sum(total:roll,score:w:{GWP_ID})"
    document = await report_of(
        context,
        group_of(
            RollupBlock(id="roll", aliases=["w", "gone"], method_id=GWP_ID, by="source"),
            NarrativeBlock(id="read", body=f"{{{{{term}}}}}"),
        ),
        sources=[read, gone],
    )
    answer = await answered(context, document)
    check = answer["blocks"]["read"]["check"]
    assert (check["causes"], check["missing"]) == ([], [])
    assert check["terms"][term]["value"] == pytest.approx(
        2 * answer["blocks"]["roll"]["total"], abs=1e-9
    )


async def test_a_rollup_refuses_a_join_naming_only_the_sources_it_read(
    context: ServerContext,
) -> None:
    system = await stored(context, staged_fixture("rollup_named"))
    w = await source_of(
        context, system, alias="w", reported_separately=ReportedSeparately(stages=["assembly"])
    )
    v = await source_of(
        context, system, alias="v", reported_separately=ReportedSeparately(stages=["materials"])
    )
    gone = SourceRef(alias="gone", product_system_id=uuid.uuid4(), content_hash="0" * 64)
    term = f"difference(total:roll,score:w:{GWP_ID})"
    document = await report_of(
        context,
        group_of(
            RollupBlock(id="roll", aliases=["w", "gone", "v"], method_id=GWP_ID, by="source"),
            NarrativeBlock(id="read", body=f"{{{{{term}}}}}"),
        ),
        sources=[w, v, gone],
    )
    answer = await answered(context, document)
    check = answer["blocks"]["read"]["check"]
    assert check["causes"] == ["figure_unstated"]
    assert check["missing"] == [
        f"{term}: {term} joins two sources that count differently: "
        "w leaves out assembly, v leaves out materials"
    ]


def patched_own_parts(
    monkeypatch: pytest.MonkeyPatch,
    context: ServerContext,
    parts: dict[str, float],
) -> None:
    """Answer each process's own part under these scores, the total their sum."""
    original = context.calculation.own_parts

    async def own_parts(
        system: object, demand: object, method: Method, separate: object
    ) -> OwnParts:
        whole = system.product_system
        if all(code in parts for code in (process.code for process in whole.processes)):
            found = [
                OwnPart(
                    ref=ForegroundRef(code=process.code),
                    stage=stage_of(process),
                    name=process.name,
                    location=process.location,
                    direct=parts[process.code],
                    inputs=[],
                    score=parts[process.code],
                )
                for process in whole.processes
            ]
            total = sum(parts[process.code] for process in whole.processes)
            return OwnParts(
                total=Score(value=total, unit=method.unit, method_id=method.id),
                counted=Score(value=total, unit=method.unit, method_id=method.id),
                parts=found,
                separate=[],
                avoided=[],
            )
        return await original(system, demand, method, separate)

    monkeypatch.setattr(context.calculation, "own_parts", own_parts)


def single_avoided_fixture(name: str) -> ProductSystem:
    """An avoided fixture whose only avoided product is the D process's steam from biomass."""
    system = avoided_fixture(name)
    processes = [
        process.model_copy(
            update={
                "exchanges": [exchange for exchange in process.exchanges if not exchange.avoided]
            }
        )
        if process.code == "incineration"
        else process
        for process in system.processes
    ]
    return system.model_copy(update={"processes": processes})


def own_score(code: str, stage: str | None, score: float, name: str | None = None) -> OwnPart:
    """One process's own part, emitting this score in its stage."""
    return OwnPart(
        ref=ForegroundRef(code=code),
        stage=stage,
        name=name or code,
        location="GLO",
        direct=score,
        inputs=[],
        score=score,
    )


def taken_credit(
    stage: str, process: str, score: float, name: str = "steam from biomass"
) -> AvoidedPart:
    """One avoided product taken by this process in its stage."""
    return AvoidedPart(
        taken_by=ForegroundRef(code=process),
        taken_by_name=process,
        stage=stage,
        exchange_id=uuid.uuid5(uuid.NAMESPACE_DNS, f"{process}|{name}|{score}"),
        type="product",
        ref=BackgroundRef(database=FIXTURE_DB, id=FIXTURE_CODES["wood"]),
        name=name,
        location="GLO",
        score=score,
        counted=True,
    )


def patched_taken_parts(
    monkeypatch: pytest.MonkeyPatch,
    context: ServerContext,
    parts: list[OwnPart],
    avoided: list[AvoidedPart],
) -> None:
    """Answer these own parts and avoided entries, counted by the source's separate choice."""
    original = context.calculation.own_parts

    async def own_parts(
        system: object, demand: object, method: Method, separate: object
    ) -> OwnParts:
        whole = system.product_system
        codes = {process.code for process in whole.processes}
        if all(part.ref.code in codes for part in parts) and all(
            entry.taken_by.code in codes for entry in avoided
        ):
            stages = set(separate.stages)
            ids = {
                exchange.name: exchange.id
                for process in whole.processes
                for exchange in process.exchanges
            }
            entries = [
                entry.model_copy(
                    update={
                        "counted": not separate.avoided_products and entry.stage not in stages,
                        "exchange_id": ids[entry.name],
                    }
                )
                for entry in avoided
            ]
            counted = sum(part.score for part in parts) + sum(
                entry.score for entry in entries if entry.counted
            )
            total = sum(part.score for part in parts) + sum(entry.score for entry in entries)
            return OwnParts(
                total=Score(value=total, unit=method.unit, method_id=method.id),
                counted=Score(value=counted, unit=method.unit, method_id=method.id),
                parts=parts,
                separate=[],
                avoided=entries,
            )
        return await original(system, demand, method, separate)

    monkeypatch.setattr(context.calculation, "own_parts", own_parts)


async def taken_answer(
    context: ServerContext, source: SourceRef, language: Language
) -> tuple[dict, dict]:
    """The report and its check, a headline over this source in this language."""
    title = "Resultado" if language == "es" else "Result"
    block = headline(title=title, digits=3)
    document = ReportDocument(
        id=uuid.uuid4(),
        title="Taken",
        language=language,
        sources=[source],
        groups=[group_of(block)],
    )
    await context.reports.put_report(document, context.actor, "created", base=None)
    server = registered(context, reports)
    async with Client(server) as client:
        answer = (
            await client.call_tool("get_report", {"report_id": str(document.id)})
        ).structured_content["value"]
        checked = (
            await client.call_tool("check_report", {"report_id": str(document.id)})
        ).structured_content["value"]
    return answer, checked


def restaged(
    system: ProductSystem,
    stages: dict[str, str | None],
    names: dict[str, str] | None = None,
) -> ProductSystem:
    """The system with each process carrying the stage and name named here."""
    processes = [
        process.model_copy(
            update={
                "metadata": {**process.metadata, "life_cycle_stage": stages[process.code]},
                "name": (names or {}).get(process.code, process.name),
            }
        )
        for process in system.processes
    ]
    return system.model_copy(deep=True, update={"processes": processes, "hash": None})


async def test_a_headline_and_check_report_state_a_stage_below_zero_and_its_boundary(
    context: ServerContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    patched_own_parts(monkeypatch, context, {"widget": -163.7, "frame": 98.3})
    system = await stored(context, staged_fixture("boundary_glulam"))
    server = registered(context, reports)
    for alias, apart in (("all", []), ("fewer", ["assembly"])):
        source = await source_of(
            context,
            system,
            alias=alias,
            reported_separately=ReportedSeparately(stages=apart),
        )
        document = await report_of(context, group_of(headline(alias=alias)), sources=[source])
        async with Client(server) as client:
            answer = (
                await client.call_tool("get_report", {"report_id": str(document.id)})
            ).structured_content["value"]
            checked = (
                await client.call_tool("check_report", {"report_id": str(document.id)})
            ).structured_content["value"]
        result = answer["blocks"]["result"]
        unit = result["unit"]
        [boundary] = checked["boundaries"]
        assert boundary["alias"] == alias
        assert boundary["counted"] == answer["sources"][0]["counted"]
        assert boundary["stages_out"] == apart
        assert boundary["decided"] is True
        if alias == "all":
            assert result["taken"] == (
                "This total counts amounts below zero: "
                f"assembly ({rendered(-163.7, unit, 4, 'en')})."
            )
            assert boundary["taken"] == {
                GWP_ID: [{"label": "assembly", "score": -163.7, "credit": False}]
            }
            assert checked["open"] == [
                {
                    "alias": "all",
                    "block_id": "result",
                    "text": (
                        "Result counts amounts below zero: assembly ("
                        f"{rendered(-163.7, unit, 4, 'en')}). Report them separately on "
                        "boundary_glulam, "
                        "or say in the text why they count."
                    ),
                }
            ]
        else:
            assert result["taken"] == ""
            assert result["separate"].startswith("Reported separately: assembly (")
            assert boundary["taken"] == {GWP_ID: []}
            assert checked["open"] == []
        assert checked["passed"] is True


async def test_check_report_states_a_credit_inside_a_positive_stage_by_its_process(
    context: ServerContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    patched_own_parts(monkeypatch, context, {"widget": 120.0, "frame": -20.0})
    system = await stored(
        context,
        restaged(
            renamed(fixture_system().product_system, "boundary_inside"),
            {"widget": "assembly", "frame": "assembly"},
        ),
    )
    source = await source_of(context, system, reported_separately=ReportedSeparately(stages=[]))
    document = await report_of(context, group_of(headline()), sources=[source])
    server = registered(context, reports)
    async with Client(server) as client:
        checked = (
            await client.call_tool("check_report", {"report_id": str(document.id)})
        ).structured_content["value"]
        answer = (
            await client.call_tool("get_report", {"report_id": str(document.id)})
        ).structured_content["value"]
    result = answer["blocks"]["result"]
    part = rendered(-20.0, result["unit"], 4, "en")
    assert result["taken"] == (f"This total counts amounts below zero: frame production ({part}).")
    [boundary] = checked["boundaries"]
    assert boundary["taken"] == {
        GWP_ID: [{"label": "frame production", "score": -20.0, "credit": False}]
    }
    assert checked["open"] == [
        {
            "alias": "w",
            "block_id": "result",
            "text": (
                f"Result counts amounts below zero: frame production ({part}). "
                "Report them separately on boundary_inside, or say in the text why they count."
            ),
        }
    ]


async def test_check_report_states_a_credit_in_a_model_of_no_stage_by_its_process(
    context: ServerContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    patched_own_parts(monkeypatch, context, {"widget": 5.0, "frame": -2.5})
    system = await stored(context, renamed(fixture_system().product_system, "boundary_no_stage"))
    source = await source_of(context, system)
    document = await report_of(context, group_of(headline()), sources=[source])
    server = registered(context, reports)
    async with Client(server) as client:
        answer = (
            await client.call_tool("get_report", {"report_id": str(document.id)})
        ).structured_content["value"]
        checked = (
            await client.call_tool("check_report", {"report_id": str(document.id)})
        ).structured_content["value"]
    result = answer["blocks"]["result"]
    part = rendered(-2.5, result["unit"], 4, "en")
    assert result["taken"] == (f"This total counts amounts below zero: frame production ({part}).")
    [boundary] = checked["boundaries"]
    assert (boundary["counted"], boundary["stages_out"], boundary["decided"]) == ([], [], True)
    assert boundary["taken"] == {
        GWP_ID: [{"label": "frame production", "score": -2.5, "credit": False}]
    }
    assert checked["open"] == [
        {
            "alias": "w",
            "block_id": "result",
            "text": (
                f"Result counts amounts below zero: frame production ({part}). "
                "Report them separately on boundary_no_stage, or say in the text why they count."
            ),
        }
    ]
    assert checked["passed"] is True


async def test_check_report_states_a_removal_in_a1_a3_by_its_process(
    context: ServerContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    patched_own_parts(monkeypatch, context, {"widget": 120.0, "frame": -20.0})
    system = await stored(
        context,
        restaged(
            renamed(fixture_system().product_system, "boundary_removal"),
            {"widget": "A1-A3", "frame": "A1-A3"},
            {"frame": "removal of biogenic carbon"},
        ),
    )
    source = await source_of(context, system, reported_separately=ReportedSeparately(stages=[]))
    document = await report_of(context, group_of(headline()), sources=[source])
    server = registered(context, reports)
    async with Client(server) as client:
        answer = (
            await client.call_tool("get_report", {"report_id": str(document.id)})
        ).structured_content["value"]
        checked = (
            await client.call_tool("check_report", {"report_id": str(document.id)})
        ).structured_content["value"]
    result = answer["blocks"]["result"]
    part = rendered(-20.0, result["unit"], 4, "en")
    assert result["taken"] == (
        f"This total counts amounts below zero: removal of biogenic carbon ({part})."
    )
    [boundary] = checked["boundaries"]
    assert boundary["taken"] == {
        GWP_ID: [{"label": "removal of biogenic carbon", "score": -20.0, "credit": False}]
    }


@pytest.mark.parametrize("language", ["en", "es"])
async def test_report_tools_name_a_counted_credit_and_an_uptake_each_in_its_sentence(
    context: ServerContext, monkeypatch: pytest.MonkeyPatch, language: Language
) -> None:
    system = await stored(context, single_avoided_fixture(f"taken_both_{language}"))
    patched_taken_parts(
        monkeypatch,
        context,
        [own_score("a1_a3", "A1-A3", -1375.5), own_score("credit", "D", 0.0)],
        [taken_credit("D", "credit", -164.1)],
    )
    source = await source_of(
        context,
        system,
        reported_separately=ReportedSeparately(avoided_products=False, stages=[], label=""),
    )
    answer, checked = await taken_answer(context, source, language)
    result = answer["blocks"]["result"]
    label = answer["sources"][0]["label"]
    credit = rendered(-164.1, result["unit"], 3, language)
    uptake = rendered(-1375.5, result["unit"], 3, language)
    if language == "en":
        assert result["taken"] == (
            f"This total counts substitution credits: D ({credit}). "
            f"This total counts amounts below zero: A1-A3 ({uptake})."
        )
        expected = [
            (
                f"Result counts substitution credits for the avoided products steam from biomass, "
                f"lowering the total: D ({credit}). "
                f"Report them separately on {label}, or say in the text why they count."
            ),
            (
                f"Result counts amounts below zero: A1-A3 ({uptake}). "
                f"Report them separately on {label}, or say in the text why they count."
            ),
        ]
    else:
        assert result["taken"] == (
            f"Este total cuenta créditos por sustitución: D ({credit}). "
            f"Este total cuenta cantidades negativas: A1-A3 ({uptake})."
        )
        expected = [
            (
                "Resultado cuenta créditos por sustitución de los productos evitados steam from "
                f"biomass, que bajan el total: D ({credit}). "
                f"Infórmalos por separado en {label}, o di en el texto por qué cuentan."
            ),
            (
                f"Resultado cuenta cantidades negativas: A1-A3 ({uptake}). "
                f"Infórmalas por separado en {label}, o di en el texto por qué cuentan."
            ),
        ]
    [boundary] = checked["boundaries"]
    assert boundary["taken"] == {
        GWP_ID: [
            {"label": "D", "score": -164.1, "credit": True},
            {"label": "A1-A3", "score": -1375.5, "credit": False},
        ]
    }
    assert [point["text"] for point in checked["open"]] == expected


@pytest.mark.parametrize("language", ["en", "es"])
async def test_report_tools_name_a_counted_credit_in_a_stage_that_emits_more(
    context: ServerContext, monkeypatch: pytest.MonkeyPatch, language: Language
) -> None:
    system = await stored(context, single_avoided_fixture(f"taken_stage_{language}"))
    patched_taken_parts(
        monkeypatch,
        context,
        [own_score("incineration", "C3", 5.0)],
        [taken_credit("C3", "incineration", -2.0)],
    )
    source = await source_of(
        context,
        system,
        reported_separately=ReportedSeparately(avoided_products=False, stages=[], label=""),
    )
    answer, checked = await taken_answer(context, source, language)
    result = answer["blocks"]["result"]
    label = answer["sources"][0]["label"]
    amount = rendered(-2.0, result["unit"], 3, language)
    if language == "en":
        assert result["taken"] == f"This total counts substitution credits: C3 ({amount})."
        opening = (
            f"Result counts substitution credits for the avoided products steam from biomass, "
            f"lowering the total: C3 ({amount}). "
            f"Report them separately on {label}, or say in the text why they count."
        )
    else:
        assert result["taken"] == f"Este total cuenta créditos por sustitución: C3 ({amount})."
        opening = (
            "Resultado cuenta créditos por sustitución de los productos evitados steam from "
            f"biomass, que bajan el total: C3 ({amount}). "
            f"Infórmalos por separado en {label}, o di en el texto por qué cuentan."
        )
    [boundary] = checked["boundaries"]
    assert boundary["taken"] == {GWP_ID: [{"label": "C3", "score": -2.0, "credit": True}]}
    assert [point["text"] for point in checked["open"]] == [opening]


@pytest.mark.parametrize("language", ["en", "es"])
async def test_report_tools_leave_out_a_credit_reported_separately(
    context: ServerContext, monkeypatch: pytest.MonkeyPatch, language: Language
) -> None:
    system = await stored(context, single_avoided_fixture(f"taken_apart_{language}"))
    patched_taken_parts(
        monkeypatch,
        context,
        [own_score("incineration", "C3", 5.0)],
        [taken_credit("C3", "incineration", -2.0)],
    )
    source = await source_of(
        context,
        system,
        reported_separately=ReportedSeparately(avoided_products=True, stages=[], label=""),
    )
    answer, checked = await taken_answer(context, source, language)
    result = answer["blocks"]["result"]
    assert result["taken"] == ""
    assert "credit" not in result["separate"].lower()
    assert "crédito" not in result["separate"].lower()
    [boundary] = checked["boundaries"]
    assert boundary["taken"] == {GWP_ID: []}
    assert checked["open"] == []


@pytest.mark.parametrize("language", ["en", "es"])
async def test_report_tools_leave_out_a_credit_that_turned_above_zero(
    context: ServerContext, monkeypatch: pytest.MonkeyPatch, language: Language
) -> None:
    system = await stored(context, single_avoided_fixture(f"taken_turned_{language}"))
    patched_taken_parts(
        monkeypatch,
        context,
        [own_score("incineration", "C3", 5.0)],
        [taken_credit("C3", "incineration", 2.0)],
    )
    source = await source_of(
        context,
        system,
        reported_separately=ReportedSeparately(avoided_products=False, stages=[], label=""),
    )
    answer, checked = await taken_answer(context, source, language)
    result = answer["blocks"]["result"]
    assert result["taken"] == ""
    [boundary] = checked["boundaries"]
    assert boundary["taken"] == {GWP_ID: []}
    assert checked["open"] == []


@pytest.mark.parametrize("language", ["en", "es"])
async def test_report_tools_state_an_uptake_alone_in_todays_sentence(
    context: ServerContext, monkeypatch: pytest.MonkeyPatch, language: Language
) -> None:
    system = await stored(context, single_avoided_fixture(f"taken_uptake_{language}"))
    patched_taken_parts(
        monkeypatch,
        context,
        [own_score("a1_a3", "A1-A3", -20.0)],
        [],
    )
    source = await source_of(
        context,
        system,
        reported_separately=ReportedSeparately(avoided_products=False, stages=[], label=""),
    )
    answer, checked = await taken_answer(context, source, language)
    result = answer["blocks"]["result"]
    label = answer["sources"][0]["label"]
    amount = rendered(-20.0, result["unit"], 3, language)
    if language == "en":
        assert result["taken"] == (f"This total counts amounts below zero: A1-A3 ({amount}).")
        opening = (
            f"Result counts amounts below zero: A1-A3 ({amount}). "
            f"Report them separately on {label}, or say in the text why they count."
        )
    else:
        assert result["taken"] == (f"Este total cuenta cantidades negativas: A1-A3 ({amount}).")
        opening = (
            f"Resultado cuenta cantidades negativas: A1-A3 ({amount}). "
            f"Infórmalas por separado en {label}, o di en el texto por qué cuentan."
        )
    [boundary] = checked["boundaries"]
    assert boundary["taken"] == {GWP_ID: [{"label": "A1-A3", "score": -20.0, "credit": False}]}
    assert [point["text"] for point in checked["open"]] == [opening]


def turning_amount_fixture(name: str) -> ProductSystem:
    """The fixture with a stored positive formula that turns negative in the case 'turn'."""
    system = renamed(fixture_system().product_system, name)
    system.process("widget").exchanges[1].formula = "steel_amount"
    return system.model_copy(
        update={
            "parameters": [Parameter(name="steel_amount", value=1.0, unit="kilogram")],
            "cases": [Case(name="turn", values={"steel_amount": -1.0})],
        }
    )


def stored_negative_fixture(name: str) -> ProductSystem:
    """The fixture with a stored steel exchange below zero and no formula."""
    system = renamed(fixture_system().product_system, name)
    exchange = system.process("widget").exchanges[1]
    exchange.formula = None
    exchange.amount = -1.0
    exchange.uncertainty = None
    return system


async def test_check_report_leaves_a_formula_turning_in_a_case_out_of_unmarked_negatives(
    context: ServerContext,
) -> None:
    system = await stored(context, turning_amount_fixture("boundary_case_turns"))
    source = await source_of(context, system, variant="turn")
    document = await report_of(context, group_of(headline()), sources=[source])
    server = registered(context, reports)
    async with Client(server) as client:
        checked = (
            await client.call_tool("check_report", {"report_id": str(document.id)})
        ).structured_content["value"]
    [boundary] = checked["boundaries"]
    assert boundary["unmarked"] == []
    assert all("no word marks" not in point["text"] for point in checked["open"])


async def test_check_report_names_a_stored_amount_below_zero_as_unmarked(
    context: ServerContext,
) -> None:
    system = await stored(context, stored_negative_fixture("boundary_stored_negative"))
    source = await source_of(
        context,
        system,
        reported_separately=ReportedSeparately(avoided_products=False, stages=[], label=""),
    )
    document = await report_of(context, group_of(headline()), sources=[source])
    server = registered(context, reports)
    async with Client(server) as client:
        checked = (
            await client.call_tool("check_report", {"report_id": str(document.id)})
        ).structured_content["value"]
    [boundary] = checked["boundaries"]
    assert boundary["unmarked"] == ["widget · steel at -1"]
    assert [point for point in checked["open"] if point["block_id"] is None] == [
        {
            "alias": "w",
            "block_id": None,
            "text": said(
                "boundary_open_negative",
                "en",
                source=checked["sources"][0]["label"],
                exchange="widget · steel at -1",
            ),
        }
    ]


async def test_check_report_names_an_undecided_source_that_states_stages(
    context: ServerContext,
) -> None:
    system = await stored(context, staged_fixture("boundary_undecided"))
    source = await source_of(context, system)
    document = await report_of(context, group_of(SourceTableBlock(id="sources")), sources=[source])
    server = registered(context, reports)
    async with Client(server) as client:
        checked = (
            await client.call_tool("check_report", {"report_id": str(document.id)})
        ).structured_content["value"]
    stages = ", ".join(checked["sources"][0]["counted"])
    [boundary] = checked["boundaries"]
    assert (boundary["stages_out"], boundary["decided"]) == ([], False)
    assert checked["open"] == [
        {
            "alias": "w",
            "block_id": None,
            "text": (
                f"boundary_undecided counts every stage and nobody decided it: {stages}. "
                "Say which are reported separately, or that every one counts."
            ),
        }
    ]
    assert checked["passed"] is True


async def test_rebase_report_sources_leaves_a_staged_version_undecided(
    context: ServerContext,
) -> None:
    original = await stored(context, renamed(fixture_system().product_system, "boundary_rebase"))
    document = await report_of(
        context,
        group_of(SourceTableBlock(id="sources")),
        sources=[await source_of(context, original)],
    )
    await context.storage.put_product_system(
        restaged(original, {"widget": "assembly", "frame": "materials"}).model_copy(
            update={"hash": original.hash}
        ),
        context.actor,
        "staged it",
    )
    server = registered(context, reports)
    async with Client(server) as client:
        await client.call_tool(
            "rebase_report_sources", {"report_id": str(document.id), "alias": "w"}
        )
        checked = (
            await client.call_tool("check_report", {"report_id": str(document.id)})
        ).structured_content["value"]
    stages = ", ".join(checked["sources"][0]["counted"])
    [boundary] = checked["boundaries"]
    assert checked["sources"][0]["current"] is True
    assert (boundary["stages_out"], boundary["decided"]) == ([], False)
    assert checked["open"] == [
        {
            "alias": "w",
            "block_id": None,
            "text": (
                f"boundary_rebase counts every stage and nobody decided it: {stages}. "
                "Say which are reported separately, or that every one counts."
            ),
        }
    ]


async def test_check_report_boundary_stores_the_scaled_amounts_a_report_states(
    context: ServerContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    patched_own_parts(monkeypatch, context, {"widget": -163.7, "frame": 98.3})
    system = await stored(context, staged_fixture("boundary_scaled"))
    source = await source_of(
        context, system, reported_separately=ReportedSeparately(stages=[]), quantity=2.0
    )
    document = await report_of(context, group_of(headline()), sources=[source])
    server = registered(context, reports)
    async with Client(server) as client:
        checked = (
            await client.call_tool("check_report", {"report_id": str(document.id)})
        ).structured_content["value"]
        answer = (
            await client.call_tool("get_report", {"report_id": str(document.id)})
        ).structured_content["value"]
    result = answer["blocks"]["result"]
    part = rendered(-163.7 * 2.0, result["unit"], 4, "en")
    assert result["taken"] == (f"This total counts amounts below zero: assembly ({part}).")
    [boundary] = checked["boundaries"]
    [amount] = boundary["taken"][GWP_ID]
    assert (amount["label"], amount["score"]) == ("assembly", pytest.approx(-163.7 * 2.0))
    assert checked["open"] == [
        {
            "alias": "w",
            "block_id": "result",
            "text": (
                f"Result counts amounts below zero: assembly ({part}). "
                "Report them separately on boundary_scaled, or say in the text why they count."
            ),
        }
    ]


async def test_check_report_leaves_out_a_method_of_an_unread_source_or_one_it_holds_not(
    context: ServerContext,
) -> None:
    system = await stored(context, staged_fixture("boundary_unheld"))
    gone = SourceRef(
        alias="gone",
        product_system_id=uuid.uuid4(),
        content_hash="0" * 64,
    )
    unread = await report_of(context, group_of(headline(alias="gone")), sources=[gone])
    ok_source = await source_of(
        context, system, alias="w", reported_separately=ReportedSeparately(stages=[])
    )
    unknown = headline().model_copy(update={"id": "unknown", "method_id": "missing_method"})
    missing = await report_of(context, group_of(unknown), sources=[ok_source])
    server = registered(context, reports)
    async with Client(server) as client:
        unread_check = (
            await client.call_tool("check_report", {"report_id": str(unread.id)})
        ).structured_content["value"]
        missing_check = (
            await client.call_tool("check_report", {"report_id": str(missing.id)})
        ).structured_content["value"]
    assert unread_check["boundaries"][0]["taken"] == {}
    assert missing_check["boundaries"][0]["taken"] == {}


async def pin_refused(
    context: ServerContext, system: ProductSystem, reported: dict[str, object]
) -> str:
    """The refusal a source tool answers when pinning this system with this choice."""
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Refused pin")
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "create_report_source",
                {
                    "report_id": report_id,
                    "alias": "w",
                    "product_system_id": str(system.id),
                    "reported_separately": reported,
                },
            )
    return json.loads(str(caught.value))["message"]


@pytest.mark.parametrize("language", ["en", "es"])
async def test_the_four_rows_of_reported_separately_over_a_staged_avoided_model(
    context: ServerContext, language: Language
) -> None:
    system = await stored(context, avoided_fixture(f"avoided_rows_{language}"))
    cases = (
        (
            ReportedSeparately(avoided_products=False, stages=[], label=""),
            5.55,
            "c3",
            5.70,
        ),
        (
            ReportedSeparately(avoided_products=True, stages=[], label=""),
            10.0,
            "avoided_products",
            -4.45,
        ),
        (
            ReportedSeparately(avoided_products=True, stages=[], label="D"),
            10.0,
            "d",
            -4.45,
        ),
        (
            ReportedSeparately(avoided_products=True, stages=["D"], label=""),
            10.0,
            "avoided_products",
            -4.30,
        ),
    )
    for choice, total, key, last_score in cases:
        source = await source_of(context, system, reported_separately=choice)
        block = ContributionBlock(id="parts", alias="w", method_id=GWP_ID, by="stage")
        document = ReportDocument(
            id=uuid.uuid4(),
            title="Rows",
            language=language,
            sources=[source],
            groups=[group_of(block)],
        )
        await context.reports.put_report(document, context.actor, "created", base=None)
        answer = await answered(context, document)
        table = answer["blocks"]["parts"]
        assert table["total"] == pytest.approx(total)
        last = table["rows"][-1]
        assert last["key"] == key
        assert last["cells"][0] == pytest.approx(last_score)


@pytest.mark.parametrize("language", ["en", "es"])
async def test_a_turned_avoided_product_above_zero_reads_as_its_amount_with_no_share(
    context: ServerContext, language: Language
) -> None:
    system = await stored(context, avoided_fixture(f"turned_{language}"))
    source = await source_of(
        context,
        system,
        alias="w",
        variant="burden",
        reported_separately=ReportedSeparately(avoided_products=True, stages=["D"], label=""),
    )
    document = ReportDocument(
        id=uuid.uuid4(),
        title="Turned",
        language=language,
        sources=[source],
        groups=[
            group_of(
                KeyResultBlock(id="result", alias="w", method_id=GWP_ID, digits=3),
                ContributionBlock(id="parts", alias="w", method_id=GWP_ID, by="stage"),
                StageMatrixBlock(id="matrix", alias="w", method_ids=[GWP_ID]),
                NarrativeBlock(id="read", body="{{part:parts:d}}"),
                NarrativeBlock(id="share", body="{{share:parts:d}}"),
            )
        ],
    )
    await context.reports.put_report(document, context.actor, "created", base=None)
    answer = await answered(context, document)
    parts = answer["blocks"]["parts"]
    row = next(one for one in parts["rows"] if one["key"] == "d")
    assert row["cells"] == [pytest.approx(0.15), None]
    assert row["printed"][1] == ""
    assert "credit" not in row["label"].lower() and "crédito" not in row["label"].lower()
    result = answer["blocks"]["result"]
    assert "credit" not in result["separate"].lower()
    assert "crédito" not in result["separate"].lower()
    assert "−0.150" not in result["separate"] and "-0.150" not in result["separate"]
    matrix = answer["blocks"]["matrix"]
    column = next(one for one in matrix["columns"] if one["key"] == "d")
    cells = matrix["rows"][0]["cells"]
    assert cells[matrix["columns"].index(column)] == pytest.approx(0.15)
    assert answer["values"]["part:parts:d"]["value"] == pytest.approx(0.15)
    assert "the total does not hold it" in " ".join(answer["blocks"]["share"]["check"]["missing"])


async def test_pinning_stages_alone_refuses_a_model_holding_avoided_products_through_a_link(
    context: ServerContext,
) -> None:
    inner = await stored(context, avoided_fixture("avoided_refused_inner"))
    outer = await stored(context, linked_taker(inner, "avoided_refused_outer", "use"))
    expected = (
        "the model of avoided_refused_inner takes 3 avoided products, heat from natural gas, "
        "electricity at medium voltage and steam from biomass. Counted, they lower the total. "
        'Say whether they are reported separately, as reported_separately={"avoided_products": '
        "true}, or counted, as false"
    )
    assert await pin_refused(context, inner, {"stages": []}) == expected
    assert await pin_refused(context, outer, {"stages": []}) == expected.replace(
        "avoided_refused_inner", "avoided_refused_outer"
    )


async def test_a_linked_system_taken_by_a_process_of_no_stage_shows_its_stages_and_avoided_products(
    context: ServerContext,
) -> None:
    inner = await stored(context, avoided_fixture("avoided_through_plain_inner"))
    outer = await stored(context, linked_taker(inner, "avoided_through_plain", None))
    source = await source_of(
        context,
        outer,
        quantity=2.0,
        reported_separately=ReportedSeparately(avoided_products=True, stages=["D"], label=""),
    )
    block = StageMatrixBlock(id="matrix", alias="w", method_ids=[GWP_ID])
    document = await report_of(context, group_of(block), sources=[source])
    answer = await answered(context, document)
    matrix = answer["blocks"]["matrix"]
    assert matrix["state"] == "ok"
    assert [column["key"] for column in matrix["columns"]] == [
        "unit",
        "c4",
        "c2",
        "c1",
        "a4",
        "a1_a3",
        "c3",
        "total",
        "d",
        "avoided_products",
    ]
    cells = matrix["rows"][0]["cells"]
    assert cells[1:] == pytest.approx([0.0, 0.0, 0.0, 0.0, 0.0, 20.0, 20.0, -0.3, -8.6])


async def test_a_treating_functional_unit_over_a_link_stays_a_burden_at_quantity_1000(
    context: ServerContext,
) -> None:
    linked = await stored(context, renamed(frame_system(), "treatment_link"))
    elec = BackgroundRef(database=FIXTURE_DB, id=FIXTURE_CODES["elec"])
    ref = SystemRef(product_system_id=linked.id, at_hash=state_of(linked))
    treatment = Process(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "treatment_burden"),
        code="treatment",
        name="treatment",
        unit="kilogram",
        location="GLO",
        reference_product="scrap",
        treats_waste=True,
        metadata={"life_cycle_stage": "C3"},
        exchanges=[
            Exchange(
                id=uuid.uuid5(uuid.NAMESPACE_DNS, "treatment_burden_production"),
                type="production",
                name="scrap",
                amount=1.0,
                unit="kilogram",
            ),
            Exchange(
                id=uuid.uuid5(uuid.NAMESPACE_DNS, "treatment_burden_link"),
                type="product",
                name="frame",
                amount=1.0,
                unit="kilogram",
                input=ref,
            ),
            Exchange(
                id=uuid.uuid5(uuid.NAMESPACE_DNS, "treatment_burden_elec"),
                type="product",
                name="electricity",
                amount=2.0,
                unit="kilowatt hour",
                input=elec,
            ),
        ],
    )
    system = await stored(
        context,
        ProductSystem(
            id=uuid.uuid5(uuid.NAMESPACE_DNS, "treatment_system"),
            name="treatment_burden",
            database=FIXTURE_DATABASE,
            processes=[treatment],
            reference_process="treatment",
        ),
    )
    source = await source_of(
        context,
        system,
        quantity=1000.0,
        reported_separately=ReportedSeparately(stages=[]),
    )
    document = await report_of(
        context,
        group_of(
            KeyResultBlock(id="result", title="Result", alias="w", method_id=GWP_ID),
            ContributionBlock(id="parts", alias="w", method_id=GWP_ID, by="stage"),
        ),
        sources=[source],
    )
    answer = await answered(context, document)
    expected = (6.672 + 2.0) * 1000.0
    headline = answer["blocks"]["result"]
    table = answer["blocks"]["parts"]
    assert headline["value"] == pytest.approx(expected)
    assert headline["value"] > 0
    assert table["rows"][0]["cells"][0] == pytest.approx(expected)
    assert table["total"] == pytest.approx(expected)
    assert table["total"] > 0


async def test_a_shared_linked_taking_stops_the_source_naming_its_taker(
    context: ServerContext,
) -> None:
    inner_process = Process(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "shared_inner_process"),
        code="inner",
        name="inner",
        unit="kilogram",
        location="GLO",
        reference_product="inner",
        metadata={"life_cycle_stage": "D"},
        exchanges=[
            Exchange(
                id=uuid.uuid5(uuid.NAMESPACE_DNS, "shared_inner_production"),
                type="production",
                name="inner",
                amount=1.0,
                unit="kilogram",
            )
        ],
    )
    inner = await stored(
        context,
        ProductSystem(
            id=uuid.uuid5(uuid.NAMESPACE_DNS, "shared_inner_system"),
            name="shared_inner",
            database=FIXTURE_DATABASE,
            processes=[inner_process],
            reference_process="inner",
        ),
    )
    ref = SystemRef(product_system_id=inner.id, at_hash=state_of(inner))

    def taker(code: str, stage: str | None) -> Process:
        return Process(
            id=uuid.uuid5(uuid.NAMESPACE_DNS, f"shared_outer_{code}"),
            code=code,
            name=code,
            unit="kilogram",
            location="GLO",
            reference_product=code,
            metadata={"life_cycle_stage": stage},
            exchanges=[
                Exchange(
                    id=uuid.uuid5(uuid.NAMESPACE_DNS, f"shared_outer_{code}_production"),
                    type="production",
                    name=code,
                    amount=1.0,
                    unit="kilogram",
                ),
                Exchange(
                    id=uuid.uuid5(uuid.NAMESPACE_DNS, f"shared_outer_{code}_link"),
                    type="product",
                    name="inner",
                    amount=1.0,
                    unit="kilogram",
                    input=ref,
                ),
            ],
        )

    outer = await stored(
        context,
        ProductSystem(
            id=uuid.uuid5(uuid.NAMESPACE_DNS, "shared_outer_system"),
            name="shared_outer",
            database=FIXTURE_DATABASE,
            processes=[taker("staged", "D"), taker("plain", "A")],
            reference_process="staged",
        ),
    )
    source = await source_of(context, outer, reported_separately=ReportedSeparately(stages=["D"]))
    document = await report_of(context, group_of(SourceTableBlock(id="pinned")), sources=[source])
    answer = await answered(context, document)
    held = answer["sources"][0]
    assert held["state"] == "shared_taking"
    assert held["reason"] == (
        "shared_inner is taken by plain too, so what it holds of the stage 'D' "
        "cannot be reported separately"
    )


async def test_a_source_whose_loop_delivers_only_through_its_credit_is_loop_without_credit(
    context: ServerContext,
) -> None:
    elec = BackgroundRef(database=FIXTURE_DB, id=FIXTURE_CODES["elec"])
    a = Process(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "loop-credit-a"),
        code="a",
        name="a",
        unit="kilogram",
        location="GLO",
        reference_product="a",
        metadata={"life_cycle_stage": "A"},
        exchanges=[
            Exchange(
                id=uuid.uuid5(uuid.NAMESPACE_DNS, "loop-credit-a-production"),
                type="production",
                name="a",
                amount=1.0,
                unit="kilogram",
            ),
            Exchange(
                id=uuid.uuid5(uuid.NAMESPACE_DNS, "loop-credit-a-b"),
                type="product",
                name="b",
                amount=1.2,
                unit="kilogram",
                input=ForegroundRef(code="b"),
            ),
            Exchange(
                id=uuid.uuid5(uuid.NAMESPACE_DNS, "loop-credit-a-elec"),
                type="product",
                name="electricity",
                amount=1.0,
                unit="kilowatt hour",
                input=elec,
            ),
        ],
    )
    b = Process(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "loop-credit-b"),
        code="b",
        name="b",
        unit="kilogram",
        location="GLO",
        reference_product="b",
        metadata={"life_cycle_stage": "B"},
        exchanges=[
            Exchange(
                id=uuid.uuid5(uuid.NAMESPACE_DNS, "loop-credit-b-production"),
                type="production",
                name="b",
                amount=1.0,
                unit="kilogram",
            ),
            Exchange(
                id=uuid.uuid5(uuid.NAMESPACE_DNS, "loop-credit-b-a"),
                type="product",
                name="a",
                amount=1.0,
                unit="kilogram",
                input=ForegroundRef(code="a"),
            ),
            Exchange(
                id=uuid.uuid5(uuid.NAMESPACE_DNS, "loop-credit-b-credit"),
                type="product",
                name="credit a",
                amount=0.5,
                unit="kilogram",
                input=ForegroundRef(code="a"),
                avoided=True,
            ),
        ],
    )
    loop = ProductSystem(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "loop-credit-system"),
        name="loop_credit",
        database=FIXTURE_DATABASE,
        processes=[a, b],
        reference_process="a",
    )
    loop = await stored(context, loop)
    other = await stored(context, renamed(fixture_system().product_system, "beside_the_loop"))
    loop_source = await source_of(
        context,
        loop,
        alias="loop",
        reported_separately=ReportedSeparately(avoided_products=False, stages=[]),
    )
    other_source = await source_of(
        context,
        other,
        alias="other",
        reported_separately=ReportedSeparately(avoided_products=False, stages=[]),
    )
    document = await report_of(
        context,
        group_of(SourceTableBlock(id="sources", title="Sources")),
        sources=[loop_source, other_source],
    )
    answer = await answered(context, document)
    held = {one["alias"]: one for one in answer["sources"]}
    assert held["loop"]["state"] == "loop_without_credit"
    assert held["loop"]["reason"] == (
        "without its avoided products, the loop through a and b uses more of its products than "
        "it makes, so what each part adds cannot be told: contribution_analysis by process "
        "answers this model"
    )
    assert held["other"]["state"] == "ok"
    assert held["loop"]["reason"] == said("reason_loop_without_credit", "en", named="a and b")
    assert "por proceso" in said("reason_loop_without_credit", "es", named="a y b")


async def test_a_contribution_by_stage_reports_a_credit_in_a_link_counted_and_separately(
    context: ServerContext,
) -> None:
    elec = BackgroundRef(database=FIXTURE_DB, id=FIXTURE_CODES["elec"])
    inner_process = Process(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "credited-link-process"),
        code="p",
        name="p",
        unit="unit",
        location="GLO",
        reference_product="p",
        metadata={"life_cycle_stage": "B"},
        exchanges=[
            Exchange(
                id=uuid.uuid5(uuid.NAMESPACE_DNS, "credited-link-production"),
                type="production",
                name="p",
                amount=1.0,
                unit="unit",
            ),
            Exchange(
                id=uuid.uuid5(uuid.NAMESPACE_DNS, "credited-link-avoided"),
                type="product",
                name="electricity avoided",
                amount=0.5,
                unit="kilowatt hour",
                input=elec,
                avoided=True,
            ),
        ],
    )
    inner = await stored(
        context,
        ProductSystem(
            id=uuid.uuid5(uuid.NAMESPACE_DNS, "credited-link-system"),
            name="credited_link",
            database=FIXTURE_DATABASE,
            processes=[inner_process],
            reference_process="p",
        ),
    )
    host_process = Process(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "credited-host-process"),
        code="h",
        name="h",
        unit="unit",
        location="GLO",
        reference_product="h",
        metadata={"life_cycle_stage": "A"},
        exchanges=[
            Exchange(
                id=uuid.uuid5(uuid.NAMESPACE_DNS, "credited-host-production"),
                type="production",
                name="h",
                amount=1.0,
                unit="unit",
            ),
            Exchange(
                id=uuid.uuid5(uuid.NAMESPACE_DNS, "credited-host-link"),
                type="product",
                name="p",
                amount=1.0,
                unit="unit",
                input=SystemRef(product_system_id=inner.id, at_hash=state_of(inner)),
            ),
        ],
    )
    host = await stored(
        context,
        ProductSystem(
            id=uuid.uuid5(uuid.NAMESPACE_DNS, "credited-host-system"),
            name="credited_host",
            database=FIXTURE_DATABASE,
            processes=[host_process],
            reference_process="h",
        ),
    )
    counted = await source_of(
        context,
        host,
        alias="counted",
        reported_separately=ReportedSeparately(avoided_products=False, stages=[]),
    )
    reported = await source_of(
        context,
        host,
        alias="reported",
        reported_separately=ReportedSeparately(avoided_products=True, stages=[]),
    )
    document = await report_of(
        context,
        group_of(
            ContributionBlock(id="counted_parts", alias="counted", method_id=GWP_ID, by="stage"),
            ContributionBlock(id="reported_parts", alias="reported", method_id=GWP_ID, by="stage"),
        ),
        sources=[counted, reported],
    )
    answer = await answered(context, document)
    counted_table = answer["blocks"]["counted_parts"]
    reported_table = answer["blocks"]["reported_parts"]
    assert counted_table["state"] == "ok"
    assert counted_table["total"] == pytest.approx(-0.5)
    assert [(row["key"], row["cells"][0]) for row in counted_table["rows"]] == [
        ("a", pytest.approx(-0.5))
    ]
    assert reported_table["state"] == "ok"
    assert reported_table["total"] == pytest.approx(0.0)
    assert reported_table["rows"][-1]["key"] == "avoided_products"
    assert reported_table["rows"][-1]["cells"][0] == pytest.approx(-0.5)


async def test_the_avoided_products_key_is_the_same_in_each_language_over_tools(
    context: ServerContext,
) -> None:
    system = await stored(context, avoided_fixture("key_both_languages"))
    for language in ("en", "es"):
        source = await source_of(
            context,
            system,
            alias="w",
            reported_separately=ReportedSeparately(avoided_products=True, stages=[], label=""),
        )
        document = ReportDocument(
            id=uuid.uuid4(),
            title="Keys",
            language=language,
            sources=[source],
            groups=[
                group_of(
                    ContributionBlock(id="parts", alias="w", method_id=GWP_ID, by="stage"),
                    StageMatrixBlock(id="matrix", alias="w", method_ids=[GWP_ID]),
                )
            ],
        )
        await context.reports.put_report(document, context.actor, "created", base=None)
        answer = await answered(context, document)
        parts = answer["blocks"]["parts"]
        assert parts["rows"][-1]["key"] == "avoided_products"
        assert said("avoided_products", language) in parts["rows"][-1]["label"]
        matrix = answer["blocks"]["matrix"]
        assert "avoided_products" in [column["key"] for column in matrix["columns"]]


async def checked_pin_with_variant(
    context: ServerContext, system: ProductSystem, variant: str
) -> str:
    server = registered(context, reports)
    async with Client(server) as client:
        report_id = await created(client, "Variant pin")
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "create_report_source",
                {
                    "report_id": report_id,
                    "alias": "w",
                    "product_system_id": str(system.id),
                    "content_hash": state_of(system),
                    "variant": variant,
                    "reported_separately": {"stages": []},
                },
            )
    return json.loads(str(caught.value))["message"]


async def test_a_pin_under_a_missing_case_still_answers_the_avoided_products_choice(
    context: ServerContext,
) -> None:
    system = await stored(context, avoided_fixture("undecided_missing_variant"))
    refused = await checked_pin_with_variant(context, system, "ghost")
    assert "takes 3 avoided products" in refused and "lower the total" in refused


async def test_a_pin_under_a_stale_scenario_still_answers_the_avoided_products_choice(
    context: ServerContext,
) -> None:
    base = avoided_fixture("undecided_stale_scenario")
    scenario = Scenario(
        name="stale",
        overrides=[
            ExchangeOverride(
                exchange_id=base.process("incineration").exchanges[1].id, multiplier=2.0
            )
        ],
        base_hash="0" * 64,
    )
    system = await stored(context, base.model_copy(update={"scenarios": [scenario]}))
    refused = await checked_pin_with_variant(context, system, "stale")
    assert "takes 3 avoided products" in refused and "lower the total" in refused


async def credited_link_host(context: ServerContext) -> ProductSystem:
    """One host process taking a linked system that holds one avoided product of the fixture."""
    steel = BackgroundRef(database=FIXTURE_DB, id=FIXTURE_CODES["steel"])
    elec = BackgroundRef(database=FIXTURE_DB, id=FIXTURE_CODES["elec"])
    inner_process = Process(
        id=uuid.uuid4(),
        code="p",
        name="p",
        unit="unit",
        location="GLO",
        reference_product="p",
        exchanges=[
            Exchange(
                id=uuid.uuid4(),
                type="production",
                name="p",
                amount=1.0,
                unit="unit",
            ),
            Exchange(
                id=uuid.uuid4(),
                type="product",
                name="steel",
                amount=1.0,
                unit="kilogram",
                input=steel,
            ),
            Exchange(
                id=uuid.uuid4(),
                type="product",
                name="electricity avoided",
                amount=2.0,
                unit="kilowatt hour",
                input=elec,
                avoided=True,
            ),
        ],
    )
    inner = await stored(
        context,
        ProductSystem(
            id=uuid.uuid4(),
            name="credited_link",
            database=FIXTURE_DATABASE,
            processes=[inner_process],
            reference_process="p",
        ),
    )
    host_process = Process(
        id=uuid.uuid4(),
        code="h",
        name="h",
        unit="unit",
        location="GLO",
        reference_product="h",
        exchanges=[
            Exchange(
                id=uuid.uuid4(),
                type="production",
                name="h",
                amount=1.0,
                unit="unit",
            ),
            Exchange(
                id=uuid.uuid4(),
                type="product",
                name="p",
                amount=1.0,
                unit="unit",
                input=SystemRef(product_system_id=inner.id, at_hash=state_of(inner)),
            ),
        ],
    )
    return await stored(
        context,
        ProductSystem(
            id=uuid.uuid4(),
            name="credited_host_totals",
            database=FIXTURE_DATABASE,
            processes=[host_process],
            reference_process="h",
        ),
    )


async def test_a_counted_score_ignores_a_linked_credit_in_headline_and_comparison(
    context: ServerContext,
) -> None:
    host = await credited_link_host(context)
    source = await source_of(
        context,
        host,
        reported_separately=ReportedSeparately(avoided_products=True, stages=[], label=""),
    )
    document = await report_of(
        context,
        group_of(
            KeyResultBlock(id="headline", title="Headline", alias="w", method_id=GWP_ID),
            ComparisonBlock(id="scores", aliases=["w"], method_ids=[GWP_ID]),
            ContributionBlock(id="stage", alias="w", method_id=GWP_ID, by="stage"),
        ),
        sources=[source],
    )
    answer = await answered(context, document)
    headline = answer["blocks"]["headline"]["value"]
    cell = answer["blocks"]["scores"]["rows"][0]["cells"][0]
    total = answer["blocks"]["stage"]["total"]
    assert headline == pytest.approx(2.78)
    assert cell == pytest.approx(2.78)
    assert total == pytest.approx(2.78)


async def test_a_contribution_by_process_and_flow_counts_without_a_linked_credit(
    context: ServerContext,
) -> None:
    host = await credited_link_host(context)
    source = await source_of(
        context,
        host,
        reported_separately=ReportedSeparately(avoided_products=True, stages=[], label=""),
    )
    document = await report_of(
        context,
        group_of(
            KeyResultBlock(id="headline", title="Headline", alias="w", method_id=GWP_ID),
            ContributionBlock(id="processes", alias="w", method_id=GWP_ID, by="process"),
            ContributionBlock(id="flows", alias="w", method_id=GWP_ID, by="flow"),
        ),
        sources=[source],
    )
    answer = await answered(context, document)
    headline = answer["blocks"]["headline"]["value"]
    assert headline == pytest.approx(2.78)
    assert answer["blocks"]["processes"]["total"] == pytest.approx(headline)
    assert answer["blocks"]["flows"]["total"] == pytest.approx(headline)
