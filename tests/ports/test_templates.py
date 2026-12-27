from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from ecosemantic.errors import Conflict, Invalid, NotFound
from ecosemantic.model.entities import Actor
from ecosemantic.ports.looks import LookSettings
from ecosemantic.ports.reports import (
    AttributionBlock,
    CaseBand,
    ComparisonBlock,
    ContributionBlock,
    GateBlock,
    KeyResultBlock,
    ModelGraphBlock,
    NarrativeBlock,
    ParameterTableBlock,
    ProductImageBlock,
    RankClaim,
    ReportLogEntry,
    RollupBlock,
    SensitivityBlock,
    SignClaim,
    SourceTableBlock,
    StageMatrixBlock,
    aliases_of,
    methods_of,
)
from ecosemantic.ports.templates import (
    BASE,
    CASE,
    CASES,
    METHODS,
    TEMPLATE_NOUN,
    MonteCarloEntry,
    Outline,
    ReportTemplate,
    StageInputsEntry,
    StoredTemplate,
    TemplateEntry,
    TemplateGroup,
    held_template,
    listed_templates,
    method_slot,
    moved_template,
    no_template_revision,
    revision_in_log,
    slot_number,
    taken,
    template_is_retired,
    template_summary,
)

TEMPLATE = uuid.UUID("4f4e4d4c-4b4a-4948-4746-454443424140")
RUN = uuid.UUID("5f5e5d5c-5b5a-5958-5756-555453525150")
AT = datetime(2026, 1, 1, tzinfo=UTC)
METHODS_HELD = ["IPCC 2021: fossil", "IPCC 2021: total", "IPCC 2021: biogenic"]


def agent() -> Actor:
    return Actor(kind="agent", id="pi", name="pi")


def every_entry() -> list[TemplateEntry]:
    return [
        ComparisonBlock(
            id="matrix",
            aliases=[BASE, CASES],
            method_ids=[method_slot(1), method_slot(2)],
        ),
        RollupBlock(id="rollup", aliases=[BASE, CASES], method_id=method_slot(1), by="stage"),
        ContributionBlock(id="parts", alias=BASE, method_id=method_slot(1), by="process"),
        AttributionBlock(
            id="difference",
            base_alias=BASE,
            other_alias=CASE,
            method_id=method_slot(2),
        ),
        SensitivityBlock(id="spread", alias=BASE, mode="tornado"),
        GateBlock(id="gate", checks=["hash_currency"]),
        SourceTableBlock(id="sources"),
        StageMatrixBlock(
            id="stages",
            alias=BASE,
            method_ids=[method_slot(1), method_slot(2)],
        ),
        ParameterTableBlock(id="parameters", alias=BASE),
        KeyResultBlock(id="headline", alias=BASE, method_id=method_slot(1)),
        ModelGraphBlock(id="graph", alias=BASE, method_id=method_slot(1)),
        ProductImageBlock(id="picture", alt="Product"),
        NarrativeBlock(id="prose", body="The total is stated in the table."),
        MonteCarloEntry(id="draws", alias=BASE),
        StageInputsEntry(id="inputs", alias=BASE, method_id=method_slot(1)),
    ]


def outline_with(
    entry: TemplateEntry,
    *,
    methods: list[str] | None = None,
) -> Outline:
    return Outline(
        methods=METHODS_HELD if methods is None else methods,
        groups=[TemplateGroup(id="results", title="Results", entries=[entry])],
    )


def template(
    *,
    name: str = "Client report",
    look: str = "editorial",
    settings: LookSettings | None = None,
    outline: Outline | None = None,
) -> ReportTemplate:
    return ReportTemplate(
        id=TEMPLATE,
        name=name,
        look=look,
        settings=LookSettings() if settings is None else settings,
        outline=Outline() if outline is None else outline,
    )


