"""The split of a score by life-cycle stage: the stages, their processes and their inputs."""

from __future__ import annotations

import uuid
from typing import cast

import pytest

from ecosemantic.compute.boundary import avoided_label_of, holding
from ecosemantic.compute.stages import (
    StagePart,
    StageProcess,
    StageSplit,
    TakenAway,
    by_stage,
    stage_keys,
    stage_split,
    taken_away,
)
from ecosemantic.conformance.calculation import GWP_METHOD
from ecosemantic.conformance.data import CODES, FIXTURE_DB
from ecosemantic.conformance.systems import fixture_system
from ecosemantic.engine.calculation import Calculation
from ecosemantic.engine.split import ActivityScore, AvoidedScore, LinkedScore, OwnScore, split
from ecosemantic.errors import Invalid
from ecosemantic.model.canonical import content_hash
from ecosemantic.model.entities import Exchange, Process, ProductSystem
from ecosemantic.model.refs import (
    BackgroundRef,
    DemandItem,
    ElementaryFlowRef,
    ForegroundRef,
    LinkedProcessRef,
    SystemRef,
)
from ecosemantic.model.separate import Separate
from ecosemantic.model.stages import stage_chain
from ecosemantic.ports.reports import ReportedSeparately
from ecosemantic.ports.types import (
    AvoidedPart,
    AvoidedType,
    InputPart,
    OwnPart,
    OwnParts,
    Score,
)
from tests.engine.conftest import SMALL, SMALL_GWP, exchange, holder, small
from tests.engine.test_own_scores import _random_system, _Rng, small_calculation

STEEL = BackgroundRef(database=FIXTURE_DB, id=CODES["steel"])
ELEC = BackgroundRef(database=FIXTURE_DB, id=CODES["elec"])
PLASTIC = BackgroundRef(database=FIXTURE_DB, id=CODES["plastic"])


def staged(stages: dict[str, str | None]) -> ProductSystem:
    """The fixture's product system with each of its processes carrying the stage named here."""
    system = fixture_system().product_system
    assert system is not None
    processes = [
        process.model_copy(
            deep=True,
            update={"metadata": {**process.metadata, "life_cycle_stage": stages[process.code]}},
        )
        for process in system.processes
    ]
    return system.model_copy(update={"processes": processes})


def widget_part(stage: str | None = None) -> OwnPart:
    """The widget's own part of the fixture's 2.49: direct 0.1, steel 1.39, electricity 1.0."""
    return OwnPart(
        ref=ForegroundRef(code="widget"),
        stage=stage,
        name="widget assembly",
        location="GLO",
        direct=0.1,
        inputs=[
            InputPart(ref=STEEL, name="steel production", location="GLO", score=1.39),
            InputPart(ref=ELEC, name="electricity production", location="GLO", score=1.0),
        ],
        score=2.49,
    )


def frame_part(stage: str | None = None) -> OwnPart:
    """The frame's own part of the fixture's 1.668: a quarter of a kilogram of steel."""
    return OwnPart(
        ref=ForegroundRef(code="frame"),
        stage=stage,
        name="frame production",
        location="GLO",
        direct=0.0,
        inputs=[InputPart(ref=STEEL, name="steel production", location="GLO", score=1.668)],
        score=1.668,
    )


def own_parts(parts: list[OwnPart], total: float) -> OwnParts:
    """These own parts and the total they make."""
    return OwnParts(
        total=Score(value=total, unit=GWP_METHOD.unit, method_id=GWP_METHOD.id),
        counted=Score(value=total, unit=GWP_METHOD.unit, method_id=GWP_METHOD.id),
        parts=parts,
        separate=[],
        avoided=[],
    )


def small_staged() -> ProductSystem:
    database = fixture_system().product_system.database
    normal = Process(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "normal"),
        code="normal",
        name="normal",
        unit="unit",
        location="GLO",
        reference_product="normal",
        metadata={"life_cycle_stage": "A"},
        exchanges=[
            Exchange(
                id=uuid.uuid5(uuid.NAMESPACE_DNS, "normal production"),
                type="production",
                name="normal",
                amount=1.0,
                unit="unit",
            ),
            Exchange(
                id=uuid.uuid5(uuid.NAMESPACE_DNS, "normal steel"),
                type="product",
                name="steel",
                amount=1.0,
                unit="kilogram",
                input=STEEL,
            ),
        ],
    )
    credit = Process(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "credit"),
        code="credit",
        name="credit",
        unit="unit",
        location="GLO",
        reference_product="credit",
        metadata={"life_cycle_stage": "D"},
        exchanges=[
            Exchange(
                id=uuid.uuid5(uuid.NAMESPACE_DNS, "credit production"),
                type="production",
                name="credit",
                amount=1.0,
                unit="unit",
            ),
            Exchange(
                id=uuid.uuid5(uuid.NAMESPACE_DNS, "credit heat"),
                type="product",
                name="heat",
                amount=1.0,
                unit="kilogram",
                input=STEEL,
                avoided=True,
            ),
        ],
    )
    return ProductSystem(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "small staged"),
        name="small",
        database=database,
        processes=[normal, credit],
        reference_process="normal",
    )


def _avoided(counted: bool) -> AvoidedPart:
    return AvoidedPart(
        taken_by=ForegroundRef(code="credit"),
        taken_by_name="credit",
        stage="D",
        exchange_id=uuid.uuid5(uuid.NAMESPACE_DNS, "credit heat"),
        type="product",
        ref=STEEL,
        name="heat",
        location="GLO",
        score=-40.0,
        counted=counted,
    )


