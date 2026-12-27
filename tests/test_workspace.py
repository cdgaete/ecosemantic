from __future__ import annotations

import asyncio
import dataclasses
import getpass
import inspect
import json
import math
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastmcp import Client

from ecosemantic import workspace as python_api
from ecosemantic.conformance.data import FIXTURE_DB, GWP
from ecosemantic.errors import Invalid, NotFound, NotSupported
from ecosemantic.local import build_context
from ecosemantic.mcp import (
    calculation,
    copies,
    discovery,
    graph,
    installs,
    modelling,
    parameters,
    reports,
    requests,
    runs,
    systems,
    tables,
    templates,
    view,
)
from ecosemantic.mcp.server import ROSTER, build_server
from ecosemantic.model.entities import Actor, Case, Parameter, Uncertainty, method_id
from ecosemantic.model.refs import ForegroundRef, SystemRef
from ecosemantic.ports.reports import ReportCover, ReportedSeparately
from ecosemantic.ports.types import DatabaseSource, RequestDraft
from ecosemantic.workspace import Database, Process, ProductSystem, Workspace
from tests.memory_installs import MemoryInstaller, MemoryInstalls

GWP_ID = method_id(" > ".join(GWP))
MODULES = [
    discovery,
    systems,
    graph,
    installs,
    copies,
    tables,
    requests,
    modelling,
    parameters,
    calculation,
    runs,
    reports,
    templates,
    view,
]
HELD = {
    Workspace: set(),
    Database: {"database"},
    ProductSystem: {"product_system_id"},
    Process: {"product_system_id", "code"},
}
BROADENED = {"input", "database", "linked", "parameters"}
FIXED: dict[str, set[str]] = {
    "graph_layout": {"detail", "card", "exchange_id", "cursor"},
    "arrange_graph": {"detail"},
    "get_product_system": {"detail", "process", "cursor"},
}


@pytest.fixture
def ws(bundle_dir: Path, tmp_path: Path) -> Iterator[Workspace]:
    systems_dir = tmp_path / "python"
    systems_dir.mkdir()
    with python_api.open(bundle_dir, systems_dir) as opened:
        yield opened


def _widget(ws: Workspace) -> tuple[ProductSystem, str]:
    """The fixture's widget through the workspace, with a parameter, a formula and a case; returns
    the system and the id of the frame's steel exchange."""
    db = ws.database(FIXTURE_DB)
    ps = ws.create_product_system("widget", db)
    frame = ps.create_process("frame", "frame production", "kilogram", "frame")
    widget = ps.create_process("widget", "widget assembly", "unit", "widget")
    ps.update_product_system(reference_process="widget")
    ps.set_parameters(
        parameters=[
            Parameter(name="mass", value=2.4),
            Parameter(name="frame_mass", formula="mass * 1.1"),
        ],
        cases=[Case(name="light", values={"mass": 2.0})],
    )
    steel = db.search_processes("steel").items[0]
    co2 = db.search_elementary_flows("carbon dioxide").items[0]
    written = frame.create_exchange("product", formula="frame_mass", input=steel)
    widget.create_exchange("product", amount=0.25, input=frame)
    widget.create_exchange("elementary", amount=0.1, input=co2)
    return ps, str(written.value.id)


async def _widget_through_the_tools(client: Client) -> tuple[str, str]:
    """The same widget through the MCP client; returns the system's id and the steel exchange's."""

    async def call(tool: str, **arguments: object) -> dict:
        return (await client.call_tool(tool, arguments)).structured_content

    made = await call("create_product_system", name="widget", database=FIXTURE_DB)
    sid = made["value"]["id"]
    for code, name, unit in (
        ("frame", "frame production", "kilogram"),
        ("widget", "widget assembly", "unit"),
    ):
        await call(
            "create_process",
            product_system_id=sid,
            code=code,
            name=name,
            unit=unit,
            reference_product=code,
        )
    await call("update_product_system", product_system_id=sid, reference_process="widget")
    await call(
        "set_parameters",
        product_system_id=sid,
        parameters=[
            {"name": "mass", "value": 2.4},
            {"name": "frame_mass", "formula": "mass * 1.1"},
        ],
        cases=[{"name": "light", "values": {"mass": 2.0}}],
    )
    steel = (await call("search_processes", database=FIXTURE_DB, query="steel"))["items"][0]["ref"]
    co2 = (await call("search_elementary_flows", database=FIXTURE_DB, query="carbon dioxide"))[
        "items"
    ][0]["ref"]
    written = await call(
        "create_exchange",
        product_system_id=sid,
        code="frame",
        type="product",
        formula="frame_mass",
        input=steel,
    )
    await call(
        "create_exchange",
        product_system_id=sid,
        code="widget",
        type="product",
        amount=0.25,
        input={"kind": "foreground", "code": "frame"},
    )
    await call(
        "create_exchange",
        product_system_id=sid,
        code="widget",
        type="elementary",
        amount=0.1,
        input=co2,
    )
    return sid, written["value"]["id"]


