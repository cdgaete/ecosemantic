from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from ecosemantic.compute.report_edits import with_group_changed
from ecosemantic.errors import Conflict, Invalid, NotFound
from ecosemantic.model.entities import Actor
from ecosemantic.ports.images import ReportImage
from ecosemantic.ports.looks import LookSettings
from ecosemantic.ports.reports import (
    DEFAULT_LOOK,
    AttributionBlock,
    CaseBand,
    ComparisonBlock,
    ContributionBlock,
    GateBlock,
    GateNotice,
    ListedReport,
    NamedGroup,
    NarrativeBlock,
    ParameterTableBlock,
    PinnedSource,
    ProductImageBlock,
    RankClaim,
    ReportBlock,
    ReportCover,
    ReportDocument,
    ReportedSeparately,
    ReportLogEntry,
    ReportSummary,
    RollupBlock,
    SectionNumber,
    SensitivityBlock,
    SignClaim,
    SourceRef,
    SourceTableBlock,
    StageMatrixBlock,
    StoredReport,
    TakenTemplate,
    aliases_of,
    by_update,
    held_report,
    moved_aliases,
    moved_report,
    next_entry,
    one_line,
    section_numbers,
    summary_of,
    twice,
)

REPORT = uuid.UUID("0f0e0d0c-0b0a-4908-8706-050403020100")
SYSTEM = uuid.UUID("1f1e1d1c-1b1a-4918-1716-151413121110")
OTHER = uuid.UUID("2f2e2d2c-2b2a-4928-2726-252423222120")
RUN = uuid.UUID("3f3e3d3c-3b3a-4938-3736-353433323130")
HASH = "a" * 64
AT = datetime(2026, 1, 1, tzinfo=UTC)


def agent() -> Actor:
    return Actor(kind="agent", id="pi", name="pi")


def source(alias: str = "mix", *, hashed: bool = True) -> SourceRef:
    return SourceRef(
        alias=alias,
        product_system_id=SYSTEM if alias == "mix" else OTHER,
        content_hash=HASH if hashed else None,
    )


def every_block() -> list[ReportBlock]:
    return [
        ComparisonBlock(id="matrix", aliases=["mix", "grid"], method_ids=["gwp", "water"]),
        RollupBlock(id="rollup", aliases=["mix", "grid"], method_id="gwp", by="stage"),
        ContributionBlock(id="parts", alias="mix", method_id="gwp", by="process"),
        AttributionBlock(id="difference", base_alias="mix", other_alias="grid", method_id="gwp"),
        SensitivityBlock(id="spread", alias="mix", mode="monte_carlo", run_id=RUN),
        GateBlock(id="gate", checks=["hash_currency", "source_states"]),
        SourceTableBlock(id="sources"),
        NarrativeBlock(id="prose", body="Together the sources emit {{total:rollup}}."),
    ]


def report(
    *,
    title: str = "Portfolio 2026",
    sources: list[SourceRef] | None = None,
    groups: list[NamedGroup] | None = None,
    settings: LookSettings | None = None,
    template: TakenTemplate | None = None,
) -> ReportDocument:
    return ReportDocument(
        id=REPORT,
        title=title,
        sources=[source("mix"), source("grid")] if sources is None else sources,
        groups=[NamedGroup(id="results", title="Results", blocks=every_block())]
        if groups is None
        else groups,
        settings=LookSettings() if settings is None else settings,
        template=template,
    )


def stored(document: ReportDocument | None = None) -> StoredReport:
    return StoredReport(
        document=report() if document is None else document,
        log=[
            ReportLogEntry(seq=1, timestamp=AT, actor=agent(), message="wrote the report"),
            ReportLogEntry(
                seq=2,
                timestamp=AT + timedelta(seconds=1),
                actor=agent(),
                message="added the results group",
            ),
        ],
    )


def taken(
    look: str = "editorial",
    settings: LookSettings | None = None,
) -> TakenTemplate:
    return TakenTemplate(
        id=OTHER,
        revision=1,
        name="Firm report",
        look=look,
        settings=LookSettings() if settings is None else settings,
    )


