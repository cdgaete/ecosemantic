"""The life-cycle stage of a process, and the order a system's stages come in."""

from __future__ import annotations

import uuid

from ecosemantic.conformance.systems import (
    fixture_product_system,
    fixture_system,
    frame_system,
    uid,
)
from ecosemantic.model.canonical import content_hash
from ecosemantic.model.entities import Exchange, Process, ProductSystem
from ecosemantic.model.refs import SystemRef
from ecosemantic.model.stages import (
    passing,
    shared_taking,
    stage_bands,
    stage_chain,
    stage_of,
    stage_order,
    stages_shown,
    stages_through,
)
from tests.layout_fixtures import staged_nine


def _restaged(system: ProductSystem, stages: dict[str, str | None]) -> ProductSystem:
    processes = [
        process.model_copy(
            deep=True,
            update={"metadata": {**process.metadata, "life_cycle_stage": stages[process.code]}},
        )
        if process.code in stages
        else process.model_copy(deep=True)
        for process in system.processes
    ]
    return system.model_copy(update={"processes": processes})


def staged(stages: dict[str, str | None]) -> ProductSystem:
    """The fixture's product system with the named processes carrying these stages."""
    system = fixture_system().product_system
    assert system is not None
    return _restaged(system, stages)


def test_stages_follow_the_walk_from_the_reference() -> None:
    system = staged({"widget": "use", "frame": "manufacturing"})
    assert stage_order(system) == ["use", "manufacturing"]
    from_frame = system.model_copy(update={"reference_process": "frame"})
    assert stage_order(from_frame) == ["manufacturing", "use"]


def test_a_process_the_walk_misses_follows_in_document_order() -> None:
    whole = fixture_system().product_system
    assert whole is not None
    spare = Process(
        id=uuid.uuid4(),
        code="spare",
        name="spare part",
        unit="unit",
        location="GLO",
        reference_product="spare part",
        exchanges=[
            Exchange(
                id=uuid.uuid4(),
                type="production",
                name="spare part",
                amount=1.0,
                unit="unit",
            )
        ],
    )
    extended = whole.model_copy(update={"processes": [*whole.processes, spare]})
    system = _restaged(extended, {"widget": "use", "frame": "manufacturing", "spare": "storage"})
    assert stage_order(system) == ["use", "manufacturing", "storage"]


def test_a_stage_met_twice_is_listed_once() -> None:
    system = staged({"widget": "assembly", "frame": "assembly"})
    assert stage_order(system) == ["assembly"]


def test_a_blank_stage_is_no_stage() -> None:
    for blank in ("", "  ", None):
        system = staged({"widget": blank, "frame": blank})
        assert stage_of(system.process("widget")) is None
    assert stage_of(staged({"widget": " use "}).process("widget")) == " use "
    assert stage_order(staged({"widget": "  ", "frame": ""})) == []


def test_the_chain_reads_from_the_highest_band_to_the_reference_stage() -> None:
    system = staged_nine()
    bands = stage_bands(system)
    chain = stage_chain(system)
    assert chain == sorted(bands, key=lambda stage: bands[stage], reverse=True)
    reference = system.reference_process
    assert reference is not None
    assert chain[-1] == stage_of(system.process(reference))


def test_a_system_of_no_stage_has_no_chain() -> None:
    system = fixture_system().product_system
    assert system is not None
    assert stage_chain(system) == []


def _link_process(code: str, stage: str | None, target: ProductSystem) -> Process:
    return Process(
        id=uid("stages-act", code),
        code=code,
        name=code,
        unit="unit",
        location="GLO",
        reference_product=code,
        metadata={"life_cycle_stage": stage},
        exchanges=[
            Exchange(
                id=uid("stages-ex", code, "production"),
                type="production",
                name=code,
                amount=1.0,
                unit="unit",
            ),
            Exchange(
                id=uid("stages-ex", code, "link"),
                type="product",
                name=target.name,
                amount=1.0,
                unit="unit",
                input=SystemRef(product_system_id=target.id, at_hash=content_hash(target)),
            ),
        ],
    )


def _wrapper(
    target: ProductSystem, stage: str | None = None, code: str = "wrapper"
) -> ProductSystem:
    doc = ProductSystem(
        id=uid("stages-product_system", code),
        name=code,
        database=target.database,
        processes=[_link_process(code, stage, target)],
        reference_process=code,
    )
    return doc.model_copy(update={"hash": content_hash(doc)})


def _staged_fixture() -> ProductSystem:
    system = fixture_product_system()
    return system.model_copy(update={"hash": content_hash(system)})


