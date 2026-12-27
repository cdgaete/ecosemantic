"""The bench a release and a working database are built on: the synthetic base installed from
its bundle, and the casing and device systems stored over it."""

from __future__ import annotations

import dataclasses
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from ecosemantic.backends.native.install import install
from ecosemantic.backends.native.store import NativeStore
from ecosemantic.conformance.background import fixture_bundle
from ecosemantic.conformance.data import CODES as FIXTURE_CODES
from ecosemantic.conformance.data import FIXTURE_BIO, FIXTURE_DATABASE, FIXTURE_DB
from ecosemantic.conformance.data import FLOW_IDS as FIXTURE_FLOW_IDS
from ecosemantic.conformance.dict_resolver import DictResolver
from ecosemantic.model.entities import (
    Actor,
    Exchange,
    Parameter,
    Process,
    ProductSystem,
    Uncertainty,
)
from ecosemantic.model.refs import BackgroundRef, Database, ElementaryFlowRef, ForegroundRef
from ecosemantic.package.background import read_background
from ecosemantic.package.manifest import BaseDatabase as ManifestBase
from ecosemantic.package.systems import StoredSystems
from ecosemantic.ports.resolver import BackgroundInfo, FlowInfo
from tests.database_fixture import (
    BASE,
    CO2,
    DATABASE,
    STEEL,
    backgrounds,
    casing_system,
    device_system,
    flows,
)
from tests.folder_storage import folder_storage
from tests.openlca_fixture import FLOW_IDS, PROCESSES, build_package

AGENT = Actor(kind="agent", id="claude")
NOW = datetime(2030, 1, 1, tzinfo=UTC)
BASE_DB = ManifestBase(name=BASE, version="1")
NS = uuid.UUID("61f0c1d2-3e4f-4a5b-9c6d-7e8f9a0b1c2d")


@dataclasses.dataclass
class Bench:
    store: NativeStore
    storage: StoredSystems
    base_bundle: Path
    casing: ProductSystem
    device: ProductSystem
    root: Path


@dataclasses.dataclass
class WordBench:
    store: NativeStore
    storage: StoredSystems
    resolver: DictResolver
    base_bundle: Path
    base_db: ManifestBase
    base_name: str
    treatment: BackgroundRef
    product: BackgroundRef
    system: ProductSystem
    gwp: tuple[str, str, str]
    root: Path


def _words_system(
    database: Database,
    treatment: BackgroundRef,
    product: BackgroundRef,
    co2: ElementaryFlowRef,
) -> ProductSystem:
    main = Process(
        id=uuid.uuid5(NS, "words-main"),
        code="main",
        name="worded assembly",
        unit="unit",
        location="GLO",
        reference_product="worded widget",
        exchanges=[
            Exchange(
                id=uuid.uuid5(NS, "words-main-production"),
                type="production",
                name="worded widget",
                amount=1.0,
                unit="unit",
            ),
            Exchange(
                id=uuid.uuid5(NS, "words-main-avoided-product"),
                type="product",
                name="steel avoided",
                amount=0.5,
                unit="kilogram",
                input=product,
                avoided=True,
            ),
            Exchange(
                id=uuid.uuid5(NS, "words-main-own-waste"),
                type="waste",
                name="scrap to own sink",
                amount=2.0,
                unit="kilogram",
                input=ForegroundRef(code="sink"),
            ),
            Exchange(
                id=uuid.uuid5(NS, "words-main-base-waste"),
                type="waste",
                name="scrap to base",
                amount=3.0,
                unit="kilogram",
                input=treatment,
                formula="waste_mass",
                uncertainty=Uncertainty(type="normal", params={"loc": 3.0, "scale": 0.3}),
            ),
            Exchange(
                id=uuid.uuid5(NS, "words-main-base-avoided-waste"),
                type="waste",
                name="base waste avoided",
                amount=0.5,
                unit="kilogram",
                input=treatment,
                avoided=True,
            ),
            Exchange(
                id=uuid.uuid5(NS, "words-main-co2"),
                type="elementary",
                name="Carbon dioxide, fossil",
                amount=0.1,
                unit="kilogram",
                input=co2,
            ),
        ],
    )
    sink = Process(
        id=uuid.uuid5(NS, "words-sink"),
        code="sink",
        name="own scrap treatment",
        unit="kilogram",
        location="GLO",
        reference_product="scrap",
        treats_waste=True,
        exchanges=[
            Exchange(
                id=uuid.uuid5(NS, "words-sink-production"),
                type="production",
                name="scrap",
                amount=1.0,
                unit="kilogram",
            ),
            Exchange(
                id=uuid.uuid5(NS, "words-sink-co2"),
                type="elementary",
                name="Carbon dioxide, fossil",
                amount=0.2,
                unit="kilogram",
                input=co2,
            ),
        ],
    )
    return ProductSystem(
        id=uuid.uuid5(NS, f"words-system-{database.name}"),
        name=f"words over {database.name}",
        database=database,
        processes=[main, sink],
        parameters=[Parameter(name="waste_mass", value=3.0, unit="kilogram")],
        reference_process="main",
    )


