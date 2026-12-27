from __future__ import annotations

import dataclasses
import uuid

from fastmcp import Client

from ecosemantic.compute.treatments import treatments_in
from ecosemantic.conformance.data import CODES, FIXTURE_DB, GWP, WATER
from ecosemantic.conformance.systems import fixture_system, frame_system, widget_linking
from ecosemantic.mcp.context import ServerContext
from ecosemantic.mcp.server import build_server
from ecosemantic.mcp.treatments import credits_inside
from ecosemantic.model.entities import Exchange, Method
from ecosemantic.model.refs import BackgroundRef
from ecosemantic.ports.types import BackgroundProcess, Score, System
from tests.memory_background import MemoryInventory


class _CountingCalculation:
    def __init__(self, value: float) -> None:
        self.value = value
        self.calls: list[tuple[System, list[object], list[Method]]] = []

    async def scores(
        self, system: System, demand: list[object], methods: list[Method]
    ) -> list[Score]:
        self.calls.append((system, demand, methods))
        return [
            Score(value=self.value, unit=method.unit, method_id=method.id) for method in methods
        ]


class _CountingInventory:
    def __init__(self) -> None:
        self.treatment_calls = 0
        self.process_calls = 0

    async def treatments(self, refs: list[BackgroundRef]) -> list[BackgroundRef]:
        self.treatment_calls += 1
        return list(refs)

    async def get_process(self, ref: BackgroundRef) -> BackgroundProcess:
        self.process_calls += 1
        return BackgroundProcess(
            ref=ref,
            name="steel, recycled",
            reference_product="steel",
            treats_waste=True,
            location="GLO",
            unit="kilogram",
        )


def _with_waste_and_avoided() -> tuple[object, BackgroundRef]:
    system = fixture_system().product_system
    assert system is not None
    steel = BackgroundRef(database=FIXTURE_DB, id=CODES["steel"])
    widget = system.process("widget")
    widget.exchanges.append(
        Exchange(
            id=uuid.uuid4(),
            type="waste",
            name="scrap",
            amount=1.0,
            unit="kilogram",
            input=steel,
        )
    )
    widget.exchanges.append(
        Exchange(
            id=uuid.uuid4(),
            type="product",
            name="electricity, avoided",
            amount=1.0,
            unit="kilowatt hour",
            input=BackgroundRef(database=FIXTURE_DB, id=CODES["elec"]),
            avoided=True,
        )
    )
    return system, steel


async def test_treatments_in_reads_the_systems_documents() -> None:
    frame = frame_system()
    glass = BackgroundRef(database=FIXTURE_DB, id=CODES["glass"])
    frame.process("frame").exchanges[1].input = glass
    widget = widget_linking(frame)
    # the widget sends elec and steel, the frame only glass; plastic is sent by neither
    inventory = MemoryInventory({CODES["elec"], CODES["glass"], CODES["plastic"]})
    found = await treatments_in(inventory, [widget, frame])
    assert found == {BackgroundRef(database=FIXTURE_DB, id=CODES["elec"]), glass}


async def test_create_scenario_resolves_which_background_swap_treats_waste(
    ports_only: ServerContext,
) -> None:
    treating = dataclasses.replace(ports_only, inventory=MemoryInventory(treating={CODES["steel"]}))
    async with Client(build_server(treating)) as client:
        made = await client.call_tool(
            "create_product_system", {"name": "cup", "database": FIXTURE_DB}
        )
        system_id = made.structured_content["value"]["id"]
        await client.call_tool(
            "create_process",
            {
                "product_system_id": system_id,
                "code": "cup",
                "name": "cup",
                "unit": "kilogram",
                "reference_product": "cup",
            },
        )
        await client.call_tool(
            "update_product_system",
            {"product_system_id": system_id, "reference_process": "cup"},
        )
        waste = (
            await client.call_tool(
                "create_exchange",
                {
                    "product_system_id": system_id,
                    "code": "cup",
                    "type": "waste",
                    "amount": 1.0,
                    "input": {
                        "kind": "background",
                        "database": FIXTURE_DB,
                        "id": CODES["landfill"],
                    },
                },
            )
        ).structured_content["value"]["id"]
        scenario = (
            await client.call_tool(
                "create_scenario",
                {
                    "product_system_id": system_id,
                    "name": "to_steel",
                    "overrides": [
                        {
                            "kind": "exchange",
                            "exchange_id": waste,
                            "input": {
                                "kind": "background",
                                "database": FIXTURE_DB,
                                "id": CODES["steel"],
                            },
                        }
                    ],
                },
            )
        ).structured_content["value"]
        assert scenario["overrides"][0]["name"] == "steel"


