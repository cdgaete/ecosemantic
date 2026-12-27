"""An outline made of a report and a report filled from an outline."""

from __future__ import annotations

import uuid

import pytest
from pydantic import ValidationError

from ecosemantic.compute.outline import (
    Filling,
    PlacedEntry,
    WaitingEntry,
    _body_in_slots,
    _entry_of,
    _Slots,
    base_of,
    checked_outline,
    filling_of,
    named_methods,
    outline_of,
    standing_fault,
    with_outline,
)
from ecosemantic.compute.report_edits import (
    with_block,
    with_block_moved,
    with_group,
    with_group_changed,
    without_block,
    without_group,
)
from ecosemantic.errors import Invalid
from ecosemantic.ports.reports import (
    AttributionBlock,
    CaseBand,
    ComparisonBlock,
    ContributionBlock,
    GateBlock,
    KeyResultBlock,
    ModelGraphBlock,
    NamedGroup,
    NarrativeBlock,
    ParameterTableBlock,
    ProductImageBlock,
    ReportDocument,
    ResultFact,
    RollupBlock,
    SensitivityBlock,
    SourceRef,
    SourceTableBlock,
    StageMatrixBlock,
)
from ecosemantic.ports.templates import (
    MonteCarloEntry,
    Outline,
    StageInputsEntry,
    TemplateGroup,
)

SMALL = Outline(
    methods=["IPCC 2021: fossil", "IPCC 2021: biogenic"],
    groups=[
        TemplateGroup(
            id="opening",
            title="Opening",
            place="opening",
            entries=[
                NarrativeBlock(id="summary", title="Summary", prompt="Write the summary."),
            ],
        ),
        TemplateGroup(
            id="results",
            title="Results",
            description="Scores by source",
            entries=[
                ComparisonBlock(
                    id="compare",
                    title="Comparison",
                    aliases=["@base", "@cases"],
                    method_ids=["@method1"],
                ),
                MonteCarloEntry(id="spread", title="Spread", alias="@base"),
                RollupBlock(
                    id="rollup",
                    title="Rollup",
                    aliases=["@base"],
                    method_id="@method1",
                    by="direct_vs_upstream",
                ),
            ],
        ),
        TemplateGroup(
            id="notes",
            title="Notes",
            entries=[
                NarrativeBlock(id="note", title="Note", body="Total {{score:@base:@method1}}."),
            ],
        ),
    ],
)


def source_ref(alias: str, role: str | None = None, variant: str | None = None) -> SourceRef:
    """A source pinning its own system under this alias."""
    return SourceRef(
        alias=alias,
        product_system_id=uuid.uuid5(uuid.NAMESPACE_URL, alias),
        content_hash=alias.ljust(64, "a"),
        role=role,
        variant=variant,
    )


def report_with(sources: list[SourceRef], groups: list[NamedGroup] | None = None) -> ReportDocument:
    """A report holding these sources and groups."""
    return ReportDocument(
        id=uuid.uuid5(uuid.NAMESPACE_URL, "report"),
        title="Study",
        sources=sources,
        groups=[] if groups is None else groups,
    )


def section_outline(*entries: object, methods: tuple[str, ...] = ("IPCC 2021: fossil",)) -> Outline:
    """One section of these entries under these method words."""
    return Outline(
        methods=list(methods),
        groups=[TemplateGroup(id="part", title="Part", entries=list(entries))],
    )


def test_base_of_answers_the_reference_the_only_source_or_refuses() -> None:
    assert base_of(report_with([])) is None
    assert base_of(report_with([source_ref("w", "baseline")])) == "w"
    assert base_of(report_with([source_ref("w"), source_ref("f", "reference")])) == "f"
    with pytest.raises(Invalid) as both:
        base_of(report_with([source_ref("a", "reference"), source_ref("b", "reference")]))
    assert str(both.value) == (
        "the sources a and b both have the role reference; one source is the base"
    )
    with pytest.raises(Invalid) as none:
        base_of(report_with([source_ref("a", "baseline"), source_ref("b", "supplier")]))
    assert str(none.value) == (
        "none of the sources a, b has the role reference; give it to the one the others are "
        "measured against"
    )


def test_filling_of_names_the_base_cases_methods_and_run() -> None:
    document = report_with([source_ref("w"), source_ref("c", "reference"), source_ref("d")])
    run = uuid.UUID(int=7)
    filling = filling_of(document, ["m1", "m2"], {"c": run})
    assert filling == Filling(base="c", cases=["w", "d"], methods=["m1", "m2"], runs={"c": run})
    with pytest.raises(ValidationError):
        filling.base = "w"


