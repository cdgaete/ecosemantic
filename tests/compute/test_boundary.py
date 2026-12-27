from __future__ import annotations

import uuid
from dataclasses import dataclass

from ecosemantic.compute.boundary import (
    Holding,
    avoided_label_of,
    count_alike,
    counted_of,
    decided,
    holding,
    missing_stages,
    nothing_counted,
    pinning_refusal,
    separate_of,
)
from ecosemantic.conformance.systems import DATABASE
from ecosemantic.model.canonical import content_hash
from ecosemantic.model.entities import Exchange, Process, ProductSystem
from ecosemantic.model.refs import BackgroundRef, ElementaryFlowRef, ForegroundRef, SystemRef
from ecosemantic.model.separate import Separate
from ecosemantic.ports.reports import ReportedSeparately

BACKGROUND = BackgroundRef(database=DATABASE.name, id="steel")
FLOW = ElementaryFlowRef(database=DATABASE.elementary_flows, id="co2")


def _exchange(
    process: str,
    name: str,
    type_: str,
    input_: object | None = None,
    *,
    avoided: bool = False,
) -> Exchange:
    return Exchange(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, f"{process}/{name}"),
        type=type_,
        name=name,
        amount=1.0,
        unit="kg",
        input=input_,
        avoided=avoided,
    )


def _process(
    code: str,
    stage: str | None,
    *,
    emits: bool = True,
    steel: bool = True,
    avoided: tuple[str, ...] = (),
) -> Process:
    exchanges = [_exchange(code, "production", "production")]
    if steel:
        exchanges.append(_exchange(code, "steel", "product", BACKGROUND))
    if emits:
        exchanges.append(_exchange(code, "co2", "elementary", FLOW))
    exchanges.extend(_exchange(code, name, "product", BACKGROUND, avoided=True) for name in avoided)
    return Process(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, code),
        code=code,
        name=code,
        unit="unit",
        location="GLO",
        reference_product=code,
        metadata={"life_cycle_stage": stage},
        exchanges=exchanges,
    )


def _system() -> ProductSystem:
    widget = _process("widget", "assembly")
    widget.exchanges.append(_exchange("widget", "frame", "product", ForegroundRef(code="frame")))
    frame = _process("frame", "materials")
    return ProductSystem(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "boundary"),
        name="boundary",
        database=DATABASE,
        processes=[widget, frame],
        reference_process="widget",
    )


def _with_avoided() -> ProductSystem:
    system = _system()
    widget = system.process("widget")
    widget.exchanges.extend(
        [
            _exchange("widget", "heat from natural gas", "product", BACKGROUND, avoided=True),
            _exchange(
                "widget", "electricity at medium voltage", "product", BACKGROUND, avoided=True
            ),
        ]
    )
    credit = _process("credit", "D", emits=False, steel=False, avoided=("heat from natural gas",))
    emitting = _process("emitting", "E", avoided=("power",))
    mixed = _process("mixed", "M", emits=False, avoided=("mixed credit",))
    own = _process("own", "O", emits=False, steel=False, avoided=("own credit",))
    own.exchanges.append(_exchange("own", "widget", "product", ForegroundRef(code="widget")))
    return system.model_copy(
        update={
            "processes": [
                widget,
                system.process("frame"),
                credit,
                emitting,
                mixed,
                own,
            ]
        }
    )


def _two_avoided() -> ProductSystem:
    system = _system()
    widget = system.process("widget")
    widget.exchanges.extend(
        [
            _exchange("widget", "heat from natural gas", "product", BACKGROUND, avoided=True),
            _exchange(
                "widget",
                "electricity at medium voltage",
                "product",
                BACKGROUND,
                avoided=True,
            ),
        ]
    )
    return system


def test_holding_names_each_avoided_product_once_and_finds_only_avoided_stages() -> None:
    found = holding(_with_avoided(), {})
    assert found.avoided == [
        "heat from natural gas",
        "electricity at medium voltage",
        "power",
        "mixed credit",
        "own credit",
    ]
    assert set(found.stages) == {"assembly", "materials", "D", "E", "M", "O"}
    assert set(found.only_avoided) == {"D", "O"}
    assert found.avoided_in == ["assembly", "D", "E", "M", "O"]
    assert found.unstaged is False


