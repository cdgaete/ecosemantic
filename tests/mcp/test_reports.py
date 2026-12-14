from __future__ import annotations

import dataclasses
import io
import json
import uuid
import zipfile
from pathlib import Path

import pytest
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError

from ecosemantic.compute.reports import FigureRun, HydratedGate, HydratedNarrative, HydratedTable
from ecosemantic.conformance.data import FIXTURE_DATABASE, FIXTURE_DB, GWP, WATER
from ecosemantic.conformance.systems import fixture_system, frame_system, widget_linking
from ecosemantic.errors import Conflict
from ecosemantic.mcp import parameters, reports, systems
from ecosemantic.mcp.context import ServerContext
from ecosemantic.mcp.hydration import (
    Hydrating,
    hydrate_report,
    hydrate_source,
    narrative_values,
)
from ecosemantic.model.canonical import base_pin
from ecosemantic.model.entities import (
    Actor,
    ExchangeOverride,
    ProductSystem,
    Scenario,
    method_id,
    state_of,
)
from ecosemantic.model.refs import DemandItem, ForegroundRef
from ecosemantic.ports.brand import Brand, LogoKind
from ecosemantic.ports.reports import (
    AttributionBlock,
    ComparisonBlock,
    ContributionBlock,
    GateBlock,
    NamedGroup,
    NarrativeBlock,
    ReportDocument,
    RollupBlock,
    SensitivityBlock,
    SourceRef,
    SourceTableBlock,
    moved_report,
    report_deleted_already,
    report_is_deleted,
)
from ecosemantic.ports.types import (
    Drawn,
    DrawnCount,
    MonteCarloCategory,
    MonteCarloConfig,
    MonteCarloResult,
    MonteCarloSummary,
    ProductSystemSummary,
    Run,
    RunDraft,
    RunPatch,
)
from tests.memory_brand import MemoryBrand
from tests.memory_runs import MemoryRuns
from tests.memory_storage import MemoryStorage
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


async def test_a_source_read_at_its_pin_answers_every_field_of_the_version(
    context: ServerContext, linked_stored: tuple[ProductSystem, ProductSystem]
) -> None:
    widget, frame = linked_stored
    source = await source_of(context, widget, role="baseline", quantity=2.0)
    hydrating = await hydrate_source(context, source, source.alias)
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
    assert hydrating.treatments == frozenset()
    assert GWP_ID in hydrating.methods


async def test_a_source_the_store_holds_no_system_for_answers_system_missing(
    context: ServerContext,
) -> None:
    source = SourceRef(alias="gone", product_system_id=uuid.uuid4(), content_hash="0" * 64)
    held = (await hydrate_source(context, source, source.alias)).source
    assert (held.state, held.current, held.name) == ("system_missing", False, None)
    assert held.reason == f"the store holds no product system {source.product_system_id}"


async def test_a_source_pinning_a_hash_the_log_never_reached_answers_version_missing(
    context: ServerContext, linked_stored: tuple[ProductSystem, ProductSystem]
) -> None:
    widget, _frame = linked_stored
    stored_widget = await context.storage.get_product_system(widget.id)
    source = SourceRef(alias="w", product_system_id=widget.id, content_hash="0" * 64)
    held = (await hydrate_source(context, source, source.alias)).source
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
    held = (await hydrate_source(context, source, source.alias)).source
    assert held.state == "variant_missing"
    assert held.reason is not None and "names no scenario or case 'ghost'" in held.reason


async def test_a_source_naming_a_scenario_pinned_to_a_moved_base_answers_variant_stale(
    context: ServerContext, moved: tuple[ProductSystem, ProductSystem]
) -> None:
    _first, system = moved
    source = await source_of(context, system, variant="double_steel")
    held = (await hydrate_source(context, source, source.alias)).source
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
    held = (await hydrate_source(context, source, source.alias)).source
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
    held = (await hydrate_source(context, source, source.alias)).source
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
    held = (await hydrate_source(context, source, source.alias)).source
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
    held = (await hydrate_source(context, source, source.alias)).source
    assert held.state == "other_build"
    assert held.reason == (
        "rebuilding name a build of fixture other than the installed build ab4a4851ae4b"
    )