def _without_system(value: dict) -> dict:
    store_dependent = {"product_system", "product_system_id"}
    return {key: item for key, item in value.items() if key not in store_dependent}


async def test_the_python_path_and_the_tool_path_answer_alike(
    bundle_dir: Path, tmp_path: Path
) -> None:
    tools_dir = tmp_path / "tools"
    tools_dir.mkdir()
    context = build_context(bundle_dir, tools_dir)
    try:
        async with Client(build_server(context)) as client:
            sid, steel = await _widget_through_the_tools(client)
            overrides = [{"kind": "exchange", "exchange_id": steel, "multiplier": 0.5}]
            await client.call_tool(
                "create_scenario",
                {"product_system_id": sid, "name": "half", "overrides": overrides},
            )
            read = (
                await client.call_tool(
                    "get_product_system", {"product_system_id": sid, "detail": "full"}
                )
            ).structured_content
            report = (
                await client.call_tool("validate_product_system", {"product_system_id": sid})
            ).structured_content
            impact = (
                await client.call_tool(
                    "calculate_impact",
                    {"product_system_id": sid, "method_id": GWP_ID, "variants": ["light", "half"]},
                )
            ).structured_content
    finally:
        context.close()
    python_dir = tmp_path / "python"
    python_dir.mkdir()

    def through_the_workspace() -> tuple[str | None, dict, dict]:
        with python_api.open(bundle_dir, python_dir) as ws:
            ps, exchange = _widget(ws)
            ps.create_scenario(
                "half", overrides=[{"kind": "exchange", "exchange_id": exchange, "multiplier": 0.5}]
            )
            return (
                ps.get_product_system().value.hash,
                ps.validate_product_system().value.model_dump(mode="json"),
                ps.calculate_impact(method_id=GWP_ID, variants=["light", "half"]).value.model_dump(
                    mode="json"
                ),
            )

    hashed, validated, scored = await asyncio.to_thread(through_the_workspace)
    assert hashed == read["value"]["hash"]
    assert validated == report["value"]
    assert _without_system(scored) == _without_system(impact["value"])


def test_the_python_api_places_as_its_actor(bundle_dir: Path, tmp_path: Path) -> None:
    def placer(actor: Actor | None) -> str | None:
        directory = tmp_path / (actor.id if actor is not None and actor.id else "default")
        directory.mkdir()
        with python_api.open(bundle_dir, directory, actor=actor) as opened:
            ps = opened.create_product_system("placed", FIXTURE_DB)
            ps.create_process("widget", "widget assembly", "unit", "widget")
            ps.update_product_system(reference_process="widget")
            answer = ps.arrange_graph([{"code": "widget", "x": 5.0, "y": 6.0}])
            return next(card for card in answer.value.cards if card.code == "widget").placed_by

    assert placer(None) == "person"
    assert placer(Actor(kind="agent", id="script")) == "agent"


def test_release_agent_holds_lets_an_agents_hold_go_and_keeps_a_persons(
    bundle_dir: Path, tmp_path: Path
) -> None:
    directory = tmp_path / "released"
    directory.mkdir()
    with python_api.open(bundle_dir, directory) as opened:
        ps = opened.create_product_system("placed", FIXTURE_DB)
        ps.create_process("widget", "widget assembly", "unit", "widget")
        ps.create_process("frame", "frame production", "kilogram", "frame")
        ps.update_product_system(reference_process="widget")
        ps.arrange_graph([{"code": "frame", "x": 5.0, "y": 6.0}])
        identifier = ps.id
    with python_api.open(bundle_dir, directory, actor=Actor(kind="agent", id="script")) as agent:
        placed = agent.product_system(identifier)
        placed.arrange_graph([{"code": "widget", "x": 40.0, "y": 60.0}])
        answer = placed.arrange_graph([], release_agent_holds=True)
        held = [(card.code, card.placed_by) for card in answer.value.cards if card.held]
    assert held == [("frame", "person")]