def test_a_process_of_no_stage_passes_a_linked_system_s_stages_through() -> None:
    target = _staged_fixture()
    wrapper = _wrapper(target)
    linked = {target.id: target}
    stages = stages_through(wrapper, linked)
    assert stages[(wrapper.id, "wrapper")] is None
    assert stages[(target.id, "tshirt")] == "manufacturing"
    assert stages[(target.id, "fabric")] == "manufacturing"
    assert stages[(target.id, "yarn")] == "raw_material_extraction"
    assert stages[(target.id, "organic_yarn")] is None
    assert stage_order(wrapper, linked) == ["manufacturing", "raw_material_extraction"]
    assert stage_chain(wrapper, linked) == ["raw_material_extraction", "manufacturing"]
    assert stage_chain(wrapper, linked) == stage_chain(target)


def test_stages_pass_through_two_links() -> None:
    bottom = _staged_fixture()
    middle = _wrapper(bottom, code="middle")
    top = _wrapper(middle, code="top")
    linked = {middle.id: middle, bottom.id: bottom}
    stages = stages_through(top, linked)
    assert stages[(top.id, "top")] is None
    assert stages[(middle.id, "middle")] is None
    assert stages[(bottom.id, "tshirt")] == "manufacturing"
    assert stages[(bottom.id, "yarn")] == "raw_material_extraction"
    assert stage_order(top, linked) == ["manufacturing", "raw_material_extraction"]
    assert stage_chain(top, linked) == ["raw_material_extraction", "manufacturing"]


def test_a_stated_stage_covers_a_linked_system_at_every_depth() -> None:
    bottom = _staged_fixture()
    middle = _wrapper(bottom, stage="conversion", code="middle")
    top = _wrapper(middle, code="top")
    linked = {middle.id: middle, bottom.id: bottom}
    stages = stages_through(top, linked)
    assert stages[(middle.id, "middle")] == "conversion"
    assert stages[(bottom.id, "tshirt")] == "conversion"
    assert stages[(bottom.id, "fabric")] == "conversion"
    assert stages[(bottom.id, "yarn")] == "conversion"
    assert stages[(bottom.id, "organic_yarn")] == "conversion"
    assert stage_order(top, linked) == ["conversion"]
    assert stage_chain(top, linked) == ["conversion"]


def test_a_process_with_a_stage_over_a_staged_system_answers_its_own_alone() -> None:
    target = _staged_fixture()
    wrapper = _wrapper(target, stage="assembly")
    linked = {target.id: target}
    stages = stages_through(wrapper, linked)
    assert stages[(wrapper.id, "wrapper")] == "assembly"
    assert stages[(target.id, "tshirt")] == "assembly"
    assert stages[(target.id, "yarn")] == "assembly"
    assert stage_order(wrapper, linked) == ["assembly"]
    assert stage_chain(wrapper, linked) == ["assembly"]


def test_shared_taking_names_a_staged_and_an_unstaged_consumer() -> None:
    target = _staged_fixture()
    system = ProductSystem(
        id=uid("stages-product_system", "shared"),
        name="shared",
        database=target.database,
        processes=[
            _link_process("staged", "use", target),
            _link_process("plain", None, target),
        ],
        reference_process="staged",
    )
    linked = {target.id: target}
    stages = stages_through(system, linked)
    assert stages[(target.id, "tshirt")] is None
    assert target.id in passing(system, linked)
    assert shared_taking(system, linked, {"use"}, avoided_products=False) is None
    taken = shared_taking(system, linked, {"manufacturing"}, avoided_products=False)
    assert taken is not None
    assert (taken.system, taken.stage, taken.taker) == (target.name, "manufacturing", "staged")


def test_shared_taking_follows_a_taking_of_one_system_through_another() -> None:
    target = _staged_frame("D")
    middle = _wrapper(target, code="middle")
    system = ProductSystem(
        id=uid("stages-product_system", "deep-shared"),
        name="deep-shared",
        database=target.database,
        processes=[
            _link_process("plain", None, target),
            _link_process("staged", "X", middle),
        ],
        reference_process="plain",
    )
    linked = {middle.id: middle, target.id: target}
    taken = shared_taking(system, linked, {"D"}, avoided_products=False)
    assert taken is not None
    assert (taken.system, taken.stage, taken.taker) == (target.name, "D", "middle")
    assert shared_taking(system, linked, {"X"}, avoided_products=False) is None


def test_shared_taking_refuses_a_stage_credited_through_a_counted_avoided_link() -> None:
    target = _staged_frame("A1")
    make = _link_process("make", None, target)
    avoid = _link_process("avoid", "D", target)
    avoid = avoid.model_copy(
        update={
            "exchanges": [
                exchange.model_copy(update={"avoided": True})
                if isinstance(exchange.input, SystemRef)
                else exchange
                for exchange in avoid.exchanges
            ]
        }
    )
    system = ProductSystem(
        id=uid("stages-product_system", "credited-shared"),
        name="credited-shared",
        database=target.database,
        processes=[make, avoid],
        reference_process="make",
    )
    linked = {target.id: target}
    taken = shared_taking(system, linked, {"A1"}, avoided_products=False)
    assert taken is not None
    assert (taken.system, taken.stage, taken.taker) == (target.name, "A1", "make")
    assert shared_taking(system, linked, {"A1"}, avoided_products=True) is None