def test_a_report_holds_its_sources_and_every_block_kind() -> None:
    held = report()
    assert [held_source.alias for held_source in held.sources] == ["mix", "grid"]
    assert [block.kind for block in held.blocks()] == [
        "comparison_matrix",
        "portfolio_rollup",
        "contribution",
        "difference_attribution",
        "sensitivity",
        "compliance_gate",
        "source_table",
        "narrative",
    ]


def test_a_report_that_states_no_look_draws_plain_and_holds_a_default_cover() -> None:
    held = report()
    assert held.look is None
    assert held.drawn_look() == DEFAULT_LOOK == "plain"
    assert held.drawn_settings() == LookSettings()
    assert held.cover == ReportCover()
    assert held.cover == ReportCover(client="", author="", version="", date="")


def test_a_report_with_no_look_and_a_template_draws_the_template_look() -> None:
    held = report()
    held.template = taken(look="editorial")
    assert held.drawn_look() == "editorial"


def test_look_under_answers_plain_without_a_template_whatever_look_is_stated() -> None:
    held = report()
    assert held.look_under() == "plain"
    held.look = "technical"
    assert held.look_under() == "plain"


def test_look_under_answers_the_template_look_whatever_look_is_stated() -> None:
    held = report()
    held.template = taken(look="editorial")
    assert held.look_under() == "editorial"
    held.look = "technical"
    assert held.look_under() == "editorial"


def test_a_report_stating_plain_over_a_template_draws_plain() -> None:
    held = report()
    held.look = "plain"
    held.template = taken(look="editorial")
    assert held.drawn_look() == "plain"


def test_a_report_draws_its_own_settings_over_the_template_settings() -> None:
    held = report()
    held.settings = LookSettings(paper="letter", margins="wide")
    held.template = taken(settings=LookSettings(text_size="large", margins="narrow"))
    drawn = held.drawn_settings()
    assert drawn.paper == "letter"
    assert drawn.text_size == "large"
    assert drawn.margins == "wide"


def test_a_stored_report_with_no_look_settings_or_template_draws_plain() -> None:
    held = ReportDocument.model_validate(
        {
            "id": str(REPORT),
            "title": "Portfolio 2026",
            "sources": [{"alias": "mix", "product_system_id": str(SYSTEM), "content_hash": HASH}],
        }
    )
    assert held.drawn_look() == "plain"
    assert held.drawn_settings() == LookSettings()


def test_a_taken_template_revision_is_at_least_one() -> None:
    with pytest.raises(ValidationError):
        TakenTemplate(
            id=OTHER,
            revision=0,
            name="Firm report",
            look="editorial",
            settings=LookSettings(),
        )


def test_a_report_holds_the_look_and_the_cover_it_names() -> None:
    held = ReportDocument(
        id=REPORT,
        title="Portfolio 2026",
        look="technical",
        cover=ReportCover(client="Acme", author="Carlos", version="1.0", date="2026-01-01"),
    )
    assert (held.look, held.cover.client, held.cover.version) == ("technical", "Acme", "1.0")


def test_a_stored_report_of_no_language_and_no_label_reads_as_english_with_empty_labels() -> None:
    held = ReportDocument.model_validate(
        {
            "id": str(REPORT),
            "title": "Portfolio 2026",
            "sources": [{"alias": "mix", "product_system_id": str(SYSTEM), "content_hash": HASH}],
        }
    )
    assert held.language == "en"
    assert held.source("mix").label == ""


def test_a_report_look_is_a_name() -> None:
    with pytest.raises(ValidationError, match="a look must match"):
        ReportDocument(id=REPORT, title="Portfolio 2026", look="Sepia")


def test_a_cover_holds_no_field_beyond_the_four_it_names() -> None:
    with pytest.raises(ValidationError, match="logo"):
        ReportCover(client="Acme", logo="acme.png")


def test_a_source_alias_matches_a_name() -> None:
    with pytest.raises(ValidationError, match="a source alias must match"):
        SourceRef(alias="Mix", product_system_id=SYSTEM, content_hash=HASH)