def test_each_lack_waits_with_its_words_and_its_fields_order() -> None:
    one = report_with([source_ref("w")])
    none = report_with([])
    base_outline = section_outline(KeyResultBlock(id="b", alias="@base", method_id="@method1"))
    base_result = with_outline(
        none, base_outline, Filling(base=None, cases=[], methods=["m1"], runs={})
    )
    assert base_result.placed == []
    assert base_result.waiting == [
        WaitingEntry(group_id="part", block_id="b", title="", waits_for=["a source"])
    ]
    case_outline = section_outline(KeyResultBlock(id="b", alias="@case", method_id="@method1"))
    case_result = with_outline(
        one, case_outline, Filling(base="w", cases=[], methods=["m1"], runs={})
    )
    assert case_result.waiting == [
        WaitingEntry(
            group_id="part",
            block_id="b",
            title="",
            waits_for=["one source beside the base"],
        )
    ]
    two = report_with([source_ref("w"), source_ref("c1"), source_ref("c2")])
    case_two = with_outline(
        two, case_outline, Filling(base="w", cases=["c1", "c2"], methods=["m1"], runs={})
    )
    assert case_two.waiting == [
        WaitingEntry(
            group_id="part",
            block_id="b",
            title="",
            waits_for=["one source beside the base"],
        )
    ]
    cases_outline = section_outline(
        ComparisonBlock(id="c", aliases=["@base", "@cases"], method_ids=["@method1"])
    )
    cases_result = with_outline(
        one, cases_outline, Filling(base="w", cases=[], methods=["m1"], runs={})
    )
    assert cases_result.waiting == [
        WaitingEntry(
            group_id="part",
            block_id="c",
            title="",
            waits_for=["a source beside the base"],
        )
    ]
    method_outline = section_outline(
        KeyResultBlock(id="k", alias="@base", method_id="@method3"),
        methods=("IPCC 2021: fossil", "IPCC 2021: biogenic", "IPCC 2021: total"),
    )
    method_result = with_outline(
        one, method_outline, Filling(base="w", cases=[], methods=["m1", "m2"], runs={})
    )
    assert method_result.waiting == [
        WaitingEntry(
            group_id="part",
            block_id="k",
            title="",
            waits_for=["method 3: IPCC 2021: total"],
        )
    ]
    methods_outline = section_outline(
        ComparisonBlock(id="c", aliases=["@base"], method_ids=["@methods"])
    )
    methods_result = with_outline(
        one, methods_outline, Filling(base="w", cases=[], methods=[], runs={})
    )
    assert methods_result.waiting == [
        WaitingEntry(group_id="part", block_id="c", title="", waits_for=["a method"])
    ]
    run_outline = section_outline(MonteCarloEntry(id="m", title="Spread", alias="@base"))
    run_result = with_outline(
        one, run_outline, Filling(base="w", cases=[], methods=["m1"], runs={})
    )
    assert run_result.waiting == [
        WaitingEntry(
            group_id="part",
            block_id="m",
            title="Spread",
            waits_for=["a finished Monte Carlo run"],
        )
    ]
    stage_outline = section_outline(
        StageInputsEntry(id="s", title="Inputs", alias="@base", method_id="@method1")
    )
    stage_result = with_outline(
        one,
        stage_outline,
        Filling(base="w", cases=[], methods=["m1"], runs={"w": uuid.UUID(int=1)}),
    )
    assert stage_result.waiting == [
        WaitingEntry(
            group_id="part",
            block_id="s",
            title="Inputs",
            waits_for=["the stage it lists"],
        )
    ]
    both_outline = section_outline(
        ModelGraphBlock(id="g", alias="@base", method_id="@method2"),
        methods=("IPCC 2021: fossil", "IPCC 2021: biogenic"),
    )
    both_result = with_outline(
        none, both_outline, Filling(base=None, cases=[], methods=["m1"], runs={})
    )
    assert both_result.waiting == [
        WaitingEntry(
            group_id="part",
            block_id="g",
            title="",
            waits_for=["a source", "method 2: IPCC 2021: biogenic"],
        )
    ]


def test_a_body_writes_its_slots_and_keeps_its_digits() -> None:
    body = "{{change(score:@case:@method1,score:@base:@method1)|2}} and {{meta:@base:norma}}"
    outline = section_outline(NarrativeBlock(id="note", title="Note", body=body))
    one_case = report_with([source_ref("w"), source_ref("c")])
    filled = with_outline(
        one_case, outline, Filling(base="w", cases=["c"], methods=["m1"], runs={})
    )
    assert filled.waiting == []
    assert filled.placed == [PlacedEntry(group_id="part", block_id="note")]
    note = filled.document.groups[0].blocks[0]
    assert isinstance(note, NarrativeBlock)
    assert note.body == "{{change(score:c:m1,score:w:m1)|2}} and {{meta:w:norma}}"
    two_cases = report_with([source_ref("w"), source_ref("c1"), source_ref("c2")])
    waited = with_outline(
        two_cases, outline, Filling(base="w", cases=["c1", "c2"], methods=["m1"], runs={})
    )
    assert waited.placed == []
    assert waited.waiting == [
        WaitingEntry(
            group_id="part",
            block_id="note",
            title="Note",
            waits_for=["one source beside the base"],
        )
    ]
    twice = section_outline(
        NarrativeBlock(
            id="note",
            title="Note",
            body="{{score:@case:@method1}} and {{score:@case:@method1}}",
        )
    )
    deduplicated = with_outline(
        two_cases, twice, Filling(base="w", cases=["c1", "c2"], methods=["m1"], runs={})
    )
    assert deduplicated.waiting == [
        WaitingEntry(
            group_id="part",
            block_id="note",
            title="Note",
            waits_for=["one source beside the base"],
        )
    ]


def test_a_body_naming_every_case_or_every_method_is_refused() -> None:
    document = report_with([source_ref("w"), source_ref("c")])
    filling = Filling(base="w", cases=["c"], methods=["m1"], runs={})
    with pytest.raises(Invalid):
        outline = section_outline(NarrativeBlock(id="note", body="{{meta:@cases:key}}"))
        with_outline(document, outline, filling)
    with pytest.raises(Invalid):
        outline = section_outline(NarrativeBlock(id="note", body="{{meta:@methods:key}}"))
        with_outline(document, outline, filling)


def test_filling_twice_answers_an_equal_document_and_nothing_placed() -> None:
    document = report_with([source_ref("w")])
    filling = filling_of(document, ["m1"], {})
    first = with_outline(document, SMALL, filling)
    second = with_outline(first.document, SMALL, filling)
    assert first.placed != []
    assert first.waiting != []
    assert [(entry.group_id, entry.block_id) for entry in first.placed] == [
        ("opening", "summary"),
        ("results", "rollup"),
        ("notes", "note"),
    ]
    assert [(entry.group_id, entry.block_id) for entry in first.waiting] == [
        ("results", "compare"),
        ("results", "spread"),
    ]
    assert first.document.group("opening").title == "Opening"
    assert first.document.group("opening").place == "opening"
    assert second.document == first.document
    assert second.placed == []
    assert second.waiting == first.waiting


def test_a_comparison_writes_its_case_and_method_slots_out() -> None:
    document = report_with([source_ref("w", "reference"), source_ref("c1"), source_ref("c2")])
    outline = section_outline(
        ComparisonBlock(id="c", aliases=["@base", "@cases"], method_ids=["@methods"]),
        methods=("IPCC 2021: fossil", "IPCC 2021: biogenic"),
    )
    filled = with_outline(document, outline, filling_of(document, ["m1", "m2"], {}))
    assert filled.waiting == []
    block = filled.document.group("part").blocks[0]
    assert isinstance(block, ComparisonBlock)
    assert block.aliases == ["w", "c1", "c2"]
    assert block.method_ids == ["m1", "m2"]


