"""Record the API's answers over the synthetic fixture as JSON the page's tests read."""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

from fastmcp import Client, FastMCP
from mcp.types import CallToolResult, Implementation
from pydantic import SecretStr
from starlette.testclient import TestClient

from ecosemantic.compute.edits import add_scenario
from ecosemantic.compute.reports import row_key
from ecosemantic.local import build_context
from ecosemantic.mcp.context import ServerContext
from ecosemantic.mcp.panels import PANEL_KEY
from ecosemantic.mcp.server import build_server
from ecosemantic.model.direction import outgoing
from ecosemantic.model.entities import (
    Actor,
    Case,
    Exchange,
    ExchangeOverride,
    ExchangeType,
    Parameter,
    ParameterOverride,
    Process,
    ProductSystem,
    method_id,
    state_of,
)
from ecosemantic.model.refs import BackgroundRef, ElementaryFlowRef, ForegroundRef
from ecosemantic.ports.reports import (
    AttributionBlock,
    CaseBand,
    ComparisonBlock,
    ContributionBlock,
    GateBlock,
    KeyResultBlock,
    ModelGraphBlock,
    NamedGroup,
    NarrativeBlock,
    ParameterTableBlock,
    ProductImageBlock,
    ReportBlock,
    ReportDocument,
    ReportedSeparately,
    ResultFact,
    SensitivityBlock,
    SourceRef,
    SourceTableBlock,
    StageMatrixBlock,
    TakenTemplate,
)
from ecosemantic.ports.templates import taken
from ecosemantic.ports.types import (
    Account,
    InstallDraft,
    InstallPatch,
    InstallProgress,
    InstallTerms,
    Outcome,
    RequestDraft,
)
from ecosemantic.view.app import build_view

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ecosemantic.conformance.background import install_fixtures  # noqa: E402
from ecosemantic.conformance.data import (
    CODES,
    FIXTURE_BIO,
    FIXTURE_DATABASE,
    FIXTURE_DB,
    FLOW_IDS,
    GWP,
)
from ecosemantic.conformance.systems import ex, fixture_system, uid  # noqa: E402

FIXTURES = Path(__file__).resolve().parents[1] / "page" / "tests" / "fixtures"
GWP_ID = method_id(" > ".join(GWP))
NOWHERE = Path("/nonexistent-static")
PERSON = Actor(kind="person", name="Carlos")
AGENT = "fixture-agent"
CLIENT = {"name": "Claude Desktop", "version": "fixture"}
BAFU_TERMS = "BAFU release terms, fixture\n"
LOOPBACK = ("127.0.0.1", 50000)


def parameterised_system() -> ProductSystem:
    """The fixture widget with a literal and a formula parameter, a case and a scenario."""
    system = fixture_system().product_system
    assert system is not None
    widget = system.process("widget")
    widget.exchanges[3].formula = "frame_mass"
    system.parameters = [
        Parameter(name="frame_mass", value=0.25, unit="kilogram", description="frame per widget"),
        Parameter(name="frame_steel", formula="frame_mass * 2.4", unit="kilogram"),
    ]
    system.cases = [Case(name="heavy", description="a heavier frame", values={"frame_mass": 0.5})]
    changed, _ = add_scenario(
        system,
        name="lighter",
        description="a lighter frame and half the electricity",
        overrides=[
            ParameterOverride(name="frame_mass", value=0.2),
            ExchangeOverride(exchange_id=widget.exchanges[2].id, multiplier=0.5),
        ],
    )
    return changed