def _small_own_parts(counted: bool) -> OwnParts:
    normal = OwnPart(
        ref=ForegroundRef(code="normal"),
        stage="A",
        name="normal",
        location="GLO",
        direct=100.0,
        inputs=[],
        score=100.0,
    )
    credit = OwnPart(
        ref=ForegroundRef(code="credit"),
        stage="D",
        name="credit",
        location="GLO",
        direct=0.0,
        inputs=[],
        score=0.0,
    )
    total = 60.0 if counted else 100.0
    return OwnParts(
        total=Score(value=total, unit=GWP_METHOD.unit, method_id=GWP_METHOD.id),
        counted=Score(value=total, unit=GWP_METHOD.unit, method_id=GWP_METHOD.id),
        parts=[normal, credit],
        separate=[],
        avoided=[_avoided(counted)],
    )


def engine_own_parts(
    calculation: Calculation,
    host: ProductSystem,
    linked: dict[uuid.UUID, ProductSystem],
    separate: Separate,
) -> OwnParts:
    """The engine's own parts of a small system as the split by stage reads them."""
    assert host.reference_process is not None
    foreground = calculation.foreground(host, linked)
    demand = [DemandItem(ref=ForegroundRef(code=host.reference_process), amount=1.0)]
    scores = split(calculation, host, linked, demand, SMALL_GWP, separate)

    def inputs_of(entry: ActivityScore | LinkedScore) -> InputPart:
        if isinstance(entry, ActivityScore):
            return InputPart(
                ref=BackgroundRef(database=SMALL.name, id=entry.label),
                name=entry.label,
                location=None,
                score=entry.score,
            )
        return InputPart(ref=entry.ref, name=entry.ref.code, location=None, score=entry.score)

    def part_of(part: OwnScore) -> OwnPart:
        process = foreground.columns[part.position].process
        return OwnPart(
            ref=part.ref,
            stage=part.stage,
            name=process.name,
            location=process.location,
            direct=part.direct,
            inputs=[inputs_of(entry) for entry in part.inputs],
            score=part.score,
        )

    def avoided_of(entry: AvoidedScore) -> AvoidedPart:
        taken_by = foreground.ref(entry.position)
        supplier = entry.supplier
        if isinstance(supplier, str):
            ref: BackgroundRef | ForegroundRef | LinkedProcessRef = BackgroundRef(
                database=SMALL.name, id=supplier
            )
            name, location = supplier, None
        else:
            ref = supplier
            name, location = getattr(supplier, "code", str(supplier)), None
            for at, column in enumerate(foreground.columns):
                if foreground.ref(at) == supplier:
                    name, location = column.process.name, column.process.location
                    break
        return AvoidedPart(
            taken_by=taken_by,
            taken_by_name=foreground.columns[entry.position].process.name,
            stage=entry.stage,
            exchange_id=entry.exchange.id,
            type=cast("AvoidedType", entry.exchange.type),
            ref=ref,
            name=name,
            location=location,
            score=entry.score,
            counted=entry.counted,
        )

    return OwnParts(
        total=Score(value=scores.total, unit=SMALL_GWP.unit, method_id=SMALL_GWP.id),
        counted=Score(value=scores.counted, unit=SMALL_GWP.unit, method_id=SMALL_GWP.id),
        parts=[part_of(part) for part in scores.parts],
        separate=[part_of(part) for part in scores.separate],
        avoided=[avoided_of(entry) for entry in scores.avoided],
    )


def test_a_shared_linked_taking_splits_its_process_at_both_stages() -> None:
    calculation = small_calculation()
    mill = BackgroundRef(database=SMALL.name, id="mill")
    target = ProductSystem(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "shared-target"),
        name="target",
        database=SMALL,
        processes=[
            holder(
                "part",
                exchange("production", "part", 1.0),
                exchange("product", "mill", 1.0, mill),
            )
        ],
        reference_process="part",
    )
    target.process("part").metadata["life_cycle_stage"] = "B"
    target = target.model_copy(update={"hash": content_hash(target)})
    staged = holder(
        "s",
        exchange("production", "s", 1.0),
        exchange(
            "product", "part", 1.0, SystemRef(product_system_id=target.id, at_hash=target.hash)
        ),
    )
    staged.metadata["life_cycle_stage"] = "A"
    front = holder(
        "fu",
        exchange("production", "fu", 1.0),
        exchange(
            "product", "part", 1.0, SystemRef(product_system_id=target.id, at_hash=target.hash)
        ),
        exchange("product", "s", 1.0, ForegroundRef(code="s")),
    )
    host = ProductSystem(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "shared-host"),
        name="host",
        database=SMALL,
        processes=[front, staged],
        reference_process="fu",
    )
    linked = {target.id: target}
    found = holding(host, linked)
    assert found.stages == ["A", "B"]
    parts = engine_own_parts(calculation, host, linked, Separate())
    result = stage_split(parts, found, ReportedSeparately(avoided_products=False, stages=[]), "en")
    assert result.total == pytest.approx(2.0)
    assert [(part.stage, part.score) for part in result.counted] == [
        ("A", pytest.approx(1.0)),
        ("B", pytest.approx(1.0)),
    ]
    assert result.separate == []