def test_holding_reads_avoided_products_of_linked_systems_too() -> None:
    linked = ProductSystem(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "linked"),
        name="linked",
        database=DATABASE,
        processes=[_process("part", "use", emits=False, steel=False, avoided=("linked heat",))],
        reference_process="part",
    )
    linked = linked.model_copy(update={"hash": content_hash(linked)})
    system = _system()
    widget = system.process("widget")
    widget.exchanges.append(
        Exchange(
            id=uuid.uuid5(uuid.NAMESPACE_DNS, "boundary/widget/linked"),
            type="product",
            name="linked",
            amount=1.0,
            unit="kg",
            input=SystemRef(product_system_id=linked.id, at_hash=linked.hash),
        )
    )
    system = system.model_copy(update={"processes": [widget, system.process("frame")]})
    found = holding(system, {linked.id: linked})
    assert "linked heat" in found.avoided


def test_holding_names_no_avoided_product_of_a_system_an_avoided_link_takes_alone() -> None:
    heat = ProductSystem(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "boundary-heat"),
        name="heat",
        database=DATABASE,
        processes=[_process("boiler", "A1-A3", steel=False)],
        reference_process="boiler",
    )
    conv_process = _process("conv", None, emits=False, steel=False)
    heat = heat.model_copy(update={"hash": content_hash(heat)})
    conv_process.exchanges.append(
        Exchange(
            id=uuid.uuid5(uuid.NAMESPACE_DNS, "boundary-conv/heat"),
            type="product",
            name="heat",
            amount=1.0,
            unit="kg",
            input=SystemRef(product_system_id=heat.id, at_hash=heat.hash),
            avoided=True,
        )
    )
    conv = ProductSystem(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "boundary-conv"),
        name="conv",
        database=DATABASE,
        processes=[conv_process],
        reference_process="conv",
    )
    conv = conv.model_copy(update={"hash": content_hash(conv)})
    host_process = _process("host", None, emits=False, steel=False)
    host_process.exchanges.append(
        Exchange(
            id=uuid.uuid5(uuid.NAMESPACE_DNS, "boundary-host/conv"),
            type="product",
            name="conv",
            amount=1.0,
            unit="kg",
            input=SystemRef(product_system_id=conv.id, at_hash=conv.hash),
        )
    )
    host = ProductSystem(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "boundary-host"),
        name="host",
        database=DATABASE,
        processes=[host_process],
        reference_process="host",
    )
    found = holding(host, {conv.id: conv, heat.id: heat})
    assert found.avoided == ["heat"]
    assert found.stages == []
    only_process = _process("d", "D", emits=False, steel=False)
    only_process.exchanges.append(
        Exchange(
            id=uuid.uuid5(uuid.NAMESPACE_DNS, "boundary-only/heat"),
            type="product",
            name="heat",
            amount=1.0,
            unit="kg",
            input=SystemRef(product_system_id=heat.id, at_hash=heat.hash),
            avoided=True,
        )
    )
    only = ProductSystem(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "boundary-only"),
        name="only",
        database=DATABASE,
        processes=[only_process],
        reference_process="d",
    )
    assert holding(only, {heat.id: heat}).only_avoided == ["D"]


def test_holding_names_no_avoided_product_of_a_process_that_shows_nowhere() -> None:
    nest = ProductSystem(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "boundary-nest"),
        name="nest",
        database=DATABASE,
        processes=[_process("part", "D", emits=True, steel=False, avoided=("inner heat",))],
        reference_process="part",
    )
    nest = nest.model_copy(update={"hash": content_hash(nest)})
    host_process = _process("host", "A", emits=False, steel=False)
    host_process.exchanges.append(
        Exchange(
            id=uuid.uuid5(uuid.NAMESPACE_DNS, "boundary-host/nest"),
            type="product",
            name="nest",
            amount=1.0,
            unit="kg",
            input=SystemRef(product_system_id=nest.id, at_hash=nest.hash),
            avoided=True,
        )
    )
    host = ProductSystem(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "boundary-host-avoiding-nest"),
        name="host",
        database=DATABASE,
        processes=[host_process],
        reference_process="host",
    )
    found = holding(host, {nest.id: nest})
    assert found.avoided == ["nest"]
    assert found.avoided_in == ["A"]