def words_system() -> ProductSystem:
    """A widget sending waste to a treatment and the landfill, avoiding a product and a waste."""
    steel = BackgroundRef(database=FIXTURE_DB, id=CODES["steel"])
    landfill = BackgroundRef(database=FIXTURE_DB, id=CODES["landfill"])
    co2 = ElementaryFlowRef(database=FIXTURE_BIO, id=FLOW_IDS["co2"])
    widget = Process(
        id=uid("fixture-act", "words-widget"),
        code="widget",
        name="widget assembly, in words",
        unit="unit",
        location="GLO",
        reference_product="widget",
        exchanges=[
            ex("words-widget", 0, "production", "widget", 1.0, "unit"),
            ex("words-widget", 1, "product", "steel", 0.5, "kilogram", steel),
            ex("words-widget", 2, "waste", "scrap", 0.25, "kilogram", ForegroundRef(code="sink")),
            ex("words-widget", 3, "waste", "scrap to landfill", 0.04, "kilogram", landfill),
            ex(
                "words-widget", 4, "product", "steel, avoided", 0.1, "kilogram", steel, avoided=True
            ),
            ex(
                "words-widget",
                5,
                "waste",
                "scrap, avoided",
                0.02,
                "kilogram",
                landfill,
                avoided=True,
            ),
            ex("words-widget", 6, "elementary", "Carbon dioxide, fossil", 0.1, "kilogram", co2),
        ],
    )
    sink = Process(
        id=uid("fixture-act", "words-sink"),
        code="sink",
        name="scrap treatment",
        unit="kilogram",
        location="GLO",
        reference_product="scrap",
        treats_waste=True,
        exchanges=[
            ex("words-sink", 0, "production", "scrap", 1.0, "kilogram"),
            ex("words-sink", 1, "elementary", "Carbon dioxide, fossil", 1.0, "kilogram", co2),
        ],
    )
    return ProductSystem(
        id=uid("fixture-product_system", "words"),
        name="words",
        database=FIXTURE_DATABASE,
        processes=[widget, sink],
        reference_process="widget",
    )


def recorded_directions() -> list[dict[str, object]]:
    """One row for each exchange word, with the side the core's outgoing rule gives it."""
    words: list[tuple[ExchangeType, bool, bool]] = [
        ("production", False, False),
        ("production", False, True),
        ("product", False, False),
        ("product", True, False),
        ("waste", False, False),
        ("waste", True, False),
    ]
    return [
        {
            "type": kind,
            "avoided": avoided,
            "treats_waste": treats,
            "leaves": outgoing(kind, avoided=avoided, treats_waste=treats),
        }
        for kind, avoided, treats in words
    ]


def unfinished_system() -> ProductSystem:
    """A product system whose one process draws nothing, so validation fails."""
    stub = Process(
        id=uid("fixture-act", "stub"),
        code="stub",
        name="stub",
        unit="unit",
        location="GLO",
        reference_product="stub",
        exchanges=[
            Exchange(
                id=uid("fixture-ex", "stub", "0"),
                type="production",
                name="stub",
                amount=1.0,
                unit="unit",
            )
        ],
    )
    return ProductSystem(
        id=uid("fixture-product_system", "unfinished"),
        name="unfinished",
        database=FIXTURE_DATABASE,
        processes=[stub],
    )


async def store_systems(context: ServerContext) -> tuple[str, str]:
    """Store both systems, an open request and a resolved one; answer both ids."""
    system = parameterised_system()
    await context.storage.put_product_system(system, context.actor, "created")
    stored = await context.storage.get_product_system(system.id)
    assert stored.hash is not None
    await context.storage.post_request(
        system.id,
        RequestDraft(
            actor=PERSON,
            kind="return",
            at_hash=stored.hash,
            message="recheck the lorry distance",
        ),
    )
    edit = await context.storage.post_request(
        system.id,
        RequestDraft(
            actor=PERSON,
            kind="edit",
            at_hash=stored.hash,
            message="use recycled steel in the frame",
            entity="process",
            entity_id="frame",
        ),
    )
    await context.storage.resolve_request(
        system.id,
        edit.id,
        Outcome(
            timestamp=datetime.now(UTC),
            actor=context.actor,
            resolution="overridden",
            message="the supplier certifies no recycled content",
        ),
    )
    unfinished = unfinished_system()
    await context.storage.put_product_system(unfinished, context.actor, "created")
    return str(system.id), str(unfinished.id)


