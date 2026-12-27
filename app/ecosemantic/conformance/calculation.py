"""The calculation port's contract over the fixture background and product system: the exact
results, and Monte Carlo. Subclass with a `calculation`."""

from __future__ import annotations

import pytest

from ecosemantic.conformance.data import CODES, FIXTURE_DB
from ecosemantic.conformance.systems import in_words_system, split_system, uid
from ecosemantic.model.canonical import content_hash
from ecosemantic.model.entities import Exchange, Method, Process, ProductSystem
from ecosemantic.model.refs import (
    BackgroundRef,
    DemandItem,
    ForegroundRef,
    LinkedProcessRef,
    SystemRef,
)
from ecosemantic.model.separate import Separate
from ecosemantic.ports.types import MonteCarloConfig, System

# the fixture's method as its bundle keys it: the category and the indicator in one name
GWP_METHOD = Method.of(
    ("fixture", "gwp", "climate change", "GWP100"),
    "kg CO2-Eq",
    direction=None,
    caveat=None,
)
WATER_METHOD = Method.of(("fixture", "water", "water use", "m3"), "m3", direction=None, caveat=None)
WIDGET = [DemandItem(ref=ForegroundRef(code="widget"), amount=1.0)]


class CalculationConformance:
    async def test_scores(self, calculation, fixture_system: System) -> None:
        score = await calculation.score(fixture_system, WIDGET, GWP_METHOD)
        assert score.value == pytest.approx(4.158)
        background = System(database=FIXTURE_DB)
        steel = [DemandItem(ref=BackgroundRef(database=FIXTURE_DB, id=CODES["steel"]), amount=1.0)]
        assert (await calculation.score(background, steel, GWP_METHOD)).value == pytest.approx(2.78)

    async def test_hotspots_and_tree_agree_with_the_score(
        self, calculation, fixture_system: System
    ) -> None:
        hotspots = await calculation.hotspots(fixture_system, WIDGET, GWP_METHOD, top_n=20)
        assert sum(h.score for h in hotspots.items) == pytest.approx(4.158)
        tree = await calculation.contribution_tree(
            fixture_system, WIDGET, GWP_METHOD, max_level=4, max_nodes=200, cutoff=0.0
        )
        assert tree.root.score == pytest.approx(4.158) and not tree.truncated

    async def test_flow_hotspots_partition_the_score(
        self, calculation, fixture_system: System
    ) -> None:
        found = await calculation.flow_hotspots(fixture_system, WIDGET, GWP_METHOD, top_n=20)
        assert found.total.value == pytest.approx(4.158)
        assert sum(f.score for f in found.items) == pytest.approx(4.158)
        assert [f.name for f in found.items] == ["Carbon dioxide, fossil", "Methane, fossil"]
        assert found.items[0].amount == pytest.approx(3.85) and found.items[0].rank == 1
        assert [(f.compartment, f.sub_compartment) for f in found.items] == [("air", None)] * 2
        tap = [DemandItem(ref=BackgroundRef(database=FIXTURE_DB, id=CODES["water"]), amount=1.0)]
        drawn = await calculation.flow_hotspots(System(database=FIXTURE_DB), tap, WATER_METHOD)
        assert [(f.name, f.compartment, f.sub_compartment) for f in drawn.items] == [
            ("Water, river", "natural resource", "in water")
        ]

    async def test_a_flat_list_accounts_for_every_part_it_does_not_show(
        self, calculation, fixture_system: System
    ) -> None:
        processes = await calculation.hotspots(
            fixture_system, WIDGET, GWP_METHOD, top_n=1, cutoff=0.1
        )
        assert [h.name for h in processes.items] == ["electricity production"]
        assert (processes.cut.below, processes.cut.unlisted) == (1, 1)
        left = (
            processes.cut.below_burdens
            + processes.cut.below_credits
            + processes.cut.unlisted_burdens
            + processes.cut.unlisted_credits
        )
        assert processes.items[0].score + left == pytest.approx(4.158)
        flows = await calculation.flow_hotspots(
            fixture_system, WIDGET, GWP_METHOD, top_n=1, cutoff=0.0
        )
        assert [f.name for f in flows.items] == ["Carbon dioxide, fossil"]
        assert (flows.cut.below, flows.cut.unlisted) == (0, 1)
        assert flows.cut.unlisted_burdens == pytest.approx(0.308)

    async def test_inventory_rows(self, calculation, fixture_system: System) -> None:
        found = await calculation.inventory(fixture_system, WIDGET)
        co2 = sum(r.amount for r in found.rows if r.name == "Carbon dioxide, fossil")
        assert co2 == pytest.approx(3.85)
        assert found.dropped == 0 and found.floor == pytest.approx(1e-34 * 3.85)

    async def test_own_parts_name_each_input(self, calculation, fixture_system: System) -> None:
        parts = await calculation.own_parts(fixture_system, WIDGET, GWP_METHOD, Separate())
        assert parts.counted.value == pytest.approx(4.158)
        assert parts.separate == [] and parts.avoided == []
        assert [part.ref.code for part in parts.parts] == ["widget", "frame"]
        widget = parts.parts[0]
        assert widget.direct == pytest.approx(0.1)
        named = {one.name: one for one in widget.inputs}
        steel = named["steel production"]
        assert steel.ref == BackgroundRef(database=FIXTURE_DB, id=CODES["steel"])
        assert (steel.location, steel.score) == ("GLO", pytest.approx(1.39))
        assert named["electricity production"].score == pytest.approx(1.0)
        assert widget.score == pytest.approx(2.49)
        assert parts.parts[1].score == pytest.approx(1.668)
        assert parts.total.value == pytest.approx(4.158)
        assert parts.total.unit == GWP_METHOD.unit
        assert parts.total.method_id == GWP_METHOD.id
        assert sum(part.score for part in parts.parts) == pytest.approx(parts.total.value)

    async def test_a_linked_input_names_the_linked_process(self, calculation) -> None:
        parts = await calculation.own_parts(split_system(), WIDGET, GWP_METHOD, Separate())
        widget, linked = parts.parts
        assert isinstance(linked.ref, LinkedProcessRef)
        assert (linked.ref.code, linked.stage, linked.score) == (
            "frame",
            None,
            pytest.approx(1.668),
        )
        assert (linked.name, linked.location) == ("frame production", "GLO")
        assert widget.score == pytest.approx(2.49)
        assert parts.total.value == pytest.approx(4.158)

    async def test_a_system_written_in_words_scores_as_its_parts_add(self, calculation) -> None:
        words = in_words_system()
        score = await calculation.score(words, WIDGET, GWP_METHOD)
        assert score.value == pytest.approx(2.462)
        parts = await calculation.own_parts(words, WIDGET, GWP_METHOD, Separate())
        assert parts.total.value == pytest.approx(2.462)
        assert parts.counted.value == pytest.approx(2.462)
        assert sum(part.score for part in parts.parts) == pytest.approx(2.74)
        [avoided] = parts.avoided
        assert avoided.counted and avoided.name == "steel production"
        assert avoided.score == pytest.approx(-0.278)
        assert sum(part.score for part in parts.parts) + sum(
            entry.score for entry in parts.avoided if entry.counted
        ) == pytest.approx(parts.counted.value)
        own_parts = await calculation.own_parts(
            words, WIDGET, GWP_METHOD, Separate(avoided_products=True)
        )
        assert own_parts.total.value == pytest.approx(2.462)
        assert own_parts.counted.value == pytest.approx(2.74)
        assert sum(part.score for part in own_parts.parts) == pytest.approx(2.74)
        [uncounted] = own_parts.avoided
        assert not uncounted.counted and uncounted.score == pytest.approx(-0.278)
        assert sum(part.score for part in own_parts.separate) + sum(
            entry.score for entry in own_parts.avoided if not entry.counted
        ) == pytest.approx(own_parts.total.value - own_parts.counted.value)
        hotspots = await calculation.hotspots(words, WIDGET, GWP_METHOD, top_n=20)
        assert sum(h.score for h in hotspots.items) == pytest.approx(2.462)
        treatment = await calculation.score(
            words, [DemandItem(ref=ForegroundRef(code="sink"), amount=1.0)], GWP_METHOD
        )
        assert treatment.value == pytest.approx(1.0)

    async def test_a_system_over_a_staged_linked_system_answers_its_stages(
        self, calculation, fixture_system: System
    ) -> None:
        base = fixture_system.product_system
        assert base is not None
        stages = {"widget": "manufacturing", "frame": "raw_material_extraction"}
        target = base.model_copy(
            update={
                "processes": [
                    process.model_copy(
                        update={
                            "metadata": {
                                **process.metadata,
                                "life_cycle_stage": stages[process.code],
                            }
                        }
                    )
                    for process in base.processes
                ]
            }
        )
        target = target.model_copy(update={"hash": content_hash(target)})
        wrapper = Process(
            id=uid("conformance-act", "stage-wrapper"),
            code="wrapper",
            name="wrapper",
            unit="unit",
            location="GLO",
            reference_product="wrapper",
            exchanges=[
                Exchange(
                    id=uid("conformance-ex", "wrapper", "production"),
                    type="production",
                    name="wrapper",
                    amount=1.0,
                    unit="unit",
                ),
                Exchange(
                    id=uid("conformance-ex", "wrapper", "link"),
                    type="product",
                    name=target.name,
                    amount=1.0,
                    unit="unit",
                    input=SystemRef(product_system_id=target.id, at_hash=target.hash),
                ),
            ],
        )
        system = ProductSystem(
            id=uid("conformance-product_system", "stage-wrapper"),
            name="stage-wrapper",
            database=target.database,
            processes=[wrapper],
            reference_process="wrapper",
        )
        parts = await calculation.own_parts(
            System.of(system, {target.id: target}),
            [DemandItem(ref=ForegroundRef(code="wrapper"), amount=1.0)],
            GWP_METHOD,
            Separate(),
        )
        assert {part.stage for part in parts.parts if part.stage is not None} == {
            "manufacturing",
            "raw_material_extraction",
        }
        assert any(
            isinstance(part.ref, LinkedProcessRef)
            and part.ref.code == "frame"
            and part.stage == "raw_material_extraction"
            for part in parts.parts
        )


class MonteCarloConformance:
    async def test_monte_carlo_is_reproducible(self, calculation, fixture_system: System) -> None:
        config = MonteCarloConfig(n=5, seed=3)
        first = await calculation.monte_carlo(fixture_system, WIDGET, [GWP_METHOD], config)
        second = await calculation.monte_carlo(fixture_system, WIDGET, [GWP_METHOD], config)
        assert first.categories[0].samples == second.categories[0].samples and first.n == 5