def test_a_source_role_matches_a_name_when_it_is_given() -> None:
    with pytest.raises(ValidationError, match="a source role must match"):
        SourceRef(alias="mix", product_system_id=SYSTEM, content_hash=HASH, role="Main")


def test_a_source_reports_separately_what_the_model_allows() -> None:
    assert (
        SourceRef(alias="mix", product_system_id=SYSTEM, content_hash=HASH).reported_separately
        is None
    )
    choice = ReportedSeparately(avoided_products=True, stages=["D"], label="D")
    held = SourceRef(
        alias="mix", product_system_id=SYSTEM, content_hash=HASH, reported_separately=choice
    )
    assert held.reported_separately == choice


def test_reported_separately_stages_are_distinct_and_spoken() -> None:
    with pytest.raises(ValidationError, match="names D twice"):
        ReportedSeparately(stages=["D", "D"])
    with pytest.raises(ValidationError, match="holds no character other than space"):
        ReportedSeparately(stages=[" "])


def test_reported_separately_label_is_one_line_and_not_blank_where_given() -> None:
    assert ReportedSeparately().label == ""
    assert ReportedSeparately(label="D").label == "D"
    with pytest.raises(ValidationError, match="holds one line"):
        ReportedSeparately(label="one\ntwo")
    with pytest.raises(ValidationError, match="holds no character other than space"):
        ReportedSeparately(label="   ")
    with pytest.raises(ValidationError, match="extra_forbidden"):
        ReportedSeparately.model_validate({"avoided_products": True, "apart": []})


def test_one_line_takes_a_spoken_single_line_and_refuses_a_blank_or_broken_one() -> None:
    assert one_line("D", "a label") == "D"
    with pytest.raises(ValueError, match="a label holds no character other than space"):
        one_line("   ", "a label")
    with pytest.raises(ValueError, match="a label holds one line"):
        one_line("one\ntwo", "a label")
    with pytest.raises(ValueError, match="a label holds one line"):
        one_line("one\rtwo", "a label")


def test_the_label_validators_keep_their_name() -> None:
    assert StageMatrixBlock._labels_are_spoken.__name__ == "_labels_are_spoken"
    assert ParameterTableBlock._labels_are_spoken.__name__ == "_labels_are_spoken"


def test_a_pinned_source_holds_what_it_counted_and_reported_separately() -> None:
    pinned = PinnedSource(avoided_products=True, stages=["D"], label="D")
    assert (pinned.avoided_products, pinned.stages, pinned.label) == (True, ["D"], "D")


@pytest.mark.parametrize("quantity", [0.0, -1.0, float("inf"), float("nan")])
def test_a_source_quantity_is_finite_and_greater_than_zero(quantity: float) -> None:
    with pytest.raises(ValidationError, match="finite and greater than 0"):
        SourceRef(alias="mix", product_system_id=SYSTEM, content_hash=HASH, quantity=quantity)


def test_a_block_id_matches_a_name() -> None:
    with pytest.raises(ValidationError, match="a block id must match"):
        SourceTableBlock(id="Sources")
    with pytest.raises(ValidationError, match="a block id must match"):
        ComparisonBlock(id="Matrix", aliases=["mix"], method_ids=["gwp"])


def test_a_group_id_matches_a_name() -> None:
    with pytest.raises(ValidationError, match="a group id must match"):
        NamedGroup(id="Results", title="Results")


def test_a_block_shows_as_the_form_its_kind_defaults_to() -> None:
    assert ComparisonBlock(id="matrix", aliases=["mix"], method_ids=["gwp"]).show_as == "table"
    assert ContributionBlock(id="parts", alias="mix", method_id="gwp", by="process").show_as == (
        "chart"
    )


def test_a_block_shows_as_one_of_the_forms_it_may_name() -> None:
    with pytest.raises(ValidationError, match="show_as"):
        ContributionBlock(id="parts", alias="mix", method_id="gwp", by="process", show_as="bars")