async def store_report(
    context: ServerContext,
    system_id: str,
    avoided: ProductSystem,
    template: TakenTemplate,
) -> str:
    """Store one report pinning the recorded system and its lighter variant in one group, holding
    its prose, its source table, its comparison table, its impact by process drawn as bars, its
    difference by stage drawn as a waterfall and as its steps, its cases drawn as points, its
    distribution and a gate; answer its id."""
    held = await context.storage.get_product_system(uuid.UUID(system_id))
    avoided_held = await context.storage.get_product_system(avoided.id)
    electricity, steel = (row_key(CODES[name]) for name in ("elec", "steel"))
    prose = NarrativeBlock(
        id="read",
        title="What the footprint is made of",
        body=(
            "Electricity and steel make "
            f"{{{{sum(share:processes:{electricity},share:processes:{steel})}}}}"
            " of the footprint."
        ),
    )
    document = ReportDocument(
        id=uuid.uuid4(),
        title="Widget study",
        description="The fixture widget, pinned as it was read",
        template=template,
        sources=[
            SourceRef(
                alias="widget",
                product_system_id=held.id,
                content_hash=state_of(held),
                role="reference",
                reported_separately=ReportedSeparately(stages=[]),
            ),
            SourceRef(
                alias="lighter",
                product_system_id=held.id,
                content_hash=state_of(held),
                variant="lighter",
                role="case",
                reported_separately=ReportedSeparately(stages=[]),
            ),
            SourceRef(
                alias="avoided",
                label="Words reported separately",
                product_system_id=avoided_held.id,
                content_hash=state_of(avoided_held),
                reported_separately=ReportedSeparately(avoided_products=True, stages=[], label=""),
            ),
            SourceRef(
                alias="counted",
                label="Words counted",
                product_system_id=avoided_held.id,
                content_hash=state_of(avoided_held),
                reported_separately=ReportedSeparately(avoided_products=False, stages=[], label=""),
            ),
        ],
        groups=[
            NamedGroup(
                id="findings",
                title="Findings",
                description="What the sources say",
                blocks=[
                    prose,
                    SourceTableBlock(id="sources", title="Sources"),
                    ComparisonBlock(
                        id="scores",
                        show_as="chart",
                        aliases=["widget"],
                        method_ids=[GWP_ID],
                    ),
                    StageMatrixBlock(
                        id="matrix",
                        title="Results by stage",
                        alias="widget",
                        method_ids=[GWP_ID],
                    ),
                    ParameterTableBlock(
                        id="parameters",
                        title="Parameters",
                        alias="widget",
                    ),
                    ContributionBlock(
                        id="processes",
                        alias="widget",
                        method_id=GWP_ID,
                        by="process",
                    ),
                    AttributionBlock(
                        id="difference",
                        title="What the lighter case changes",
                        base_alias="widget",
                        other_alias="lighter",
                        method_id=GWP_ID,
                        by="stage",
                    ),
                    AttributionBlock(
                        id="stages",
                        title="What the lighter case changes, step by step",
                        base_alias="widget",
                        other_alias="lighter",
                        method_id=GWP_ID,
                        by="stage",
                        show_as="table",
                    ),
                    ComparisonBlock(
                        id="cases",
                        title="The cases against the widget base",
                        show_as="chart",
                        aliases=["widget", "lighter"],
                        method_ids=[GWP_ID],
                        base="widget",
                        bands=[
                            CaseBand(
                                title="Lighter frame",
                                note="A lighter frame and half the electricity",
                                aliases=["lighter"],
                            )
                        ],
                    ),
                    SensitivityBlock(
                        id="spread",
                        title="The spread of the widget run",
                        alias="widget",
                        mode="monte_carlo",
                        run_id=uuid.uuid4(),
                        draw="distribution",
                    ),
                    GateBlock(id="gate", checks=["hash_currency", "source_states"]),
                ],
            )
        ],
    )
    await context.reports.put_report(document, PERSON, "created the report", base=None)
    return str(document.id)


async def store_opening(context: ServerContext, report_id: str) -> None:
    """Pin the staged widget for the reading view after recording the unstaged model and check."""
    from tests.ports.test_images import png

    report = await context.reports.get_report(uuid.UUID(report_id))
    document = report.document
    source = document.sources[0]
    system = await context.storage.get_product_system(source.product_system_id)
    system.process("frame").metadata["life_cycle_stage"] = "Frame production"
    system.process("widget").metadata["life_cycle_stage"] = "Assembly"
    await context.storage.put_product_system(system, PERSON, "named the stages")
    staged = await context.storage.get_product_system(system.id)
    document.sources = [
        SourceRef(
            alias=one.alias,
            product_system_id=system.id,
            content_hash=state_of(staged),
            variant=one.variant,
            quantity=one.quantity,
            role=one.role,
            label=one.label,
            reported_separately=one.reported_separately,
            metadata=(
                {"declared_unit": "one finished widget", "boundary": "Cradle to gate"}
                if at == 0
                else one.metadata
            ),
        )
        if one.product_system_id == system.id
        else one
        for at, one in enumerate(document.sources)
    ]
    opening = NamedGroup(
        id="opening",
        title="Overview",
        place="opening",
        blocks=[
            KeyResultBlock(
                id="result",
                title="Carbon footprint",
                alias=source.alias,
                method_id=GWP_ID,
                per="declared_unit",
                facts=[ResultFact(label="Boundary", key="boundary")],
            ),
            ModelGraphBlock(
                id="model", title="Widget stages", alias=source.alias, method_id=GWP_ID
            ),
            ProductImageBlock(
                id="photo", title="Finished widget", alt="A red widget", credit="Fixture studio"
            ),
        ],
    )
    document.groups.insert(0, opening)
    document.images["photo"] = await context.reports.put_image(document.id, png(160, 120))
    await context.reports.put_report(document, PERSON, "added the opening", base=report.seq)