def test_only_if_better_keeps_an_agents_hold_that_does_not_lower_the_score(
    bundle_dir: Path, tmp_path: Path
) -> None:
    directory = tmp_path / "better"
    directory.mkdir()
    with python_api.open(bundle_dir, directory) as opened:
        ps = opened.create_product_system("placed", FIXTURE_DB)
        ps.create_process("widget", "widget assembly", "unit", "widget")
        ps.create_process("frame", "frame production", "kilogram", "frame")
        ps.update_product_system(reference_process="widget")
        placed = ps.arrange_graph([{"code": "frame", "x": 5.0, "y": 6.0}])
        where = {card.code: (card.x, card.y) for card in placed.value.cards}
        identifier = ps.id
    with python_api.open(bundle_dir, directory, actor=Actor(kind="agent", id="script")) as agent:
        held = agent.product_system(identifier)
        useful = held.arrange_graph(
            [{"code": "widget", "x": where["widget"][0], "y": where["widget"][1]}]
        )
        assert useful.value.score == placed.value.score
        kept = held.arrange_graph([], release_agent_holds=True, only_if_better=True)
        assert kept.value.score == useful.value.score
        assert {card.code: card.placed_by for card in kept.value.cards if card.held} == {
            "frame": "person",
            "widget": "agent",
        }
        misplaced = held.arrange_graph(
            [{"code": "widget", "x": where["frame"][0], "y": where["frame"][1]}]
        )
        assert misplaced.value.score > kept.value.score
        better = held.arrange_graph([], release_agent_holds=True, only_if_better=True)
        assert better.value.score == placed.value.score < misplaced.value.score
        assert {card.code: card.placed_by for card in better.value.cards if card.held} == {
            "frame": "person"
        }


def test_a_workspace_s_write_is_logged_as_the_person(ws: Workspace) -> None:
    ps = ws.create_product_system("jar", FIXTURE_DB)
    entry = ps.get_product_system_log().items[0]
    assert entry.actor == Actor(kind="person", name=getpass.getuser())
    assert ps.written is not None and ps.written.entry.actor == entry.actor


def test_a_method_answers_inside_a_running_event_loop(ws: Workspace) -> None:
    async def cell() -> list[str]:
        return [database.name for database in ws.list_databases().value]

    assert FIXTURE_DB in asyncio.run(cell())


def test_close_stops_the_loop_and_its_thread(bundle_dir: Path, tmp_path: Path) -> None:
    opened = python_api.open(bundle_dir, tmp_path)
    thread = opened._thread
    opened.close()
    opened.close()
    assert not thread.is_alive() and opened._loop.is_closed()
    assert all(task.done() for task in opened.context.watchers)


def test_open_takes_this_platform_s_directories_for_those_left_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.delenv("ECOSEMANTIC_DATA_DIR", raising=False)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "share"))
    with python_api.open() as ws:
        assert ws.context.data_dir == tmp_path / "share" / "ecosemantic" / "data"
        assert ws.context.systems_dir == tmp_path / "share" / "ecosemantic" / "systems"


def test_a_typed_error_is_raised_unrendered(ws: Workspace) -> None:
    with pytest.raises(NotFound):
        ws.product_system("00000000-0000-0000-0000-000000000000").get_product_system()


def test_a_handle_or_a_hit_stands_for_the_ref_it_carries(ws: Workspace) -> None:
    db = ws.database(FIXTURE_DB)
    other = ws.create_product_system("frame", db)
    other.create_process("frame", "frame production", "kilogram", "frame")
    other.update_product_system(reference_process="frame")
    ps = ws.create_product_system("widget", db)
    widget = ps.create_process("widget", "widget assembly", "unit", "widget")
    frame = ps.create_process("frame", "frame production", "kilogram", "frame")
    hit = db.search_processes("steel").items[0]
    assert widget.create_exchange("product", amount=1.0, input=frame).value.input == ForegroundRef(
        code="frame"
    )
    assert widget.create_exchange("product", amount=1.0, input=hit).value.input == hit.ref
    linked = widget.create_exchange("product", amount=1.0, input=other).value.input
    assert isinstance(linked, SystemRef) and linked.product_system_id == other.id
    uncertain = frame.create_exchange(
        "product",
        amount=2.0,
        input=hit,
        uncertainty={"type": "lognormal", "params": {"loc": math.log(2.0), "scale": 0.1}},
    )
    assert isinstance(uncertain.value.uncertainty, Uncertainty)