def test_filling_again_keeps_every_edit_and_returns_the_deleted_block_after_its_neighbour() -> None:
    document = report_with([source_ref("w", "reference"), source_ref("c")])
    filling = filling_of(document, ["m1"], {"w": uuid.UUID(int=3)})
    filled = with_outline(document, SMALL, filling)
    assert [group.block_ids() for group in filled.document.groups] == [
        ["summary"],
        ["compare", "spread", "rollup"],
        ["note"],
    ]
    assert filled.document.block("compare")[1].aliases == ["w", "c"]
    assert filled.document.block("compare")[1].method_ids == ["m1"]
    assert filled.document.block("rollup")[1].aliases == ["w"]
    assert filled.document.block("rollup")[1].method_id == "m1"
    assert filled.document.block("spread")[1].alias == "w"
    assert filled.document.block("note")[1].body == "Total {{score:w:m1}}."
    edited = with_group_changed(
        filled.document,
        "results",
        title="Findings",
        description=None,
        position=None,
        place=None,
    )
    edited = with_block_moved(edited, "summary", "notes", None)
    edited = without_block(edited, "rollup")
    edited = with_block(edited, "results", SourceTableBlock(id="own", title="Own"), 1)
    again = with_outline(edited, SMALL, filling)
    assert again.placed == [PlacedEntry(group_id="results", block_id="rollup")]
    assert again.waiting == []
    assert [group.block_ids() for group in again.document.groups] == [
        [],
        ["compare", "own", "spread", "rollup"],
        ["note", "summary"],
    ]
    assert again.document.group("results").title == "Findings"
    assert again.document.group("results").description == "Scores by source"
    assert again.document.group("notes").title == "Notes"


def test_a_run_given_the_second_time_places_its_block_between_its_neighbours() -> None:
    document = report_with([source_ref("w", "reference"), source_ref("c")])
    waited = with_outline(document, SMALL, filling_of(document, ["m1"], {}))
    assert waited.document.group("results").block_ids() == ["compare", "rollup"]
    run = uuid.UUID(int=5)
    given = with_outline(waited.document, SMALL, filling_of(document, ["m1"], {"w": run}))
    assert given.placed == [PlacedEntry(group_id="results", block_id="spread")]
    assert given.waiting == []
    assert given.document.group("results").block_ids() == ["compare", "spread", "rollup"]
    spread = given.document.block("spread")[1]
    assert isinstance(spread, SensitivityBlock)
    assert spread.run_id == run
    assert spread.mode == "monte_carlo"


def test_a_source_added_places_the_comparison_alone() -> None:
    one = report_with([source_ref("w", "reference")])
    run = uuid.UUID(int=5)
    first = with_outline(one, SMALL, filling_of(one, ["m1"], {"w": run}))
    assert first.document.group("results").block_ids() == ["spread", "rollup"]
    two = first.document.model_copy(update={"sources": [*first.document.sources, source_ref("c")]})
    second = with_outline(two, SMALL, filling_of(two, ["m1"], {"w": run}))
    assert second.placed == [PlacedEntry(group_id="results", block_id="compare")]
    assert second.waiting == []
    assert second.document.group("results").block_ids() == ["compare", "spread", "rollup"]


def test_a_run_is_taken_from_the_source_the_entry_names() -> None:
    document = report_with([source_ref("w", "reference"), source_ref("c")])
    outline = section_outline(MonteCarloEntry(id="m", title="Spread", alias="@case"))
    base_run = uuid.UUID(int=7)
    case_run = uuid.UUID(int=8)
    waited = with_outline(
        document,
        outline,
        Filling(base="w", cases=["c"], methods=[], runs={"w": base_run}),
    )
    assert waited.placed == []
    assert waited.waiting == [
        WaitingEntry(
            group_id="part",
            block_id="m",
            title="Spread",
            waits_for=["a finished Monte Carlo run"],
        )
    ]
    given = with_outline(
        document,
        outline,
        Filling(base="w", cases=["c"], methods=[], runs={"w": base_run, "c": case_run}),
    )
    assert given.waiting == []
    block = given.document.block("m")[1]
    assert isinstance(block, SensitivityBlock)
    assert (block.alias, block.run_id) == ("c", case_run)


def test_a_group_all_of_whose_entries_wait_is_not_made_and_one_that_stands_takes_them() -> None:
    document = report_with([source_ref("w")])
    outline = section_outline(MonteCarloEntry(id="m", title="Spread", alias="@base"))
    waited = with_outline(document, outline, Filling(base="w", cases=[], methods=[], runs={}))
    assert waited.document.groups == []
    assert waited.waiting == [
        WaitingEntry(
            group_id="part",
            block_id="m",
            title="Spread",
            waits_for=["a finished Monte Carlo run"],
        )
    ]
    with_group_ = with_group(document, NamedGroup(id="part", title="Mine", blocks=[]), None)
    given = with_outline(
        with_group_, outline, Filling(base="w", cases=[], methods=[], runs={"w": uuid.UUID(int=2)})
    )
    assert given.placed == [PlacedEntry(group_id="part", block_id="m")]
    assert len(given.document.groups) == 1
    assert given.document.group("part").title == "Mine"
    assert given.document.group("part").block_ids() == ["m"]


def test_the_outline_opening_beside_another_report_opening_is_refused() -> None:
    document = report_with(
        [source_ref("w")],
        groups=[NamedGroup(id="cover", title="Cover", place="opening", blocks=[])],
    )
    outlined = Outline(
        methods=["IPCC 2021: fossil"],
        groups=[
            TemplateGroup(
                id="opening",
                title="Opening",
                place="opening",
                entries=[NarrativeBlock(id="summary", prompt="Write the summary.")],
            ),
            TemplateGroup(id="part", title="Part", entries=[SourceTableBlock(id="own")]),
        ],
    )
    with pytest.raises(Invalid) as refused:
        with_outline(document, outlined, Filling(base="w", cases=[], methods=[], runs={}))
    assert str(refused.value) == (
        "the report opens with cover, and the template with opening; a report has one opening"
    )


def test_a_new_group_lands_after_the_report_opening_where_no_outline_group_before_stands() -> None:
    document = report_with(
        [source_ref("w")],
        groups=[NamedGroup(id="cover", title="Cover", place="opening", blocks=[])],
    )
    outline = Outline(
        groups=[TemplateGroup(id="part", title="Part", entries=[SourceTableBlock(id="own")])]
    )
    filled = with_outline(document, outline, Filling(base="w", cases=[], methods=[], runs={}))
    assert [group.id for group in filled.document.groups] == ["cover", "part"]


def slots_for() -> _Slots:
    """Slots over the copper base, two other sources and two methods."""
    return _Slots(base="copper", methods=["m_a", "m_b", "m_c"])