def test_every_block_kind_is_full_width_where_it_names_none() -> None:
    assert [block.width for block in every_block()] == ["full"] * 8


def test_a_group_holds_no_layout() -> None:
    with pytest.raises(ValidationError, match="layout"):
        NamedGroup(id="results", title="Results", layout="grid")


def test_a_report_refuses_a_second_opening() -> None:
    opening = NamedGroup(id="opening", title="Page 1", place="opening")
    front = NamedGroup(id="front", title="Front", place="opening")
    with pytest.raises(ValidationError, match="the report holds two openings, opening and front"):
        report(groups=[opening, front])


def test_a_report_refuses_an_opening_that_does_not_stand_first() -> None:
    groups = [NamedGroup(id="results", title="Results")]
    groups.append(NamedGroup(id="opening", title="Page 1", place="opening"))
    with pytest.raises(ValidationError, match="the opening opening stands first"):
        report(groups=groups)


def test_a_group_stating_no_place_reads_as_a_section() -> None:
    held = ReportDocument.model_validate(
        {
            "id": str(REPORT),
            "title": "Portfolio 2026",
            "groups": [{"id": "results", "title": "Results"}],
        }
    )
    assert held.group("results").place == "section"


def test_a_summary_numbers_its_sections_from_one_and_leaves_the_opening_unnumbered() -> None:
    groups = [
        NamedGroup(id="front", title="Page 1", place="opening"),
        NamedGroup(id="one", title="One"),
        NamedGroup(id="two", title="Two"),
    ]
    summary = summary_of(stored(report(groups=groups)))
    assert [group.number for group in summary.groups] == [None, "1", "2"]


def test_a_gate_requires_metadata_keys_of_a_name() -> None:
    with pytest.raises(ValidationError, match="the role Main of a gate must match"):
        GateBlock(id="gate", checks=["required_metadata"], required_metadata={"Main": ["owner"]})


def test_a_gate_requires_a_key_of_every_role() -> None:
    with pytest.raises(ValidationError, match="the role client of a gate requires no key"):
        GateBlock(id="gate", checks=["required_metadata"], required_metadata={"client": []})


def test_a_comparison_names_no_alias_twice() -> None:
    with pytest.raises(ValidationError, match="a comparison names mix twice"):
        ComparisonBlock(id="matrix", aliases=["mix", "mix"], method_ids=["gwp"])


def test_a_comparison_names_no_method_twice() -> None:
    with pytest.raises(ValidationError, match="a comparison of methods names gwp twice"):
        ComparisonBlock(id="matrix", aliases=["mix"], method_ids=["gwp", "gwp"])


def test_a_comparison_s_defaults_hold_no_base_no_bands_and_the_given_order() -> None:
    block = ComparisonBlock(id="matrix", aliases=["mix"], method_ids=["gwp"])
    assert (block.base, block.bands, block.order) == (None, [], "given")


def test_a_comparison_names_a_base_it_lists() -> None:
    with pytest.raises(ValidationError, match="other"):
        ComparisonBlock(id="matrix", aliases=["mix"], method_ids=["gwp"], base="other")


def test_a_comparison_names_the_aliases_its_bands_hold() -> None:
    band = CaseBand(title="Suppliers", aliases=["other"])
    with pytest.raises(ValidationError, match="other"):
        ComparisonBlock(
            id="matrix",
            aliases=["mix"],
            method_ids=["gwp"],
            base="mix",
            bands=[band],
        )


def test_a_comparison_puts_an_alias_in_one_band_only() -> None:
    bands = [
        CaseBand(title="One", aliases=["mix"]),
        CaseBand(title="Two", aliases=["mix"]),
    ]
    with pytest.raises(ValidationError, match="mix"):
        ComparisonBlock(
            id="matrix",
            aliases=["mix", "grid"],
            method_ids=["gwp"],
            base="mix",
            bands=bands,
        )


