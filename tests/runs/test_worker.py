from __future__ import annotations

import asyncio
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

from ecosemantic.backends.filesystem.records import RecordFolder
from ecosemantic.backends.filesystem.run_folder import run_dir
from ecosemantic.backends.filesystem.runs import FilesystemRuns
from ecosemantic.backends.native.calculation import NativeCalculation
from ecosemantic.backends.native.inventory import NativeInventory
from ecosemantic.backends.native.store import NativeStore
from ecosemantic.compute.parameters import materialize
from ecosemantic.conformance.data import CODES as FIXTURE_CODES
from ecosemantic.conformance.data import FIXTURE_DATABASE, FIXTURE_DB
from ecosemantic.conformance.systems import fixture_system
from ecosemantic.mcp.calculation import demand_of
from ecosemantic.mcp.context import AGENT, ServerContext
from ecosemantic.model.canonical import content_hash
from ecosemantic.model.entities import Exchange, Process, ProductSystem, state_of
from ecosemantic.model.refs import BackgroundRef, ForegroundRef, SystemRef
from ecosemantic.model.separate import Separate, counted_model
from ecosemantic.package.resolver import InventoryResolver
from ecosemantic.ports.types import MonteCarloConfig, Run, RunDraft, RunPatch, System
from ecosemantic.runs.worker import carry_run, main, run_once
from tests.memory_runs import MemoryRuns
from tests.memory_storage import MemoryStorage


async def queued(
    context: ServerContext,
    runs_root: Path,
    system: ProductSystem,
    n: int,
    separate: Separate | None = None,
    seed: int = 12345,
) -> tuple[FilesystemRuns, uuid.UUID]:
    """A queued run over the fixture system, pinned at the hash it is stored under."""
    runs = FilesystemRuns(runs_root)
    methods = await context.inventory.list_methods(system.database.name, None)
    run = await runs.post_run(
        RunDraft(
            product_system_id=system.id,
            at_hash=content_hash(system),
            demand=demand_of(system, None),
            methods=methods[:1],
            config=MonteCarloConfig(n=n, n_min=1, n_max=200, seed=seed),
            separate=Separate() if separate is None else separate,
        )
    )
    return runs, run.id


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


def without_exchanges(whole: ProductSystem, stage: str) -> ProductSystem:
    """The system with every own exchange of a process of that stage deleted, its production and
    foreground inputs kept."""
    processes = []
    for process in whole.processes:
        if process.metadata.get("life_cycle_stage") != stage:
            processes.append(process)
            continue
        kept = [
            exchange
            for exchange in process.exchanges
            if exchange.type == "production" or isinstance(exchange.input, ForegroundRef)
        ]
        processes.append(process.model_copy(update={"exchanges": kept}))
    return whole.model_copy(update={"processes": processes})


async def test_a_run_with_a_stage_reported_separately_samples_without_its_exchanges(
    context: ServerContext,
    systems_dir: Path,
    bundle_dir: Path,
    tmp_path: Path,
    fixture_system_stored: ProductSystem,
) -> None:
    system = staged(fixture_system_stored, {"widget": "assembly", "frame": "use"})
    await context.storage.put_product_system(system, context.actor, "created")
    stored = await context.storage.get_product_system(system.id)
    runs, run_id = await queued(
        context, tmp_path, stored, 6, separate=Separate(stages=("use",)), seed=1
    )
    await asyncio.to_thread(run_once, systems_dir, bundle_dir, tmp_path, run_id)
    done = await runs.get_run(run_id)
    assert done.status == "done" and done.result is not None
    deleted = without_exchanges(materialize(stored), "use")
    expected = await context.calculation.monte_carlo(
        System(database=deleted.database.name, product_system=deleted),
        done.demand,
        done.methods,
        done.config,
    )
    assert [category.samples for category in done.result.categories] == [
        category.samples for category in expected.categories
    ]
    assert done.result == expected


async def test_a_run_with_nothing_reported_separately_samples_the_whole_system(
    context: ServerContext,
    systems_dir: Path,
    bundle_dir: Path,
    tmp_path: Path,
    fixture_system_stored: ProductSystem,
) -> None:
    system = staged(fixture_system_stored, {"widget": "assembly", "frame": "use"})
    await context.storage.put_product_system(system, context.actor, "created")
    stored = await context.storage.get_product_system(system.id)
    runs, run_id = await queued(context, tmp_path, stored, 6, separate=Separate(), seed=1)
    await asyncio.to_thread(run_once, systems_dir, bundle_dir, tmp_path, run_id)
    done = await runs.get_run(run_id)
    assert done.status == "done" and done.result is not None
    whole = materialize(stored)
    expected = await context.calculation.monte_carlo(
        System(database=whole.database.name, product_system=whole),
        done.demand,
        done.methods,
        done.config,
    )
    assert done.result == expected