def test_slots_name_the_base_a_case_lists_of_aliases_and_methods() -> None:
    slots = slots_for()
    assert slots.alias("copper") == "@base"
    assert slots.alias("brass") == "@case"
    assert slots.aliases(["copper"]) == ["@base"]
    assert slots.aliases(["copper", "brass", "zinc"]) == ["@base", "@cases"]
    assert slots.aliases(["brass", "zinc"]) == ["@cases"]
    assert slots.method("m_b") == "@method2"


def test_a_comparison_becomes_an_entry_with_slot_aliases_base_and_no_bands() -> None:
    block = ComparisonBlock(
        id="cmp",
        title="Scores",
        aliases=["copper", "brass"],
        method_ids=["m_a", "m_b"],
        base="copper",
        bands=[CaseBand(title="Metals", aliases=["brass"])],
        order="ranked",
    )
    assert _entry_of(block, slots_for(), "en") == ComparisonBlock(
        id="cmp",
        title="Scores",
        aliases=["@base", "@cases"],
        method_ids=["@method1", "@method2"],
        base="@base",
        bands=[],
        order="ranked",
    )


def test_a_comparison_with_no_base_keeps_none() -> None:
    block = ComparisonBlock(
        id="cmp",
        title="Scores",
        aliases=["copper", "brass"],
        method_ids=["m_a", "m_b"],
        base=None,
    )
    assert _entry_of(block, slots_for(), "en") == ComparisonBlock(
        id="cmp",
        title="Scores",
        aliases=["@base", "@cases"],
        method_ids=["@method1", "@method2"],
        base=None,
    )


def test_a_comparison_against_a_non_base_source_is_refused() -> None:
    block = ComparisonBlock(
        id="m",
        title="Scores",
        aliases=["x", "y"],
        method_ids=["m_a"],
        base="x",
    )
    with pytest.raises(Invalid) as refused:
        _entry_of(block, slots_for(), "en")
    assert str(refused.value) == "block m compares against x, which is not the base of the report"


def test_a_rollup_becomes_an_entry_with_slot_aliases_and_method() -> None:
    block = RollupBlock(
        id="roll",
        title="Parts",
        aliases=["copper", "brass"],
        method_id="m_b",
        by="stage",
        order="ranked",
    )
    assert _entry_of(block, slots_for(), "en") == RollupBlock(
        id="roll",
        title="Parts",
        aliases=["@base", "@cases"],
        method_id="@method2",
        by="stage",
        order="ranked",
    )


def test_a_headline_becomes_an_entry_with_slot_alias_method_and_metadata_keys() -> None:
    block = KeyResultBlock(
        id="head",
        title="Head",
        alias="brass",
        method_id="m_a",
        per="unit",
        facts=[ResultFact(label="Mass", key="mass")],
    )
    assert _entry_of(block, slots_for(), "en") == KeyResultBlock(
        id="head",
        title="Head",
        alias="@case",
        method_id="@method1",
        per="unit",
        facts=[ResultFact(label="Mass", key="mass")],
    )


def test_a_model_graph_becomes_an_entry_with_its_alias_and_method() -> None:
    block = ModelGraphBlock(id="graph", title="Graph", alias="copper", method_id="m_b")
    assert _entry_of(block, slots_for(), "en") == ModelGraphBlock(
        id="graph", title="Graph", alias="@base", method_id="@method2"
    )


def test_a_contribution_becomes_an_entry_and_one_with_a_stage_becomes_stage_inputs() -> None:
    block = ContributionBlock(
        id="parts",
        title="Parts",
        alias="brass",
        method_id="m_a",
        by="stage",
        order="ranked",
    )
    assert _entry_of(block, slots_for(), "en") == ContributionBlock(
        id="parts",
        title="Parts",
        alias="@case",
        method_id="@method1",
        by="stage",
        order="ranked",
    )
    staged = ContributionBlock(
        id="inputs",
        title="Inputs",
        alias="copper",
        method_id="m_b",
        by="process",
        stage="smelting",
        top_n=5,
        cutoff=0.02,
    )
    assert _entry_of(staged, slots_for(), "en") == StageInputsEntry(
        id="inputs",
        title="Inputs",
        alias="@base",
        method_id="@method2",
        top_n=5,
        cutoff=0.02,
    )


def test_a_difference_writes_each_side_as_its_own_slot() -> None:
    slots = _Slots(base="base", methods=["m_a"])
    forward = AttributionBlock(
        id="why",
        title="Why",
        base_alias="base",
        other_alias="x",
        method_id="m_a",
    )
    assert _entry_of(forward, slots, "en") == AttributionBlock(
        id="why",
        title="Why",
        base_alias="@base",
        other_alias="@case",
        method_id="@method1",
    )
    backward = forward.model_copy(update={"base_alias": "x", "other_alias": "base"})
    assert _entry_of(backward, slots, "en") == AttributionBlock(
        id="why",
        title="Why",
        base_alias="@case",
        other_alias="@base",
        method_id="@method1",
    )


def test_a_difference_between_two_non_base_sources_is_refused() -> None:
    slots = _Slots(base="base", methods=["m_a"])
    block = AttributionBlock(
        id="xy",
        title="Diff",
        base_alias="x",
        other_alias="y",
        method_id="m_a",
    )
    with pytest.raises(Invalid) as refused:
        _entry_of(block, slots, "en")
    assert str(refused.value) == (
        "block xy compares x and y, and neither is the base; "
        "a template compares the base with one other source"
    )


def test_a_sensitivity_of_a_run_becomes_a_monte_carlo_entry_and_another_keeps_its_mode() -> None:
    block = SensitivityBlock(
        id="spread",
        title="Spread",
        alias="brass",
        mode="monte_carlo",
        run_id=uuid.UUID(int=9),
        draw="distribution",
    )
    assert _entry_of(block, slots_for(), "en") == MonteCarloEntry(
        id="spread", title="Spread", alias="@case", draw="distribution"
    )
    tornado = SensitivityBlock(id="tornado", title="Tornado", alias="copper", mode="tornado")
    assert _entry_of(tornado, slots_for(), "en") == SensitivityBlock(
        id="tornado", title="Tornado", alias="@base", mode="tornado"
    )