def test_a_counted_avoided_product_in_a_linked_process_with_no_part_sums_to_the_total() -> None:
    calculation = small_calculation()
    mill = BackgroundRef(database=SMALL.name, id="mill")
    inner = holder(
        "p",
        exchange("production", "p", 1.0),
        exchange("product", "mill avoided", 0.5, mill, avoided=True),
    )
    inner.metadata["life_cycle_stage"] = "B"
    linked_system = ProductSystem(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "credited-inner"),
        name="inner",
        database=SMALL,
        processes=[inner],
        reference_process="p",
    )
    linked_system = linked_system.model_copy(update={"hash": content_hash(linked_system)})
    host_process = holder(
        "s",
        exchange("production", "s", 1.0),
        exchange(
            "product",
            "p",
            1.0,
            SystemRef(product_system_id=linked_system.id, at_hash=linked_system.hash),
        ),
    )
    host_process.metadata["life_cycle_stage"] = "A"
    host = ProductSystem(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "credited-host"),
        name="host",
        database=SMALL,
        processes=[host_process],
        reference_process="s",
    )
    linked = {linked_system.id: linked_system}
    found = holding(host, linked)
    parts = engine_own_parts(calculation, host, linked, Separate())
    result = stage_split(parts, found, ReportedSeparately(avoided_products=False, stages=[]), "en")
    assert result.total == pytest.approx(-0.5)
    [stage] = result.counted
    assert (stage.stage, stage.score) == ("A", pytest.approx(-0.5))
    assert [(process.name, process.score) for process in stage.processes] == [
        ("p", pytest.approx(-0.5)),
        ("s", pytest.approx(0.0)),
    ]


def test_a_separately_reported_avoided_product_of_a_link_keeps_its_process_part() -> None:
    calculation = small_calculation()
    mill = BackgroundRef(database=SMALL.name, id="mill")
    inner = holder(
        "p",
        exchange("production", "p", 1.0),
        exchange("product", "mill avoided", 0.5, mill, avoided=True),
    )
    inner.metadata["life_cycle_stage"] = "B"
    linked_system = ProductSystem(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "separate-credited-inner"),
        name="inner",
        database=SMALL,
        processes=[inner],
        reference_process="p",
    )
    linked_system = linked_system.model_copy(update={"hash": content_hash(linked_system)})
    front = holder(
        "fu",
        exchange("production", "fu", 1.0),
        exchange(
            "product",
            "p",
            1.0,
            SystemRef(product_system_id=linked_system.id, at_hash=linked_system.hash),
        ),
    )
    other = holder(
        "other",
        exchange("production", "other", 1.0),
        exchange("product", "mill", 1.0, mill),
    )
    other.metadata["life_cycle_stage"] = "B"
    host = ProductSystem(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "separate-credited-host"),
        name="host",
        database=SMALL,
        processes=[front, other],
        reference_process="fu",
    )
    linked = {linked_system.id: linked_system}
    found = holding(host, linked)
    assert "B" in found.stages and "B" not in found.only_avoided
    parts = engine_own_parts(calculation, host, linked, Separate(stages=("B",)))
    result = stage_split(
        parts,
        found,
        ReportedSeparately(avoided_products=False, stages=["B"]),
        "en",
    )
    assert result.total == pytest.approx(0.0)
    assert result.counted == []
    [part] = result.separate
    assert (part.stage, part.score) == ("B", pytest.approx(-0.5))
    assert [(process.name, process.score) for process in part.processes] == [
        ("p", pytest.approx(-0.5)),
        ("other", pytest.approx(0.0)),
    ]


def test_random_systems_of_two_deep_linked_documents_split_by_stage_without_loss() -> None:
    calculation = Calculation(
        small(["mill", "energy"], ["mill", "energy"], [1.0, 1.0], [False, False])
    )
    rng = _Rng(20261209)
    counter = [0]
    accepted = 0
    attempts = 0
    while accepted < 100 and attempts < 3000:
        attempts += 1
        host, linked, flags = _random_system(rng, counter, False)
        if not flags["two_deep"]:
            continue
        assert host.reference_process is not None
        stages = stage_chain(host, linked)
        chosen = tuple(rng.sample(stages, rng.randint(0, len(stages))))
        separate = Separate(avoided_products=rng.random() < 0.5, stages=chosen)
        try:
            parts = engine_own_parts(calculation, host, linked, separate)
        except Invalid:
            continue
        accepted += 1
        found = holding(host, linked)
        choice = ReportedSeparately(
            avoided_products=separate.avoided_products,
            stages=list(separate.stages),
            label="",
        )
        result = stage_split(parts, found, choice, "en")
        gross = sum(abs(part.score) for part in [*parts.parts, *parts.separate]) + sum(
            abs(entry.score) for entry in parts.avoided
        )
        counted = sum(part.score for part in result.counted)
        separate_total = sum(part.score for part in result.separate)
        assert abs(counted - result.total) <= 1e-12 * gross
        assert abs(separate_total - (parts.total.value - result.total)) <= 1e-12 * gross
        stages = [
            part.stage for part in [*result.counted, *result.separate] if part.stage is not None
        ]
        assert len(stages) == len(set(stages))
        for part in [*result.counted, *result.separate]:
            names = [process.name for process in part.processes]
            assert len(names) == len(set(names))
    assert accepted == 100