def test_a_comparison_names_bands_only_with_a_base() -> None:
    band = CaseBand(title="Contracts", aliases=["mix"])
    with pytest.raises(ValidationError, match="Contracts"):
        ComparisonBlock(id="matrix", aliases=["mix"], method_ids=["gwp"], bands=[band])


def test_a_band_title_is_spoken() -> None:
    with pytest.raises(ValidationError, match="a band title holds no character other than space"):
        CaseBand(title="   ", aliases=["mix"])


def test_a_band_holds_at_least_one_alias() -> None:
    with pytest.raises(ValidationError):
        CaseBand(title="Contracts", aliases=[])


def test_a_band_names_no_alias_twice() -> None:
    with pytest.raises(ValidationError, match="a band names mix twice"):
        CaseBand(title="Contracts", aliases=["mix", "mix"])


def test_a_band_may_hold_the_base() -> None:
    band = CaseBand(title="Contracts", aliases=["mix", "grid"])
    block = ComparisonBlock(
        id="matrix",
        aliases=["mix", "grid"],
        method_ids=["gwp"],
        base="mix",
        bands=[band],
    )
    assert block.base == "mix" and block.bands == [band]


def test_a_rollup_names_no_alias_twice() -> None:
    with pytest.raises(ValidationError, match="a roll-up names mix twice"):
        RollupBlock(id="rollup", aliases=["mix", "mix"], method_id="gwp", by="source")


def test_a_gate_names_no_check_twice() -> None:
    with pytest.raises(ValidationError, match="a gate names hash_currency twice"):
        GateBlock(id="gate", checks=["hash_currency", "hash_currency"])


def test_a_gate_notice_holds_a_character_other_than_space() -> None:
    with pytest.raises(ValidationError, match="a gate notice holds no character other than"):
        GateNotice(text="   ")


def test_a_narrative_holds_a_body_or_a_prompt_for_one() -> None:
    with pytest.raises(ValidationError, match="a narrative holds a body, or a prompt for one"):
        NarrativeBlock(id="prose")


def test_a_narrative_body_of_spaces_is_refused_in_the_words_it_was() -> None:
    with pytest.raises(
        ValidationError, match="a narrative body holds no character other than space"
    ):
        NarrativeBlock(id="prose", body=" ")


def test_a_narrative_prompt_of_spaces_is_refused() -> None:
    with pytest.raises(ValidationError, match="a prompt holds no character other than space"):
        NarrativeBlock(id="prose", prompt=" ")


def test_a_narrative_holds_a_body_or_a_prompt_never_both() -> None:
    with pytest.raises(ValidationError, match="a narrative holds a body or a prompt, never both"):
        NarrativeBlock(id="prose", body="The mix.", prompt="Write about the mix.")


def test_a_narrative_prompt_cites_no_figure() -> None:
    with pytest.raises(ValidationError, match="a prompt cites no figure"):
        NarrativeBlock(id="prose", prompt="Write {{score:mix:gwp}} here.")


@pytest.mark.parametrize(
    "fields",
    [
        {"declared_ranks": [RankClaim(order="descending", terms=["a", "b"])]},
        {"declared_signs": [SignClaim(term="score:mix:gwp", sign="positive")]},
        {"pinned": {"score:mix:gwp": 1.0}},
        {"pinned_hashes": {"mix": HASH}},
        {"pinned_sources": {"mix": PinnedSource(label="Mix")}},
    ],
)
def test_a_narrative_prompt_declares_no_claim_and_pins_no_figure(fields: dict) -> None:
    with pytest.raises(ValidationError, match="a prompt declares no claim and pins no figure"):
        NarrativeBlock(id="prose", prompt="Write about the mix.", **fields)


def test_a_stored_narrative_without_a_prompt_reads_with_an_empty_prompt() -> None:
    block = NarrativeBlock.model_validate_json('{"id": "prose", "body": "The mix."}')
    assert (block.body, block.prompt) == ("The mix.", "")


def test_a_monte_carlo_sensitivity_names_the_run_it_reads() -> None:
    with pytest.raises(ValidationError, match="a monte_carlo sensitivity names the run_id"):
        SensitivityBlock(id="spread", alias="mix", mode="monte_carlo")