async def test_the_worker_carries_a_queued_run_to_done(
    context: ServerContext,
    systems_dir: Path,
    bundle_dir: Path,
    tmp_path: Path,
    fixture_system_stored: ProductSystem,
) -> None:
    runs, run_id = await queued(context, tmp_path, fixture_system_stored, 4)
    await asyncio.to_thread(run_once, systems_dir, bundle_dir, tmp_path, run_id)
    done = await runs.get_run(run_id)
    assert done.status == "done"
    assert done.result is not None and done.result.n == 4
    assert done.result.database == await context.inventory.get_database(FIXTURE_DB)
    assert done.progress.iterations == 4
    assert done.started_at is not None and done.finished_at is not None
    system = System(
        database=fixture_system_stored.database.name,
        product_system=materialize(fixture_system_stored),
    )
    # the same seed and config answer the same samples in this process
    assert done.result == await context.calculation.monte_carlo(
        system, done.demand, done.methods, done.config
    )


async def test_the_worker_beats_its_heartbeat_at_start_and_at_each_draw(
    context: ServerContext,
    systems_dir: Path,
    bundle_dir: Path,
    tmp_path: Path,
    fixture_system_stored: ProductSystem,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runs, run_id = await queued(context, tmp_path, fixture_system_stored, 4)
    beaten: list[Path] = []
    monkeypatch.setattr("ecosemantic.runs.worker.beat", beaten.append)
    await asyncio.to_thread(run_once, systems_dir, bundle_dir, tmp_path, run_id)
    assert (await runs.get_run(run_id)).status == "done"
    # once before the run reads its system, then once for each of the four draws
    assert beaten == [run_dir(tmp_path, run_id)] * 5


async def test_a_run_asked_to_stop_is_cancelled_and_keeps_what_it_had(
    context: ServerContext,
    systems_dir: Path,
    bundle_dir: Path,
    tmp_path: Path,
    fixture_system_stored: ProductSystem,
) -> None:
    runs, run_id = await queued(context, tmp_path, fixture_system_stored, 50)
    await runs.update_run(run_id, RunPatch(cancel_requested=True))
    await asyncio.to_thread(run_once, systems_dir, bundle_dir, tmp_path, run_id)
    stopped = await runs.get_run(run_id)
    assert stopped.status == "cancelled"
    # it stopped at the first report and kept that sample
    assert stopped.result is not None and 0 < stopped.result.n < 50


async def test_a_hash_the_store_does_not_hold_fails_as_the_envelope(
    context: ServerContext,
    systems_dir: Path,
    bundle_dir: Path,
    tmp_path: Path,
    fixture_system_stored: ProductSystem,
) -> None:
    runs = FilesystemRuns(tmp_path)
    run = await runs.post_run(
        RunDraft(
            product_system_id=fixture_system_stored.id,
            at_hash="0" * 64,
            demand=[],
            methods=[],
            config=MonteCarloConfig(n=2),
        )
    )
    args = ["--systems-dir", str(systems_dir), "--data-dir", str(bundle_dir)]
    args += ["--runs-dir", str(tmp_path), "--run", str(run.id)]
    assert await asyncio.to_thread(main, args) == 0
    failed = await runs.get_run(run.id)
    assert failed.status == "failed"
    assert failed.error is not None and failed.error.error == "not_found"


async def test_a_system_on_another_build_fails_as_the_envelope(
    context: ServerContext,
    systems_dir: Path,
    bundle_dir: Path,
    tmp_path: Path,
    fixture_system_stored: ProductSystem,
) -> None:
    system = fixture_system_stored.model_copy(deep=True, update={"hash": None})
    system.id = uuid.uuid5(system.id, "worker on another build")
    system.database = system.database.model_copy(update={"fingerprint": "0" * 64})
    await context.storage.put_product_system(system, context.actor, "created")
    stored = await context.storage.get_product_system(system.id)
    runs, run_id = await queued(context, tmp_path, stored, 2)
    await asyncio.to_thread(run_once, systems_dir, bundle_dir, tmp_path, run_id)
    failed = await runs.get_run(run_id)
    assert failed.status == "failed" and failed.error is not None
    assert failed.error.error == "conflict" and failed.error.details["named"] == "0" * 64


async def test_a_crash_inside_the_sampling_is_recorded_and_still_raised(
    context: ServerContext,
    systems_dir: Path,
    bundle_dir: Path,
    tmp_path: Path,
    fixture_system_stored: ProductSystem,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fall_over(self: object, *args: object, **kwargs: object) -> None:
        raise RuntimeError("the sampler fell over")

    monkeypatch.setattr(NativeCalculation, "monte_carlo", fall_over)
    runs, run_id = await queued(context, tmp_path, fixture_system_stored, 2)
    with pytest.raises(RuntimeError, match="the sampler fell over"):
        await asyncio.to_thread(run_once, systems_dir, bundle_dir, tmp_path, run_id)
    failed = await runs.get_run(run_id)
    assert failed.status == "failed" and failed.finished_at is not None
    assert failed.error is not None and failed.error.error == "failed"


def test_the_module_runs_as_a_subprocess() -> None:
    out = subprocess.run(
        [sys.executable, "-m", "ecosemantic.runs.worker", "--help"],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert out.returncode == 0 and "--run" in out.stdout


def test_main_refuses_without_its_arguments() -> None:
    try:
        main([])
    except SystemExit as exit_code:
        assert exit_code.code == 2
    else:
        raise AssertionError("main accepted no arguments")


async def test_the_worker_reads_the_record_once_an_iteration(
    context: ServerContext,
    systems_dir: Path,
    bundle_dir: Path,
    tmp_path: Path,
    fixture_system_stored: ProductSystem,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runs, run_id = await queued(context, tmp_path, fixture_system_stored, 4)
    reads: list[uuid.UUID] = []
    read = RecordFolder.read

    def counted(self: RecordFolder[Run], found: uuid.UUID) -> Run:
        reads.append(found)
        return read(self, found)

    monkeypatch.setattr(RecordFolder, "read", counted)
    await asyncio.to_thread(run_once, systems_dir, bundle_dir, tmp_path, run_id)
    # two reads and two patches around the sampling, then one patch an iteration
    assert len(reads) == 8


async def carried_system(storage: MemoryStorage) -> ProductSystem:
    """The fixture widget stored in a store in memory, as the run a test carries reads it."""
    system = fixture_system().product_system
    await storage.put_product_system(system, AGENT, "created")
    return system


async def memory_run(
    context: ServerContext, runs: MemoryRuns, system: ProductSystem, n: int
) -> uuid.UUID:
    """A queued run over a system in memory, pinned at the hash it is stored under."""
    methods = await context.inventory.list_methods(system.database.name, None)
    run = await runs.post_run(
        RunDraft(
            product_system_id=system.id,
            at_hash=content_hash(system),
            demand=demand_of(system, None),
            methods=methods[:1],
            config=MonteCarloConfig(n=n, n_min=1, n_max=200, seed=12345),
        )
    )
    return run.id


async def test_carry_run_runs_on_memory_stores(
    context: ServerContext, native_store: NativeStore
) -> None:
    storage = MemoryStorage(InventoryResolver(NativeInventory(native_store)))
    system = await carried_system(storage)
    runs = MemoryRuns()
    run_id = await memory_run(context, runs, system, 4)
    beats: list[int] = []

    async def beat() -> None:
        beats.append(1)

    await carry_run(storage, runs, NativeCalculation(native_store), run_id, beat)
    done = await runs.get_run(run_id)
    assert done.status == "done" and done.result is not None and done.result.n == 4
    # one beat before the first read, then one for each of the four draws
    assert beats == [1] * 5
    assert done.progress.iterations == 4


async def test_carry_run_stops_a_run_asked_to_cancel(
    context: ServerContext, native_store: NativeStore
) -> None:
    storage = MemoryStorage(InventoryResolver(NativeInventory(native_store)))
    system = await carried_system(storage)
    runs = MemoryRuns()
    run_id = await memory_run(context, runs, system, 50)
    beats: list[int] = []

    async def beat() -> None:
        beats.append(1)
        if len(beats) == 3:
            await runs.cancel_run(run_id)

    await carry_run(storage, runs, NativeCalculation(native_store), run_id, beat)
    stopped = await runs.get_run(run_id)
    assert stopped.status == "cancelled"
    assert stopped.result is not None and 0 < stopped.result.n < 50


async def test_a_run_reporting_avoided_products_samples_its_counted_model(
    context: ServerContext,
    systems_dir: Path,
    bundle_dir: Path,
    tmp_path: Path,
    fixture_system_stored: ProductSystem,
) -> None:
    system = fixture_system_stored.model_copy(deep=True)
    widget = system.process("widget")
    elec = BackgroundRef(database=FIXTURE_DB, id=FIXTURE_CODES["elec"])
    widget.exchanges.append(
        Exchange(
            id=uuid.uuid5(uuid.NAMESPACE_DNS, "worker avoided electricity"),
            type="product",
            name="avoided electricity",
            amount=3.0,
            unit="kilowatt hour",
            input=elec,
            avoided=True,
        )
    )
    system = system.model_copy(
        deep=True,
        update={
            "id": uuid.uuid5(system.id, "worker avoided"),
            "name": "worker avoided",
            "processes": [widget, system.process("frame")],
            "hash": None,
        },
    )
    await context.storage.put_product_system(system, context.actor, "created")
    stored = await context.storage.get_product_system(system.id)
    runs, run_id = await queued(
        context,
        tmp_path,
        stored,
        4,
        separate=Separate(avoided_products=True, stages=()),
        seed=1,
    )
    await asyncio.to_thread(run_once, systems_dir, bundle_dir, tmp_path, run_id)
    done = await runs.get_run(run_id)
    assert done.status == "done" and done.result is not None
    counted, counted_linked = counted_model(materialize(stored), {}, done.separate)
    expected = await context.calculation.monte_carlo(
        System.of(counted, counted_linked),
        done.demand,
        done.methods,
        done.config,
    )
    assert done.result == expected


async def test_a_run_of_a_counted_link_draws_the_counted_score_and_the_whole_with_nothing_said(
    context: ServerContext,
    systems_dir: Path,
    bundle_dir: Path,
    tmp_path: Path,
) -> None:
    steel = BackgroundRef(database=FIXTURE_DB, id=FIXTURE_CODES["steel"])
    elec = BackgroundRef(database=FIXTURE_DB, id=FIXTURE_CODES["elec"])
    inner_process = Process(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "worker-link-process"),
        code="p",
        name="p",
        unit="unit",
        location="GLO",
        reference_product="p",
        exchanges=[
            Exchange(
                id=uuid.uuid5(uuid.NAMESPACE_DNS, "worker-link-production"),
                type="production",
                name="p",
                amount=1.0,
                unit="unit",
            ),
            Exchange(
                id=uuid.uuid5(uuid.NAMESPACE_DNS, "worker-link-steel"),
                type="product",
                name="steel",
                amount=1.0,
                unit="kilogram",
                input=steel,
            ),
            Exchange(
                id=uuid.uuid5(uuid.NAMESPACE_DNS, "worker-link-avoided"),
                type="product",
                name="electricity avoided",
                amount=2.0,
                unit="kilowatt hour",
                input=elec,
                avoided=True,
            ),
        ],
    )
    inner = ProductSystem(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "worker-link-system"),
        name="worker_link",
        database=FIXTURE_DATABASE,
        processes=[inner_process],
        reference_process="p",
    )
    await context.storage.put_product_system(inner, context.actor, "created")
    stored_inner = await context.storage.get_product_system(inner.id)
    host_process = Process(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "worker-link-host-process"),
        code="h",
        name="h",
        unit="unit",
        location="GLO",
        reference_product="h",
        exchanges=[
            Exchange(
                id=uuid.uuid5(uuid.NAMESPACE_DNS, "worker-link-host-production"),
                type="production",
                name="h",
                amount=1.0,
                unit="unit",
            ),
            Exchange(
                id=uuid.uuid5(uuid.NAMESPACE_DNS, "worker-link-host-link"),
                type="product",
                name="p",
                amount=1.0,
                unit="unit",
                input=SystemRef(product_system_id=stored_inner.id, at_hash=state_of(stored_inner)),
            ),
        ],
    )
    host = ProductSystem(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "worker-link-host-system"),
        name="worker_link_host",
        database=FIXTURE_DATABASE,
        processes=[host_process],
        reference_process="h",
    )
    await context.storage.put_product_system(host, context.actor, "created")
    stored_host = await context.storage.get_product_system(host.id)
    runs, run_id = await queued(
        context,
        tmp_path,
        stored_host,
        3,
        separate=Separate(avoided_products=True, stages=()),
        seed=1,
    )
    await asyncio.to_thread(run_once, systems_dir, bundle_dir, tmp_path, run_id)
    counted = await runs.get_run(run_id)
    assert counted.status == "done" and counted.result is not None
    assert all(
        sample == pytest.approx(2.78)
        for category in counted.result.categories
        for sample in category.samples or []
    )
    whole_runs, whole_id = await queued(
        context, tmp_path, stored_host, 3, separate=Separate(), seed=1
    )
    await asyncio.to_thread(run_once, systems_dir, bundle_dir, tmp_path, whole_id)
    whole = await whole_runs.get_run(whole_id)
    assert whole.status == "done" and whole.result is not None
    assert all(
        sample == pytest.approx(0.78)
        for category in whole.result.categories
        for sample in category.samples or []
    )
