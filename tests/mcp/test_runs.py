from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import json
import shutil
import threading
import time
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError

from ecosemantic.compute.boundary import holding, pinning_refusal
from ecosemantic.compute.parameters import materialize
from ecosemantic.conformance.data import CODES as FIXTURE_CODES
from ecosemantic.conformance.data import FIXTURE_DATABASE, GWP, WATER
from ecosemantic.conformance.systems import fixture_system
from ecosemantic.local import build_context
from ecosemantic.mcp.calculation import demand_of
from ecosemantic.mcp.context import ServerContext
from ecosemantic.mcp.server import build_server
from ecosemantic.mcp.watcher import reap
from ecosemantic.model.canonical import content_hash
from ecosemantic.model.entities import Exchange, Method, Process, ProductSystem, method_id
from ecosemantic.model.refs import BackgroundRef, DemandItem, ForegroundRef, SystemRef
from ecosemantic.model.separate import Separate, counted_model
from ecosemantic.package.resolver import InventoryResolver
from ecosemantic.ports.reports import ReportedSeparately
from ecosemantic.ports.run import RunLauncher, RunPort
from ecosemantic.ports.types import (
    STALE_SECONDS,
    VALUE_CHOICES,
    MonteCarloCategory,
    MonteCarloConfig,
    MonteCarloResult,
    MonteCarloSummary,
    Run,
    RunDraft,
    RunPatch,
    System,
    WeightingFactor,
    WeightingSet,
)
from tests.conftest import drawn_counts
from tests.mcp.test_reports import avoided_fixture, stored
from tests.memory_background import MemoryInventory
from tests.memory_runs import MemoryRuns

GWP_ID = method_id(" > ".join(GWP))
WATER_ID = method_id(" > ".join(WATER))