def test_shared_taking_falls_back_to_the_avoided_taker_of_a_credited_chain() -> None:
    bottom = _staged_frame("A1")
    middle = _wrapper(bottom, code="middle")
    avoid = _link_process("avoid", "D", middle)
    avoid = avoid.model_copy(
        update={
            "exchanges": [
                exchange.model_copy(update={"avoided": True})
                if isinstance(exchange.input, SystemRef)
                else exchange
                for exchange in avoid.exchanges
            ]
        }
    )
    system = ProductSystem(
        id=uid("stages-product_system", "credited-chain"),
        name="credited-chain",
        database=bottom.database,
        processes=[avoid],
        reference_process="avoid",
    )
    linked = {middle.id: middle, bottom.id: bottom}
    taken = shared_taking(system, linked, {"A1"}, avoided_products=False)
    assert taken is not None
    assert (taken.system, taken.stage, taken.taker) == (bottom.name, "A1", "avoid")


def test_takers_of_different_stages_give_the_linked_process_no_stage() -> None:
    target = _staged_fixture()
    system = ProductSystem(
        id=uid("stages-product_system", "two-stages"),
        name="two-stages",
        database=target.database,
        processes=[
            _link_process("a", "A", target),
            _link_process("b", "B", target),
        ],
        reference_process="a",
    )
    linked = {target.id: target}
    stages = stages_through(system, linked)
    assert stages[(target.id, "tshirt")] is None
    assert target.id not in passing(system, linked)


def _staged_frame(stage: str) -> ProductSystem:
    frame = frame_system()
    return _restaged(frame, {"frame": stage}).model_copy(update={"hash": content_hash(frame)})


def test_stages_shown_lists_the_stage_a_shared_linked_process_shows_at_twice() -> None:
    target = _staged_frame("B")
    system = ProductSystem(
        id=uid("stages-product_system", "shown-shared"),
        name="shown-shared",
        database=target.database,
        processes=[
            _link_process("staged", "A", target),
            _link_process("plain", None, target),
        ],
        reference_process="staged",
    )
    shown = stages_shown(system, {target.id: target})
    assert shown[(system.id, "staged")] == frozenset({"A"})
    assert shown[(system.id, "plain")] == frozenset({None})
    assert shown[(target.id, "frame")] == frozenset({"A", "B"})
    assert stages_through(system, {target.id: target})[(target.id, "frame")] is None
    assert stage_order(system, {target.id: target}) == ["A", "B"]


def test_stages_shown_carries_a_linked_stage_through_two_links() -> None:
    bottom = _staged_fixture()
    middle = _wrapper(bottom, code="shown-middle")
    top = _wrapper(middle, code="shown-top")
    linked = {middle.id: middle, bottom.id: bottom}
    shown = stages_shown(top, linked)
    assert shown[(top.id, "shown-top")] == frozenset({None})
    assert shown[(middle.id, "shown-middle")] == frozenset({None})
    assert shown[(bottom.id, "tshirt")] == frozenset({"manufacturing"})
    assert shown[(bottom.id, "yarn")] == frozenset({"raw_material_extraction"})
    assert shown[(bottom.id, "organic_yarn")] == frozenset({None})


def test_stages_shown_lists_a_linked_process_at_each_stage_its_takers_state() -> None:
    target = _staged_frame("B")
    system = ProductSystem(
        id=uid("stages-product_system", "shown-two"),
        name="shown-two",
        database=target.database,
        processes=[_link_process("a", "A", target), _link_process("c", "C", target)],
        reference_process="a",
    )
    shown = stages_shown(system, {target.id: target})
    assert shown[(target.id, "frame")] == frozenset({"A", "C"})
    assert stages_through(system, {target.id: target})[(target.id, "frame")] is None
    assert stage_order(system, {target.id: target}) == ["A", "C"]


def _avoiding(target: ProductSystem, code: str) -> ProductSystem:
    doc = _wrapper(target, code=code)
    process = doc.process(code)
    exchanges = [
        exchange.model_copy(update={"avoided": True})
        if isinstance(exchange.input, SystemRef)
        else exchange
        for exchange in process.exchanges
    ]
    process = process.model_copy(update={"exchanges": exchanges})
    doc = doc.model_copy(update={"processes": [process]})
    return doc.model_copy(update={"hash": content_hash(doc)})


def test_an_avoided_link_shows_no_stage_of_the_system_it_takes() -> None:
    heat = _staged_frame("A1-A3")
    conv = _avoiding(heat, "conv")
    host = _wrapper(conv, code="host")
    linked = {conv.id: conv, heat.id: heat}
    shown = stages_shown(host, linked)
    assert shown[(host.id, "host")] == frozenset({None})
    assert shown[(conv.id, "conv")] == frozenset({None})
    assert shown[(heat.id, "frame")] == frozenset()
    assert stage_order(host, linked) == []
    assert heat.id not in passing(host, linked)