def test_separate_of_makes_the_choice_a_source_states() -> None:
    found = holding(_with_avoided(), {})
    assert separate_of(
        found, ReportedSeparately(avoided_products=True, stages=[], label="")
    ) == Separate(avoided_products=True, stages=())
    assert separate_of(
        found, ReportedSeparately(avoided_products=False, stages=["D"], label="")
    ) == Separate(avoided_products=False, stages=("D",))


def test_pinning_refuses_an_undecided_avoided_products_choice_naming_what_it_takes() -> None:
    found = holding(_two_avoided(), {})
    assert pinning_refusal(
        found, ReportedSeparately(avoided_products=None, stages=[], label=""), "boundary"
    ) == (
        "the model of boundary takes 2 avoided products, heat from natural gas and electricity at "
        "medium voltage. Counted, they lower the total. Say whether they are reported "
        'separately, as reported_separately={"avoided_products": true}, or counted, as false'
    )


def test_pinning_refuses_undecided_stages_in_the_new_field_words() -> None:
    found = holding(_system(), {})
    assert pinning_refusal(found, ReportedSeparately(), "boundary") == (
        "the model of boundary states the stages materials, assembly. Say which of them are "
        'reported separately, as reported_separately={"stages": ["<stage>"]}, or '
        'reported_separately={"stages": []} where every one counts.'
    )


def test_pinning_answers_both_undecided_choices_once() -> None:
    found = holding(_two_avoided(), {})
    refused = pinning_refusal(found, ReportedSeparately(), "boundary")
    assert refused is not None
    assert "takes 2 avoided products" in refused and "they lower the total" in refused
    assert "states the stages materials, assembly" in refused
    assert refused.count("the model of boundary") == 2


def test_pinning_refuses_a_stage_the_model_holds_not() -> None:
    found = holding(_system(), {})
    assert (
        pinning_refusal(
            found, ReportedSeparately(avoided_products=False, stages=["C4"], label=""), "boundary"
        )
        == "boundary holds no stage 'C4'; it holds materials, assembly"
    )


def test_pinning_refuses_a_label_that_names_a_counted_stage() -> None:
    found = holding(_system(), {})
    refused = pinning_refusal(
        found,
        ReportedSeparately(avoided_products=False, stages=[], label="assembly"),
        "boundary",
    )
    assert refused is not None and "counted stage" in refused and "'assembly'" in refused


def test_pinning_takes_a_label_naming_a_stage_holding_avoided_products_alone() -> None:
    found = holding(_with_avoided(), {})
    assert set(found.only_avoided) == {"D", "O"}
    assert (
        pinning_refusal(
            found, ReportedSeparately(avoided_products=True, stages=[], label="D"), "boundary"
        )
        is None
    )


def test_pinning_takes_avoided_products_true_over_a_model_that_holds_none() -> None:
    found = holding(_system(), {})
    assert (
        pinning_refusal(
            found, ReportedSeparately(avoided_products=True, stages=[], label=""), "boundary"
        )
        is None
    )


def test_pinning_refuses_when_a_stage_holding_avoided_products_alone_leaves_nothing_counted() -> (
    None
):
    found = holding(_with_avoided(), {})
    refused = pinning_refusal(
        found,
        ReportedSeparately(
            avoided_products=True,
            stages=["assembly", "materials", "E", "M"],
            label="",
        ),
        "boundary",
    )
    assert refused == "boundary reports every process's stage separately; nothing is counted"


@dataclass(frozen=True)
class _Side:
    stages_out: list[str]
    counted: list[str]
    counts_avoided: bool = False
    separates_avoided: bool = False


def test_count_alike_follows_the_rule_over_stages() -> None:
    every = _Side(stages_out=[], counted=["A1-A3", "D"])
    fewer = _Side(stages_out=["D"], counted=["A1-A3"])
    assert count_alike(every, fewer) is False
    g = _Side(stages_out=["D"], counted=["A1-A3", "C4"])
    h = _Side(stages_out=["C4"], counted=["A1-A3", "D"])
    assert count_alike(g, h) is False
    named = _Side(stages_out=["D"], counted=["A1-A3"])
    other = _Side(stages_out=["Beneficios"], counted=["A1-A3"])
    assert count_alike(named, other) is True