def test_a_matrix_and_a_parameter_table_become_entries_without_stages_names_or_labels() -> None:
    matrix = StageMatrixBlock(
        id="matrix",
        title="Matrix",
        alias="brass",
        method_ids=["m_a", "m_c"],
        stages=["smelting"],
        labels={"m_a": "Warm"},
        total=False,
    )
    assert _entry_of(matrix, slots_for(), "en") == StageMatrixBlock(
        id="matrix",
        title="Matrix",
        alias="@case",
        method_ids=["@method1", "@method3"],
        stages=None,
        labels={},
        total=False,
    )
    table = ParameterTableBlock(
        id="params",
        title="Params",
        alias="copper",
        names=["mass"],
        only="uncertain",
        labels={"mass": "Mass"},
    )
    assert _entry_of(table, slots_for(), "en") == ParameterTableBlock(
        id="params",
        title="Params",
        alias="@base",
        names=None,
        only="uncertain",
        labels={},
    )


def test_an_image_becomes_an_entry_with_the_product_words_and_no_credit() -> None:
    block = ProductImageBlock(id="photo", title="The plant", alt="A photo", credit="Photo: X")
    assert _entry_of(block, slots_for(), "en") == ProductImageBlock(
        id="photo", title="The plant", alt="Image of the product", credit=""
    )
    assert _entry_of(block, slots_for(), "es").alt == "Imagen del producto"


def test_a_gate_and_a_source_table_become_entries_as_they_are() -> None:
    gate = GateBlock(
        id="gate",
        title="Gate",
        checks=["hash_currency"],
        required_metadata={"reference": ["norma"]},
    )
    assert _entry_of(gate, slots_for(), "en") == GateBlock(
        id="gate",
        title="Gate",
        checks=["hash_currency"],
        required_metadata={"reference": ["norma"]},
    )
    table = SourceTableBlock(id="sources", title="Sources")
    assert _entry_of(table, slots_for(), "en") == SourceTableBlock(id="sources", title="Sources")


def test_a_citing_title_is_emptied_and_a_plain_title_is_kept() -> None:
    cited = RollupBlock(
        id="roll",
        title="Total {{total:parts}}",
        aliases=["copper"],
        method_id="m_a",
        by="stage",
    )
    assert _entry_of(cited, slots_for(), "en").title == ""
    plain = RollupBlock(id="plain", title="Plain", aliases=["copper"], method_id="m_a", by="stage")
    assert _entry_of(plain, slots_for(), "en").title == "Plain"


def test_every_field_a_block_keeps_stands_in_its_entry() -> None:
    slots = slots_for()
    comparison = _entry_of(
        ComparisonBlock(
            id="cmp",
            title="Scores",
            show_as="both",
            width="half",
            digits=5,
            aliases=["copper", "brass"],
            method_ids=["m_a", "m_b"],
            base="copper",
            order="ranked",
        ),
        slots,
        "en",
    )
    assert (comparison.show_as, comparison.width, comparison.digits, comparison.order) == (
        "both",
        "half",
        5,
        "ranked",
    )
    rollup = _entry_of(
        RollupBlock(
            id="roll",
            title="Parts",
            show_as="both",
            width="half",
            digits=5,
            aliases=["copper"],
            method_id="m_a",
            by="stage",
            order="ranked",
        ),
        slots,
        "en",
    )
    assert (rollup.show_as, rollup.width, rollup.digits, rollup.by, rollup.order) == (
        "both",
        "half",
        5,
        "stage",
        "ranked",
    )
    headline = _entry_of(
        KeyResultBlock(
            id="head",
            title="Head",
            width="half",
            alias="copper",
            method_id="m_a",
            digits=5,
            per="unit",
            facts=[ResultFact(label="Mass", key="mass")],
        ),
        slots,
        "en",
    )
    assert (headline.width, headline.digits, headline.per, headline.facts) == (
        "half",
        5,
        "unit",
        [ResultFact(label="Mass", key="mass")],
    )
    graph = _entry_of(
        ModelGraphBlock(id="graph", title="Graph", width="half", alias="copper", method_id="m_a"),
        slots,
        "en",
    )
    assert graph.width == "half"
    contribution = _entry_of(
        ContributionBlock(
            id="parts",
            title="Parts",
            show_as="both",
            width="half",
            digits=5,
            alias="copper",
            method_id="m_a",
            by="stage",
            order="ranked",
            top_n=7,
            cutoff=0.03,
            max_level=3,
            max_nodes=9,
        ),
        slots,
        "en",
    )
    assert (
        contribution.show_as,
        contribution.width,
        contribution.digits,
        contribution.by,
        contribution.order,
        contribution.top_n,
        contribution.cutoff,
        contribution.max_level,
        contribution.max_nodes,
    ) == ("both", "half", 5, "stage", "ranked", 7, 0.03, 3, 9)
    staged = _entry_of(
        ContributionBlock(
            id="inputs",
            title="Inputs",
            show_as="both",
            width="half",
            digits=5,
            alias="copper",
            method_id="m_a",
            by="process",
            stage="smelting",
            top_n=7,
            cutoff=0.03,
        ),
        slots,
        "en",
    )
    assert isinstance(staged, StageInputsEntry)
    assert (
        staged.id,
        staged.width,
        staged.show_as,
        staged.digits,
        staged.top_n,
        staged.cutoff,
    ) == (
        "inputs",
        "half",
        "both",
        5,
        7,
        0.03,
    )
    attribution = _entry_of(
        AttributionBlock(
            id="why",
            title="Why",
            show_as="both",
            width="half",
            digits=5,
            base_alias="brass",
            other_alias="copper",
            method_id="m_a",
            by="stage",
        ),
        slots,
        "en",
    )
    assert (attribution.show_as, attribution.width, attribution.digits, attribution.by) == (
        "both",
        "half",
        5,
        "stage",
    )
    spread = _entry_of(
        SensitivityBlock(
            id="spread",
            title="Spread",
            show_as="both",
            width="half",
            digits=5,
            alias="copper",
            mode="monte_carlo",
            run_id=uuid.UUID(int=9),
            draw="distribution",
        ),
        slots,
        "en",
    )
    assert isinstance(spread, MonteCarloEntry)
    assert (spread.width, spread.show_as, spread.digits, spread.draw) == (
        "half",
        "both",
        5,
        "distribution",
    )
    tornado = _entry_of(
        SensitivityBlock(
            id="tornado",
            title="Tornado",
            show_as="both",
            width="half",
            digits=5,
            alias="copper",
            mode="tornado",
        ),
        slots,
        "en",
    )
    assert (tornado.show_as, tornado.width, tornado.digits, tornado.mode, tornado.draw) == (
        "both",
        "half",
        5,
        "tornado",
        "interval",
    )
    matrix = _entry_of(
        StageMatrixBlock(
            id="matrix",
            title="Matrix",
            digits=5,
            alias="copper",
            method_ids=["m_a"],
            total=False,
        ),
        slots,
        "en",
    )
    assert (matrix.digits, matrix.total) == (5, False)
    table = _entry_of(
        ParameterTableBlock(
            id="params",
            title="Params",
            digits=5,
            alias="copper",
            only="changed",
        ),
        slots,
        "en",
    )
    assert (table.digits, table.only) == (5, "changed")
    image = _entry_of(
        ProductImageBlock(id="photo", title="Photo", width="half", alt="Old", credit="Old"),
        slots,
        "en",
    )
    assert (image.title, image.width) == ("Photo", "half")
    gate = _entry_of(
        GateBlock(
            id="gate",
            title="Gate",
            width="half",
            checks=["hash_currency"],
            required_metadata={"reference": ["norma"]},
        ),
        slots,
        "en",
    )
    assert (gate.width, gate.checks, gate.required_metadata) == (
        "half",
        ["hash_currency"],
        {"reference": ["norma"]},
    )
    sources = _entry_of(SourceTableBlock(id="sources", title="Sources", width="half"), slots, "en")
    assert (sources.title, sources.width) == ("Sources", "half")


