from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from ecosemantic.errors import Conflict, NotFound
from ecosemantic.model.entities import Actor
from ecosemantic.ports.reports import (
    DEFAULT_LOOK,
    AttributionBlock,
    ComparisonBlock,
    ContributionBlock,
    GateBlock,
    GateNotice,
    ListedReport,
    NamedGroup,
    NarrativeBlock,
    ReportBlock,
    ReportCover,
    ReportDocument,
    ReportLogEntry,
    ReportSummary,
    RollupBlock,
    SensitivityBlock,
    SourceRef,
    SourceTableBlock,
    StoredReport,
    aliases_of,
    by_update,
    held_report,
    moved_aliases,
    moved_report,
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
) -> ReportDocument:
    return ReportDocument(
        id=REPORT,
        title=title,
        sources=[source("mix"), source("grid")] if sources is None else sources,
        groups=[NamedGroup(id="results", title="Results", blocks=every_block())]
        if groups is None
        else groups,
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


def test_a_report_stated_with_no_look_and_no_cover_reads_with_both_defaults() -> None:
    held = report()
    assert held.look == DEFAULT_LOOK == "plain"
    assert held.cover == ReportCover()
    assert held.cover == ReportCover(client="", author="", version="", date="")


def test_a_report_holds_the_look_and_the_cover_it_names() -> None:
    held = ReportDocument(
        id=REPORT,
        title="Portfolio 2026",
        look="technical",
        cover=ReportCover(client="Acme", author="Carlos", version="1.0", date="2026-01-01"),
    )
    assert (held.look, held.cover.client, held.cover.version) == ("technical", "Acme", "1.0")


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


def test_a_rollup_names_no_alias_twice() -> None:
    with pytest.raises(ValidationError, match="a roll-up names mix twice"):
        RollupBlock(id="rollup", aliases=["mix", "mix"], method_id="gwp", by="source")


def test_a_gate_names_no_check_twice() -> None:
    with pytest.raises(ValidationError, match="a gate names hash_currency twice"):
        GateBlock(id="gate", checks=["hash_currency", "hash_currency"])


def test_a_gate_notice_holds_a_character_other_than_space() -> None:
    with pytest.raises(ValidationError, match="a gate notice holds no character other than"):
        GateNotice(text="   ")


def test_a_narrative_body_holds_a_character_other_than_space() -> None:
    with pytest.raises(ValidationError, match="a narrative body holds no character other than"):
        NarrativeBlock(id="prose", body=" ")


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
