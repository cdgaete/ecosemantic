"""The counted model: what a score counts and what it reports separately."""

from __future__ import annotations

import pytest

from ecosemantic.conformance.data import CODES, FIXTURE_DB
from ecosemantic.conformance.systems import (
    fixture_product_system,
    fixture_system,
    frame_system,
    split_system,
    uid,
)
from ecosemantic.errors import Invalid
from ecosemantic.model.canonical import content_hash
from ecosemantic.model.entities import Exchange, Process, ProductSystem
from ecosemantic.model.refs import BackgroundRef, ForegroundRef, SystemRef
from ecosemantic.model.separate import Separate, counted_model


def _restaged(system: ProductSystem, stages: dict[str, str | None]) -> ProductSystem:
    processes = [
        process.model_copy(
            update={"metadata": {**process.metadata, "life_cycle_stage": stages[process.code]}}
        )
        if process.code in stages
        else process
        for process in system.processes
    ]
    return system.model_copy(update={"processes": processes})


def _link_process(code: str, target: ProductSystem) -> Process:
    return Process(
        id=uid("separate-act", code),
        code=code,
        name=code,
        unit="unit",
        location="GLO",
        reference_product=code,
        exchanges=[
            Exchange(
                id=uid("separate-ex", code, "production"),
                type="production",
                name=code,
                amount=1.0,
                unit="unit",
            ),
            Exchange(
                id=uid("separate-ex", code, "link"),
                type="product",
                name=target.name,
                amount=1.0,
                unit="unit",
                input=SystemRef(product_system_id=target.id, at_hash=content_hash(target)),
            ),
        ],
    )


def _linking(code: str, target: ProductSystem) -> ProductSystem:
    doc = ProductSystem(
        id=uid("separate-product_system", code),
        name=code,
        database=target.database,
        processes=[_link_process(code, target)],
        reference_process=code,
    )
    return doc.model_copy(update={"hash": content_hash(doc)})


def test_a_stage_taken_out_keeps_its_production_and_its_own_foreground_inputs() -> None:
    base = fixture_system().product_system
    assert base is not None
    system = _restaged(base, {"widget": "assembly", "frame": "materials"})
    counted, linked = counted_model(system, {}, Separate(stages=("assembly",)))
    assert [exchange.name for exchange in counted.process("widget").exchanges] == [
        "widget",
        "frame",
    ]
    assert [exchange.name for exchange in counted.process("frame").exchanges] == [
        "frame",
        "steel",
    ]
    assert linked == {}
    assert [exchange.name for exchange in system.process("widget").exchanges] == [
        "widget",
        "steel",
        "electricity",
        "frame",
        "Carbon dioxide, fossil",
    ]


def test_a_stage_taken_out_loses_its_link_and_leaves_a_non_passing_linked_system_whole() -> None:
    base = split_system()
    assert base.product_system is not None
    system = _restaged(base.product_system, {"widget": "assembly"})
    [frame] = base.linked.values()
    frame = _restaged(frame, {"frame": "materials"})
    counted, linked = counted_model(system, {frame.id: frame}, Separate(stages=("assembly",)))
    assert [exchange.name for exchange in counted.process("widget").exchanges] == ["widget"]
    assert [exchange.name for exchange in linked[frame.id].process("frame").exchanges] == [
        "frame",
        "steel",
    ]
    assert linked[frame.id].hash == frame.hash


def test_an_a_and_b_taking_of_one_linked_system_keeps_b_s_share_whole() -> None:
    target = frame_system()
    target = target.model_copy(update={"hash": content_hash(target)})
    system = ProductSystem(
        id=uid("separate-product_system", "ab"),
        name="ab",
        database=target.database,
        processes=[_link_process("a", target), _link_process("b", target)],
        reference_process="a",
    )
    system = _restaged(system, {"a": "A", "b": "B"})
    counted, counted_linked = counted_model(system, {target.id: target}, Separate(stages=("A",)))
    assert [exchange.name for exchange in counted.process("a").exchanges] == ["a"]
    assert [exchange.name for exchange in counted.process("b").exchanges] == ["b", "frame"]
    assert counted_linked[target.id] is target


def test_an_avoided_exchange_is_taken_out_of_a_system_two_links_deep() -> None:
    bottom = frame_system()
    frame = bottom.process("frame")
    avoided = Exchange(
        id=uid("separate-ex", "frame", "avoided"),
        type="product",
        name="avoided steel",
        amount=0.2,
        unit="kilogram",
        input=BackgroundRef(database=FIXTURE_DB, id=CODES["steel"]),
        avoided=True,
    )
    bottom = bottom.model_copy(
        update={"processes": [frame.model_copy(update={"exchanges": [*frame.exchanges, avoided]})]}
    )
    bottom = bottom.model_copy(update={"hash": content_hash(bottom)})
    middle = _linking("middle", bottom)
    root = _linking("root", middle)
    counted_root, counted_linked = counted_model(
        root, {middle.id: middle, bottom.id: bottom}, Separate(avoided_products=True)
    )
    assert [exchange.name for exchange in counted_linked[bottom.id].process("frame").exchanges] == [
        "frame",
        "steel",
    ]
    assert [
        exchange.name for exchange in counted_linked[middle.id].process("middle").exchanges
    ] == [
        "middle",
        "frame",
    ]
    assert [exchange.name for exchange in counted_root.process("root").exchanges] == [
        "root",
        "middle",
    ]
    assert counted_linked[middle.id].hash == middle.hash
    assert counted_linked[bottom.id].hash == bottom.hash