def test_a_sensitivity_of_another_mode_names_no_run() -> None:
    with pytest.raises(ValidationError, match="a tornado sensitivity names no run_id"):
        SensitivityBlock(id="spread", alias="mix", mode="tornado", run_id=RUN)


@pytest.mark.parametrize("title", ["", " ", "\t"])
def test_a_group_title_holds_a_character_other_than_space(title: str) -> None:
    with pytest.raises(ValidationError, match="a group title holds no character other than"):
        NamedGroup(id="results", title=title)


@pytest.mark.parametrize("title", ["", " --- ", "!!"])
def test_a_report_title_holds_a_letter_or_a_digit(title: str) -> None:
    with pytest.raises(ValidationError, match="a report title holds a letter or a digit"):
        report(title=title)


def test_a_report_names_each_source_once() -> None:
    with pytest.raises(ValidationError, match="the report names source mix twice"):
        report(sources=[source("mix"), source("mix")])


def test_every_source_of_a_report_names_a_content_hash() -> None:
    with pytest.raises(ValidationError, match="source mix names no content hash"):
        report(sources=[source("mix", hashed=False)])


def test_a_report_names_each_group_once() -> None:
    group = NamedGroup(id="results", title="Results")
    with pytest.raises(ValidationError, match="the report names group results twice"):
        report(groups=[group, group])


def test_a_report_names_each_block_once_across_its_groups() -> None:
    first = NamedGroup(id="first", title="First", blocks=[SourceTableBlock(id="sources")])
    second = NamedGroup(id="second", title="Second", blocks=[SourceTableBlock(id="sources")])
    with pytest.raises(ValidationError, match="the report names block sources twice"):
        report(groups=[first, second])


def test_a_block_names_only_the_sources_the_report_holds() -> None:
    group = NamedGroup(
        id="results",
        title="Results",
        blocks=[ContributionBlock(id="parts", alias="grid", method_id="gwp", by="stage")],
    )
    with pytest.raises(
        ValidationError, match="block parts names source grid, which the report holds not"
    ):
        report(sources=[source("mix")], groups=[group])


def test_a_report_log_holds_its_seqs_in_order() -> None:
    with pytest.raises(ValidationError, match="a report log holds seqs 1 to 1 in order"):
        StoredReport(
            document=report(),
            log=[ReportLogEntry(seq=2, timestamp=AT, actor=agent(), message="wrote")],
        )


def test_next_entry_dates_now_and_counts_from_one() -> None:
    before = datetime.now(UTC)
    first = next_entry([], agent(), "created the report")
    after = datetime.now(UTC)
    assert (first.seq, first.actor, first.message) == (1, agent(), "created the report")
    assert before <= first.timestamp <= after
    second = next_entry([first], agent(), "changed the report")
    assert second.seq == 2


def test_aliases_of_answers_every_kind() -> None:
    assert [aliases_of(block) for block in every_block()] == [
        ["mix", "grid"],
        ["mix", "grid"],
        ["mix"],
        ["mix", "grid"],
        ["mix"],
        [],
        [],
        [],
    ]


def test_a_report_answers_its_source_group_and_block_by_name() -> None:
    held = report()
    assert held.source("mix").product_system_id == SYSTEM
    assert held.group("results").title == "Results"
    group, block = held.block("parts")
    assert group.id == "results"
    assert block.kind == "contribution"


def test_a_report_refuses_a_source_group_or_block_it_holds_not() -> None:
    held = report()
    with pytest.raises(NotFound, match=f"report {REPORT} holds no source gas"):
        held.source("gas")
    with pytest.raises(NotFound, match=f"report {REPORT} holds no group summary"):
        held.group("summary")
    with pytest.raises(NotFound, match=f"report {REPORT} holds no block matrix_two"):
        held.block("matrix_two")