def test_each_method_takes_its_tool_s_arguments() -> None:
    functions = {
        name: getattr(module, name)
        for module in MODULES
        for name in ROSTER
        if hasattr(module, name)
    }
    methods = {
        name: (handle, getattr(handle, name))
        for handle in HELD
        for name in ROSTER
        if hasattr(handle, name)
    }
    assert sorted(methods) == sorted(ROSTER)
    for name, (handle, method) in methods.items():
        tool = [
            parameter
            for parameter in list(inspect.signature(functions[name]).parameters.values())[1:]
            if parameter.name not in HELD[handle] | FIXED.get(name, set())
        ]
        own = list(inspect.signature(method).parameters.values())[1:]
        assert [p.name for p in own] == [p.name for p in tool], name
        assert [p.default for p in own] == [p.default for p in tool], name
        for mine, theirs in zip(own, tool, strict=True):
            if mine.name not in BROADENED:
                assert (
                    mine.annotation.replace("ProcessEntity", "Process").replace(
                        "DatabaseRecord", "Database"
                    )
                    == theirs.annotation
                ), (name, mine.name)


def test_the_install_methods_reach_their_tools(bundle_dir: Path, tmp_path: Path) -> None:
    systems_dir = tmp_path / "installing"
    systems_dir.mkdir()
    context = build_context(bundle_dir, systems_dir, environ={})
    launcher = MemoryInstaller(
        [
            DatabaseSource(
                name="uslci", versions=["2024"], system_models=[], credential=None, terms=False
            )
        ]
    )
    bound = Workspace(
        dataclasses.replace(context, installs=MemoryInstalls(), installer=launcher, view_url=None)
    )
    try:
        assert [source.name for source in bound.list_sources().value] == ["uslci"]
        posted = bound.install_database("uslci").value
        assert posted.pid == 4242
        assert bound.get_install(str(posted.id)).value.id == posted.id
        assert [install.id for install in bound.list_installs().value] == [posted.id]
        assert bound.cancel_install(str(posted.id)).value.cancel_requested is True
    finally:
        bound.close()


def _settled(ws: Workspace, run_id: str) -> str:
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        run = ws.get_run(run_id).value
        if not run.open:
            return run.status
        time.sleep(0.2)
    raise AssertionError(f"run {run_id} never settled")


def test_the_python_api_reads_a_case_s_contributions(ws: Workspace) -> None:
    ps, _ = _widget(ws)
    base = ps.calculate_impact(method_id=GWP_ID).value.scores[0].value
    scored = ps.calculate_impact(method_id=GWP_ID, variants=["light"]).value
    out = ps.contribution_analysis(method_id=GWP_ID, variant="light").value
    assert out.variant == "light"
    assert out.total.value == pytest.approx(scored.variants[0].scores[0].value)
    # the case draws 0.25 kg of a frame of 2.2 kg steel a kilogram, and the widget emits 0.1
    assert out.total.value == pytest.approx(0.25 * 2.2 * 2.78 + 0.1)
    assert base == pytest.approx(0.25 * 2.4 * 1.1 * 2.78 + 0.1)
    assert out.total.value != pytest.approx(base)