async def pin_distribution_run(
    context: ServerContext, client: TestClient, system_id: str, report_id: str
) -> None:
    """Start a finished run at the staged system and pin it in the report's distribution."""
    base = f"/api/product-systems/{system_id}"
    started = client.post(
        f"{base}/runs",
        json={"method_id": GWP_ID, "monte_carlo": {"n": 12, "n_min": 1, "seed": 12345}},
    ).json()
    run_id = started["value"]["id"]
    finished_run(client, run_id)
    report = await context.reports.get_report(uuid.UUID(report_id))
    document = report.document

    def pinned(block: ReportBlock) -> ReportBlock:
        if isinstance(block, SensitivityBlock):
            return block.model_copy(update={"run_id": uuid.UUID(run_id)})
        return block

    groups = [
        group.model_copy(update={"blocks": [pinned(block) for block in group.blocks]})
        for group in document.groups
    ]
    await context.reports.put_report(
        document.model_copy(update={"groups": groups}),
        PERSON,
        "pinned the distribution run",
        base=report.seq,
    )


async def store_retired_report(context: ServerContext) -> str:
    """Store the report the page lists as deleted; answer its id."""
    document = ReportDocument(
        id=uuid.uuid4(),
        title="Retired study",
        description="A study the fixture removed",
    )
    await context.reports.put_report(document, PERSON, "created the report", base=None)
    return str(document.id)


async def store_unwritten_report(context: ServerContext, report_id: str) -> str:
    """Store a report whose one text waits to be written, on the recorded report's sources;
    answer its id."""
    recorded = await context.reports.get_report(uuid.UUID(report_id))
    held = recorded.document
    document = ReportDocument(
        id=uuid.uuid4(),
        title="Unwritten study",
        description="A study whose text is still to be written",
        template=held.template,
        sources=held.sources,
        groups=[
            NamedGroup(
                id="findings",
                title="Findings",
                description="What the sources say",
                blocks=[
                    NarrativeBlock(
                        id="about",
                        title="What the footprint is made of",
                        prompt="Write about the mix.",
                    )
                ],
            )
        ],
    )
    await context.reports.put_report(document, PERSON, "created the report", base=None)
    return str(document.id)


def store_templates(client: TestClient) -> str:
    """Create two templates; answer the id of the first."""
    outline = {
        "methods": ["gwp: Climate change", "water: Water use"],
        "groups": [
            {
                "id": "appendix",
                "title": "Appendix",
                "description": "",
                "place": "section",
                "entries": [
                    {
                        "kind": "source_table",
                        "id": "source_list",
                        "title": "Source list",
                        "width": "full",
                    },
                    {
                        "kind": "stage_matrix",
                        "id": "water_by_stage",
                        "title": "Water by stage",
                        "width": "full",
                        "digits": 3,
                        "alias": "@base",
                        "method_ids": ["@method2"],
                        "stages": None,
                        "labels": {},
                        "total": True,
                    },
                ],
            }
        ],
    }
    made = client.post(
        "/api/report-templates",
        json={
            "actor": PERSON.name,
            "name": "Firm report",
            "description": "The firm's sections",
            "language": "en",
            "look": "plain",
            "outline": outline,
        },
    )
    assert made.status_code == 201, made.text
    template_id = made.json()["value"]["id"]
    other = client.post(
        "/api/report-templates",
        json={
            "actor": PERSON.name,
            "name": "Brief report",
            "description": "A short briefing",
            "language": "en",
            "look": "briefing",
            "outline": {"methods": [], "groups": []},
        },
    )
    assert other.status_code == 201, other.text
    return template_id


def finished_run(client: TestClient, run_id: str) -> dict[str, object]:
    """The run's answer once it is no longer open."""
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        answer = client.get(f"/api/runs/{run_id}").json()
        if not answer["value"]["open"]:
            return answer
        time.sleep(0.2)
    raise TimeoutError(f"run {run_id} did not settle")


