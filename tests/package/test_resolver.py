from __future__ import annotations

import asyncio

import pytest

from ecosemantic.backends.native.inventory import NativeInventory
from ecosemantic.backends.native.store import NativeStore
from ecosemantic.conformance.data import CODES, FIXTURE_BIO, FIXTURE_DB, FLOW_IDS
from ecosemantic.conformance.dict_resolver import DictResolver
from ecosemantic.conformance.resolver import ResolverConformance
from ecosemantic.conformance.systems import BACKGROUNDS, CO2, COTTON, FLOWS
from ecosemantic.errors import NotFound, Unavailable
from ecosemantic.model.refs import BackgroundRef, ElementaryFlowRef
from ecosemantic.package.resolver import InventoryResolver
from ecosemantic.ports.resolver import BackgroundInfo, FlowInfo, Resolver
from ecosemantic.ports.types import BackgroundProcess
from tests.memory_background import MemoryInventory


def test_dict_resolver_answers_known_references(resolver: DictResolver) -> None:
    assert resolver.background(COTTON).reference_product == "cotton fibre"
    assert resolver.flow(CO2).flow_type == "emission"


def test_dict_resolver_raises_on_unknown(resolver: DictResolver) -> None:
    with pytest.raises(NotFound):
        resolver.background(BackgroundRef(database="d", id="x"))
    with pytest.raises(NotFound):
        resolver.flow(ElementaryFlowRef(database="b", id="x"))


@pytest.fixture
def inventory_resolver(native_store: NativeStore) -> InventoryResolver:
    return InventoryResolver(NativeInventory(native_store))


def test_inventory_resolver_satisfies_the_protocol(inventory_resolver: InventoryResolver) -> None:
    assert isinstance(inventory_resolver, Resolver)


def test_inventory_resolver_names_a_background_process(
    inventory_resolver: InventoryResolver,
) -> None:
    info = inventory_resolver.background(BackgroundRef(database=FIXTURE_DB, id=CODES["steel"]))
    assert info.name == "steel production" and info.reference_product == "steel"
    assert info.location == "GLO" and info.unit == "kilogram"


def test_inventory_resolver_carries_the_flow_type(
    inventory_resolver: InventoryResolver,
) -> None:
    water = inventory_resolver.flow(
        ElementaryFlowRef(database=FIXTURE_BIO, id=FLOW_IDS["water_in"])
    )
    assert water.name == "Water, river" and water.compartment == "natural resource"
    assert water.sub_compartment == "in water" and water.unit == "cubic meter"
    assert water.flow_type == "natural resource"
    co2 = inventory_resolver.flow(ElementaryFlowRef(database=FIXTURE_BIO, id=FLOW_IDS["co2"]))
    assert co2.flow_type == "emission"


def test_inventory_resolver_raises_rather_than_inventing(
    inventory_resolver: InventoryResolver,
) -> None:
    with pytest.raises(NotFound):
        inventory_resolver.background(
            BackgroundRef(database=FIXTURE_DB, id=CODES["steel"][:-1] + "0")
        )
    with pytest.raises(NotFound):
        inventory_resolver.flow(ElementaryFlowRef(database=FIXTURE_BIO, id="nothing"))


def test_the_resolver_reuses_one_loop_and_rebuilds_it_after_close(
    inventory_resolver: InventoryResolver,
) -> None:
    ref = BackgroundRef(database=FIXTURE_DB, id=CODES["steel"])
    inventory_resolver.background(ref)
    loop = inventory_resolver._loop
    assert loop is not None
    inventory_resolver.background(ref)
    assert inventory_resolver._loop is loop
    inventory_resolver.close()
    assert inventory_resolver._loop is None
    assert inventory_resolver.background(ref).name == "steel production"
    assert inventory_resolver._loop is not None and inventory_resolver._loop is not loop


def test_flow_info_carries_its_side() -> None:
    info = FlowInfo(
        name="Secondary materials",
        compartment="inventory indicator",
        sub_compartment="resource use",
        unit="kilogram",
        flow_type="inventory indicator",
    )
    assert info.side == "input" and info.model_dump()["side"] == "input"


class TestDictResolver(ResolverConformance):
    @pytest.fixture
    def known_background(self) -> BackgroundRef:
        return COTTON

    @pytest.fixture
    def known_background_info(self) -> BackgroundInfo:
        return BACKGROUNDS[COTTON.id]

    @pytest.fixture
    def known_flow(self) -> ElementaryFlowRef:
        return CO2

    @pytest.fixture
    def known_flow_info(self) -> FlowInfo:
        return FLOWS[CO2.id]


class TestInventoryResolver(ResolverConformance):
    @pytest.fixture
    def resolver(self, inventory_resolver: InventoryResolver) -> InventoryResolver:
        return inventory_resolver

    @pytest.fixture
    def known_background(self) -> BackgroundRef:
        return BackgroundRef(database=FIXTURE_DB, id=CODES["steel"])

    @pytest.fixture
    def known_background_info(self) -> BackgroundInfo:
        return BackgroundInfo(
            name="steel production", reference_product="steel", location="GLO", unit="kilogram"
        )

    @pytest.fixture
    def known_flow(self) -> ElementaryFlowRef:
        return ElementaryFlowRef(database=FIXTURE_BIO, id=FLOW_IDS["co2"])

    @pytest.fixture
    def known_flow_info(self) -> FlowInfo:
        return FlowInfo(
            name="Carbon dioxide, fossil",
            compartment="air",
            sub_compartment=None,
            unit="kilogram",
            flow_type="emission",
        )


class GatedInventory(MemoryInventory):
    """An inventory whose lookup awaits an event of the loop it belongs to."""

    def __init__(self, gate: asyncio.Event) -> None:
        super().__init__()
        self.gate = gate

    async def get_process(self, ref: BackgroundRef, exchanges: bool = False) -> BackgroundProcess:
        await self.gate.wait()
        return await super().get_process(ref, exchanges)


async def test_a_resolver_given_a_loop_resolves_through_it() -> None:
    gate = asyncio.Event()
    resolver = InventoryResolver(GatedInventory(gate), asyncio.get_running_loop())
    steel = BackgroundRef(database=FIXTURE_DB, id=CODES["steel"])
    lookup = asyncio.create_task(asyncio.to_thread(resolver.background, steel))
    await asyncio.sleep(0.05)
    gate.set()
    assert (await asyncio.wait_for(lookup, 20)).reference_product == "steel"


async def test_a_resolver_called_on_its_loop_s_thread_raises() -> None:
    resolver = InventoryResolver(MemoryInventory(), asyncio.get_running_loop())
    with pytest.raises(Unavailable, match="thread of the loop"):
        resolver.background(BackgroundRef(database=FIXTURE_DB, id=CODES["steel"]))


def test_closing_a_resolver_leaves_a_loop_it_was_given_open() -> None:
    loop = asyncio.new_event_loop()
    try:
        InventoryResolver(MemoryInventory(), loop).close()
        assert not loop.is_closed()
    finally:
        loop.close()