def test_the_stage_split_follows_the_four_rows_of_reported_separately() -> None:
    system = small_staged()
    found = holding(system, {})
    assert found.only_avoided == ["D"]
    counted = stage_split(
        _small_own_parts(True),
        found,
        ReportedSeparately(avoided_products=False, stages=[], label=""),
        "en",
    )
    assert counted.total == pytest.approx(60.0)
    assert {part.stage: part.score for part in counted.counted} == {
        "A": pytest.approx(100.0),
        "D": pytest.approx(-40.0),
    }
    assert counted.separate == []
    by_avoided = stage_split(
        _small_own_parts(False),
        found,
        ReportedSeparately(avoided_products=True, stages=[], label=""),
        "en",
    )
    assert by_avoided.total == pytest.approx(100.0)
    assert [(part.stage, part.score) for part in by_avoided.counted] == [
        ("A", pytest.approx(100.0))
    ]
    assert [(part.stage, part.score) for part in by_avoided.separate] == [
        ("Avoided products", pytest.approx(-40.0))
    ]
    assert [process.name for process in by_avoided.separate[0].processes] == ["credit"]
    assert [one.name for one in by_avoided.separate[0].processes[0].inputs] == ["heat"]
    by_label = stage_split(
        _small_own_parts(False),
        found,
        ReportedSeparately(avoided_products=True, stages=[], label="D"),
        "en",
    )
    assert [(part.stage, part.score) for part in by_label.separate] == [("D", pytest.approx(-40.0))]
    by_stage = stage_split(
        _small_own_parts(False),
        found,
        ReportedSeparately(avoided_products=True, stages=["D"], label=""),
        "en",
    )
    assert [(part.stage, part.score) for part in by_stage.separate] == [("D", pytest.approx(-40.0))]
    assert stage_keys([*by_stage.counted, *by_stage.separate])["D"] == "d"
    assert stage_keys([*by_avoided.counted, *by_avoided.separate])["Avoided products"] == (
        "avoided_products"
    )
    assert (
        avoided_label_of(
            found, ReportedSeparately(avoided_products=False, stages=[], label=""), "en"
        )
        is None
    )
    assert (
        avoided_label_of(
            found, ReportedSeparately(avoided_products=True, stages=[], label=""), "en"
        )
        == "Avoided products"
    )
    assert (
        avoided_label_of(
            found, ReportedSeparately(avoided_products=True, stages=[], label=""), "es"
        )
        == "Productos evitados"
    )
    assert (
        avoided_label_of(
            found, ReportedSeparately(avoided_products=True, stages=["D"], label=""), "en"
        )
        == "D"
    )


def test_the_label_stands_last_beside_a_named_stage_of_avoided_products_alone() -> None:
    system = small_staged()
    normal = system.process("normal")
    normal.exchanges.append(
        Exchange(
            id=uuid.uuid5(uuid.NAMESPACE_DNS, "normal power"),
            type="product",
            name="power",
            amount=1.0,
            unit="kilogram",
            input=STEEL,
            avoided=True,
        )
    )
    system = system.model_copy(update={"processes": [normal, system.process("credit")]})
    found = holding(system, {})
    assert found.only_avoided == ["D"]
    assert found.avoided_in == ["A", "D"]
    normal_part = OwnPart(
        ref=ForegroundRef(code="normal"),
        stage="A",
        name="normal",
        location="GLO",
        direct=100.0,
        inputs=[],
        score=100.0,
    )
    credit_part = OwnPart(
        ref=ForegroundRef(code="credit"),
        stage="D",
        name="credit",
        location="GLO",
        direct=0.0,
        inputs=[],
        score=0.0,
    )
    heat = AvoidedPart(
        taken_by=ForegroundRef(code="credit"),
        taken_by_name="credit",
        stage="D",
        exchange_id=uuid.uuid5(uuid.NAMESPACE_DNS, "credit heat"),
        type="product",
        ref=STEEL,
        name="heat",
        location="GLO",
        score=-40.0,
        counted=False,
    )
    power = AvoidedPart(
        taken_by=ForegroundRef(code="normal"),
        taken_by_name="normal",
        stage="A",
        exchange_id=uuid.uuid5(uuid.NAMESPACE_DNS, "normal power"),
        type="product",
        ref=STEEL,
        name="power",
        location="GLO",
        score=-10.0,
        counted=False,
    )
    parts = OwnParts(
        total=Score(value=100.0, unit=GWP_METHOD.unit, method_id=GWP_METHOD.id),
        counted=Score(value=100.0, unit=GWP_METHOD.unit, method_id=GWP_METHOD.id),
        parts=[normal_part, credit_part],
        separate=[],
        avoided=[heat, power],
    )
    choice = ReportedSeparately(avoided_products=True, stages=["D"], label="L")
    assert avoided_label_of(found, choice, "en") == "L"
    split = stage_split(parts, found, choice, "en")
    assert [(part.stage, part.score) for part in split.separate] == [
        ("D", pytest.approx(-40.0)),
        ("L", pytest.approx(-10.0)),
    ]


def test_a_stage_that_emits_and_takes_an_avoided_product_named_has_one_part_and_no_label() -> None:
    system = small_staged()
    credit = system.process("credit")
    co2 = Exchange(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "credit co2"),
        type="elementary",
        name="co2",
        amount=1.0,
        unit="kilogram",
        input=ElementaryFlowRef(database=system.database.elementary_flows, id="co2"),
    )
    credit = credit.model_copy(update={"exchanges": [*credit.exchanges, co2]})
    system = system.model_copy(update={"processes": [system.process("normal"), credit]})
    found = holding(system, {})
    assert found.only_avoided == []
    normal_part = OwnPart(
        ref=ForegroundRef(code="normal"),
        stage="A",
        name="normal",
        location="GLO",
        direct=100.0,
        inputs=[],
        score=100.0,
    )
    credit_part = OwnPart(
        ref=ForegroundRef(code="credit"),
        stage="D",
        name="credit",
        location="GLO",
        direct=10.0,
        inputs=[],
        score=10.0,
    )
    heat = _avoided(False).model_copy(update={"score": -4.0})
    parts = OwnParts(
        total=Score(value=100.0, unit=GWP_METHOD.unit, method_id=GWP_METHOD.id),
        counted=Score(value=100.0, unit=GWP_METHOD.unit, method_id=GWP_METHOD.id),
        parts=[normal_part],
        separate=[credit_part],
        avoided=[heat],
    )
    choice = ReportedSeparately(avoided_products=False, stages=["D"], label="")
    assert avoided_label_of(found, choice, "en") is None
    split = stage_split(parts, found, choice, "en")
    assert len(split.separate) == 1
    [part] = split.separate
    assert part.stage == "D"
    assert part.score == pytest.approx(6.0)
    assert [process.name for process in part.processes] == ["credit"]