def stored(*, log: list[ReportLogEntry] | None = None) -> StoredTemplate:
    entries = [ReportLogEntry(seq=1, timestamp=AT, actor=agent(), message="wrote")]
    return StoredTemplate(
        document=template(settings=LookSettings(paper="letter")),
        log=entries if log is None else log,
    )


def test_an_outline_of_every_kind_reads_back_equal_from_its_json() -> None:
    outline = Outline(
        methods=METHODS_HELD,
        groups=[
            TemplateGroup(
                id="results",
                title="Results",
                description="Every part",
                entries=every_entry(),
            )
        ],
    )
    assert Outline.model_validate_json(outline.model_dump_json()) == outline
    assert [entry.kind for entry in outline.groups[0].entries] == [
        "comparison_matrix",
        "portfolio_rollup",
        "contribution",
        "difference_attribution",
        "sensitivity",
        "compliance_gate",
        "source_table",
        "stage_matrix",
        "parameter_table",
        "key_result",
        "model_graph",
        "product_image",
        "narrative",
        "monte_carlo_entry",
        "stage_inputs_entry",
    ]


def test_aliases_of_and_methods_of_read_each_block_entry() -> None:
    blocks = [
        entry
        for entry in every_entry()
        if not isinstance(entry, (MonteCarloEntry, StageInputsEntry))
    ]
    assert [aliases_of(block) for block in blocks] == [
        ["@base", "@cases"],
        ["@base", "@cases"],
        ["@base"],
        ["@base", "@case"],
        ["@base"],
        [],
        [],
        ["@base"],
        ["@base"],
        ["@base"],
        ["@base"],
        [],
        [],
    ]
    assert [methods_of(block) for block in blocks] == [
        ["@method1", "@method2"],
        ["@method1"],
        ["@method1"],
        ["@method2"],
        [],
        [],
        [],
        ["@method1", "@method2"],
        [],
        ["@method1"],
        ["@method1"],
        [],
        [],
    ]


def test_the_slots_are_named_as_the_outline_states() -> None:
    assert (BASE, CASES, CASE, METHODS) == ("@base", "@cases", "@case", "@methods")


def test_the_two_entries_state_the_block_settings_they_default_to() -> None:
    monte_carlo = MonteCarloEntry(id="draws")
    assert monte_carlo.kind == "monte_carlo_entry"
    assert (monte_carlo.title, monte_carlo.width, monte_carlo.show_as) == ("", "full", "chart")
    assert (monte_carlo.digits, monte_carlo.alias, monte_carlo.draw) == (3, "@base", "interval")
    stage_inputs = StageInputsEntry(id="inputs", method_id="@method1")
    assert stage_inputs.kind == "stage_inputs_entry"
    assert (stage_inputs.title, stage_inputs.width, stage_inputs.show_as) == (
        "",
        "full",
        "chart",
    )
    assert (stage_inputs.digits, stage_inputs.alias) == (3, "@base")
    assert (stage_inputs.top_n, stage_inputs.cutoff) == (10, 0.001)


def test_the_two_entries_and_template_types_refuse_a_field_they_do_not_state() -> None:
    with pytest.raises(ValidationError):
        MonteCarloEntry(id="draws", unknown="value")
    with pytest.raises(ValidationError):
        StageInputsEntry(id="inputs", method_id="@method1", unknown="value")
    with pytest.raises(ValidationError):
        TemplateGroup(id="results", title="Results", unknown="value")
    with pytest.raises(ValidationError):
        Outline(unknown="value")
    with pytest.raises(ValidationError):
        ReportTemplate(id=TEMPLATE, name="Client", unknown="value")


def test_the_two_entries_hold_ids_of_a_name_and_digits_from_one_to_six() -> None:
    with pytest.raises(ValidationError, match="a block id must match"):
        MonteCarloEntry(id="Draws")
    with pytest.raises(ValidationError, match="a block id must match"):
        StageInputsEntry(id="Inputs", method_id="@method1")
    with pytest.raises(ValidationError):
        MonteCarloEntry(id="draws", digits=0)
    with pytest.raises(ValidationError):
        StageInputsEntry(id="inputs", method_id="@method1", digits=7)