async def finished(
    client: Client, run_id: str, seconds: float = 120, samples: bool = False
) -> dict[str, object]:
    """The run once it is no longer open, or an assertion failure when it never settles."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        out = await client.call_tool("get_run", {"run_id": run_id, "samples": samples})
        run = out.structured_content["value"]
        if not run["open"]:
            return run
        await asyncio.sleep(0.2)
    raise AssertionError(f"run {run_id} never settled")


def starting(system: ProductSystem, **monte_carlo: object) -> dict[str, object]:
    return {"product_system_id": str(system.id), "method_id": GWP_ID, "monte_carlo": monte_carlo}


async def settle(runs: RunPort, *run_ids: uuid.UUID) -> None:
    """Settle runs no worker carries, so the next test does not find them open."""
    for run_id in run_ids:
        await runs.update_run(run_id, RunPatch(status="done"))


@pytest.fixture(autouse=True)
async def _every_run_settled(context: ServerContext) -> AsyncIterator[None]:
    """Settle the runs a test leaves open, so an assertion that fails before a test settles its
    run cannot refuse every later start in this file."""
    yield
    held = await context.runs.list_runs()
    await settle(context.runs, *[run.id for run in held if run.open])


class RecordingLauncher:
    """Starts nothing, so the run it is handed stays open however fast the machine is, and keeps
    the run ids it was asked to start."""

    def __init__(self) -> None:
        self.started: list[uuid.UUID] = []

    def start(self, run_id: uuid.UUID) -> int:
        self.started.append(run_id)
        return 4242

    def alive(self, run_id: uuid.UUID) -> bool:
        return run_id in self.started


class GatedLauncher:
    """Hands a run to the launcher it wraps only once the test opens the gate, so the run is still
    open when the test stops it, and names the run it was handed."""

    def __init__(self, inner: RunLauncher) -> None:
        self.inner = inner
        self.entered = threading.Event()
        self.opened = threading.Event()
        self.run_id: uuid.UUID | None = None

    def start(self, run_id: uuid.UUID) -> int:
        self.run_id = run_id
        self.entered.set()
        self.opened.wait()
        return self.inner.start(run_id)

    def alive(self, run_id: uuid.UUID) -> bool:
        return self.inner.alive(run_id)


async def test_a_started_run_finishes_with_the_answer_the_synchronous_call_gives(
    full_server: FastMCP, context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    async with Client(full_server) as client:
        started = await client.call_tool(
            "start_monte_carlo", starting(fixture_system_stored, n=3, n_min=1, seed=12345)
        )
        run = started.structured_content["value"]
        assert run["status"] in ("queued", "running") and run["at_hash"] and run["pid"]
        done = await finished(client, run["id"], samples=True)
    assert done["status"] == "done" and done["progress"]["iterations"] == 3
    assert done["at_hash"] == run["at_hash"]
    stored = await context.storage.get_version(fixture_system_stored.id, run["at_hash"])
    system = System(database=stored.database.name, product_system=materialize(stored))
    methods = [await context.inventory.resolve_method(stored.database.name, GWP_ID)]
    demand = [DemandItem.model_validate(item) for item in done["demand"]]
    config = MonteCarloConfig(n=3, n_min=1, seed=12345)
    same = await context.calculation.monte_carlo(system, demand, methods, config)
    assert MonteCarloResult.model_validate(done["result"]) == same


async def test_a_run_given_no_demand_says_it_is_for_one_of_what_the_process_makes(
    context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    system = fixture_system_stored.model_copy(deep=True, update={"hash": None, "id": uuid.uuid4()})
    system.process("widget").exchanges[0].amount = 2.0
    await context.storage.put_product_system(system, context.actor, "created")
    server = build_server(dataclasses.replace(context, launcher=RecordingLauncher()))
    demand = [{"ref": {"kind": "foreground", "code": "widget"}, "amount": 2.0}]
    async with Client(server) as client:
        for arguments, expected in (
            ({}, "a demand of 2 answers for all of it"),
            ({"demand": demand}, None),
        ):
            out = await client.call_tool(
                "start_monte_carlo", {**starting(system, n=3, n_min=1), **arguments}
            )
            hint = out.structured_content["hint"]
            assert (hint is None) if expected is None else hint.endswith(expected)
            await settle(context.runs, uuid.UUID(out.structured_content["value"]["id"]))


async def test_a_second_run_is_refused_while_one_is_open(
    context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    bound = dataclasses.replace(context, launcher=RecordingLauncher())
    async with Client(build_server(bound)) as client:
        first = await client.call_tool(
            "start_monte_carlo", starting(fixture_system_stored, n=40, n_min=1, seed=12345)
        )
        run = first.structured_content["value"]
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "start_monte_carlo", starting(fixture_system_stored, n=2, n_min=1, seed=1)
            )
        refused = json.loads(str(caught.value))
        assert refused["error"] == "conflict" and run["id"] in refused["message"]
        assert refused["details"] == {
            "run_id": run["id"],
            "product_system_id": str(fixture_system_stored.id),
        }


async def test_two_starts_at_once_leave_one_run(
    context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    bound = dataclasses.replace(context, launcher=RecordingLauncher())
    async with Client(build_server(bound)) as client:
        outcomes = await asyncio.gather(
            client.call_tool(
                "start_monte_carlo", starting(fixture_system_stored, n=40, n_min=1, seed=1)
            ),
            client.call_tool(
                "start_monte_carlo", starting(fixture_system_stored, n=40, n_min=1, seed=2)
            ),
            return_exceptions=True,
        )
    started = [o.structured_content["value"] for o in outcomes if not isinstance(o, Exception)]
    refused = [json.loads(str(o)) for o in outcomes if isinstance(o, ToolError)]
    assert len(started) == 1 and len(refused) == 1, (started, refused)
    assert refused[0]["error"] == "conflict" and started[0]["id"] in refused[0]["message"]


async def test_two_servers_over_one_workspace_start_one_run(
    bundle_dir: Path,
    context: ServerContext,
    fixture_system_stored: ProductSystem,
) -> None:
    other = build_context(bundle_dir, context.systems_dir)
    one_context = dataclasses.replace(context, launcher=RecordingLauncher())
    two_context = dataclasses.replace(other, launcher=RecordingLauncher())
    try:
        async with (
            Client(build_server(one_context)) as one,
            Client(build_server(two_context)) as two,
        ):
            outcomes = await asyncio.gather(
                one.call_tool(
                    "start_monte_carlo", starting(fixture_system_stored, n=40, n_min=1, seed=1)
                ),
                two.call_tool(
                    "start_monte_carlo", starting(fixture_system_stored, n=40, n_min=1, seed=2)
                ),
                return_exceptions=True,
            )
    finally:
        other.close()
    started = [o.structured_content["value"] for o in outcomes if not isinstance(o, Exception)]
    refused = [json.loads(str(o)) for o in outcomes if isinstance(o, ToolError)]
    assert len(started) == 1 and len(refused) == 1, (started, refused)
    assert refused[0]["details"]["run_id"] == started[0]["id"]


async def test_a_start_over_a_record_this_version_cannot_read_names_it(
    full_server: FastMCP, context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    posted = await context.runs.post_run(
        RunDraft(
            product_system_id=fixture_system_stored.id,
            at_hash="0" * 64,
            demand=[],
            methods=[],
            config=MonteCarloConfig(),
        )
    )
    folder = context.systems_dir / "runs" / str(posted.id)
    stored = json.loads((folder / "run.json").read_text(encoding="utf-8"))
    del stored["at_hash"]
    (folder / "run.json").write_text(json.dumps(stored), encoding="utf-8")
    try:
        async with Client(full_server) as client:
            with pytest.raises(ToolError) as caught:
                await client.call_tool(
                    "start_monte_carlo", starting(fixture_system_stored, n=2, n_min=1, seed=1)
                )
        refused = json.loads(str(caught.value))
        assert refused["error"] == "unavailable" and str(posted.id) in refused["message"]
        assert str(folder) in refused["details"]["hint"]
    finally:
        shutil.rmtree(folder)


async def test_a_cancelled_run_settles_as_cancelled_and_keeps_its_samples(
    context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    gated = GatedLauncher(context.launcher)
    bound = dataclasses.replace(context, launcher=gated)
    async with Client(build_server(bound)) as client:
        carrying = asyncio.create_task(
            client.call_tool(
                "start_monte_carlo", starting(fixture_system_stored, n=60, n_min=1, seed=12345)
            )
        )
        try:
            await asyncio.wait_for(asyncio.to_thread(gated.entered.wait), 60)
            assert gated.run_id is not None
            asked = await client.call_tool("cancel_run", {"run_id": str(gated.run_id)})
            # the worker starts only once the gate opens, so the run was still in flight
            assert asked.structured_content["value"]["cancel_requested"] is True
            assert asked.structured_content["value"]["status"] == "queued"
            gated.opened.set()
            await carrying
            settled = await finished(client, str(gated.run_id), samples=True)
            with pytest.raises(ToolError) as caught:
                await client.call_tool("cancel_run", {"run_id": str(gated.run_id)})
        finally:
            gated.opened.set()
            if not carrying.done():
                carrying.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await carrying
    assert settled["status"] == "cancelled"
    assert settled["result"]["stopped"] == "cancelled"
    assert settled["result"]["n"] == len(settled["result"]["categories"][0]["samples"])
    assert json.loads(str(caught.value))["error"] == "conflict"


async def test_runs_are_listed_newest_first_for_one_product_system(
    full_server: FastMCP, fixture_system_stored: ProductSystem
) -> None:
    async with Client(full_server) as client:
        started = await client.call_tool(
            "start_monte_carlo", starting(fixture_system_stored, n=2, n_min=1, seed=12345)
        )
        newest = started.structured_content["value"]["id"]
        await finished(client, newest)
        mine = await client.call_tool(
            "list_runs", {"product_system_id": str(fixture_system_stored.id)}
        )
        every = await client.call_tool("list_runs", {})
    listed = mine.structured_content["value"]
    assert listed[0]["id"] == newest
    assert all(r["product_system_id"] == str(fixture_system_stored.id) for r in listed)
    posted = [r["posted_at"] for r in every.structured_content["value"]]
    assert posted == sorted(posted, reverse=True)


async def test_the_listing_answers_each_run_without_its_result_which_get_run_answers(
    full_server: FastMCP, fixture_system_stored: ProductSystem
) -> None:
    async with Client(full_server) as client:
        started = await client.call_tool(
            "start_monte_carlo", starting(fixture_system_stored, n=2, n_min=1, seed=12345)
        )
        run_id = started.structured_content["value"]["id"]
        await finished(client, run_id)
        listed = (
            await client.call_tool(
                "list_runs", {"product_system_id": str(fixture_system_stored.id)}
            )
        ).structured_content["value"]
        one = (await client.call_tool("get_run", {"run_id": run_id})).structured_content["value"]
    [mine] = [run for run in listed if run["id"] == run_id]
    assert one["result"]["n"] == 2
    assert mine == {key: value for key, value in one.items() if key != "result"}


async def test_an_unknown_run_is_not_found(full_server: FastMCP) -> None:
    async with Client(full_server) as client:
        with pytest.raises(ToolError) as caught:
            await client.call_tool("get_run", {"run_id": "00000000-0000-0000-0000-000000000001"})
    assert json.loads(str(caught.value))["error"] == "not_found"


async def test_a_finished_run_survives_the_product_system_moving(
    full_server: FastMCP, context: ServerContext
) -> None:
    widget = fixture_system().product_system
    assert widget is not None
    # a copy of its own, so moving it leaves the shared fixture where other tests expect it
    mover = widget.model_copy(update={"id": uuid.uuid4(), "name": "widget, moved"})
    await context.storage.put_product_system(mover, context.actor, "created")
    async with Client(full_server) as client:
        started = await client.call_tool("start_monte_carlo", starting(mover, n=2, n_min=1, seed=1))
        run = started.structured_content["value"]
        done = await finished(client, run["id"])
        moved = await client.call_tool(
            "set_parameters",
            {
                "product_system_id": str(mover.id),
                "parameters": [{"name": "moved_after_the_run", "value": 1.0}],
            },
        )
        again = await client.call_tool("get_run", {"run_id": run["id"]})
    after = again.structured_content["value"]
    # the run still answers, and says which state it answered for
    assert moved.structured_content["entry"]["result_hash"] != done["at_hash"]
    assert after["status"] == "done" and after["at_hash"] == done["at_hash"]
    assert after["result"]["n"] == 2


async def test_the_server_publishes_the_run_it_started_until_it_settles(
    full_server: FastMCP, context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    queue = context.events.subscribe(fixture_system_stored.id)
    async with Client(full_server) as client:
        started = await client.call_tool(
            "start_monte_carlo", starting(fixture_system_stored, n=3, n_min=1, seed=12345)
        )
        run_id = started.structured_content["value"]["id"]
        await finished(client, run_id)
    deadline = time.monotonic() + 10
    while context.watchers and time.monotonic() < deadline:
        await asyncio.sleep(0.05)
    context.events.unsubscribe(fixture_system_stored.id, queue)
    seen = []
    while not queue.empty():
        seen.append(queue.get_nowait())
    assert context.watchers == set()
    assert [e.call.tool for e in seen if e.kind == "call"] == ["start_monte_carlo"]
    moved = [e for e in seen if e.kind == "run"]
    assert moved and all(str(e.run.id) == run_id for e in moved)
    assert moved[-1].run.status == "done" and moved[-1].run.result.n == 3


async def test_start_monte_carlo_starts_the_run_through_the_context_launcher(
    context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    launcher = RecordingLauncher()
    bound = dataclasses.replace(context, launcher=launcher)
    async with Client(build_server(bound)) as client:
        answer = await client.call_tool(
            "start_monte_carlo", starting(fixture_system_stored, n=2, n_min=1)
        )
    run = answer.structured_content["value"]
    assert launcher.started == [uuid.UUID(run["id"])]
    assert run["pid"] == 4242


def staged(system: ProductSystem, stages: dict[str, str]) -> ProductSystem:
    """A copy of the system whose named processes state the stage given, under an id of its own."""
    processes = [
        process.model_copy(
            deep=True,
            update={"metadata": {**process.metadata, "life_cycle_stage": stages[process.code]}},
        )
        if process.code in stages
        else process.model_copy(deep=True)
        for process in system.processes
    ]
    return system.model_copy(
        deep=True,
        update={"id": uuid.uuid4(), "name": f"{system.name}, staged", "processes": processes},
    )


async def test_a_run_keeps_the_stages_it_leaves_out(
    context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    system = staged(fixture_system_stored, {"widget": "assembly", "frame": "use"})
    await context.storage.put_product_system(system, context.actor, "created")
    stored = await context.storage.get_product_system(system.id)
    bound = dataclasses.replace(context, launcher=RecordingLauncher())
    async with Client(build_server(bound)) as client:
        answer = await client.call_tool(
            "start_monte_carlo",
            {
                **starting(stored, n=2, n_min=1),
                "reported_separately": {"stages": ["use"]},
            },
        )
        run = answer.structured_content["value"]
        read = await client.call_tool("get_run", {"run_id": run["id"]})
    assert run["separate"] == {"avoided_products": False, "stages": ["use"]}
    assert read.structured_content["value"]["separate"] == {
        "avoided_products": False,
        "stages": ["use"],
    }


@pytest.mark.parametrize("stages", [["missing"], ["assembly", "use"]])
async def test_a_run_refuses_stages_as_a_source_does(
    context: ServerContext, fixture_system_stored: ProductSystem, stages: list[str]
) -> None:
    system = staged(fixture_system_stored, {"widget": "assembly", "frame": "use"})
    await context.storage.put_product_system(system, context.actor, "created")
    stored = await context.storage.get_product_system(system.id)
    choice = ReportedSeparately(avoided_products=False, stages=stages)
    expected = pinning_refusal(holding(materialize(stored), {}), choice, stored.name)
    assert expected is not None
    bound = dataclasses.replace(context, launcher=RecordingLauncher())
    async with Client(build_server(bound)) as client:
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "start_monte_carlo",
                {
                    **starting(stored, n=2, n_min=1),
                    "reported_separately": {"stages": stages},
                },
            )
    refused = json.loads(str(caught.value))
    assert refused["error"] == "invalid" and refused["message"] == expected


async def test_the_run_tools_link_to_the_simulation_page(
    context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    bound = dataclasses.replace(context, view_url="http://127.0.0.1:1?token=abc")
    async with Client(build_server(bound)) as client:
        started = await client.call_tool(
            "start_monte_carlo", starting(fixture_system_stored, n=3, n_min=1, seed=1)
        )
        run_id = started.structured_content["value"]["id"]
        read = await client.call_tool("get_run", {"run_id": run_id})
        await finished(client, run_id)
    expected = (
        f"http://127.0.0.1:1/systems/{fixture_system_stored.id}/simulations/{run_id}?token=abc"
    )
    assert started.structured_content["view_url"] == expected
    assert read.structured_content["view_url"] == expected


async def test_get_run_answers_a_histogram_unless_the_samples_are_asked_for(
    context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    async with Client(build_server(context)) as client:
        started = await client.call_tool(
            "start_monte_carlo", starting(fixture_system_stored, n=3, n_min=1, seed=1)
        )
        run_id = started.structured_content["value"]["id"]
        await finished(client, run_id)
        bare = (await client.call_tool("get_run", {"run_id": run_id})).structured_content["value"]
        asked = (
            await client.call_tool("get_run", {"run_id": run_id, "samples": True})
        ).structured_content["value"]
    assert [category["samples"] for category in bare["result"]["categories"]] == [None]
    assert bare["result"]["categories"][0]["summary"] == asked["result"]["categories"][0]["summary"]
    histogram = bare["result"]["categories"][0]["histogram"]
    assert len(histogram["counts"]) == 20
    assert sum(histogram["counts"]) == bare["result"]["n"] == 3
    draws = asked["result"]["categories"][0]["samples"]
    assert len(draws) == asked["result"]["n"] == 3
    assert asked["result"]["categories"][0]["histogram"] is None


async def test_get_run_answers_a_record_naming_each_method_by_its_whole_record(
    context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    method = await context.inventory.resolve_method(fixture_system_stored.database.name, GWP_ID)
    run = recorded_run(fixture_system_stored, method)
    folder = context.systems_dir / "runs" / str(run.id)
    try:
        written_naming_whole_methods(folder, run, method)
        async with Client(build_server(context)) as client:
            read = (
                await client.call_tool("get_run", {"run_id": str(run.id), "samples": True})
            ).structured_content["value"]
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    ids = [listed["id"] for listed in read["methods"]]
    assert ids == [method.id]
    assert [category["method_id"] for category in read["result"]["categories"]] == ids
    assert read["result"]["categories"][0]["samples"] == [0.000149, 0.000147, 0.000157]


def recorded_run(stored: ProductSystem, method: Method) -> Run:
    """A finished run of a product system under one method, carrying one category's draws."""
    return Run(
        id=uuid.UUID(int=7),
        product_system_id=stored.id,
        at_hash="9c1d" + "0" * 60,
        methods=[method],
        config=MonteCarloConfig(n=3),
        posted_at=datetime(2026, 1, 1, tzinfo=UTC),
        status="done",
        result=MonteCarloResult(
            database=FIXTURE_DATABASE,
            n=3,
            stopped="fixed",
            gating_method=None,
            constant=[],
            indistinguishable_from_zero=[],
            scope="full",
            drawn=drawn_counts(),
            credit_loops=[],
            dropped_draws=[],
            dropped_loops=[],
            dropped_background=[],
            categories=[
                MonteCarloCategory(
                    method_id=method.id,
                    summary=MonteCarloSummary(
                        n=3,
                        mean=0.00016,
                        median=0.00015,
                        median_ci95=(0.00014, 0.00017),
                        percentiles=(0.0001, 0.00025),
                        rel_se=0.046,
                    ),
                    samples=[0.000149, 0.000147, 0.000157],
                )
            ],
        ),
    )