def test_a_separate_stage_puts_an_avoided_product_of_another_process_in_its_own_part() -> None:
    system = small_staged()
    co2 = Exchange(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "stack co2"),
        type="elementary",
        name="co2",
        amount=1.0,
        unit="kilogram",
        input=ElementaryFlowRef(database=system.database.elementary_flows, id="co2"),
    )
    stack = Process(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "stack"),
        code="stack",
        name="stack",
        unit="unit",
        location="GLO",
        reference_product="stack",
        metadata={"life_cycle_stage": "D"},
        exchanges=[
            Exchange(
                id=uuid.uuid5(uuid.NAMESPACE_DNS, "stack production"),
                type="production",
                name="stack",
                amount=1.0,
                unit="unit",
            ),
            co2,
        ],
    )
    system = system.model_copy(
        update={"processes": [system.process("normal"), system.process("credit"), stack]}
    )
    found = holding(system, {})
    assert found.only_avoided == []
    normal_part = OwnPart(
        ref=ForegroundRef(code="normal"),
        stage="A",
        name="normal",
        location="GLO",
        direct=100.0,
        inputs=[],
        score=100.0,
    )
    stack_part = OwnPart(
        ref=ForegroundRef(code="stack"),
        stage="D",
        name="stack",
        location="GLO",
        direct=20.0,
        inputs=[],
        score=20.0,
    )
    heat = _avoided(False).model_copy(update={"score": -4.0})
    parts = OwnParts(
        total=Score(value=100.0, unit=GWP_METHOD.unit, method_id=GWP_METHOD.id),
        counted=Score(value=100.0, unit=GWP_METHOD.unit, method_id=GWP_METHOD.id),
        parts=[normal_part],
        separate=[stack_part],
        avoided=[heat],
    )
    split = stage_split(
        parts,
        found,
        ReportedSeparately(avoided_products=False, stages=["D"], label=""),
        "en",
    )
    [part] = split.separate
    assert part.score == pytest.approx(16.0)
    assert [(process.name, process.score) for process in part.processes] == [
        ("stack", pytest.approx(20.0)),
        ("credit", pytest.approx(-4.0)),
    ]


def fixture_parts(
    widget: OwnPart | None = None,
    total: float = 4.158,
    widget_stage: str | None = None,
    frame_stage: str | None = None,
) -> OwnParts:
    """The fixture's own parts, the widget's this one and the total they make."""
    return own_parts(
        [
            widget_part(widget_stage) if widget is None else widget,
            frame_part(frame_stage),
        ],
        total,
    )


def test_stages_partition_the_total_in_the_chain_order() -> None:
    system = staged({"widget": "assembly", "frame": "materials"})
    split = by_stage(
        fixture_parts(widget_stage="assembly", frame_stage="materials"),
        stage_chain(system),
        cutoff=0.01,
    )
    assert [part.stage for part in split] == ["materials", "assembly"]
    assert [part.stage for part in split] == stage_chain(system)
    assert [part.score for part in split] == pytest.approx([1.668, 2.49])
    assert [part.fraction for part in split] == pytest.approx([1.668 / 4.158, 2.49 / 4.158])
    assert [process.ref.code for part in split for process in part.processes] == [
        "frame",
        "widget",
    ]
    assert [(process.name, process.location) for process in split[0].processes] == [
        ("frame production", "GLO")
    ]


def test_by_stage_answers_in_the_chain_order_with_the_processes_of_no_stage_last() -> None:
    system = staged({"widget": "assembly", "frame": None})
    assert stage_chain(system) == ["assembly"]
    split = by_stage(fixture_parts(widget_stage="assembly"), stage_chain(system), cutoff=0.01)
    assert [part.stage for part in split] == [*stage_chain(system), None]


def test_processes_of_one_stage_come_by_falling_magnitude() -> None:
    system = staged({"widget": "assembly", "frame": "assembly"})
    split = by_stage(
        own_parts([frame_part("assembly"), widget_part("assembly")], 4.158),
        stage_chain(system),
        cutoff=0.01,
    )
    [assembly] = split
    assert [process.ref.code for process in assembly.processes] == ["widget", "frame"]
    assert [process.score for process in assembly.processes] == pytest.approx([2.49, 1.668])
    assert assembly.fraction == pytest.approx(1.0)


def test_processes_without_a_stage_form_the_last_part() -> None:
    one_unstaged = staged({"widget": "assembly", "frame": None})
    split = by_stage(fixture_parts(widget_stage="assembly"), stage_chain(one_unstaged), cutoff=0.01)
    assert [part.stage for part in split] == ["assembly", None]
    assert [part.score for part in split] == pytest.approx([2.49, 1.668])
    none_staged = staged({"widget": None, "frame": None})
    unstaged = by_stage(fixture_parts(), stage_chain(none_staged), cutoff=0.01)
    assert [part.stage for part in unstaged] == [None]
    assert [process.ref.code for process in unstaged[0].processes] == ["widget", "frame"]


def test_a_stage_none_of_whose_processes_takes_part_is_not_listed() -> None:
    system = staged({"widget": "assembly", "frame": "materials"})
    widget_only = own_parts([widget_part("assembly")], 2.49)
    assert [part.stage for part in by_stage(widget_only, stage_chain(system), cutoff=0.01)] == [
        "assembly"
    ]