def test_a_template_defaults_to_the_plain_look_and_english() -> None:
    held = ReportTemplate(id=TEMPLATE, name="Client report")
    assert (held.description, held.language, held.look) == ("", "en", "plain")
    assert held.outline == Outline()
    assert held.settings == LookSettings()


def test_a_template_group_id_and_title_are_held_as_a_report_group_s() -> None:
    with pytest.raises(ValidationError, match="a group id must match"):
        TemplateGroup(id="Results", title="Results")
    with pytest.raises(ValidationError, match="a group title holds no character other than"):
        TemplateGroup(id="results", title=" ")


def test_a_template_group_answers_the_ids_its_entries_hold() -> None:
    group = TemplateGroup(
        id="results",
        title="Results",
        entries=[
            SourceTableBlock(id="sources"),
            GateBlock(id="gate", checks=["hash_currency"]),
        ],
    )
    assert group.block_ids() == ["sources", "gate"]


def test_a_template_refuses_a_look_that_is_no_name() -> None:
    with pytest.raises(ValidationError, match="a look must match"):
        template(look="Editorial")


@pytest.mark.parametrize(("number", "slot"), [(1, "@method1"), (9, "@method9"), (12, "@method12")])
def test_method_slot_and_slot_number_read_each_other(number: int, slot: str) -> None:
    assert method_slot(number) == slot
    assert slot_number(slot) == number


@pytest.mark.parametrize(
    "slot",
    [METHODS, "@method0", "@method01", "@method", "@methodx", "method1", "@method-1", "gwp"],
)
def test_slot_number_reads_none_for_anything_but_a_method_slot(slot: str) -> None:
    assert slot_number(slot) is None


def test_taken_holds_the_revision_the_look_and_the_settings() -> None:
    settings = LookSettings(paper="letter")
    record = StoredTemplate(
        document=template(look="declaration", settings=settings),
        log=[
            ReportLogEntry(seq=1, timestamp=AT, actor=agent(), message="created"),
            ReportLogEntry(seq=2, timestamp=AT, actor=agent(), message="changed"),
        ],
    )
    taken_template = taken(record)
    assert record.seq == 2
    assert not hasattr(record, "revision")
    assert taken_template.id == TEMPLATE
    assert taken_template.revision == 2
    assert taken_template.name == "Client report"
    assert taken_template.look == "declaration"
    assert taken_template.settings == settings


def test_a_template_summary_reads_the_last_write_and_the_group_titles() -> None:
    record = StoredTemplate(
        document=template(
            outline=Outline(
                methods=METHODS_HELD,
                groups=[
                    TemplateGroup(id="opening", title="Page 1", place="opening"),
                    TemplateGroup(id="results", title="Results"),
                ],
            )
        ),
        log=[
            ReportLogEntry(seq=1, timestamp=AT, actor=agent(), message="created"),
            ReportLogEntry(seq=2, timestamp=AT, actor=agent(), message="changed"),
        ],
        retired=True,
    )
    summary = template_summary(record)
    assert (summary.id, summary.name, summary.revision) == (TEMPLATE, "Client report", 2)
    assert (summary.description, summary.language, summary.look) == ("", "en", "editorial")
    assert (summary.retired, summary.updated_at, summary.updated_by) == (
        True,
        AT,
        agent(),
    )
    assert summary.groups == ["Page 1", "Results"]


def test_stored_template_refuses_a_log_that_is_not_counted_from_one() -> None:
    entry = ReportLogEntry(seq=2, timestamp=AT, actor=agent(), message="wrote")
    with pytest.raises(ValidationError, match="a template log holds seqs 1 to 1 in order"):
        stored(log=[entry])


def test_a_stored_template_is_frozen() -> None:
    record = stored()
    with pytest.raises(ValidationError):
        record.retired = True