def test_a_stored_report_counts_its_log_and_summarises_itself() -> None:
    record = stored()
    assert record.seq == 2
    summary = summary_of(record)
    assert summary.id == REPORT
    assert summary.title == "Portfolio 2026"
    assert summary.seq == 2
    assert summary.updated_at == AT + timedelta(seconds=1)
    assert summary.updated_by == agent()
    assert [group.id for group in summary.groups] == ["results"]
    assert summary.block_count == 8


def test_a_summary_numbers_its_groups_from_one() -> None:
    groups = [NamedGroup(id="one", title="One"), NamedGroup(id="two", title="Two")]
    summary = summary_of(stored(report(groups=groups)))
    assert [group.number for group in summary.groups] == ["1", "2"]


def appendix_groups() -> list[NamedGroup]:
    return [
        NamedGroup(id="opening", title="Page 1", place="opening"),
        NamedGroup(id="a", title="A"),
        NamedGroup(id="b", title="B"),
        NamedGroup(id="c", title="C"),
        NamedGroup(id="d", title="D"),
    ]


def test_the_appendix_letters_from_the_group_it_names_and_counters_before_it() -> None:
    numbers = section_numbers(appendix_groups(), "c")
    assert numbers == {
        "opening": SectionNumber(None, False),
        "a": SectionNumber("1", False),
        "b": SectionNumber("2", False),
        "c": SectionNumber("A", True),
        "d": SectionNumber("B", True),
    }


def test_an_appendix_none_or_held_by_no_group_letters_nothing() -> None:
    expected = {
        "opening": SectionNumber(None, False),
        "a": SectionNumber("1", False),
        "b": SectionNumber("2", False),
        "c": SectionNumber("3", False),
        "d": SectionNumber("4", False),
    }
    assert section_numbers(appendix_groups(), None) == expected
    assert section_numbers(appendix_groups(), "missing") == expected


def test_twenty_eight_lettered_groups_end_at_ab() -> None:
    groups = [NamedGroup(id=f"g{index}", title=f"G{index}") for index in range(28)]
    numbers = section_numbers(groups, "g0")
    assert [numbers[group.id].printed for group in groups][:2] == ["A", "B"]
    assert numbers["g25"].printed == "Z"
    assert numbers["g27"].printed == "AB"
    assert all(numbers[group.id].appendix for group in groups)


def test_a_summary_letters_its_appendix_from_its_own_or_its_template_s_settings() -> None:
    groups = [NamedGroup(id="one", title="One"), NamedGroup(id="two", title="Two")]
    own = summary_of(stored(report(groups=groups, settings=LookSettings(appendix="two"))))
    assert [group.number for group in own.groups] == ["1", "A"]
    template = summary_of(
        stored(
            report(
                groups=groups,
                template=taken(settings=LookSettings(appendix="two")),
            )
        )
    )
    assert [group.number for group in template.groups] == ["1", "A"]


def test_a_report_refuses_its_own_settings_naming_its_opening_as_the_appendix() -> None:
    groups = appendix_groups()
    with pytest.raises(
        ValidationError, match="the appendix starts at a section, and opening is the opening"
    ):
        report(groups=groups, settings=LookSettings(appendix="opening"))


def test_changing_a_group_the_appendix_starts_at_into_the_opening_is_refused() -> None:
    groups = [NamedGroup(id=one, title=one.upper()) for one in ("a", "b", "c", "d")]
    held = report(groups=groups, settings=LookSettings(appendix="c"))
    with pytest.raises(Invalid, match="the appendix starts at a section, and c is the opening"):
        with_group_changed(held, "c", None, None, None, "opening")


def test_a_template_may_name_its_opening_as_the_appendix_and_letters_nothing_after_it() -> None:
    held = report(
        groups=appendix_groups(),
        template=taken(settings=LookSettings(appendix="opening")),
    )
    summary = summary_of(stored(held))
    assert [group.number for group in summary.groups] == [None, "1", "2", "3", "4"]