async def record_installs(context: ServerContext) -> None:
    """Hold an ecoinvent account and write one install, stopped at its terms, into the record store
    directly, so the recorded answers carry a held kind and an install without a process."""
    context.credentials["ecoinvent"] = Account(username="fixture", password=SecretStr("fixture"))
    context.client.update(CLIENT)
    licence = context.data_dir / "installs" / "bafu-terms.txt"
    licence.parent.mkdir(parents=True, exist_ok=True)
    licence.write_text(BAFU_TERMS, encoding="utf-8")
    posted = await context.installs.post_install(
        InstallDraft(source="bafu", actor=PERSON, version="2026-v1")
    )
    await context.installs.update_install(
        posted.id,
        InstallPatch(
            status="terms",
            progress=InstallProgress(step="fetching the terms"),
            terms=InstallTerms(licence=str(licence), citation="BAFU 2026-v1, openLCA Nexus"),
            finished_at=datetime.now(UTC),
        ),
    )


def record(
    client: TestClient,
    system_id: str,
    unfinished_id: str,
    report_id: str,
    retired_id: str,
) -> dict[str, object]:
    """Every answer the page's tests read, keyed by fixture name."""
    base = f"/api/product-systems/{system_id}"
    retired = client.post(
        f"/api/reports/{retired_id}/delete", json={"actor": PERSON.name, "base": 1}
    )
    assert retired.status_code == 200, retired.text
    recorded: dict[str, object] = {
        "databases": client.get("/api/databases").json(),
        "sources": client.get("/api/sources").json(),
        "installs": client.get("/api/installs").json(),
        "credentials": client.get("/api/credentials").json(),
        "server": client.get("/api/server").json(),
        "monte_carlo": client.get("/api/monte-carlo").json(),
        "vocabulary_impact_methods": client.get(
            f"/api/databases/{FIXTURE_DB}/vocabulary/impact_methods"
        ).json(),
        "vocabulary_compartments": client.get(
            f"/api/databases/{FIXTURE_DB}/vocabulary/compartments"
        ).json(),
        "search_processes": client.get(
            f"/api/databases/{FIXTURE_DB}/processes", params={"query": "steel"}
        ).json(),
        "search_methods": client.get(
            f"/api/databases/{FIXTURE_DB}/methods", params={"query": "GWP"}
        ).json(),
        "search_elementary_flows": client.get(
            f"/api/databases/{FIXTURE_DB}/elementary-flows", params={"query": "carbon"}
        ).json(),
        "explorer_summary": client.get(f"/api/databases/{FIXTURE_DB}/summary").json(),
        "explorer_schemes": client.get(f"/api/databases/{FIXTURE_DB}/classifications").json(),
        "explorer_tree": client.get(
            f"/api/databases/{FIXTURE_DB}/classifications/ISIC%20rev.4%20ecoinvent"
        ).json(),
        "explorer_processes": client.get(
            f"/api/databases/{FIXTURE_DB}/classifications/ISIC%20rev.4%20ecoinvent/processes",
            params={"node": "24"},
        ).json(),
        "explorer_compartments": client.get(f"/api/databases/{FIXTURE_DB}/compartments").json(),
        "explorer_flows": client.get(
            f"/api/databases/{FIXTURE_DB}/compartments/air/flows",
            params={"sub_compartment": "urban air close to ground"},
        ).json(),
        "explorer_methods": client.get(f"/api/databases/{FIXTURE_DB}/impact-methods").json(),
        "explorer_factors": client.get(
            f"/api/databases/{FIXTURE_DB}/impact-methods/{GWP_ID}/factors"
        ).json(),
        "elementary_flow": client.get(
            f"/api/databases/{FIXTURE_BIO}/elementary-flows/{FLOW_IDS['water_in']}"
        ).json(),
        "elementary_flows": client.post(
            f"/api/databases/{FIXTURE_DB}/elementary-flows/read",
            json={"ids": list(FLOW_IDS.values())},
        ).json(),
        "systems": client.get("/api/product-systems").json(),
        "reports_deleted": client.get("/api/reports", params={"deleted": "true"}).json(),
        "report_check": client.get(f"/api/reports/{report_id}/check").json(),
        "home": client.get("/api/home").json(),
        "system": client.get(base).json(),
        "parameters": client.get(f"{base}/parameters").json(),
        "log": client.get(f"{base}/log").json(),
        "validation": client.get(f"{base}/validation").json(),
        "validation_errors": client.get(f"/api/product-systems/{unfinished_id}/validation").json(),
        "anchors": client.get(f"{base}/anchors").json(),
        "anchors_unfinished": client.get(f"/api/product-systems/{unfinished_id}/anchors").json(),
        "layout": client.get(f"{base}/layout").json(),
        "requests": client.get(f"{base}/requests").json(),
        "impact": client.post(
            f"{base}/impact", json={"impact_method": GWP[1], "variants": []}
        ).json(),
        "impact_monte_carlo": client.post(
            f"{base}/impact",
            json={
                "impact_method": GWP[1],
                "variants": ["heavy", "lighter"],
                "monte_carlo": {"n_min": 6, "n_max": 8, "rel_se_target": 0.05, "seed": 12345},
            },
        ).json(),
        "contributions_process": client.post(
            f"{base}/contributions", json={"method_id": GWP_ID, "by": "process"}
        ).json(),
        "contributions_flow": client.post(
            f"{base}/contributions", json={"method_id": GWP_ID, "by": "flow"}
        ).json(),
        "contributions_path": client.post(
            f"{base}/contributions", json={"method_id": GWP_ID, "by": "path", "max_level": 2}
        ).json(),
        "contributions_stage": client.post(
            f"{base}/contributions", json={"method_id": GWP_ID, "by": "stage"}
        ).json(),
        "inventory": client.post(f"{base}/inventory", json={"limit": 50}).json(),
        "error_not_found": client.get(
            "/api/product-systems/00000000-0000-4000-8000-000000000000"
        ).json(),
    }
    hits = recorded["search_processes"]
    assert isinstance(hits, dict)
    ref = hits["items"][0]["ref"]["id"]
    recorded["background_process"] = client.get(
        f"/api/databases/{FIXTURE_DB}/processes/{ref}"
    ).json()
    for name, code in (("background_landfill", "landfill"), ("background_board", "board")):
        recorded[name] = client.get(f"/api/databases/{FIXTURE_DB}/processes/{CODES[code]}").json()
    started = client.post(
        f"{base}/runs",
        json={"method_id": GWP_ID, "monte_carlo": {"n": 6, "n_min": 1, "seed": 12345}},
    ).json()
    recorded["run"] = finished_run(client, started["value"]["id"])
    recorded["runs"] = client.get(f"{base}/runs").json()
    return recorded