@pytest.mark.parametrize(
    ("entry", "words"),
    [
        (
            ContributionBlock(id="parts", alias="@other", method_id=method_slot(1), by="process"),
            "entry parts names source @other; an outline names @base, @case or @cases",
        ),
        (
            ContributionBlock(id="parts", alias=CASES, method_id=method_slot(1), by="process"),
            "entry parts names @cases where one source stands",
        ),
        (
            MonteCarloEntry(id="draws", alias="@other"),
            "entry draws names source @other; an outline names @base, @case or @cases",
        ),
        (
            StageInputsEntry(id="inputs", alias=CASES, method_id="@method1"),
            "entry inputs names @cases where one source stands",
        ),
        (
            StageInputsEntry(id="inputs", alias=BASE, method_id="gwp"),
            "entry inputs names method gwp; an outline names @methods or a method slot",
        ),
        (
            RollupBlock(id="rollup", aliases=[BASE], method_id="gwp", by="stage"),
            "entry rollup names method gwp; an outline names @methods or a method slot",
        ),
        (
            RollupBlock(id="rollup", aliases=[BASE], method_id="@method0", by="stage"),
            "entry rollup names method @method0; an outline names @methods or a method slot",
        ),
        (
            SensitivityBlock(id="spread", alias=BASE, mode="monte_carlo", run_id=RUN),
            "entry spread names a run, which a template holds none of",
        ),
        (
            ContributionBlock(
                id="parts",
                alias=BASE,
                method_id=method_slot(1),
                by="process",
                stage="manufacturing",
            ),
            "entry parts names a stage, which a template holds none of",
        ),
        (
            StageMatrixBlock(id="stages", alias=BASE, method_ids=[method_slot(1)], stages=["use"]),
            "entry stages names stages, which a template holds none of",
        ),
        (
            ParameterTableBlock(id="parameters", alias=BASE, names=["electricity"]),
            "entry parameters names parameters, which a template holds none of",
        ),
        (
            StageMatrixBlock(
                id="stages",
                alias=BASE,
                method_ids=[method_slot(1)],
                labels={method_slot(1): "Fossil"},
            ),
            "entry stages names labels, which a template holds none of",
        ),
        (
            ParameterTableBlock(
                id="parameters",
                alias=BASE,
                labels={"electricity": "Power"},
            ),
            "entry parameters names labels, which a template holds none of",
        ),
        (
            ComparisonBlock(
                id="matrix",
                aliases=[BASE, CASE],
                method_ids=[method_slot(1)],
                base=BASE,
                bands=[CaseBand(title="Suppliers", aliases=[CASE])],
            ),
            "entry matrix holds a band, which names sources",
        ),
        (
            ComparisonBlock(
                id="m",
                aliases=[BASE, CASE, CASES],
                method_ids=[method_slot(1)],
                base=BASE,
            ),
            "entry m names @case beside @cases",
        ),
        (
            ComparisonBlock(
                id="m",
                aliases=[BASE],
                method_ids=[METHODS, method_slot(1)],
            ),
            "entry m names @methods beside @method1",
        ),
        (
            ContributionBlock(
                id="parts",
                alias=BASE,
                method_id=method_slot(1),
                by="process",
                title="Total {{score:parts}}",
            ),
            "entry parts: the title of an entry cites no figure",
        ),
    ],
)
def test_an_outline_refuses_an_entry_that_names_one_model_or_cites_a_figure(
    entry: TemplateEntry,
    words: str,
) -> None:
    with pytest.raises(ValidationError, match=words):
        outline_with(entry)