@pytest.fixture(params=["waste-flow", "negative-production"])
async def word_bench(request: pytest.FixtureRequest, tmp_path: Path) -> AsyncIterator[WordBench]:
    kind = request.param
    if kind == "waste-flow":
        base_bundle = build_package(tmp_path / "base.zip")
        base_name = BASE
        imported = read_background(base_bundle, base_name, foreground=frozenset())
        treatment = BackgroundRef(
            database=base_name, id=f"{PROCESSES['treatment']}_{FLOW_IDS['scrap']}"
        )
        product = STEEL
        co2 = CO2
        resolver = DictResolver(
            {
                **backgrounds(),
                treatment.id: BackgroundInfo(
                    name="treatment production",
                    reference_product="steel scrap",
                    location="GLO",
                    unit="kilogram",
                ),
            },
            flows(),
        )
        gwp = ("fixture method", "climate change", "climate change")
    else:
        base_bundle = fixture_bundle(tmp_path)
        base_name = FIXTURE_DB
        imported = read_background(base_bundle, base_name, foreground=frozenset())
        treatment = BackgroundRef(database=base_name, id=FIXTURE_CODES["landfill"])
        product = BackgroundRef(database=base_name, id=FIXTURE_CODES["steel"])
        co2 = ElementaryFlowRef(database=FIXTURE_BIO, id=FIXTURE_FLOW_IDS["co2"])
        resolver = DictResolver(
            {
                treatment.id: BackgroundInfo(
                    name="scrap metal, to landfill",
                    reference_product="scrap metal",
                    location="GLO",
                    unit="kilogram",
                ),
                product.id: BackgroundInfo(
                    name="steel production",
                    reference_product="steel",
                    location="GLO",
                    unit="kilogram",
                ),
            },
            {
                co2.id: FlowInfo(
                    name="Carbon dioxide, fossil",
                    compartment="air",
                    sub_compartment=None,
                    unit="kilogram",
                    flow_type="emission",
                )
            },
        )
        gwp = ("gwp", "climate change", "GWP100")
    install(
        tmp_path / "data",
        dataclasses.replace(imported, unlinked=[]),
        base_bundle,
        version="1",
        system_model="unit process",
    )
    store = NativeStore(tmp_path / "data")
    storage = folder_storage(tmp_path / "systems", resolver)
    database = DATABASE if kind == "waste-flow" else FIXTURE_DATABASE
    system = _words_system(database, treatment, product, co2)
    await storage.put_product_system(system, AGENT, "created")
    system = await storage.get_product_system(system.id)
    yield WordBench(
        store=store,
        storage=storage,
        resolver=resolver,
        base_bundle=base_bundle,
        base_db=ManifestBase(name=base_name, version="1"),
        base_name=base_name,
        treatment=treatment,
        product=product,
        system=system,
        gwp=gwp,
        root=tmp_path,
    )
    store.close()


@pytest.fixture
async def bench(tmp_path: Path) -> AsyncIterator[Bench]:
    base_bundle = build_package(tmp_path / "base.zip")
    imported = read_background(base_bundle, BASE, foreground=frozenset())
    install(
        tmp_path / "data",
        dataclasses.replace(imported, unlinked=[]),
        base_bundle,
        version="1",
        system_model="unit process",
    )
    store = NativeStore(tmp_path / "data")
    storage = folder_storage(tmp_path / "systems", DictResolver(backgrounds(), flows()))
    casing = casing_system()
    await storage.put_product_system(casing, AGENT, "created")
    casing = await storage.get_product_system(casing.id)
    device = device_system(casing)
    await storage.put_product_system(device, AGENT, "created")
    device = await storage.get_product_system(device.id)
    yield Bench(store, storage, store.bundle_of(BASE), casing, device, tmp_path)
    store.close()