async def agent_at_work(server: FastMCP) -> tuple[str, int, int]:
    """An agent builds a system through the tools, leaving a trail a search led, a trail a
    calculation led, and an open trail with a failed read; answer the system's id and the seqs
    of the two entries."""
    agent = Client(server, client_info=Implementation(name=AGENT, version="1"))
    async with agent as session:
        made = await session.call_tool(
            "create_product_system", {"name": "bottle", "database": FIXTURE_DB}
        )
        system_id = made.structured_content["value"]["id"]
        await session.call_tool(
            "create_process",
            {
                "product_system_id": system_id,
                "code": "bottle",
                "name": "bottle",
                "unit": "kilogram",
                "reference_product": "bottle",
            },
        )
        await session.call_tool(
            "update_product_system",
            {"product_system_id": system_id, "reference_process": "bottle"},
        )
        hits = await session.call_tool(
            "search_processes", {"database": FIXTURE_DB, "query": "steel"}
        )
        chosen = hits.structured_content["items"][0]["ref"]["id"]
        await session.call_tool(
            "get_background_process", {"database": FIXTURE_DB, "process_id": chosen}
        )
        linked = await session.call_tool(
            "create_exchange",
            {
                "product_system_id": system_id,
                "code": "bottle",
                "type": "product",
                "amount": 0.5,
                "input": {"kind": "background", "database": FIXTURE_DB, "id": chosen},
            },
        )
        methods = await session.call_tool(
            "search_methods", {"database": FIXTURE_DB, "query": "climate"}
        )
        await session.call_tool(
            "calculate_impact",
            {
                "product_system_id": system_id,
                "method_id": methods.structured_content["items"][0]["id"],
            },
        )
        edited = await session.call_tool(
            "update_exchange",
            {
                "product_system_id": system_id,
                "exchange_id": linked.structured_content["value"]["id"],
                "amount": 0.6,
            },
        )
        await session.call_tool(
            "search_processes", {"database": FIXTURE_DB, "query": "electricity"}
        )
        await session.call_tool(
            "get_background_process",
            {"database": FIXTURE_DB, "process_id": "missing"},
            raise_on_error=False,
        )
    return (
        system_id,
        linked.structured_content["entry"]["seq"],
        edited.structured_content["entry"]["seq"],
    )