def test_count_alike_clashes_counting_avoided_products_with_separating_some() -> None:
    counted = _Side(stages_out=[], counted=["A1-A3"], counts_avoided=True)
    separated = _Side(stages_out=[], counted=["A1-A3"], separates_avoided=True)
    assert count_alike(counted, separated) is False
    both = _Side(stages_out=[], counted=["A1-A3"], counts_avoided=True, separates_avoided=True)
    assert count_alike(both, both) is True
    plain = _Side(stages_out=[], counted=["A1-A3"])
    assert count_alike(plain, counted) is True
    assert count_alike(plain, separated) is True
    some = _Side(stages_out=["C"], counted=["A"], counts_avoided=True, separates_avoided=True)
    other = _Side(stages_out=["D"], counted=["A"], counts_avoided=True, separates_avoided=True)
    assert count_alike(some, some) is True
    assert count_alike(some, other) is False


def test_avoided_label_is_none_when_counted_products_stand_with_their_stage() -> None:
    found = holding(_with_avoided(), {})
    assert (
        avoided_label_of(
            found, ReportedSeparately(avoided_products=False, stages=["assembly"]), "en"
        )
        is None
    )
    assert (
        avoided_label_of(found, ReportedSeparately(avoided_products=False, stages=["D"]), "en")
        == "D"
    )
    assert (
        avoided_label_of(found, ReportedSeparately(avoided_products=True, stages=[]), "en")
        == "Avoided products"
    )
    assert (
        avoided_label_of(
            found, ReportedSeparately(avoided_products=True, stages=[], label="L"), "en"
        )
        == "L"
    )


def test_stages_d_holding_avoided_alone_compares_with_avoided_products_true() -> None:
    system = _system()
    credit = _process("credit", "D", emits=False, steel=False, avoided=("credit",))
    alone = holding(
        system.model_copy(
            update={"processes": [system.process("widget"), system.process("frame"), credit]}
        ),
        {},
    )
    assert alone.only_avoided == ["D"]
    by_stage = counted_of(alone, ReportedSeparately(avoided_products=False, stages=["D"], label=""))
    by_avoided = counted_of(alone, ReportedSeparately(avoided_products=True, stages=[], label=""))
    assert by_stage.stages_out == [] and "D" not in by_stage.counted
    assert by_avoided.stages_out == [] and "D" not in by_avoided.counted
    assert count_alike(by_stage, by_avoided) is True


def test_decided_answers_each_question_the_model_asks() -> None:
    found = holding(_two_avoided(), {})
    assert decided(found, ReportedSeparately()) is False
    assert decided(found, ReportedSeparately(avoided_products=False)) is False
    assert decided(found, ReportedSeparately(stages=[])) is False
    assert decided(found, ReportedSeparately(avoided_products=False, stages=[])) is True
    empty = Holding(avoided=[], stages=[], only_avoided=[], avoided_in=[], unstaged=False)
    assert decided(empty, ReportedSeparately()) is True


def test_missing_stages_speaks_in_the_language_given() -> None:
    found = holding(_system(), {})
    choice = ReportedSeparately(avoided_products=False, stages=["C4"])
    assert missing_stages(found, choice, "boundary", "es") == (
        "boundary no tiene la etapa 'C4'; tiene materials, assembly"
    )
    assert (
        missing_stages(
            found, ReportedSeparately(avoided_products=False, stages=[]), "boundary", "en"
        )
        is None
    )


def test_nothing_counted_names_an_unstaged_process_as_answered() -> None:
    found = holding(_with_avoided(), {})
    choice = ReportedSeparately(avoided_products=True, stages=["assembly", "materials", "E", "M"])
    assert nothing_counted(found, choice, "boundary", "es") == (
        "boundary informa por separado la etapa de cada proceso; no se cuenta nada"
    )
    system = _system()
    frame = system.process("frame").model_copy(update={"metadata": {"life_cycle_stage": None}})
    unstaged = holding(
        system.model_copy(update={"processes": [system.process("widget"), frame]}), {}
    )
    assert (
        nothing_counted(
            unstaged,
            ReportedSeparately(avoided_products=False, stages=["assembly"]),
            "boundary",
            "en",
        )
        is None
    )