def test_every_method_answers_on_the_fixture_database(
    ws: Workspace, bundle_dir: Path, tmp_path: Path
) -> None:
    db = ws.database(FIXTURE_DB)
    assert FIXTURE_DB in [database.name for database in ws.list_databases().value]
    steel = db.search_processes("steel").items[0]
    co2 = db.search_elementary_flows("carbon dioxide").items[0]
    assert db.search_methods("climate").items
    assert db.list_factors(GWP_ID).items
    assert db.get_background_process(steel.ref.id).value.name == steel.name
    assert db.get_elementary_flow(co2.ref.id).value.name == co2.name
    assert db.list_vocabulary("units").value

    ps, exchange = _widget(ws)
    assert ps.id in [card.id for card in ws.list_product_systems().value]
    assert ps.get_product_system().value.reference_process == "widget"
    assert ps.validate_product_system().value.is_valid
    assert ps.get_product_system_log().items
    assert ps.graph_layout().value
    assert ps.arrange_graph([{"code": "frame", "x": 0.0, "y": 0.0}]).value
    assert ps.get_parameters().value
    assert (
        ps.update_exchange(exchange, formula="frame_mass * 1.0").value.formula == "frame_mass * 1.0"
    )
    ps.create_scenario(
        "half", overrides=[{"kind": "exchange", "exchange_id": exchange, "multiplier": 0.5}]
    )
    ps.update_product_system(description="a widget")
    with pytest.raises(Invalid, match="scenario 'half' is at the base of widget already"):
        ps.rebase_scenario("half")
    ps.update_exchange(exchange, formula="frame_mass * 1.5")
    assert ps.rebase_scenario("half").value.name == "half"
    assert ps.calculate_impact(method_id=GWP_ID, variants=["light", "half"]).value.scores
    assert ps.contribution_analysis(method_id=GWP_ID).value
    assert ps.calculate_inventory().items
    with pytest.raises(Invalid, match="already"):
        ps.rebase_database(database=db)
    with pytest.raises(NotSupported):
        ps.view_link()

    done = ps.start_monte_carlo(method_id=GWP_ID, monte_carlo={"n": 3, "n_min": 1, "seed": 7}).value
    assert _settled(ws, str(done.id)) == "done"
    stopped = ps.start_monte_carlo(
        method_id=GWP_ID, monte_carlo={"n": 1000, "n_min": 1, "seed": 7}
    ).value
    ws.cancel_run(str(stopped.id))
    _settled(ws, str(stopped.id))
    assert {str(run.id) for run in ps.list_runs().value} == {str(done.id), str(stopped.id)}

    folder = tmp_path / "tables"
    folder.mkdir()
    exported = ps.export_tables(folder).value
    inputs = Path(exported.path) / "inputs" / "input_parameters.csv"
    inputs.write_text(
        inputs.read_text(encoding="utf-8").replace("mass,2.4", "mass,2.5"), encoding="utf-8"
    )
    assert ws.import_tables(exported.path).value

    reviewer = build_context(bundle_dir, ws.context.systems_dir)
    try:
        stated = ps.get_product_system().value.hash
        draft = RequestDraft(
            actor=Actor(kind="person", name="reviewer"),
            kind="return",
            at_hash=stated,
            message="check",
        )
        posted = asyncio.run(reviewer.storage.post_request(ps.id, draft))
    finally:
        reviewer.close()
    assert [request.id for request in ps.list_requests().value] == [posted.id]
    assert ps.resolve_request(str(posted.id), "overridden", "as modelled").value.outcome

    frame_system = ws.create_product_system("frame", db)
    frame_system.create_process("frame", "frame production", "kilogram", "frame")
    frame_system.update_product_system(reference_process="frame")
    linking = ps.process("widget").create_exchange("product", amount=1.0, input=frame_system)
    frame_system.process("frame").update_process(name="frame making")
    assert ps.rebase_links(linked=frame_system).value
    assert ps.delete_exchange(str(linking.value.id)).value

    spare = ps.create_process("spare", "spare part", "kilogram", "spare")
    assert spare.update_process(comment="unused").value.comment == "unused"
    assert spare.delete_process().value == "spare"
    assert ps.delete_scenario("half").value == "half"

    package = tmp_path / "widget.zip"
    ps.export_product_system(package)
    assert ps.delete_product_system().value.id == ps.id
    back = ws.import_product_system(package)
    assert back.id == ps.id and back.written is not None


def test_the_listing_names_a_source_whose_system_moved_past_its_pin(ws: Workspace) -> None:
    ps, _steel = _widget(ws)
    report_id = str(ws.create_report("Portfolio", "").value.id)
    ws.create_report_group(report_id, "results", "Results")
    ws.create_report_source(report_id, "widget", str(ps.id))
    pinned = ws.list_reports().value[0]
    assert (pinned.moved, pinned.groups[0].number) == ([], "1")
    ps.set_parameters(parameters=[Parameter(name="mass", value=3.0)])
    assert ws.list_reports().value[0].moved == ["widget"]


def test_a_report_keeps_the_look_and_the_cover_it_names(ws: Workspace) -> None:
    made = ws.create_report("Dressed", "")
    report_id = str(made.value.id)
    assert made.value.look is None
    assert ws.get_report(report_id).value.look.name == "plain"
    assert made.value.cover.client == ""
    changed = ws.update_report(
        report_id, look="declaration", cover=ReportCover(client="Acme", version="2.0")
    )
    assert (changed.value.look, changed.value.cover.client) == ("declaration", "Acme")
    assert changed.value.cover.version == "2.0"
    assert ws.get_report(report_id).value.look.held is True
    with pytest.raises(NotFound):
        ws.update_report(report_id, look="sepia")