def record_activity(
    client: TestClient, system_id: str, searched: int, computed: int
) -> dict[str, object]:
    """The agents, the agent's calls, its system, that system's log, the two trails, the open
    trail, the calculations the record holds for the system, and its calculation run again over
    the edited system. The calculations are read before that rerun, which is itself recorded as
    a calculation the page made."""
    base = f"/api/product-systems/{system_id}"
    calls = client.get("/api/activity", params={"agent": AGENT}).json()
    impact = next(call for call in calls["value"] if call["effect"] == "compute")
    return {
        "agents": client.get("/api/agents").json(),
        "calls": calls,
        "agent_system": client.get(base).json(),
        "agent_log": client.get(f"{base}/log").json(),
        "trail": client.get(f"{base}/log/{searched}/trail").json(),
        "trail_compute": client.get(f"{base}/log/{computed}/trail").json(),
        "open_trail": client.get(f"/api/agents/{AGENT}/trail").json(),
        "calculations": client.get(f"{base}/calculations").json(),
        "rerun": client.post(f"/api/activity/{impact['id']}/rerun").json(),
    }


def panel_fixture(answered: CallToolResult, *, holds_content: bool) -> dict[str, object]:
    """One answer a host hands a chat's panel: the panel entry of the tool's metadata and, where
    the fixture holds one, the tool's structured content."""
    assert answered.meta is not None
    held: dict[str, object] = {"_meta": {PANEL_KEY: answered.meta[PANEL_KEY]}}
    if holds_content:
        return {"structuredContent": answered.structured_content, **held}
    return held


async def record_panels(
    server: FastMCP, system_id: str, words_id: str, report_id: str, draft_report_id: str
) -> dict[str, object]:
    """The five answers a chat's panels draw and the tool each comes from: `panel_impact` from
    `calculate_impact` with one variant under a Monte Carlo block and no samples, so each
    category carries its histogram, beside `panel_impact_one` under one method alone and
    `panel_impact_cases` in the heavy case with no draws; `panel_contribution` from
    `contribution_analysis` by process under one method; `panel_comparison` from
    `compare_product_systems` of the system at its base and in the heavy case under one method;
    `panel_inventory` from `calculate_inventory` of its first five rows; and `panel_report`
    from `get_report`, holding metadata alone since `report.json` is its structured content;
    beside them `panel_contribution_stage` and `panel_contribution_path`,
    `panel_contribution_avoided` over the system that lists an avoided product, and
    `panel_inventory_more` of one row at a time; and `panel_report_draft` from `get_report`
    of the report whose one text waits to be written."""
    chat = Client(
        server, client_info=Implementation(name=CLIENT["name"], version=CLIENT["version"])
    )
    async with chat as session:
        impact = await session.call_tool(
            "calculate_impact",
            {
                "product_system_id": system_id,
                "impact_method": GWP[1],
                "variants": ["heavy"],
                "monte_carlo": {
                    "n_min": 6,
                    "n_max": 8,
                    "rel_se_target": 0.05,
                    "seed": 12345,
                },
            },
        )
        impact_one = await session.call_tool(
            "calculate_impact",
            {"product_system_id": system_id, "method_id": GWP_ID},
        )
        impact_cases = await session.call_tool(
            "calculate_impact",
            {
                "product_system_id": system_id,
                "method_id": GWP_ID,
                "variants": ["heavy"],
            },
        )
        contribution = await session.call_tool(
            "contribution_analysis",
            {"product_system_id": system_id, "by": "process", "method_id": GWP_ID},
        )
        contribution_stage = await session.call_tool(
            "contribution_analysis",
            {"product_system_id": system_id, "by": "stage", "method_id": GWP_ID},
        )
        contribution_path = await session.call_tool(
            "contribution_analysis",
            {"product_system_id": system_id, "by": "path", "method_id": GWP_ID},
        )
        contribution_avoided = await session.call_tool(
            "contribution_analysis",
            {"product_system_id": words_id, "by": "stage", "method_id": GWP_ID},
        )
        comparison = await session.call_tool(
            "compare_product_systems",
            {
                "sources": [
                    {"alias": "base", "product_system_id": system_id},
                    {
                        "alias": "heavy",
                        "product_system_id": system_id,
                        "variant": "heavy",
                    },
                ],
                "method_ids": [GWP_ID],
            },
        )
        inventory = await session.call_tool(
            "calculate_inventory", {"product_system_id": system_id, "limit": 5}
        )
        inventory_more = await session.call_tool(
            "calculate_inventory", {"product_system_id": system_id, "limit": 1}
        )
        report = await session.call_tool("get_report", {"report_id": report_id})
        report_draft = await session.call_tool("get_report", {"report_id": draft_report_id})
    return {
        "panel_impact": panel_fixture(impact, holds_content=True),
        "panel_impact_one": panel_fixture(impact_one, holds_content=True),
        "panel_impact_cases": panel_fixture(impact_cases, holds_content=True),
        "panel_contribution": panel_fixture(contribution, holds_content=True),
        "panel_contribution_stage": panel_fixture(contribution_stage, holds_content=True),
        "panel_contribution_path": panel_fixture(contribution_path, holds_content=True),
        "panel_contribution_avoided": panel_fixture(contribution_avoided, holds_content=True),
        "panel_comparison": panel_fixture(comparison, holds_content=True),
        "panel_inventory": panel_fixture(inventory, holds_content=True),
        "panel_inventory_more": panel_fixture(inventory_more, holds_content=True),
        "panel_report": panel_fixture(report, holds_content=False),
        "panel_report_draft": panel_fixture(report_draft, holds_content=True),
    }