def written_naming_whole_methods(folder: Path, run: Run, method: Method) -> None:
    """The run's record in the shape a store wrote when a result named each method by its whole
    record."""
    stored = run.model_dump(mode="json")
    result = stored["result"]
    assert isinstance(result, dict)
    whole = method.model_dump(mode="json")
    result["gating_method"] = whole
    for category in result["categories"]:
        assert isinstance(category, dict)
        del category["method_id"]
        category["method"] = whole
    folder.mkdir(parents=True)
    (folder / "run.json").write_text(json.dumps(stored), encoding="utf-8")


async def test_a_finished_run_names_each_category_by_the_id_of_one_of_its_methods(
    context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    async with Client(build_server(context)) as client:
        started = await client.call_tool(
            "start_monte_carlo", starting(fixture_system_stored, n=3, n_min=1, seed=1)
        )
        run_id = started.structured_content["value"]["id"]
        run = await finished(client, run_id)
    ids = [method["id"] for method in run["methods"]]
    assert ids == [GWP_ID]
    assert [category["method_id"] for category in run["result"]["categories"]] == ids
    assert run["result"]["gating_method"] is None


async def test_the_progress_reports_the_worst_measured_error(
    context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    methods = await context.inventory.list_methods(fixture_system_stored.database.name, None)
    assert {method.id for method in methods} == {GWP_ID, WATER_ID}
    posted = await context.runs.post_run(
        RunDraft(
            product_system_id=fixture_system_stored.id,
            at_hash=content_hash(fixture_system_stored),
            demand=demand_of(fixture_system_stored, None),
            methods=methods,
            config=MonteCarloConfig(n_min=6, n_max=60, rel_se_target=1e-9, seed=12345),
        )
    )
    await asyncio.to_thread(context.launcher.start, posted.id)
    seen: list[tuple[int, float | None]] = []
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        reading = await context.runs.get_run(posted.id)
        seen.append((reading.progress.iterations, reading.progress.worst_rel_se))
        if not reading.open:
            break
        await asyncio.sleep(0.05)
    done = await context.runs.get_run(posted.id)
    assert done.status == "done" and done.result is not None
    # the widget's water score is 0 in every draw, so no draw measures the water category
    assert done.result.constant == [WATER_ID]
    assert [iterations for iterations, _ in seen if iterations >= 6]
    assert all(error is not None for iterations, error in seen if iterations >= 6)


FAMILY_SETS = [
    WeightingSet(
        impact_method="gwp",
        name="weighted",
        unit="Pt",
        factors=[WeightingFactor(method_id=GWP_ID, normalisation=None, weighting=2.0)],
    ),
    WeightingSet(
        impact_method="gwp",
        name=None,
        unit=None,
        factors=[WeightingFactor(method_id=GWP_ID, normalisation=None, weighting=1.0)],
    ),
]


async def test_a_run_on_a_family_answers_one_total_per_set(
    context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    inventory = MemoryInventory(weighting_sets=FAMILY_SETS)
    bound = dataclasses.replace(context, inventory=inventory, resolver=InventoryResolver(inventory))
    async with Client(build_server(bound)) as client:
        started = await client.call_tool(
            "start_monte_carlo",
            {
                "product_system_id": str(fixture_system_stored.id),
                "impact_method": "gwp",
                "monte_carlo": {"n": 3, "n_min": 1, "seed": 12345},
            },
        )
        done = await finished(client, started.structured_content["value"]["id"], samples=True)
    totals = done["result"]["totals"]
    assert [(total["weighting_set"], total["position"]) for total in totals] == [
        ("weighted", 0),
        (None, 1),
    ]
    assert [total["summary"]["n"] for total in totals] == [3, 3]
    assert [total["value_choices"] for total in totals] == [VALUE_CHOICES, VALUE_CHOICES]
    assert totals[0]["samples"] == pytest.approx([2.0 * draw for draw in totals[1]["samples"]])


async def unstarted(fixture_system_stored: ProductSystem) -> tuple[MemoryRuns, Run]:
    """A queued run in memory that no launcher carries."""
    runs = MemoryRuns()
    return runs, await runs.post_run(
        RunDraft(
            product_system_id=fixture_system_stored.id,
            at_hash="0" * 64,
            demand=[],
            methods=[],
            config=MonteCarloConfig(n=2),
        )
    )


async def test_a_queued_run_nothing_carries_is_failed_after_its_grace(
    fixture_system_stored: ProductSystem,
) -> None:
    runs, posted = await unstarted(fixture_system_stored)
    settled = await reap(
        runs,
        RecordingLauncher(),
        posted,
        now=posted.posted_at + timedelta(seconds=STALE_SECONDS),
    )
    assert settled.status == "failed" and settled.finished_at is not None
    assert settled.error is not None and settled.error.error == "failed"
    assert str(posted.id) in settled.error.message
    assert (await runs.get_run(posted.id)).status == "failed"


async def test_a_queued_run_within_its_grace_or_carried_is_left_as_it_is(
    fixture_system_stored: ProductSystem,
) -> None:
    runs, posted = await unstarted(fixture_system_stored)
    launcher = RecordingLauncher()
    within = await reap(
        runs,
        launcher,
        posted,
        now=posted.posted_at + timedelta(seconds=STALE_SECONDS - 1),
    )
    assert within.status == "queued" and within.finished_at is None
    launcher.start(posted.id)
    carried = await reap(
        runs,
        launcher,
        posted,
        now=posted.posted_at + timedelta(seconds=STALE_SECONDS * 10),
    )
    assert carried.status == "queued" and carried.finished_at is None


async def test_a_run_posted_with_reported_separately_samples_its_counted_model(
    context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    system = staged(fixture_system_stored, {"widget": "assembly", "frame": "use"})
    widget = system.process("widget").model_copy(
        deep=True,
        update={
            "exchanges": [
                exchange.model_copy(update={"uncertainty": None})
                for exchange in system.process("widget").exchanges
            ]
        },
    )
    system = system.model_copy(update={"processes": [widget, system.process("frame")]})
    await context.storage.put_product_system(system, context.actor, "created")
    stored = await context.storage.get_product_system(system.id)
    async with Client(build_server(context)) as client:
        started = await client.call_tool(
            "start_monte_carlo",
            {
                **starting(stored, n=3, n_min=1, seed=12345),
                "reported_separately": {"stages": ["use"]},
            },
        )
        run = started.structured_content["value"]
        assert run["separate"] == {"avoided_products": False, "stages": ["use"]}
        done = await finished(client, run["id"], samples=True)
    version = await context.storage.get_version(stored.id, run["at_hash"])
    counted, counted_linked = counted_model(materialize(version), {}, Separate(stages=("use",)))
    methods = [await context.inventory.resolve_method(version.database.name, GWP_ID)]
    demand = [DemandItem.model_validate(item) for item in done["demand"]]
    config = MonteCarloConfig(n=3, n_min=1, seed=12345)
    expected = await context.calculation.monte_carlo(
        System.of(counted, counted_linked), demand, methods, config
    )
    result = MonteCarloResult.model_validate(done["result"])
    assert result == expected
    assert result.categories[0].summary.median == pytest.approx(2.49, abs=1e-9)


async def test_a_run_with_a_label_is_refused(
    context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    async with Client(build_server(context)) as client:
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "start_monte_carlo",
                {
                    **starting(fixture_system_stored, n=2, n_min=1),
                    "reported_separately": {"stages": [], "label": "D"},
                },
            )
    refused = json.loads(str(caught.value))
    assert refused["error"] == "invalid"
    assert refused["message"] == (
        "a run has no use for a label; give reported_separately without a label"
    )


async def test_a_run_that_says_nothing_reports_nothing_separately_and_samples_the_whole(
    context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    async with Client(build_server(context)) as client:
        started = await client.call_tool(
            "start_monte_carlo", starting(fixture_system_stored, n=3, n_min=1, seed=12345)
        )
        run = started.structured_content["value"]
        assert run["separate"] == {"avoided_products": False, "stages": []}
        done = await finished(client, run["id"], samples=True)
    version = await context.storage.get_version(fixture_system_stored.id, run["at_hash"])
    whole = materialize(version)
    methods = [await context.inventory.resolve_method(version.database.name, GWP_ID)]
    demand = [DemandItem.model_validate(item) for item in done["demand"]]
    expected = await context.calculation.monte_carlo(
        System(database=whole.database.name, product_system=whole),
        demand,
        methods,
        MonteCarloConfig(n=3, n_min=1, seed=12345),
    )
    assert MonteCarloResult.model_validate(done["result"]) == expected


async def test_a_run_of_a_model_with_avoided_products_and_stages_unsaid_samples_the_whole(
    context: ServerContext,
) -> None:
    system = await stored(context, avoided_fixture("run_unsaid_avoided"))
    async with Client(build_server(context)) as client:
        started = await client.call_tool(
            "start_monte_carlo", starting(system, n=3, n_min=1, seed=12345)
        )
        run = started.structured_content["value"]
        assert run["separate"] == {"avoided_products": False, "stages": []}
        done = await finished(client, run["id"], samples=True)
    version = await context.storage.get_version(system.id, run["at_hash"])
    whole = materialize(version)
    methods = [await context.inventory.resolve_method(version.database.name, GWP_ID)]
    demand = [DemandItem.model_validate(item) for item in done["demand"]]
    expected = await context.calculation.monte_carlo(
        System(database=whole.database.name, product_system=whole),
        demand,
        methods,
        MonteCarloConfig(n=3, n_min=1, seed=12345),
    )
    assert MonteCarloResult.model_validate(done["result"]) == expected


async def test_a_run_of_a_model_with_a_stage_named_for_the_avoided_products_posts(
    context: ServerContext,
) -> None:
    elec = BackgroundRef(database=FIXTURE_DATABASE.name, id=FIXTURE_CODES["elec"])
    credit = Process(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "run-word-stage-credit"),
        code="c",
        name="credit",
        unit="unit",
        location="GLO",
        reference_product="c",
        metadata={"life_cycle_stage": "Avoided products"},
        exchanges=[
            Exchange(
                id=uuid.uuid5(uuid.NAMESPACE_DNS, "run-word-stage-production"),
                type="production",
                name="c",
                amount=1.0,
                unit="unit",
            ),
            Exchange(
                id=uuid.uuid5(uuid.NAMESPACE_DNS, "run-word-stage-avoided"),
                type="product",
                name="electricity",
                amount=0.2,
                unit="kilowatt hour",
                input=elec,
                avoided=True,
            ),
        ],
    )
    front = Process(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "run-word-stage-front"),
        code="fu",
        name="fu",
        unit="unit",
        location="GLO",
        reference_product="fu",
        metadata={"life_cycle_stage": "A"},
        exchanges=[
            Exchange(
                id=uuid.uuid5(uuid.NAMESPACE_DNS, "run-word-stage-front-production"),
                type="production",
                name="fu",
                amount=1.0,
                unit="unit",
            ),
            Exchange(
                id=uuid.uuid5(uuid.NAMESPACE_DNS, "run-word-stage-front-elec"),
                type="product",
                name="electricity",
                amount=1.0,
                unit="kilowatt hour",
                input=elec,
            ),
            Exchange(
                id=uuid.uuid5(uuid.NAMESPACE_DNS, "run-word-stage-front-credit"),
                type="product",
                name="c",
                amount=1.0,
                unit="unit",
                input=ForegroundRef(code="c"),
            ),
        ],
    )
    system = ProductSystem(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "run-word-stage-system"),
        name="word_stage_run",
        database=FIXTURE_DATABASE,
        processes=[front, credit],
        reference_process="fu",
    )
    await context.storage.put_product_system(system, context.actor, "created")
    stored = await context.storage.get_product_system(system.id)
    bound = dataclasses.replace(context, launcher=RecordingLauncher())
    async with Client(build_server(bound)) as client:
        answer = await client.call_tool("start_monte_carlo", starting(stored, n=2, n_min=1))
    run = answer.structured_content["value"]
    assert run["separate"] == {"avoided_products": False, "stages": []}


async def test_a_run_over_a_shared_taking_is_refused_before_it_posts_anything(
    context: ServerContext,
) -> None:
    elec = BackgroundRef(database=FIXTURE_DATABASE.name, id=FIXTURE_CODES["elec"])
    inner = Process(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "run-shared-inner"),
        code="x",
        name="x",
        unit="kilogram",
        location="GLO",
        reference_product="x",
        metadata={"life_cycle_stage": "X"},
        exchanges=[
            Exchange(
                id=uuid.uuid5(uuid.NAMESPACE_DNS, "run-shared-inner-production"),
                type="production",
                name="x",
                amount=1.0,
                unit="kilogram",
            ),
            Exchange(
                id=uuid.uuid5(uuid.NAMESPACE_DNS, "run-shared-inner-elec"),
                type="product",
                name="electricity",
                amount=1.0,
                unit="kilowatt hour",
                input=elec,
            ),
        ],
    )
    linked = ProductSystem(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "run-shared-linked"),
        name="shared_link",
        database=FIXTURE_DATABASE,
        processes=[inner],
        reference_process="x",
    )
    linked = linked.model_copy(update={"hash": content_hash(linked)})
    held_link = await stored(context, linked)

    def taker(code: str, stage: str | None) -> Process:
        return Process(
            id=uuid.uuid5(uuid.NAMESPACE_DNS, f"run-shared-{code}"),
            code=code,
            name=code,
            unit="kilogram",
            location="GLO",
            reference_product=code,
            metadata={"life_cycle_stage": stage},
            exchanges=[
                Exchange(
                    id=uuid.uuid5(uuid.NAMESPACE_DNS, f"run-shared-{code}-production"),
                    type="production",
                    name=code,
                    amount=1.0,
                    unit="kilogram",
                ),
                Exchange(
                    id=uuid.uuid5(uuid.NAMESPACE_DNS, f"run-shared-{code}-link"),
                    type="product",
                    name="shared_link",
                    amount=1.0,
                    unit="kilogram",
                    input=SystemRef(
                        product_system_id=held_link.id, at_hash=content_hash(held_link)
                    ),
                ),
            ],
        )

    host = ProductSystem(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "run-shared-host"),
        name="shared_host",
        database=FIXTURE_DATABASE,
        processes=[taker("p", None), taker("q", "A")],
        reference_process="p",
    )
    held_host = await stored(context, host)
    before = len(await context.runs.list_runs())
    bound = dataclasses.replace(context, launcher=RecordingLauncher())
    async with Client(build_server(bound)) as client:
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "start_monte_carlo",
                {
                    **starting(held_host, n=2, n_min=1),
                    "reported_separately": {"avoided_products": False, "stages": ["X"]},
                },
            )
    payload = json.loads(str(caught.value))
    assert payload["error"] == "invalid"
    assert "shared_link is taken by q too" in payload["message"]
    assert "stage 'X'" in payload["message"]
    assert bound.launcher.started == []
    assert len(await context.runs.list_runs()) == before