def test_the_report_methods_reach_their_tools(ws: Workspace, tmp_path: Path) -> None:
    ps, _steel = _widget(ws)
    made = ws.create_report("Portfolio", "two systems")
    report_id = str(made.value.id)
    assert made.logged.seq == 1
    pinned = ws.create_report_source(report_id, "widget", str(ps.id), role="baseline")
    assert [source.alias for source in pinned.value.sources] == ["widget"]
    assert pinned.value.sources[0].content_hash is not None
    assert ws.update_report(report_id, description="one system").value.description == "one system"
    assert ws.create_report_group(report_id, "prose", "Prose").value.groups
    assert ws.update_report_group(report_id, "prose", title="Prose and figures").value.groups
    placed = ws.create_report_block(report_id, "prose", {"kind": "source_table", "id": "pinned"})
    assert (placed.value.group_id, placed.value.block.id) == ("prose", "pinned")
    assert placed.value.check is None
    replaced = ws.update_report_block(
        report_id, {"kind": "source_table", "id": "pinned", "title": "Pins"}
    )
    assert replaced.value.block.title == "Pins"
    ws.create_report_group(report_id, "spare", "Spare")
    moved = ws.move_report_block(report_id, "pinned", "spare")
    assert [len(group.blocks) for group in moved.value.groups] == [0, 1]
    assert ws.delete_report_block(report_id, "pinned").value.groups[1].blocks == []
    assert [group.id for group in ws.delete_report_group(report_id, "spare").value.groups] == [
        "prose"
    ]
    assert ws.rebase_report_sources(report_id).value.sources[0].alias == "widget"
    changed = ws.update_report_source(report_id, "widget", quantity=2.0)
    assert changed.value.sources[0].quantity == 2.0
    target = tmp_path / "portfolio.json"
    written = ws.export_report(report_id, str(target), "json")
    assert (written.value.path, written.value.format, written.value.seq) == (
        str(target),
        "json",
        13,
    )
    assert json.loads(target.read_text(encoding="utf-8"))["schema"] == 2
    typeset = tmp_path / "portfolio.pdf"
    exported = ws.export_report(report_id, str(typeset), "pdf")
    assert (exported.value.format, exported.value.seq) == ("pdf", 13)
    assert typeset.read_bytes().startswith(b"%PDF-")
    assert ws.get_report(report_id).value.seq == 13
    assert ws.check_report(report_id).value.id == made.value.id
    assert ws.delete_report_source(report_id, "widget").value.sources == []
    assert ws.get_report(report_id, seq=1).value.seq == 1
    assert ws.delete_report(report_id).value.id == made.value.id
    assert ws.list_reports().value == []
    assert [one.id for one in ws.list_reports(deleted=True).value] == [made.value.id]
    assert ws.restore_report(report_id).value.id == made.value.id
    assert [one.id for one in ws.list_reports().value] == [made.value.id]
    assert ws.delete_report(report_id).value.id == made.value.id
    assert ws.delete_report(report_id, for_good=True).value.id == made.value.id
    assert ws.list_reports().value == []


def test_the_report_source_methods_choose_the_stages_a_source_counts(ws: Workspace) -> None:
    db = ws.database(FIXTURE_DB)
    ps = ws.create_product_system("staged", db)
    ps.create_process(
        "assembly",
        "assembly",
        "unit",
        "assembly",
        metadata={"life_cycle_stage": "assembly"},
    )
    ps.update_product_system(reference_process="assembly")
    report_id = str(ws.create_report("Staged", "").value.id)
    with pytest.raises(Invalid):
        ws.create_report_source(report_id, "one", str(ps.id))
    pinned = ws.create_report_source(
        report_id, "one", str(ps.id), reported_separately=ReportedSeparately(stages=[])
    )
    assert pinned.value.sources[0].reported_separately == ReportedSeparately(stages=[])
    kept = ws.update_report_source(report_id, "one", label="Kept")
    assert kept.value.sources[0].reported_separately == ReportedSeparately(stages=[])
    with pytest.raises(Invalid):
        ws.update_report_source(
            report_id, "one", reported_separately=ReportedSeparately(stages=["assembly"])
        )
