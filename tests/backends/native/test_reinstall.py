"""A store that holds a database open while another process installs it again."""

import asyncio
import dataclasses
import threading
from pathlib import Path

import pytest

from ecosemantic.backends.native.calculation import NativeCalculation
from ecosemantic.backends.native.install import install
from ecosemantic.backends.native.inventory import NativeInventory
from ecosemantic.backends.native.store import NativeStore
from ecosemantic.conformance.background import NOW, fixture_rows
from ecosemantic.conformance.data import CODES, FIXTURE_DB, FIXTURE_FINGERPRINT
from ecosemantic.conformance.systems import fixture_system
from ecosemantic.engine.background import Background
from ecosemantic.errors import NotFound, OtherBuild
from ecosemantic.model.entities import Method
from ecosemantic.model.refs import BackgroundRef, ForegroundRef
from ecosemantic.package.background import read_background
from ecosemantic.package.base_writer import write_base_bundle
from ecosemantic.ports.types import DemandItem

GWP = Method.of(
    ("fixture", "gwp", "climate change", "GWP100"), "kg CO2-Eq", direction=None, caveat=None
)
WIDGET = [DemandItem(ref=ForegroundRef(code="widget"), amount=1.0)]
STEEL = BackgroundRef(database=FIXTURE_DB, id=CODES["steel"])
RENAMED = "steel production, recycled"


def put(data: Path, *, changed: bool = False) -> None:
    """Install the fixture, or the fixture with steel renamed and every input of it doubled, over
    whatever build the directory holds."""
    rows = fixture_rows()
    if changed:
        rows = dataclasses.replace(
            rows,
            datasets=tuple(
                dataclasses.replace(
                    dataset,
                    name=RENAMED,
                    exchanges=tuple(
                        exchange
                        if exchange.kind == "production"
                        else dataclasses.replace(
                            exchange, amount=2 * exchange.amount, uncertainty=None
                        )
                        for exchange in dataset.exchanges
                    ),
                )
                if dataset.code == CODES["steel"]
                else dataset
                for dataset in rows.datasets
            ),
        )
    source = data / f"{'changed' if changed else 'first'}.zip"
    source.unlink(missing_ok=True)
    data.mkdir(parents=True, exist_ok=True)
    written = write_base_bundle(
        rows, scheme="olca", name=FIXTURE_DB, version="1", destination=source, now=NOW
    )
    install(
        data,
        read_background(written.bundle, FIXTURE_DB, foreground=frozenset()),
        written.bundle,
        version="1",
        system_model="unit process",
        replace=True,
    )


@pytest.fixture
def running(tmp_path: Path):
    """A store that has read a dataset and scored a system, so it holds everything open."""
    put(tmp_path)
    store = NativeStore(tmp_path)

    async def used() -> None:
        assert (await NativeInventory(store).get_process(STEEL)).name == "steel production"
        score = await NativeCalculation(store).score(fixture_system(), WIDGET, GWP)
        assert score.value == pytest.approx(4.158)

    asyncio.run(used())
    yield store
    store.close()


async def test_a_dataset_read_after_a_reinstall_is_the_new_build_s(
    tmp_path: Path, running: NativeStore
) -> None:
    put(tmp_path, changed=True)
    assert (await NativeInventory(running).get_process(STEEL)).name == RENAMED


async def test_a_new_system_is_stamped_with_the_reinstalled_build(
    tmp_path: Path, running: NativeStore
) -> None:
    put(tmp_path, changed=True)
    named = running.registered(FIXTURE_DB).database.fingerprint
    held = running.call(FIXTURE_DB, lambda: running.background(FIXTURE_DB))
    assert named == held.fingerprint() != FIXTURE_FINGERPRINT


async def test_a_system_on_the_build_a_reinstall_replaced_is_refused(
    tmp_path: Path, running: NativeStore
) -> None:
    put(tmp_path, changed=True)
    with pytest.raises(OtherBuild) as raised:
        await NativeCalculation(running).score(fixture_system(), WIDGET, GWP)
    assert raised.value.named == FIXTURE_FINGERPRINT


async def test_a_reinstall_while_a_calculation_waits_its_turn_is_refused_not_scored(
    tmp_path: Path, running: NativeStore
) -> None:
    busy, free = threading.Event(), threading.Event()

    def hold() -> None:
        busy.set()
        assert free.wait(20)

    holding = asyncio.create_task(running.run(FIXTURE_DB, hold))
    await asyncio.to_thread(busy.wait, 20)
    waiting = asyncio.create_task(NativeCalculation(running).score(fixture_system(), WIDGET, GWP))
    # the calculation passes everything it checks before its turn on the worker thread
    await asyncio.sleep(0.05)
    await asyncio.to_thread(put, tmp_path, changed=True)
    free.set()
    await holding
    with pytest.raises(OtherBuild):
        await waiting


def test_a_job_keeps_the_build_it_started_on(tmp_path: Path, running: NativeStore) -> None:
    def job() -> tuple[object, Background, object, Background]:
        entry, background = running.registered(FIXTURE_DB), running.background(FIXTURE_DB)
        put(tmp_path, changed=True)
        return entry, background, running.registered(FIXTURE_DB), running.background(FIXTURE_DB)

    entry, background, entry_after, background_after = running.call(FIXTURE_DB, job)
    assert entry is entry_after and background is background_after
    assert running.registered(FIXTURE_DB).database.fingerprint != FIXTURE_FINGERPRINT


async def test_a_database_taken_away_is_not_served_from_what_the_store_held(
    tmp_path: Path, running: NativeStore
) -> None:
    # the pointer alone: Windows deletes no file of a build the store holds open
    (tmp_path / "databases" / "fixture" / "current").unlink()
    with pytest.raises(NotFound, match="no database 'fixture'"):
        await NativeInventory(running).get_process(STEEL)