def test_a_named_stage_no_process_states_is_refused_naming_it_and_the_stages_there() -> None:
    base = fixture_system().product_system
    assert base is not None
    system = _restaged(base, {"widget": "assembly", "frame": "materials"})
    with pytest.raises(Invalid) as caught:
        counted_model(system, {}, Separate(stages=("absent",)))
    message = str(caught.value)
    assert "absent" in message and "assembly" in message and "materials" in message


def test_a_named_stage_of_a_linked_system_is_accepted_and_an_absent_one_lists_it() -> None:
    staged = fixture_product_system()
    staged = staged.model_copy(update={"hash": content_hash(staged)})
    root = _linking("wrapper", staged)
    linked = {staged.id: staged}
    counted, _ = counted_model(root, linked, Separate(stages=("manufacturing",)))
    assert [exchange.name for exchange in counted.process("wrapper").exchanges] == [
        "wrapper",
        "cotton_tshirt",
    ]
    with pytest.raises(Invalid) as caught:
        counted_model(root, linked, Separate(stages=("absent",)))
    message = str(caught.value)
    assert "absent" in message
    assert "manufacturing" in message and "raw_material_extraction" in message


def test_an_avoided_own_system_exchange_of_a_stage_taken_out_is_left_out() -> None:
    base = fixture_system().product_system
    assert base is not None
    system = _restaged(base, {"widget": "assembly", "frame": "materials"})
    widget = system.process("widget")
    avoided = Exchange(
        id=uid("separate-ex", "widget", "avoided frame"),
        type="product",
        name="avoided frame",
        amount=0.1,
        unit="kilogram",
        input=ForegroundRef(code="frame"),
        avoided=True,
    )
    system = system.model_copy(
        update={
            "processes": [
                widget.model_copy(update={"exchanges": [*widget.exchanges, avoided]}),
                system.process("frame"),
            ]
        }
    )
    counted, _ = counted_model(system, {}, Separate(stages=("assembly",)))
    assert [exchange.name for exchange in counted.process("widget").exchanges] == [
        "widget",
        "frame",
    ]


def test_a_shared_linked_system_stage_is_refused_naming_its_taker() -> None:
    target = frame_system()
    target = _restaged(target, {"frame": "B"}).model_copy(update={"hash": content_hash(target)})
    staged = _link_process("staged", target)
    staged.metadata["life_cycle_stage"] = "A"
    plain = _link_process("plain", target)
    plain.metadata["life_cycle_stage"] = None
    system = ProductSystem(
        id=uid("separate-product_system", "shared"),
        name="shared",
        database=target.database,
        processes=[staged, plain],
        reference_process="staged",
    )
    with pytest.raises(Invalid) as caught:
        counted_model(system, {target.id: target}, Separate(stages=("B",)))
    assert str(caught.value) == (
        f"{target.name} is taken by staged too, so what it holds of the stage 'B' "
        "cannot be reported separately"
    )
    with pytest.raises(Invalid) as caught:
        counted_model(system, {target.id: target}, Separate(stages=("C",)))
    assert "A" in str(caught.value) and "B" in str(caught.value)


def test_a_shared_linked_system_none_of_whose_stages_is_named_splits_as_it_stands() -> None:
    target = frame_system()
    target = _restaged(target, {"frame": "B"}).model_copy(update={"hash": content_hash(target)})
    staged = _link_process("staged", target)
    staged.metadata["life_cycle_stage"] = "A"
    plain = _link_process("plain", target)
    plain.metadata["life_cycle_stage"] = None
    system = ProductSystem(
        id=uid("separate-product_system", "shared-quiet"),
        name="shared-quiet",
        database=target.database,
        processes=[staged, plain],
        reference_process="staged",
    )
    counted, linked = counted_model(system, {target.id: target}, Separate())
    assert counted is system
    assert linked[target.id] is target


def test_a_shared_stage_names_the_missing_stage_before_the_sharing() -> None:
    target = frame_system()
    target = _restaged(target, {"frame": "B"}).model_copy(update={"hash": content_hash(target)})
    staged = _link_process("staged", target)
    staged.metadata["life_cycle_stage"] = "A"
    plain = _link_process("plain", target)
    plain.metadata["life_cycle_stage"] = None
    system = ProductSystem(
        id=uid("separate-product_system", "shared-missing"),
        name="shared-missing",
        database=target.database,
        processes=[staged, plain],
        reference_process="staged",
    )
    with pytest.raises(Invalid) as caught:
        counted_model(system, {target.id: target}, Separate(stages=("B", "absent")))
    assert "absent" in str(caught.value) and "is taken by" not in str(caught.value)