async def test_a_source_naming_no_reference_process_answers_no_reference_process(
    context: ServerContext,
) -> None:
    system = renamed(frame_system().model_copy(update={"reference_process": None}), "unitless")
    kept = await stored(context, system)
    source = SourceRef(alias="w", product_system_id=kept.id, content_hash=state_of(kept))
    held = (await hydrate_source(context, source, source.alias)).source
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
    assert why.reason == (
        "attributing a difference to the matrices is a calculation the calculation port "
        "does not offer"
    )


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


def a_result(median: float) -> MonteCarloResult:
    """A finished run's result: one category of three draws around this median."""
    return MonteCarloResult(
        database=FIXTURE_DATABASE,
        n=3,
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
                    n=3,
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
) -> Run:
    """A run of the source's system, queued at the hash and demand given."""
    return await context.runs.post_run(
        RunDraft(
            product_system_id=held.source.product_system_id,
            at_hash=at_hash if at_hash is not None else held.source.content_hash,
            demand=held.items if demand is None else demand,
            methods=[held.methods[GWP_ID]],
            config=MonteCarloConfig(n=3),
        )
    )


async def test_a_sensitivity_block_reads_the_categories_of_a_finished_run(
    running: ServerContext,
    widget_and_frame: tuple[SourceRef, SourceRef],
) -> None:
    widget, _frame = widget_and_frame
    held = await hydrate_source(running, widget, widget.alias)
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
    held = await hydrate_source(running, widget, widget.alias)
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
        ),
        sources=[widget, gone],
    )
    hydrated = await hydrate_report(context, await context.reports.get_report(document.id))
    roll = hydrated.blocks["roll"]
    assert isinstance(roll, HydratedTable)
    assert roll.state == "unavailable" and roll.rows == []
    assert roll.reason == f"gone is system_missing; the database holds no method {GWP_ID}"
    parts = hydrated.blocks["parts"]
    assert isinstance(parts, HydratedTable)
    assert parts.state == "unavailable" and parts.rows == []
    assert parts.reason == (
        f"gone is system_missing: the store holds no product system {gone.product_system_id}"
    )
    unknown = hydrated.blocks["unknown"]
    assert isinstance(unknown, HydratedTable)
    assert unknown.state == "unavailable" and unknown.rows == []
    assert unknown.reason == "w is ok; the database holds no method m_0000000000"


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
            "footnote": "gwp > climate change > GWP100 · fixture",
            "chart": None,
            "table": True,
            "width": "full",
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
        },
    ]
    check = value["check"]
    assert (check["passed"], check["sources_current"]) == (True, 2)
    assert [gate["id"] for gate in check["gates"]] == ["gate"]
    assert checked.structured_content["value"] == check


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


async def pinned(client: Client, report_id: str, source: SourceRef, alias: str = "w") -> None:
    """A source the tools pinned into the report under this alias."""
    await client.call_tool(
        "create_report_source",
        {
            "report_id": report_id,
            "alias": alias,
            "product_system_id": str(source.product_system_id),
        },
    )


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
            "name at least one of title, description, look or cover"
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
    assert started.structured_content["value"]["document"]["look"] == "plain"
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
        "looks": ["declaration", "plain", "technical"],
    }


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
    assert refused["message"] == ("no look sepia; this server holds declaration, plain, technical")
    assert held.structured_content["value"]["document"]["look"] == "plain"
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
        "looks": ["declaration", "plain", "technical"],
    }
    assert rewritten.structured_content["value"]["look"] == "sepia"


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
        assert json.loads(written["json"])["schema"] == 1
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
    assert refused["message"] == "no look sepia; this server holds declaration, plain, technical"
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