def fault_outline() -> Outline:
    """One section holding one entry whose id is parts, over one method."""
    return Outline(
        methods=["Climate A"],
        groups=[TemplateGroup(id="part", title="Part", entries=[SourceTableBlock(id="parts")])],
    )


def test_a_body_writes_m1_and_m10_as_their_own_method_slots() -> None:
    body = "{{score:base:m1}} and {{score:base:m10}}"
    slots = _Slots(base="base", methods=["m1", "m10"])
    assert _body_in_slots(body, slots) == "{{score:@base:@method1}} and {{score:@base:@method2}}"


def test_a_change_under_an_operator_keeps_its_operator_and_digits() -> None:
    body = "{{change(score:base:m1,score:base:m2)|2}}"
    slots = _Slots(base="base", methods=["m1", "m2"])
    assert _body_in_slots(body, slots) == (
        "{{change(score:@base:@method1,score:@base:@method2)|2}}"
    )


@pytest.mark.parametrize("others", [1, 3])
def test_a_standing_body_over_another_source_is_refused_by_its_name(others: int) -> None:
    sources = [
        source_ref("base", "reference"),
        *(source_ref(f"other{index}") for index in range(1, others + 1)),
    ]
    document = report_with(
        sources,
        groups=[
            NamedGroup(
                id="notes",
                title="Notes",
                blocks=[NarrativeBlock(id="note", body="Value {{score:ppa:m1}}.")],
            )
        ],
    )
    with pytest.raises(Invalid) as refused:
        outline_of(document, {"m1": "One"}, {"note"})
    assert str(refused.value) == (
        "note: score:ppa:m1 names ppa; prose in an outline names @base, @case and @method1 "
        "to @method1"
    )


def test_meta_and_total_refs_write_slots_with_an_optional_method_and_keep_unwritable_ones() -> None:
    body = (
        "{{meta:base:norma}} {{total:parts}} {{total:parts:m2}} {{total:parts:unknown}} "
        "{{score:base:unknown}} {{meta:ppa:norma}} {{part:parts:row}}"
    )
    slots = _Slots(base="base", methods=["m1", "m2"])
    assert _body_in_slots(body, slots) == (
        "{{meta:@base:norma}} {{total:parts}} {{total:parts:@method2}} "
        "{{total:parts:unknown}} "
        "{{score:@base:unknown}} {{meta:ppa:norma}} {{part:parts:row}}"
    )


def test_standing_fault_refuses_rows_parameters_and_runs_in_their_words() -> None:
    outline = fault_outline()
    for ref in (
        "part:parts:row",
        "share:parts:row",
        "param:base:mass",
        "run:parts:row:median",
    ):
        assert standing_fault(f"Value {{{{{ref}}}}}.", outline) == (
            f"{ref} names a row, a parameter or a run, which belong to one report"
        )


def test_standing_fault_refuses_an_alias_or_method_that_is_no_slot() -> None:
    outline = fault_outline()
    assert standing_fault("Value {{meta:ppa:norma}}.", outline) == (
        "meta:ppa:norma names ppa; prose in an outline names @base, @case and @method1 to @method1"
    )
    assert standing_fault("Value {{meta:@cases:norma}}.", outline) == (
        "meta:@cases:norma names @cases; prose in an outline names @base, @case and @method1 "
        "to @method1"
    )
    assert standing_fault("Value {{score:@base:m1}}.", outline) == (
        "score:@base:m1 names m1; prose in an outline names @base, @case and @method1 to @method1"
    )
    assert standing_fault("Value {{score:@base:@methods}}.", outline) == (
        "score:@base:@methods names @methods; prose in an outline names @base, @case and "
        "@method1 to @method1"
    )


def test_standing_fault_refuses_a_method_slot_past_the_outline_methods() -> None:
    outline = fault_outline()
    assert standing_fault("Value {{score:@base:@method2}}.", outline) == (
        "score:@base:@method2 names @method2; prose in an outline names @base, @case and "
        "@method1 to @method1"
    )
    assert standing_fault("Value {{total:parts:@method2}}.", outline) == (
        "total:parts:@method2 names @method2; prose in an outline names @base, @case and "
        "@method1 to @method1"
    )


def test_standing_fault_refuses_a_total_of_a_block_the_outline_holds_not() -> None:
    outline = fault_outline()
    assert standing_fault("Value {{total:missing}}.", outline) == (
        "total:missing cites block missing, which the outline holds not"
    )
    assert standing_fault("Value {{total:missing:@method1}}.", outline) == (
        "total:missing:@method1 cites block missing, which the outline holds not"
    )


def test_a_markdown_body_is_refused_and_a_plain_body_stands() -> None:
    outline = fault_outline()
    assert standing_fault("**Value** {{score:@base:@method1}}.", outline) == (
        "line 1, column 1: an asterisk"
    )
    assert standing_fault("{{score:@base:@method1}} **bold**", outline) == (
        "line 1, column 19: an asterisk"
    )
    assert (
        standing_fault(
            "Value {{score:@base:@method1}} {{meta:@base:norma}} {{total:parts}}.", outline
        )
        is None
    )


