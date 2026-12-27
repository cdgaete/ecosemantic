from __future__ import annotations

import json
import math
import zipfile
from pathlib import Path

import pytest

from ecosemantic.backends.native.calculation import NativeCalculation
from ecosemantic.backends.native.install import install
from ecosemantic.backends.native.store import NativeStore
from ecosemantic.compute.links import linked_documents
from ecosemantic.compute.overrides import apply_case
from ecosemantic.compute.parameters import materialize
from ecosemantic.compute.render import product_flow_id
from ecosemantic.errors import Conflict, Invalid, NotFound
from ecosemantic.model.entities import Method, ProductSystem, Uncertainty
from ecosemantic.model.refs import (
    BackgroundRef,
    DemandItem,
    ForegroundRef,
    SystemRef,
    split_native_id,
)
from ecosemantic.package.background import read_background
from ecosemantic.package.manifest import CHANGELOG, BaseDatabase, Changelog, read_manifest
from ecosemantic.package.release import build_release
from ecosemantic.package.wholeness import misses
from ecosemantic.ports.types import System
from tests.database_fixture import BASE
from tests.openlca_fixture import METHOD
from tests.package.conftest import AGENT, BASE_DB, NOW, Bench, WordBench


def _methods(database: str) -> list[Method]:
    return [
        Method.of(
            (database, METHOD, "climate change", "climate change"),
            "kg CO2-Eq",
            direction=None,
            caveat=None,
        ),
        Method.of(
            (database, METHOD, "water use", "water use"),
            "m3",
            direction=None,
            caveat=None,
        ),
    ]


async def _platform(
    calculation: NativeCalculation, bench: Bench, system: ProductSystem, case: str | None
) -> list[float]:
    resolved = apply_case(system, system.case(case)) if case else materialize(system)
    linked = await linked_documents(system, bench.storage.get_version)
    demand = [DemandItem(ref=ForegroundRef(code=system.reference_process), amount=1.0)]
    scores = await calculation.scores(System.of(resolved, linked), demand, _methods(BASE))
    return [s.value for s in scores]


async def test_a_release_scores_every_reference_dataset_as_the_platform_does(bench: Bench) -> None:
    target = bench.root / "release.zip"
    manifest = await build_release(
        bench.storage, bench.base_bundle, BASE_DB, "release", "1", target, None, NOW
    )
    assert misses(target) == [] and read_manifest(target) == manifest
    assert {(d.process_code, d.case) for d in manifest.datasets} == {
        ("assembly", "light"),
        ("casing", "light"),
        ("assembly", "heavy"),
        ("casing", "heavy"),
        ("device", "base"),
    }
    imported = read_background(target, "release", foreground=frozenset())
    install(bench.store.directory, imported, target, version="1", system_model="unit process")
    store = NativeStore(bench.store.directory)
    calculation = NativeCalculation(store)
    systems = {bench.casing.id: bench.casing, bench.device.id: bench.device}
    for dataset in manifest.datasets:
        system = systems[dataset.product_system_id]
        if dataset.process_code != system.reference_process:
            continue
        ref = BackgroundRef(
            database="release",
            id=f"{dataset.id}_{product_flow_id(system.id, dataset.process_code)}",
        )
        released = await calculation.scores(
            System(database="release"), [DemandItem(ref=ref, amount=1.0)], _methods("release")
        )
        case = None if dataset.case == "base" else dataset.case
        platform = await _platform(calculation, bench, system, case)
        for got, want in zip([s.value for s in released], platform, strict=True):
            assert got == pytest.approx(want, rel=1e-12)
    store.close()


async def test_a_second_release_says_what_changed(bench: Bench) -> None:
    first = bench.root / "r1.zip"
    await build_release(bench.storage, bench.base_bundle, BASE_DB, "release", "1", first, None, NOW)
    edited = bench.device.model_copy(deep=True)
    edited.process("device").exchanges[2].amount = 0.3
    await bench.storage.put_product_system(edited, AGENT, "more direct CO2")
    second = bench.root / "r2.zip"
    manifest = await build_release(
        bench.storage, bench.base_bundle, BASE_DB, "release", "2", second, first, NOW
    )
    log = changelog_of(second)
    device = [d.id for d in manifest.datasets if d.process_code == "device"]
    assert log.changed == device and log.added == [] and log.removed == []
    assert len(log.unchanged) == 4 and log.previous == "1"


async def test_the_gates_refuse_before_anything_is_written(bench: Bench) -> None:
    taken = bench.root / "taken.zip"
    taken.write_bytes(b"")
    with pytest.raises(Conflict, match="taken.zip"):
        await build_release(
            bench.storage, bench.base_bundle, BASE_DB, "release", "1", taken, None, NOW
        )
    with pytest.raises(Invalid, match="not on"):
        await build_release(
            bench.storage,
            bench.base_bundle,
            BaseDatabase(name="other", version="1"),
            "release",
            "1",
            bench.root / "a.zip",
            None,
            NOW,
        )
    edited = bench.casing.model_copy(deep=True)
    edited.process("casing").exchanges[2].amount = 0.07
    await bench.storage.put_product_system(edited, AGENT, "edit behind the link")
    with pytest.raises(Invalid, match="device"):
        await build_release(
            bench.storage,
            bench.base_bundle,
            BASE_DB,
            "release",
            "1",
            bench.root / "b.zip",
            None,
            NOW,
        )
    assert not (bench.root / "b.zip").exists() and not (bench.root / "b.zip.partial").exists()


