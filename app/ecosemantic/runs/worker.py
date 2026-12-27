"""One run, in its own process: read the record, sample, and write back what happened."""

from __future__ import annotations

import argparse
import asyncio
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path

from ecosemantic.backends.filesystem.run_folder import beat, run_dir
from ecosemantic.backends.filesystem.runs import FilesystemRuns
from ecosemantic.backends.filesystem.systems import FilesystemSystemRecords
from ecosemantic.backends.native.calculation import NativeCalculation
from ecosemantic.backends.native.inventory import NativeInventory
from ecosemantic.backends.native.store import NativeStore
from ecosemantic.compute.links import linked_documents
from ecosemantic.compute.parameters import materialize
from ecosemantic.compute.totals import with_totals
from ecosemantic.engine.solver import DEFAULT_SOLVER, SOLVERS, SolverName
from ecosemantic.errors import EcoSemanticError, error_payload, failure_payload
from ecosemantic.model.separate import counted_model
from ecosemantic.package.resolver import InventoryResolver
from ecosemantic.package.systems import StoredSystems
from ecosemantic.ports.calculation import CalculationPort
from ecosemantic.ports.run import RunPort
from ecosemantic.ports.storage import StoragePort
from ecosemantic.ports.types import MonteCarloResult, RunPatch, RunProgress, System


async def _beaten(beat: Callable[[], Awaitable[None]]) -> None:
    """A run's beat, awaited on the loop a worker hands it to."""
    await beat()


def _reporter(
    runs: RunPort,
    run_id: uuid.UUID,
    beat: Callable[[], Awaitable[None]],
    loop: asyncio.AbstractEventLoop,
) -> Callable[[int, float | None], bool]:
    """A callback for the sampling loop: beat the heartbeat, record the iteration, and stop when
    asked.

    The sampling loop calls it on the store's worker thread, which runs no event loop, so it hands
    the beat and the patch to the loop `carry_run` runs on and waits for them.
    """

    def watch(iterations: int, worst: float | None) -> bool:
        asyncio.run_coroutine_threadsafe(_beaten(beat), loop).result()
        patched = asyncio.run_coroutine_threadsafe(
            runs.update_run(
                run_id, RunPatch(progress=RunProgress(iterations=iterations, worst_rel_se=worst))
            ),
            loop,
        ).result()
        return not patched.cancel_requested

    return watch


async def carry_run(
    storage: StoragePort,
    runs: RunPort,
    calculation: CalculationPort,
    run_id: uuid.UUID,
    beat: Callable[[], Awaitable[None]],
) -> None:
    """Carry one run to a terminal status on the ports given, beating as it samples.

    The one bridge from the sampling loop's thread to this loop, which the run store is written
    from, is `_reporter`, so a store on an asynchronous pool carries a run as the folder store
    does.
    """
    await beat()
    run = await runs.get_run(run_id)
    await runs.update_run(run_id, RunPatch(status="running", started_at=datetime.now(UTC)))
    try:
        stored = await storage.get_version(run.product_system_id, run.at_hash)
        linked = await linked_documents(stored, storage.get_version)
        counted, counted_linked = counted_model(materialize(stored), linked, run.separate)
        system = System.of(counted, counted_linked)
        result: MonteCarloResult = with_totals(
            await calculation.monte_carlo(
                system,
                run.demand,
                run.methods,
                run.config,
                on_iteration=_reporter(runs, run_id, beat, asyncio.get_running_loop()),
            ),
            run.weighting_sets,
            run.methods,
        )
        asked = (await runs.get_run(run_id)).cancel_requested
        await runs.update_run(
            run_id,
            RunPatch(
                status="cancelled" if asked else "done",
                result=result,
                finished_at=datetime.now(UTC),
            ),
        )
    except EcoSemanticError as error:
        await runs.update_run(
            run_id,
            RunPatch(status="failed", error=error_payload(error), finished_at=datetime.now(UTC)),
        )
    except Exception as error:
        await runs.update_run(
            run_id,
            RunPatch(
                status="failed",
                error=failure_payload(str(error)),
                finished_at=datetime.now(UTC),
            ),
        )
        raise


async def _carry(
    systems: Path, data: Path, runs_root: Path, run_id: uuid.UUID, solver: SolverName
) -> None:
    runs = FilesystemRuns(runs_root)
    folder = run_dir(runs_root, run_id)
    store = NativeStore(data, solver)
    try:
        resolver = InventoryResolver(NativeInventory(store))
        storage = StoredSystems(FilesystemSystemRecords(systems), resolver)

        async def beat_in_the_folder() -> None:
            await asyncio.to_thread(beat, folder)

        await carry_run(storage, runs, NativeCalculation(store), run_id, beat_in_the_folder)
    finally:
        store.close()


def run_once(
    systems: Path,
    data: Path,
    runs_root: Path,
    run_id: uuid.UUID,
    solver: SolverName = DEFAULT_SOLVER,
) -> None:
    """Carry one run to a terminal status, in this process, under the named solver."""
    asyncio.run(_carry(systems, data, runs_root, run_id, solver))


def main(argv: list[str] | None = None) -> int:
    """Carry the run the arguments name; 0 whatever status it reached, 2 on a usage error."""
    parser = argparse.ArgumentParser(prog="ecosemantic-run")
    parser.add_argument("--systems-dir", required=True, type=Path)
    parser.add_argument("--data-dir", required=True, type=Path)
    parser.add_argument("--runs-dir", required=True, type=Path)
    parser.add_argument("--run", required=True, type=uuid.UUID)
    parser.add_argument("--solver", choices=SOLVERS, default=DEFAULT_SOLVER)
    args = parser.parse_args(argv)
    run_once(args.systems_dir, args.data_dir, args.runs_dir, args.run, args.solver)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