def test_inputs_under_the_cutoff_fold_into_one_remainder() -> None:
    system = staged({"widget": "assembly", "frame": "materials"})
    split = by_stage(
        fixture_parts(widget_stage="assembly", frame_stage="materials"),
        stage_chain(system),
        cutoff=0.3,
    )
    materials, assembly = split
    widget = assembly.processes[0]
    assert [(one.kind, one.name) for one in widget.inputs] == [
        ("process", "steel production"),
        ("remainder", "remainder"),
    ]
    assert [one.score for one in widget.inputs] == pytest.approx([1.39, 1.0])
    assert widget.inputs[1].ref is None and widget.inputs[1].location is None
    assert widget.direct + sum(one.score for one in widget.inputs) == pytest.approx(2.49)
    assert [one.kind for one in materials.processes[0].inputs] == ["process"]


def test_a_credit_is_a_negative_part_and_the_split_still_sums() -> None:
    credit = InputPart(ref=PLASTIC, name="plastic production", location="GLO", score=-2.5)
    credited = widget_part("assembly").model_copy(
        update={"inputs": [*widget_part().inputs, credit], "score": -0.01}
    )
    system = staged({"widget": "assembly", "frame": "materials"})
    split = by_stage(
        fixture_parts(credited, 1.658, frame_stage="materials"),
        stage_chain(system),
        cutoff=0.01,
    )
    materials, assembly = split
    assert [one.score for one in assembly.processes[0].inputs] == pytest.approx([-2.5, 1.39, 1.0])
    assert assembly.processes[0].inputs[0].score < 0
    assert assembly.fraction is not None and assembly.fraction < 0
    assert materials.fraction is not None and materials.fraction > 1
    assert sum(part.score for part in split) == pytest.approx(1.658)


def test_over_a_total_of_zero_no_part_is_a_share() -> None:
    nought = [
        part.model_copy(
            update={
                "direct": 0.0,
                "score": 0.0,
                "inputs": [one.model_copy(update={"score": 0.0}) for one in part.inputs],
            }
        )
        for part in (widget_part("assembly"), frame_part("materials"))
    ]
    system = staged({"widget": "assembly", "frame": "materials"})
    split = by_stage(own_parts(nought, 0.0), stage_chain(system), cutoff=0.01)
    assert [part.stage for part in split] == ["materials", "assembly"]
    for part in split:
        assert part.fraction is None
        for process in part.processes:
            assert process.fraction is None
            assert [one.fraction for one in process.inputs] == [None] * len(process.inputs)


def test_a_split_that_misses_its_total_raises() -> None:
    system = staged({"widget": "assembly", "frame": "materials"})
    with pytest.raises(Invalid, match="misses"):
        by_stage(
            fixture_parts(
                total=4.158 * (1 + 1e-6), widget_stage="assembly", frame_stage="materials"
            ),
            stage_chain(system),
            cutoff=0.01,
        )


def staged_part(stage: str | None, score: float) -> StagePart:
    """One stage's part holding no process."""
    return StagePart(stage=stage, score=score, fraction=None, processes=[])


def test_stage_keys_are_taken_over_the_whole_model_in_chain_order() -> None:
    parts = [
        staged_part("Use A", 1.0),
        staged_part("Use-A", 1.0),
        staged_part("C4", 1.0),
        staged_part(None, 1.0),
    ]
    assert stage_keys(parts) == {
        "Use A": "use_a",
        "Use-A": "use_a_2",
        "C4": "c4",
        None: "no_stage",
    }


def test_stage_keys_keep_a_model_s_keys_where_no_pair_shares_one() -> None:
    parts = [staged_part("A1-A3", 1.0), staged_part("C4", 1.0)]
    assert stage_keys(parts) == {"A1-A3": "a1_a3", "C4": "c4"}


def process_part(stage: str | None, process: str, score: float, others: float = 0.0) -> StagePart:
    """One stage whose part holds this process and others whose own parts make up the rest."""
    processes = [
        StageProcess(
            ref=ForegroundRef(code=process.replace(" ", "_")),
            name=process,
            location="GLO",
            score=score,
            fraction=None,
            direct=score,
            inputs=[],
        )
    ]
    if others != 0.0:
        processes.append(
            StageProcess(
                ref=ForegroundRef(code="rest"),
                name="rest",
                location="GLO",
                score=others,
                fraction=None,
                direct=others,
                inputs=[],
            )
        )
    return StagePart(stage=stage, score=score + others, fraction=None, processes=processes)


def test_taken_away_names_a_stage_below_zero_by_its_label() -> None:
    parts = [staged_part("A1-A3", 98.3), staged_part("D", -163.7)]
    assert taken_away(split_of(parts)) == [TakenAway(label="D", score=-163.7, credit=False)]


def split_of(
    parts: list[StagePart],
    avoided: tuple[AvoidedPart, ...] = (),
    counted_avoided: tuple[AvoidedPart, ...] = (),
) -> StageSplit:
    """The split over these counted parts and avoided products."""
    return StageSplit(
        counted=parts,
        separate=[],
        total=sum(part.score for part in parts),
        avoided=list(avoided),
        counted_avoided=list(counted_avoided),
    )


def avoided_entry(
    stage: str | None, process: str, name: str, score: float, counted: bool = True
) -> AvoidedPart:
    """One avoided product taken by this process at this stage."""
    return AvoidedPart(
        taken_by=ForegroundRef(code=process.replace(" ", "_")),
        taken_by_name=process,
        stage=stage,
        exchange_id=uuid.uuid4(),
        type="product",
        ref=STEEL,
        name=name,
        location="GLO",
        score=score,
        counted=counted,
    )