@pytest.mark.parametrize(
    "entry",
    [
        RollupBlock(id="rollup", aliases=[BASE], method_id=METHODS, by="stage"),
        ContributionBlock(id="parts", alias=BASE, method_id=METHODS, by="process"),
        AttributionBlock(
            id="difference",
            base_alias=BASE,
            other_alias=CASE,
            method_id=METHODS,
        ),
        KeyResultBlock(id="headline", alias=BASE, method_id=METHODS),
        ModelGraphBlock(id="graph", alias=BASE, method_id=METHODS),
        StageInputsEntry(id="inputs", alias=BASE, method_id=METHODS),
    ],
)
def test_an_outline_refuses_methods_where_one_method_stands(entry: TemplateEntry) -> None:
    with pytest.raises(
        ValidationError,
        match=f"entry {entry.id} names @methods where one method stands",
    ):
        outline_with(entry, methods=METHODS_HELD)


@pytest.mark.parametrize(
    "methods",
    [
        ["IPCC 2021: fossil"],
        [
            "IPCC 2021: fossil",
            "IPCC 2021: total",
            "IPCC 2021: biogenic",
            "IPCC 2021: fossil methane",
            "IPCC 2021: fossil nitrous",
            "IPCC 2021: land use",
        ],
    ],
)
@pytest.mark.parametrize(
    "entry",
    [
        ComparisonBlock(id="matrix", aliases=[BASE, CASES], method_ids=[METHODS]),
        StageMatrixBlock(id="stages", alias=BASE, method_ids=[METHODS]),
    ],
)
def test_an_outline_takes_methods_where_a_block_takes_a_list(
    entry: TemplateEntry,
    methods: list[str],
) -> None:
    outline = outline_with(entry, methods=methods)
    assert outline.groups[0].entries[0] == entry
    assert len(outline.methods) == len(methods)


def test_an_outline_refuses_a_method_slot_past_the_methods_it_holds() -> None:
    entry = KeyResultBlock(id="headline", alias=BASE, method_id=method_slot(4))
    with pytest.raises(
        ValidationError,
        match="entry headline names @method4, and the outline holds 3 methods",
    ):
        outline_with(entry, methods=METHODS_HELD)


@pytest.mark.parametrize(
    "entry",
    [
        NarrativeBlock(
            id="prose",
            body="The total is stated in the table.",
            pinned={"total:prose": 1.0},
        ),
        NarrativeBlock(
            id="prose",
            body="The total is stated in the table.",
            declared_ranks=[RankClaim(order="ascending", terms=["a", "b"])],
        ),
        NarrativeBlock(
            id="prose",
            body="The total is stated in the table.",
            declared_signs=[SignClaim(term="a", sign="positive")],
        ),
    ],
)
def test_an_outline_refuses_a_narrative_with_a_pin_a_rank_or_a_sign(
    entry: NarrativeBlock,
) -> None:
    with pytest.raises(ValidationError, match="entry prose holds a pin, a rank or a sign"):
        outline_with(entry)


def test_an_outline_refuses_a_group_id_twice() -> None:
    group = TemplateGroup(id="results", title="Results")
    with pytest.raises(ValidationError, match="the outline names group results twice"):
        Outline(groups=[group, group])


def test_an_outline_refuses_a_second_opening() -> None:
    opening = TemplateGroup(id="opening", title="Page 1", place="opening")
    front = TemplateGroup(id="front", title="Front", place="opening")
    with pytest.raises(ValidationError, match="the outline holds two openings, opening and front"):
        Outline(groups=[opening, front])


def test_an_outline_refuses_an_opening_that_does_not_stand_first() -> None:
    groups = [TemplateGroup(id="results", title="Results")]
    groups.append(TemplateGroup(id="opening", title="Page 1", place="opening"))
    with pytest.raises(ValidationError, match="the opening opening stands first"):
        Outline(groups=groups)


def test_an_outline_refuses_a_block_id_twice() -> None:
    first = TemplateGroup(id="first", title="First", entries=[SourceTableBlock(id="sources")])
    second = TemplateGroup(id="second", title="Second", entries=[SourceTableBlock(id="sources")])
    with pytest.raises(ValidationError, match="the outline names block sources twice"):
        Outline(groups=[first, second])