async def record_fixtures(context: ServerContext) -> dict[str, object]:
    """Store the recorded systems in the context's storage, let an agent work, and answer every
    recorded route."""
    system_id, unfinished_id = await store_systems(context)
    await record_installs(context)
    words = words_system()
    await context.storage.put_product_system(words, context.actor, "created")
    retired_id = await store_retired_report(context)
    server = build_server(context)
    agent_system, searched, computed = await agent_at_work(server)
    with TestClient(build_view(context, server, static=NOWHERE), client=LOOPBACK) as client:
        template_id = store_templates(client)
        stored_template = await context.templates.get(uuid.UUID(template_id))
        report_id = await store_report(context, system_id, words, taken(stored_template))
        recorded = record(client, system_id, unfinished_id, report_id, retired_id)
        activity = record_activity(client, agent_system, searched, computed)
        await store_opening(context, report_id)
        await pin_distribution_run(context, client, system_id, report_id)
        recorded["report_check"] = client.get(f"/api/reports/{report_id}/check").json()
        recorded["reports"] = client.get("/api/reports").json()
        recorded["report"] = client.get(f"/api/reports/{report_id}").json()
        recorded["report_templates"] = client.get("/api/report-templates").json()
        recorded["report_template"] = client.get(
            f"/api/report-templates/{template_id}", params={"revision": 1}
        ).json()
        seq = client.get(f"/api/reports/{report_id}").json()["value"]["seq"]
        sections = client.post(
            f"/api/reports/{report_id}/template-sections",
            json={"actor": PERSON.name, "base": seq, "method_ids": [GWP_ID]},
        )
        assert sections.status_code == 200, sections.text
        recorded["template_sections"] = sections.json()
        recorded["words"] = client.get(f"/api/product-systems/{words.id}").json()
        recorded["contributions_words"] = client.post(
            f"/api/product-systems/{words.id}/contributions",
            json={"method_id": GWP_ID, "by": "stage"},
        ).json()
    draft_report_id = await store_unwritten_report(context, report_id)
    recorded["directions"] = recorded_directions()
    return {
        **recorded,
        **activity,
        **await record_panels(server, system_id, str(words.id), report_id, draft_report_id),
    }


async def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        data_dir = Path(tmp) / "data"
        systems_dir = Path(tmp) / "systems"
        data_dir.mkdir()
        systems_dir.mkdir()
        install_fixtures(data_dir, Path(tmp))
        context = build_context(data_dir, systems_dir)
        recorded = await record_fixtures(context)
        context.close()
    FIXTURES.mkdir(parents=True, exist_ok=True)
    for name, payload in recorded.items():
        (FIXTURES / f"{name}.json").write_text(
            json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    print(f"wrote {len(recorded)} fixtures to {FIXTURES}")


if __name__ == "__main__":
    asyncio.run(main())