def test_checked_outline_names_the_entry_whose_body_cannot_stand() -> None:
    good = fault_outline()
    assert checked_outline(good) is good
    bad = Outline(
        methods=["Climate A"],
        groups=[
            TemplateGroup(
                id="part",
                title="Part",
                entries=[NarrativeBlock(id="note", body="Value {{score:@base:@method2}}.")],
            )
        ],
    )
    with pytest.raises(Invalid) as refused:
        checked_outline(bad)
    assert str(refused.value) == (
        "entry note: score:@base:@method2 names @method2; prose in an outline names "
        "@base, @case and @method1 to @method1"
    )


METHOD_WORDS = {
    "m1": "Method one",
    "m2": "Method two",
    "m3": "Method three",
    "m4": "Method four",
    "m5": "Method five",
    "m6": "Method six",
}
RUN_ID = uuid.UUID(int=42)
ALL_ALIASES = ["base", *(f"case{i}" for i in range(1, 12))]
REPORT_SOURCES = [
    source_ref("base", role="reference"),
    *(source_ref(f"case{i}", variant=f"v{i}") for i in range(1, 12)),
]
REPORT_DOC = report_with(
    REPORT_SOURCES,
    groups=[
        NamedGroup(
            id="scores",
            title="Scores",
            blocks=[
                ComparisonBlock(
                    id="compare_six",
                    title="All twelve",
                    aliases=list(ALL_ALIASES),
                    method_ids=["m1", "m2", "m3", "m4", "m5", "m6"],
                    base="base",
                ),
                ComparisonBlock(
                    id="compare_one",
                    title="One method",
                    aliases=list(ALL_ALIASES),
                    method_ids=["m1"],
                    base="base",
                ),
                ContributionBlock(
                    id="parts1", title="Parts one", alias="base", method_id="m1", by="stage"
                ),
                ContributionBlock(
                    id="parts2", title="Parts two", alias="base", method_id="m2", by="stage"
                ),
                ContributionBlock(
                    id="parts3",
                    title="Parts three",
                    alias="base",
                    method_id="m3",
                    by="stage",
                ),
                ContributionBlock(
                    id="parts4",
                    title="Parts four",
                    alias="base",
                    method_id="m4",
                    by="stage",
                ),
                ContributionBlock(
                    id="parts6", title="Parts six", alias="base", method_id="m6", by="stage"
                ),
                SensitivityBlock(
                    id="spread",
                    title="Spread",
                    alias="base",
                    mode="monte_carlo",
                    run_id=RUN_ID,
                ),
                SourceTableBlock(id="sources", title="Source table"),
                GateBlock(
                    id="gate",
                    title="Gate",
                    checks=["hash_currency"],
                    required_metadata={"reference": ["norma"]},
                ),
            ],
        ),
        NamedGroup(
            id="notes",
            title="Notes",
            blocks=[
                NarrativeBlock(
                    id="titled_note", title="Narrative title", body="A plain statement."
                ),
                NarrativeBlock(id="untitled_note", body="Another plain statement."),
                NarrativeBlock(id="scored", width="half", body="Value {{score:base:m1}}."),
                NarrativeBlock(id="parted", body="Value {{part:c1:mina}}."),
            ],
        ),
    ],
)


def test_an_outline_of_the_report_has_six_words_five_chart_slots_and_nothing_of_report() -> None:
    outline = outline_of(REPORT_DOC, METHOD_WORDS, set())
    assert outline.methods == [
        "Method one",
        "Method two",
        "Method three",
        "Method four",
        "Method five",
        "Method six",
    ]
    entries = {entry.id: entry for group in outline.groups for entry in group.entries}
    assert [
        (group.id, group.title, group.description, group.place) for group in outline.groups
    ] == [
        ("scores", "Scores", "", "section"),
        ("notes", "Notes", "", "section"),
    ]
    for block_id, slot in (
        ("parts1", "@method1"),
        ("parts2", "@method2"),
        ("parts3", "@method3"),
        ("parts4", "@method4"),
        ("parts6", "@method6"),
    ):
        entry = entries[block_id]
        assert isinstance(entry, ContributionBlock)
        assert entry.method_id == slot
    dumped = outline.model_dump_json()
    assert "base" in dumped
    for alias in ALL_ALIASES:
        if alias != "base":
            assert alias not in dumped
    for method_id in METHOD_WORDS:
        assert method_id not in dumped
    assert str(RUN_ID) not in dumped
    assert "{{" not in dumped
    untitled = entries["untitled_note"]
    assert isinstance(untitled, NarrativeBlock)
    assert untitled.prompt == "Notes"


def test_the_outline_filled_into_one_source_reads_its_methods_and_waits_for_cases_and_run() -> None:
    outline = outline_of(REPORT_DOC, METHOD_WORDS, set())
    one = report_with([source_ref("single")])
    filled = with_outline(one, outline, filling_of(one, ["f1", "f2", "f3", "f4", "f5", "f6"], {}))
    assert [entry.block_id for entry in filled.waiting] == [
        "compare_six",
        "compare_one",
        "spread",
    ]
    for block_id, method_id in (
        ("parts1", "f1"),
        ("parts2", "f2"),
        ("parts3", "f3"),
        ("parts4", "f4"),
        ("parts6", "f6"),
    ):
        block = filled.document.block(block_id)[1]
        assert isinstance(block, ContributionBlock)
        assert block.method_id == method_id
        assert block.alias == "single"
    assert len(filled.placed) == 11


def test_filled_into_three_sources_and_four_methods_waits_for_methods_five_and_six() -> None:
    outline = outline_of(REPORT_DOC, METHOD_WORDS, set())
    three = report_with([source_ref("w", role="reference"), source_ref("ca"), source_ref("cb")])
    filled = with_outline(
        three,
        outline,
        filling_of(three, ["f1", "f2", "f3", "f4"], {"w": uuid.UUID(int=9)}),
    )
    waiting = {entry.block_id: entry.waits_for for entry in filled.waiting}
    assert waiting == {
        "compare_six": ["method 5: Method five", "method 6: Method six"],
        "parts6": ["method 6: Method six"],
    }
    block = filled.document.block("compare_one")[1]
    assert isinstance(block, ComparisonBlock)
    assert block.aliases == ["w", "ca", "cb"]
    assert block.method_ids == ["f1"]