def test_a_listed_report_names_the_sources_whose_system_moved_past_its_pin() -> None:
    current = SourceRef(alias="current", product_system_id=SYSTEM, content_hash=HASH)
    elsewhere = SourceRef(alias="elsewhere", product_system_id=OTHER, content_hash=HASH)
    absent = SourceRef(alias="absent", product_system_id=uuid.UUID(int=9), content_hash=HASH)
    hashes = {SYSTEM: HASH, OTHER: "b" * 64}
    assert moved_aliases([current, elsewhere, absent], hashes) == ["elsewhere", "absent"]
    assert moved_aliases([current], hashes) == []
    assert moved_aliases([], hashes) == []
    summary = summary_of(stored())
    listed = ListedReport(**summary.model_dump(), moved=moved_aliases([current], hashes))
    assert (listed.title, listed.moved) == ("Portfolio 2026", [])


def test_listings_stand_newest_first_the_id_breaking_a_tie() -> None:
    def listing(ident: int, at: datetime) -> ReportSummary:
        return ReportSummary(
            id=uuid.UUID(int=ident),
            title="Portfolio",
            seq=1,
            updated_at=at,
            updated_by=agent(),
            sources=[],
            groups=[],
            block_count=0,
        )

    low, high, later = listing(1, AT), listing(2, AT), listing(0, AT + timedelta(seconds=1))
    assert by_update([low, later, high]) == [later, high, low]


def test_every_block_kind_reads_back_from_json() -> None:
    held = report()
    read = ReportDocument.model_validate_json(held.model_dump_json())
    assert [block.kind for block in read.blocks()] == [block.kind for block in held.blocks()]
    assert read == held


def test_a_contribution_block_takes_every_decomposition_and_a_sankey() -> None:
    for view in ["process", "path", "flow", "stage", "sankey"]:
        held = ContributionBlock(id="parts", alias="mix", method_id="gwp", by=view)
        assert held.by == view
    with pytest.raises(ValidationError):
        ContributionBlock.model_validate(
            {"id": "parts", "alias": "mix", "method_id": "gwp", "by": "waterfall"}
        )


def test_the_refusals_name_the_report_and_the_read_they_depend_on() -> None:
    assert str(moved_report(REPORT)) == f"report {REPORT} changed since it was read; read it again"
    assert str(held_report(REPORT)) == (
        f"report {REPORT} is held already; a commit that names no base adds a new report only"
    )
    assert isinstance(moved_report(REPORT), Conflict)


def test_twice_names_the_first_value_that_stands_twice_and_none_when_each_stands_once() -> None:
    assert twice(["mix", "grid", "mix", "grid"]) == "mix"
    assert twice(["mix", "grid"]) is None
    assert twice([]) is None


def test_a_product_image_block_names_the_words_a_reader_hears_and_its_credit() -> None:
    block = ProductImageBlock(id="shot", title="The product", alt="a red square")
    assert (block.kind, block.width, block.credit) == ("product_image", "full", "")
    assert aliases_of(block) == []
    with pytest.raises(ValidationError, match="alt holds no character other than space"):
        ProductImageBlock(id="shot", alt="  ")
    with pytest.raises(ValidationError, match="a block id must match"):
        ProductImageBlock(id="Shot", alt="a red square")


def test_a_report_holds_an_image_only_for_a_block_that_holds_one() -> None:
    block = ProductImageBlock(id="shot", alt="a red square")
    image = ReportImage(kind="png", sha256="a" * 64, width=4, height=4)
    held = report(
        groups=[NamedGroup(id="opening", title="Opening", place="opening", blocks=[block])]
    )
    pictures = held.model_copy(update={"images": {"shot": image}})
    assert ReportDocument.model_validate(pictures.model_dump()).images == {"shot": image}
    with pytest.raises(ValidationError, match="holds an image for block shot"):
        ReportDocument.model_validate({**report().model_dump(), "images": {"shot": image}})


def test_a_report_refuses_a_title_pin_for_a_block_it_holds_not() -> None:
    pinned = {**report().model_dump(), "title_pins": {"missing": {"figures": {}, "hashes": {}}}}
    with pytest.raises(ValidationError, match="holds a title pin for block missing"):
        ReportDocument.model_validate(pinned)