def test_taken_away_names_a_credit_in_a_stage_above_zero_by_its_process() -> None:
    parts = [process_part("A1-A3", "removal of biogenic carbon", -20.0, 120.0)]
    assert taken_away(split_of(parts)) == [
        TakenAway(label="removal of biogenic carbon", score=-20.0, credit=False)
    ]


def test_taken_away_names_a_credit_in_a_model_of_no_stage_by_its_process() -> None:
    parts = [process_part(None, "frame production", -2.5, 5.0)]
    assert taken_away(split_of(parts)) == [
        TakenAway(label="frame production", score=-2.5, credit=False)
    ]


def test_taken_away_names_a_process_stating_no_stage_beside_named_stages() -> None:
    parts = [
        staged_part("A1-A3", 10.0),
        process_part(None, "unstaged credit", -2.5, 5.0),
    ]
    assert taken_away(split_of(parts)) == [
        TakenAway(label="unstaged credit", score=-2.5, credit=False)
    ]


def test_taken_away_reads_only_the_parts_a_source_counts() -> None:
    parts = [staged_part("A1-A3", 98.3), staged_part("D", -163.7)]
    counted = split_of(parts)
    assert taken_away(counted) == [TakenAway(label="D", score=-163.7, credit=False)]
    avoided = avoided_entry(None, "credit", "steam", -163.7, counted=False)
    apart = StageSplit(
        counted=[parts[0]],
        separate=[parts[1]],
        total=98.3,
        avoided=[avoided],
        counted_avoided=[],
    )
    assert taken_away(apart) == []


def test_taken_away_passes_over_the_solver_s_rounding_within_the_gross() -> None:
    parts = [staged_part("A", 100.0), staged_part("B", -1e-10)]
    assert taken_away(split_of(parts)) == []


def test_taken_away_lists_the_largest_magnitude_first() -> None:
    parts = [staged_part("A", -2.0), staged_part("D", -163.7), staged_part("C", -10.0)]
    assert [one.label for one in taken_away(split_of(parts))] == ["D", "C", "A"]


def test_taken_away_puts_a_counted_credit_before_an_uptake_by_magnitude() -> None:
    parts = [staged_part("A1-A3", -1375.5), staged_part("D", -164.1)]
    credit = avoided_entry("D", "credit", "steam", -164.1)
    found = taken_away(split_of(parts, counted_avoided=(credit,)))
    assert [(one.label, one.score, one.credit) for one in found] == [
        ("D", -164.1, True),
        ("A1-A3", -1375.5, False),
    ]


def test_taken_away_names_a_credit_in_a_stage_above_zero() -> None:
    parts = [process_part("C3", "incineration", -2.0, 5.0)]
    credit = avoided_entry("C3", "incineration", "heat", -2.0)
    found = taken_away(split_of(parts, counted_avoided=(credit,)))
    assert [(one.label, one.credit) for one in found] == [("C3", True)]


def test_taken_away_names_a_credit_of_no_stage_by_the_process_that_takes_it() -> None:
    parts = [process_part(None, "frame production", -2.5, 7.5)]
    credit = avoided_entry(None, "frame production", "steel", -2.5)
    found = taken_away(split_of(parts, counted_avoided=(credit,)))
    assert [(one.label, one.credit) for one in found] == [("frame production", True)]


def test_taken_away_leaves_a_credit_that_turned_above_zero_unnamed() -> None:
    parts = [process_part("C3", "incineration", 2.0, 5.0)]
    turned = avoided_entry("C3", "incineration", "heat", 2.0)
    assert taken_away(split_of(parts, counted_avoided=(turned,))) == []


def test_taken_away_takes_a_counted_credit_out_of_a_stage_and_process_below_zero() -> None:
    parts = [process_part("C3", "incineration", -5.0, 1.0)]
    credit = avoided_entry("C3", "incineration", "heat", -5.0)
    found = taken_away(split_of(parts, counted_avoided=(credit,)))
    assert [(one.label, one.score, one.credit) for one in found] == [("C3", -5.0, True)]


def test_taken_away_passes_over_a_credit_within_the_gross() -> None:
    parts = [staged_part("A", 100.0)]
    credit = avoided_entry("A", "assembly", "heat", -1e-10)
    assert taken_away(split_of(parts, counted_avoided=(credit,))) == []


def test_by_stage_holds_counted_avoided_products_among_their_process_inputs() -> None:
    system = staged({"widget": "assembly", "frame": "materials"})
    avoided = AvoidedPart(
        taken_by=ForegroundRef(code="widget"),
        taken_by_name="widget assembly",
        stage="assembly",
        exchange_id=uuid.uuid4(),
        type="product",
        ref=STEEL,
        name="steel, avoided",
        location="GLO",
        score=-0.5,
        counted=True,
    )
    base = fixture_parts(total=4.158, widget_stage="assembly", frame_stage="materials")
    parts = base.model_copy(
        update={
            "total": Score(value=3.658, unit=GWP_METHOD.unit, method_id=GWP_METHOD.id),
            "counted": Score(value=3.658, unit=GWP_METHOD.unit, method_id=GWP_METHOD.id),
            "avoided": [avoided],
        }
    )
    materials, assembly = by_stage(parts, stage_chain(system), cutoff=0.01)
    widget = assembly.processes[0]
    assert widget.score == pytest.approx(1.99)
    assert any(
        one.ref == STEEL and one.name == "steel, avoided" and one.score == pytest.approx(-0.5)
        for one in widget.inputs
    )
    assert widget.direct + sum(one.score for one in widget.inputs) == pytest.approx(widget.score)
    assert sum(part.score for part in (materials, assembly)) == pytest.approx(3.658)