async def test_a_link_naming_no_case_of_a_system_with_cases_is_refused(bench: Bench) -> None:
    caseless = bench.device.model_copy(deep=True)
    link = caseless.process("device").exchanges[1]
    link.input = SystemRef(product_system_id=bench.casing.id, at_hash=bench.casing.hash, case=None)
    await bench.storage.put_product_system(caseless, AGENT, "link the casing's base")
    with pytest.raises(NotFound, match="casing"):
        await build_release(
            bench.storage,
            bench.base_bundle,
            BASE_DB,
            "release",
            "1",
            bench.root / "c.zip",
            None,
            NOW,
        )


def changelog_of(bundle: Path) -> Changelog:
    with zipfile.ZipFile(bundle) as zipped:
        return Changelog.model_validate_json(zipped.read(CHANGELOG))


def _word_methods(database: str, bench: WordBench) -> list[Method]:
    family, category, indicator = bench.gwp
    return [
        Method.of(
            (database, family, category, indicator),
            "kg CO2-Eq",
            direction=None,
            caveat=None,
        )
    ]


async def _word_platform(
    calculation: NativeCalculation, bench: WordBench, code: str
) -> list[float]:
    resolved = materialize(bench.system)
    linked = await linked_documents(bench.system, bench.storage.get_version)
    demand = [DemandItem(ref=ForegroundRef(code=code), amount=1.0)]
    scores = await calculation.scores(
        System.of(resolved, linked), demand, _word_methods(bench.base_name, bench)
    )
    return [s.value for s in scores]


async def test_a_release_of_words_scores_each_process_as_a_foreground_on_each_base_form(
    word_bench: WordBench,
) -> None:
    target = word_bench.root / "words-release.zip"
    manifest = await build_release(
        word_bench.storage,
        word_bench.base_bundle,
        word_bench.base_db,
        "release",
        "1",
        target,
        None,
        NOW,
    )
    assert misses(target) == []
    assert {d.process_code for d in manifest.datasets} == {"main", "sink"}
    main_dataset = next(d for d in manifest.datasets if d.process_code == "main")
    with zipfile.ZipFile(target) as zipped:
        main = json.loads(zipped.read(f"processes/{main_dataset.id}.json"))
    base_flow = split_native_id(word_bench.treatment.id)[1]
    sent = next(e for e in main["exchanges"] if e.get("flow", {}).get("@id") == base_flow)
    assert "amountFormula" not in sent
    assert sent["amount"] == pytest.approx(-3.0 if sent["isInput"] else 3.0)
    imported = read_background(target, "release", foreground=frozenset())
    install(
        word_bench.store.directory,
        imported,
        target,
        version="1",
        system_model="unit process",
    )
    store = NativeStore(word_bench.store.directory)
    calculation = NativeCalculation(store)
    for dataset in manifest.datasets:
        ref = BackgroundRef(
            database="release",
            id=f"{dataset.id}_{product_flow_id(word_bench.system.id, dataset.process_code)}",
        )
        released = await calculation.scores(
            System(database="release"),
            [DemandItem(ref=ref, amount=1.0)],
            _word_methods("release", word_bench),
        )
        platform = await _word_platform(calculation, word_bench, dataset.process_code)
        for got, want in zip([s.value for s in released], platform, strict=True):
            assert got == pytest.approx(want, rel=1e-12)
    store.close()


@pytest.mark.parametrize(
    "spread",
    [
        Uncertainty(type="lognormal", params={"loc": math.log(3.0), "scale": 0.2}),
        Uncertainty(
            type="triangular",
            params={"minimum": 2.5, "loc": 3.0, "maximum": 3.5},
        ),
    ],
    ids=["lognormal", "triangular"],
)
async def test_a_release_centres_a_base_wastes_spread_on_the_amount_it_stands_beside(
    word_bench: WordBench, spread: Uncertainty, tmp_path: Path
) -> None:
    system = word_bench.system.model_copy(deep=True)
    sent = next(
        exchange
        for exchange in system.process("main").exchanges
        if exchange.name == "scrap to base"
    )
    sent.uncertainty = spread
    await word_bench.storage.put_product_system(system, AGENT, "waste spread")
    target = tmp_path / f"spread-{spread.type}.zip"
    manifest = await build_release(
        word_bench.storage,
        word_bench.base_bundle,
        word_bench.base_db,
        "release",
        "1",
        target,
        None,
        NOW,
    )
    imported = read_background(target, "release", foreground=frozenset())
    main = next(dataset for dataset in manifest.datasets if dataset.process_code == "main")
    dataset = imported.datasets[("release", f"{main.id}_{product_flow_id(system.id, 'main')}")]
    provider, flow_id = split_native_id(word_bench.treatment.id)
    row = next(
        exchange
        for exchange in dataset["exchanges"]
        if exchange["input"] == ("release", f"{provider}_{flow_id}")
        and exchange["amount"] == pytest.approx(-3.0)
    )
    assert row["uncertainty"].type == spread.type
    assert row["uncertainty"].centre() == pytest.approx(row["amount"])