async def test_credits_inside_names_a_treatment_below_zero_beside_an_avoided_exchange() -> None:
    method = Method.of(GWP, "kg CO2-Eq", direction=None, caveat=None)
    system, _ = _with_waste_and_avoided()
    calculation = _CountingCalculation(-1.5)
    inventory = _CountingInventory()
    found = await credits_inside(calculation, inventory, system, {}, [method])
    assert found == ["widget assembly · steel, recycled at -1.5 kg CO2-Eq per kilogram"]
    assert len(calculation.calls) == 1 and inventory.treatment_calls == 1
    assert inventory.process_calls == 1


async def test_credits_inside_asks_each_category_once_and_names_the_first_below_zero() -> None:
    first = Method.of(GWP, "kg CO2-Eq", direction=None, caveat=None)
    second = Method.of(WATER, "m3", direction=None, caveat=None)
    system, _ = _with_waste_and_avoided()

    class _TwoCategories(_CountingCalculation):
        def __init__(self, values: dict[str, float]) -> None:
            super().__init__(0.0)
            self.values = values

        async def scores(
            self, system: System, demand: list[object], methods: list[Method]
        ) -> list[Score]:
            self.calls.append((system, demand, methods))
            return [
                Score(value=self.values[method.id], unit=method.unit, method_id=method.id)
                for method in methods
            ]

    calculation = _TwoCategories({first.id: -1.5, second.id: -2.5})
    inventory = _CountingInventory()
    found = await credits_inside(calculation, inventory, system, {}, [first, second])
    assert found == [
        "widget assembly · steel, recycled at -1.5 kg CO2-Eq per kilogram under Climate change"
    ]
    assert len(calculation.calls) == 1
    later = _TwoCategories({first.id: 1.5, second.id: -2.5})
    found = await credits_inside(later, inventory, system, {}, [first, second])
    assert found == ["widget assembly · steel, recycled at -2.5 m3 per kilogram under Water use"]
    assert len(later.calls) == 1


async def test_credits_inside_asks_nothing_without_a_process_holding_both_words() -> None:
    method = Method.of(GWP, "kg CO2-Eq", direction=None, caveat=None)
    system = fixture_system().product_system
    assert system is not None
    calculation = _CountingCalculation(-1.5)
    inventory = _CountingInventory()
    assert await credits_inside(calculation, inventory, system, {}, [method]) == []
    assert calculation.calls == [] and inventory.treatment_calls == 0
    system.process("widget").exchanges[1].avoided = True
    assert await credits_inside(calculation, inventory, system, {}, [method]) == []
    assert calculation.calls == [] and inventory.treatment_calls == 0


async def test_credits_inside_leaves_out_a_treatment_that_scores_above_zero() -> None:
    method = Method.of(GWP, "kg CO2-Eq", direction=None, caveat=None)
    system, _ = _with_waste_and_avoided()
    calculation = _CountingCalculation(1.5)
    inventory = _CountingInventory()
    assert await credits_inside(calculation, inventory, system, {}, [method]) == []
    assert len(calculation.calls) == 1


async def test_credits_inside_names_the_linked_system_where_the_process_is_another() -> None:
    method = Method.of(GWP, "kg CO2-Eq", direction=None, caveat=None)
    linked, _ = _with_waste_and_avoided()
    base = fixture_system().product_system
    assert base is not None
    moved = linked.model_copy(deep=True, update={"id": uuid.uuid4(), "name": "part"})
    calculation = _CountingCalculation(-1.5)
    inventory = _CountingInventory()
    found = await credits_inside(calculation, inventory, base, {moved.id: moved}, [method])
    assert found == ["widget assembly of part · steel, recycled at -1.5 kg CO2-Eq per kilogram"]


async def test_credits_inside_names_nothing_when_either_exchange_is_at_zero() -> None:
    method = Method.of(GWP, "kg CO2-Eq", direction=None, caveat=None)
    system, _ = _with_waste_and_avoided()
    widget = system.process("widget")
    waste, avoided = widget.exchanges[-2], widget.exchanges[-1]
    waste.amount = 0.0
    calculation = _CountingCalculation(-1.5)
    inventory = _CountingInventory()
    assert await credits_inside(calculation, inventory, system, {}, [method]) == []
    assert calculation.calls == [] and inventory.treatment_calls == 0
    waste.amount = 1.0
    avoided.amount = 0.0
    assert await credits_inside(calculation, inventory, system, {}, [method]) == []
    assert calculation.calls == [] and inventory.treatment_calls == 0


async def test_credits_inside_leaves_out_an_avoided_waste_to_a_crediting_treatment() -> None:
    method = Method.of(GWP, "kg CO2-Eq", direction=None, caveat=None)
    system, _ = _with_waste_and_avoided()
    system.process("widget").exchanges[-2].avoided = True
    calculation = _CountingCalculation(-1.5)
    inventory = _CountingInventory()
    assert await credits_inside(calculation, inventory, system, {}, [method]) == []
    assert calculation.calls == []