def test_an_outline_refuses_a_blank_method_description() -> None:
    with pytest.raises(ValidationError, match="a method holds no character other than space"):
        Outline(methods=["   "])


def test_an_outline_refuses_a_method_description_of_two_lines() -> None:
    with pytest.raises(ValidationError, match="a method holds one line"):
        Outline(methods=["IPCC 2021: fossil\nsecond line"])


def test_a_template_refuses_an_appendix_that_names_no_group_of_it() -> None:
    with pytest.raises(
        ValidationError,
        match="the appendix names group missing, which the template holds not",
    ):
        template(settings=LookSettings(appendix="missing"))


def test_a_template_refuses_an_appendix_that_names_its_opening() -> None:
    outline = Outline(groups=[TemplateGroup(id="opening", title="Page 1", place="opening")])
    with pytest.raises(
        ValidationError,
        match="the appendix starts at a section, and opening is the opening",
    ):
        template(settings=LookSettings(appendix="opening"), outline=outline)


@pytest.mark.parametrize("name", ["", "   "])
def test_a_template_name_holds_a_character_other_than_space(name: str) -> None:
    with pytest.raises(
        ValidationError,
        match="a template name holds no character other than space",
    ):
        template(name=name)


def test_a_template_name_holds_one_line() -> None:
    with pytest.raises(ValidationError, match="a template name holds one line"):
        template(name="Client\nreport")


def test_the_template_refusals_state_their_words() -> None:
    assert TEMPLATE_NOUN == "report template"
    assert str(moved_template(TEMPLATE)) == (
        f"report template {TEMPLATE} changed since it was read; read it again"
    )
    assert str(held_template(TEMPLATE)) == (
        f"report template {TEMPLATE} is held already; a commit that names no base adds a new "
        "report template only"
    )
    assert str(no_template_revision(TEMPLATE, 3)) == (
        f"no revision 3 of report template {TEMPLATE}"
    )
    assert str(template_is_retired(stored())) == (
        "the template Client report is retired; update_report_template with retired false "
        "brings it back"
    )
    assert isinstance(moved_template(TEMPLATE), Conflict)
    assert isinstance(no_template_revision(TEMPLATE, 3), NotFound)
    assert isinstance(template_is_retired(stored()), Invalid)


def test_revision_in_log_refuses_zero_and_past_the_last() -> None:
    record = stored(
        log=[
            ReportLogEntry(seq=1, timestamp=AT, actor=agent(), message="created"),
            ReportLogEntry(seq=2, timestamp=AT, actor=agent(), message="changed"),
        ]
    )
    revision_in_log(record, 1)
    revision_in_log(record, 2)
    for revision in (0, 3):
        with pytest.raises(NotFound) as raised:
            revision_in_log(record, revision)
        assert str(raised.value) == str(no_template_revision(TEMPLATE, revision))


def test_listed_templates_keeps_the_retired_mark_and_orders_names_by_case_then_id() -> None:
    def template_named(template_id: uuid.UUID, name: str, retired: bool) -> StoredTemplate:
        return StoredTemplate(
            document=ReportTemplate(id=template_id, name=name),
            log=[ReportLogEntry(seq=1, timestamp=AT, actor=agent(), message="created")],
            retired=retired,
        )

    alpha = template_named(uuid.UUID(int=1), "Alpha", False)
    other_alpha = template_named(uuid.UUID(int=2), "alpha", False)
    beta = template_named(uuid.UUID(int=3), "beta", False)
    gone = template_named(uuid.UUID(int=4), "Gamma", True)
    records = [beta, other_alpha, gone, alpha]
    assert [summary.id for summary in listed_templates(records, retired=False)] == [
        uuid.UUID(int=1),
        uuid.UUID(int=2),
        uuid.UUID(int=3),
    ]
    assert [summary.id for summary in listed_templates(records, retired=True)] == [uuid.UUID(int=4)]