def test_the_outline_filled_into_its_own_sources_restores_every_block_but_the_narratives() -> None:
    outline = outline_of(REPORT_DOC, METHOD_WORDS, set())
    own = report_with(list(REPORT_SOURCES))
    filled = with_outline(
        own,
        outline,
        filling_of(own, ["m1", "m2", "m3", "m4", "m5", "m6"], {"base": RUN_ID}),
    )
    assert filled.waiting == []
    for block in REPORT_DOC.blocks():
        if isinstance(block, NarrativeBlock):
            continue
        assert filled.document.block(block.id)[1] == block


def test_standing_keeps_a_scored_narrative_in_slots_and_refuses_a_part_or_a_chart_id() -> None:
    kept = outline_of(REPORT_DOC, METHOD_WORDS, {"scored"})
    scored = next(entry for group in kept.groups for entry in group.entries if entry.id == "scored")
    assert isinstance(scored, NarrativeBlock)
    assert scored.width == "half"
    assert scored.body == "Value {{score:@base:@method1}}."
    assert scored.prompt == ""
    with pytest.raises(Invalid) as parted:
        outline_of(REPORT_DOC, METHOD_WORDS, {"parted"})
    assert str(parted.value) == (
        "parted: part:c1:mina names a row, a parameter or a run, which belong to one report"
    )
    with pytest.raises(Invalid) as chart:
        outline_of(REPORT_DOC, METHOD_WORDS, {"parts1"})
    assert str(chart.value) == "parts1 is no prose of the report"


def test_checked_outline_takes_every_outline_made_of_the_report() -> None:
    outline = outline_of(REPORT_DOC, METHOD_WORDS, set())
    assert checked_outline(outline) is outline
    kept = outline_of(REPORT_DOC, METHOD_WORDS, {"scored"})
    assert checked_outline(kept) is kept


def test_a_standing_body_names_its_methods_after_the_blocks_once() -> None:
    document = report_with(
        [source_ref("base", "reference")],
        groups=[
            NamedGroup(
                id="part",
                title="Part",
                blocks=[KeyResultBlock(id="head", title="Head", alias="base", method_id="m1")],
            ),
            NamedGroup(
                id="notes",
                title="Notes",
                blocks=[
                    NarrativeBlock(
                        id="note",
                        body="{{score:base:m2}} {{total:head:m3}} {{score:base:m2}}",
                    )
                ],
            ),
        ],
    )
    outline = outline_of(document, {"m1": "One", "m2": "Two", "m3": "Three"}, {"note"})
    assert outline.methods == ["One", "Two", "Three"]
    assert list(named_methods(document, {"note"})) == ["m1", "m2", "m3"]
    assert list(named_methods(document, set())) == ["m1"]


def test_named_methods_answers_the_block_that_first_names_each_method() -> None:
    document = report_with(
        [source_ref("base", "reference")],
        groups=[
            NamedGroup(
                id="part",
                title="Part",
                blocks=[
                    KeyResultBlock(id="head", title="Head", alias="base", method_id="m2"),
                    ComparisonBlock(
                        id="cmp",
                        title="Compare",
                        aliases=["base"],
                        method_ids=["m2", "m1"],
                    ),
                ],
            ),
            NamedGroup(
                id="notes",
                title="Notes",
                blocks=[
                    NarrativeBlock(
                        id="note",
                        body="{{score:base:m1}} {{score:base:m3}}",
                    )
                ],
            ),
        ],
    )
    named = named_methods(document, {"note"})
    assert named == {"m2": "head", "m1": "cmp", "m3": "note"}
    assert list(named) == ["m2", "m1", "m3"]
    assert named_methods(document, set()) == {"m2": "head", "m1": "cmp"}


def test_a_narrative_becomes_a_prompt_from_its_own_then_its_title_then_its_section() -> None:
    document = report_with(
        [source_ref("base", "reference")],
        groups=[
            NamedGroup(
                id="notes",
                title="Section title",
                description="Section notes",
                place="opening",
                blocks=[
                    NarrativeBlock(id="own", title="Own title", width="half", prompt="Write here."),
                    NarrativeBlock(
                        id="titled", title="Titled prose", body="Some {{score:base:m1}} text."
                    ),
                    NarrativeBlock(
                        id="cited", title="Total {{total:own}}", body="More {{score:base:m1}}."
                    ),
                    NarrativeBlock(id="blank", title="", body="Plain text."),
                ],
            )
        ],
    )
    outline = outline_of(document, {"m1": "One"}, set())
    assert [
        (group.id, group.title, group.description, group.place) for group in outline.groups
    ] == [("notes", "Section title", "Section notes", "opening")]
    entries = {entry.id: entry for group in outline.groups for entry in group.entries}
    own = entries["own"]
    assert isinstance(own, NarrativeBlock)
    assert own.width == "half"
    assert own.prompt == "Write here."
    titled = entries["titled"]
    assert isinstance(titled, NarrativeBlock)
    assert titled.prompt == "Titled prose"
    cited = entries["cited"]
    assert isinstance(cited, NarrativeBlock)
    assert cited.title == ""
    assert cited.prompt == "Section title"
    blank = entries["blank"]
    assert isinstance(blank, NarrativeBlock)
    assert blank.prompt == "Section title"


def test_a_deleted_section_comes_back_in_its_place() -> None:
    outline = Outline(
        groups=[
            TemplateGroup(
                id="opening",
                title="Opening",
                place="opening",
                entries=[SourceTableBlock(id="cover", title="Cover")],
            ),
            TemplateGroup(
                id="one",
                title="One",
                entries=[SourceTableBlock(id="b1", title="First")],
            ),
            TemplateGroup(
                id="two",
                title="Two",
                entries=[SourceTableBlock(id="b2", title="Second")],
            ),
            TemplateGroup(
                id="three",
                title="Three",
                entries=[SourceTableBlock(id="b3", title="Third")],
            ),
        ]
    )
    one = report_with([source_ref("w")])
    filling = filling_of(one, [], {})
    filled = with_outline(one, outline, filling).document
    assert [group.id for group in filled.groups] == ["opening", "one", "two", "three"]
    edited, _ = without_group(filled, "two")
    edited = with_group(
        edited,
        NamedGroup(id="own", title="Own", blocks=[SourceTableBlock(id="mine", title="Mine")]),
        None,
    )
    again = with_outline(edited, outline, filling).document
    assert [group.id for group in again.groups] == ["opening", "one", "two", "three", "own"]
    other = with_outline(one, outline, filling).document
    other, _ = without_group(other, "one")
    restored = with_outline(other, outline, filling).document
    assert [group.id for group in restored.groups] == ["opening", "one", "two", "three"]