def test_separate_of_names_the_stages_in_the_model_s_order() -> None:
    found = holding(_system(), {})
    assert found.stages == ["materials", "assembly"]
    one = separate_of(
        found, ReportedSeparately(avoided_products=False, stages=["assembly", "materials"])
    )
    other = separate_of(
        found, ReportedSeparately(avoided_products=False, stages=["materials", "assembly"])
    )
    assert one == other == Separate(avoided_products=False, stages=("materials", "assembly"))


def test_stages_d_also_emitting_does_not_compare_with_avoided_products_true() -> None:
    system = _system()
    extra = _process("power", "D", emits=True, steel=False, avoided=("power",))
    mixed = system.model_copy(
        update={"processes": [system.process("widget"), system.process("frame"), extra]}
    )
    found = holding(mixed, {})
    assert "D" not in found.only_avoided
    by_stage = counted_of(found, ReportedSeparately(avoided_products=False, stages=["D"], label=""))
    by_avoided = counted_of(found, ReportedSeparately(avoided_products=True, stages=[], label=""))
    assert count_alike(by_stage, by_avoided) is False


def test_pinning_refuses_a_counted_stage_named_for_the_avoided_products_in_either_language() -> (
    None
):
    for stage, word in (("Avoided products", "en"), ("Productos evitados", "es")):
        system = ProductSystem(
            id=uuid.uuid5(uuid.NAMESPACE_DNS, "word-stage-" + word),
            name="word-stage-" + word,
            database=DATABASE,
            processes=[
                _process("maker", stage, avoided=("power",)),
            ],
            reference_process="maker",
        )
        found = holding(system, {})
        assert stage not in found.only_avoided
        choice = ReportedSeparately(avoided_products=True, stages=[], label="")
        assert pinning_refusal(found, choice, "word-stage-" + word) == (
            f"the counted stage {stage!r} has the name the avoided products are read by; "
            "give them a label of their own, or report that stage separately"
        )
        labelled = ReportedSeparately(avoided_products=True, stages=[], label="D")
        assert pinning_refusal(found, labelled, "word-stage-" + word) is None
        counted = ReportedSeparately(avoided_products=False, stages=[], label="")
        assert pinning_refusal(found, counted, "word-stage-" + word) is None


def test_a_stage_named_for_the_avoided_products_alone_is_taken_counted_beside_and_named() -> None:
    for stage, word in (("Avoided products", "en"), ("Productos evitados", "es")):
        system = ProductSystem(
            id=uuid.uuid5(uuid.NAMESPACE_DNS, "word-alone-" + word),
            name="word-alone-" + word,
            database=DATABASE,
            processes=[
                _process("normal", "A"),
                _process("maker", stage, emits=False, steel=False, avoided=("power",)),
            ],
            reference_process="normal",
        )
        found = holding(system, {})
        assert found.only_avoided == [stage]
        choices = (
            ReportedSeparately(avoided_products=False, stages=[], label=""),
            ReportedSeparately(avoided_products=True, stages=[], label=""),
            ReportedSeparately(avoided_products=False, stages=[stage], label=""),
        )
        for choice in choices:
            assert pinning_refusal(found, choice, "word-alone-" + word) is None


def test_a_stage_taking_an_unmarked_linked_system_is_not_only_avoided() -> None:
    process = _process("credit", "D", emits=False, steel=False, avoided=("power",))
    process.exchanges.append(
        _exchange(
            "credit",
            "part",
            "product",
            SystemRef(product_system_id=uuid.uuid4(), at_hash="a" * 64),
        )
    )
    system = ProductSystem(
        id=uuid.uuid5(uuid.NAMESPACE_DNS, "linked-only-stage"),
        name="linked-only-stage",
        database=DATABASE,
        processes=[process],
        reference_process="credit",
    )
    assert holding(system, {}).only_avoided == []