def test_by_stage_names_a_linked_process_from_its_own_part() -> None:
    system = staged({"widget": "assembly", "frame": "materials"})
    linked = OwnPart(
        ref=LinkedProcessRef(
            product_system_id=uuid.uuid4(),
            at_hash="a" * 64,
            code="elsewhere",
        ),
        stage="materials",
        name="elsewhere process",
        location="SE",
        direct=0.0,
        inputs=[],
        score=1.0,
    )
    parts = own_parts([widget_part("assembly"), linked], 3.49)
    materials, assembly = by_stage(parts, stage_chain(system), cutoff=0.01)
    assert [process.name for process in materials.processes] == ["elsewhere process"]
    assert materials.processes[0].location == "SE"
    assert materials.processes[0].ref == linked.ref


def test_by_stage_gives_no_row_to_an_unstaged_pass_through() -> None:
    system = staged({"widget": "assembly", "frame": "materials"})
    converter = OwnPart(
        ref=ForegroundRef(code="convert"),
        stage=None,
        name="conversion",
        location="GLO",
        direct=0.0,
        inputs=[],
        score=0.0,
    )
    linked = OwnPart(
        ref=LinkedProcessRef(product_system_id=uuid.uuid4(), at_hash="b" * 64, code="widget"),
        stage="assembly",
        name="linked widget",
        location="GLO",
        direct=0.1,
        inputs=[],
        score=2.49,
    )
    split = by_stage(own_parts([converter, linked], 2.49), stage_chain(system), cutoff=0.01)
    assert [part.stage for part in split] == ["assembly"]
    assert [process.ref for process in split[0].processes] == [linked.ref]
    assert sum(part.score for part in split) == pytest.approx(2.49)


def test_by_stage_measures_every_share_of_the_counted_score_below_zero_total() -> None:
    system = staged({"widget": "assembly", "frame": "materials"})
    base = fixture_parts(widget_stage="assembly", frame_stage="materials")
    avoided = AvoidedPart(
        taken_by=ForegroundRef(code="widget"),
        taken_by_name="widget assembly",
        stage=None,
        exchange_id=uuid.uuid4(),
        type="product",
        ref=STEEL,
        name="steel, avoided",
        location="GLO",
        score=-1.158,
        counted=False,
    )
    parts = base.model_copy(
        update={
            "total": Score(value=-1.158, unit=GWP_METHOD.unit, method_id=GWP_METHOD.id),
            "counted": Score(value=4.158, unit=GWP_METHOD.unit, method_id=GWP_METHOD.id),
            "avoided": [avoided],
        }
    )
    split = by_stage(parts, stage_chain(system), cutoff=0.3)
    assert [part.stage for part in split] == ["materials", "assembly"]
    assert [part.score for part in split] == pytest.approx([1.668, 2.49])
    assert [part.fraction for part in split] == pytest.approx([1.668 / 4.158, 2.49 / 4.158])
    assert all(part.fraction is not None and part.fraction > 0 for part in split)
    assert sum(part.fraction for part in split if part.fraction is not None) == pytest.approx(1.0)
    assert sum(part.score for part in split) == pytest.approx(parts.counted.value)
    widget = split[1].processes[0]
    assert [one.kind for one in widget.inputs] == ["process", "remainder"]
    assert widget.inputs[1].score == pytest.approx(1.0)
    assert all(
        abs(one.score + 1.158) > 1e-9
        for part in split
        for process in part.processes
        for one in process.inputs
    )


def test_by_stage_gives_no_row_to_a_stage_holding_avoided_products_alone() -> None:
    system = staged({"widget": "D", "frame": "A1-A3"})
    alone = OwnPart(
        ref=ForegroundRef(code="widget"),
        stage="D",
        name="widget assembly",
        location="GLO",
        direct=0.0,
        inputs=[],
        score=0.0,
    )
    frame = OwnPart(
        ref=ForegroundRef(code="frame"),
        stage="A1-A3",
        name="frame production",
        location="GLO",
        direct=0.0,
        inputs=[InputPart(ref=STEEL, name="steel production", location="GLO", score=1.668)],
        score=1.668,
    )
    avoided = AvoidedPart(
        taken_by=ForegroundRef(code="widget"),
        taken_by_name="widget assembly",
        stage="D",
        exchange_id=uuid.uuid4(),
        type="product",
        ref=STEEL,
        name="steel, avoided",
        location="GLO",
        score=-2.826,
        counted=False,
    )
    parts = own_parts([alone, frame], 1.668).model_copy(
        update={
            "total": Score(value=-1.158, unit=GWP_METHOD.unit, method_id=GWP_METHOD.id),
            "avoided": [avoided],
        }
    )
    split = by_stage(parts, stage_chain(system), cutoff=0.01)
    assert [part.stage for part in split] == ["A1-A3"]
    assert [process.name for part in split for process in part.processes] == ["frame production"]


def test_by_stage_keeps_a_staged_process_at_zero_that_holds_no_avoided_product() -> None:
    system = staged({"widget": "D", "frame": "A1-A3"})
    zero = OwnPart(
        ref=ForegroundRef(code="widget"),
        stage="D",
        name="widget assembly",
        location="GLO",
        direct=0.0,
        inputs=[],
        score=0.0,
    )
    frame = OwnPart(
        ref=ForegroundRef(code="frame"),
        stage="A1-A3",
        name="frame production",
        location="GLO",
        direct=1.0,
        inputs=[],
        score=1.0,
    )
    split = by_stage(own_parts([zero, frame], 1.0), stage_chain(system), cutoff=0.01)
    assert [part.stage for part in split] == ["A1-A3", "D"]
    d_part = split[1]
    assert [process.name for process in d_part.processes] == ["widget assembly"]
    assert d_part.processes[0].score == 0.0
