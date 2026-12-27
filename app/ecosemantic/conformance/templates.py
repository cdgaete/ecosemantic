"""The template port's contract. Subclass with a `templates` fixture that yields an empty
store."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from ecosemantic.errors import Conflict, NotFound
from ecosemantic.model.entities import Actor
from ecosemantic.ports.looks import LookSettings
from ecosemantic.ports.reports import (
    AttributionBlock,
    ComparisonBlock,
    ContributionBlock,
    GateBlock,
    KeyResultBlock,
    ModelGraphBlock,
    NarrativeBlock,
    ParameterTableBlock,
    ProductImageBlock,
    ReportLogEntry,
    RollupBlock,
    SensitivityBlock,
    SourceTableBlock,
    StageMatrixBlock,
)
from ecosemantic.ports.templates import (
    MonteCarloEntry,
    Outline,
    ReportTemplate,
    StageInputsEntry,
    StoredTemplate,
    TemplateEntry,
    TemplateGroup,
)

AGENT = Actor(kind="agent", id="claude")
AT = datetime(2030, 1, 1, 12, 0, tzinfo=UTC)
TEMPLATE = uuid.UUID("0f0e0d0c-0b0a-4908-8706-050403020100")
ALPHA = uuid.UUID(int=1)
ALPHA_OTHER = uuid.UUID(int=2)
BETA = uuid.UUID(int=3)
METHODS_HELD = ["IPCC 2021: fossil", "IPCC 2021: total", "IPCC 2021: biogenic"]


def entry_of(seq: int, *, at: datetime = AT) -> ReportLogEntry:
    """The write a template's log holds at this seq, dated a second after the one before it."""
    return ReportLogEntry(
        seq=seq,
        timestamp=at + timedelta(seconds=seq - 1),
        actor=AGENT,
        message=f"write {seq}",
    )


def every_entry() -> list[TemplateEntry]:
    """One entry of every block kind, and both entries that are not blocks, with their slots."""
    return [
        ComparisonBlock(
            id="matrix",
            aliases=["@base", "@cases"],
            method_ids=["@method1", "@method2"],
        ),
        RollupBlock(id="rollup", aliases=["@base", "@cases"], method_id="@method1", by="stage"),
        ContributionBlock(id="parts", alias="@base", method_id="@method1", by="process"),
        AttributionBlock(
            id="difference",
            base_alias="@base",
            other_alias="@case",
            method_id="@method2",
        ),
        SensitivityBlock(id="spread", alias="@base", mode="tornado"),
        GateBlock(id="gate", checks=["hash_currency"]),
        SourceTableBlock(id="sources"),
        StageMatrixBlock(
            id="stages",
            alias="@base",
            method_ids=["@method1", "@method2"],
        ),
        ParameterTableBlock(id="parameters", alias="@base"),
        KeyResultBlock(id="headline", alias="@base", method_id="@method1"),
        ModelGraphBlock(id="graph", alias="@base", method_id="@method1"),
        ProductImageBlock(id="picture", alt="Product"),
        NarrativeBlock(id="prose", body="The total is stated in the table."),
        MonteCarloEntry(id="draws", alias="@base"),
        StageInputsEntry(id="inputs", alias="@base", method_id="@method1"),
    ]


def template_of(
    template_id: uuid.UUID = TEMPLATE,
    *,
    name: str = "Client report",
    look: str = "editorial",
    settings: LookSettings | None = None,
    outline: Outline | None = None,
) -> ReportTemplate:
    """A report template holding every entry kind under the settings it names."""
    full = Outline(
        methods=METHODS_HELD,
        groups=[TemplateGroup(id="results", title="Results", entries=every_entry())],
    )
    return ReportTemplate(
        id=template_id,
        name=name,
        look=look,
        settings=LookSettings() if settings is None else settings,
        outline=full if outline is None else outline,
    )


def committed(
    document: ReportTemplate | None = None,
    *,
    writes: int = 1,
    retired: bool = False,
    at: datetime = AT,
) -> StoredTemplate:
    """A stored template of the document, its log holding the first `writes` writes from `at`."""
    held = template_of() if document is None else document
    return StoredTemplate(
        document=held,
        log=[entry_of(seq, at=at) for seq in range(1, writes + 1)],
        retired=retired,
    )


class TemplatesConformance:
    async def test_a_template_of_every_kind_reads_back_whole(self, templates) -> None:
        record = committed(template_of())
        await templates.commit(record, base=None)
        read = await templates.get(record.document.id)
        assert read == record
        assert [entry.kind for entry in read.document.outline.groups[0].entries] == [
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

    async def test_a_store_that_holds_nothing_lists_nothing_and_misses(self, templates) -> None:
        missing = uuid.uuid4()
        assert await templates.summaries(retired=False) == []
        assert await templates.summaries(retired=True) == []
        with pytest.raises(NotFound) as raised:
            await templates.get(missing)
        assert str(raised.value) == f"no report template {missing}"

    async def test_a_second_commit_with_no_base_or_a_stale_base_conflicts_and_keeps_all(
        self, templates
    ) -> None:
        first_document = template_of(name="Client report")
        first = committed(first_document)
        await templates.commit(first, base=None)
        with pytest.raises(Conflict) as raised:
            await templates.commit(committed(template_of(name="Other report")), base=None)
        assert str(raised.value) == (
            f"report template {TEMPLATE} is held already; a commit that names no base adds a new "
            "report template only"
        )
        stale = committed(template_of(name="Stale report"), writes=2)
        with pytest.raises(Conflict) as raised:
            await templates.commit(stale, base=2)
        assert str(raised.value) == (
            f"report template {TEMPLATE} changed since it was read; read it again"
        )
        assert await templates.get(TEMPLATE) == first
        assert await templates.revision(TEMPLATE, 1) == first_document
        with pytest.raises(NotFound):
            await templates.revision(TEMPLATE, 2)

    async def test_revision_one_answers_its_document_after_three_more_commits(
        self, templates
    ) -> None:
        documents = [template_of(name=f"Report {number}") for number in range(1, 5)]
        await templates.commit(committed(documents[0], writes=1), base=None)
        for seq in (2, 3, 4):
            await templates.commit(committed(documents[seq - 1], writes=seq), base=seq - 1)
        assert await templates.revision(TEMPLATE, 1) == documents[0]
        assert await templates.revision(TEMPLATE, 4) == documents[3]

    async def test_revisions_zero_and_past_the_last_raise(self, templates) -> None:
        await templates.commit(committed(template_of(), writes=2), base=None)
        for revision in (0, 3):
            with pytest.raises(NotFound) as raised:
                await templates.revision(TEMPLATE, revision)
            assert str(raised.value) == (f"no revision {revision} of report template {TEMPLATE}")

    async def test_a_retired_template_leaves_the_held_list_and_keeps_answering(
        self, templates
    ) -> None:
        document = template_of()
        record = committed(document, retired=True)
        await templates.commit(record, base=None)
        assert await templates.summaries(retired=False) == []
        assert [
            (summary.id, summary.name, summary.revision, summary.retired, summary.groups)
            for summary in await templates.summaries(retired=True)
        ] == [(TEMPLATE, "Client report", 1, True, ["Results"])]
        assert await templates.get(TEMPLATE) == record
        assert await templates.revision(TEMPLATE, 1) == document

    async def test_listings_order_by_name_without_case_and_id_on_a_tie(self, templates) -> None:
        alpha = committed(template_of(ALPHA, name="Alpha"))
        other_alpha = committed(template_of(ALPHA_OTHER, name="alpha"))
        beta = committed(template_of(BETA, name="Beta"))
        for record in (beta, other_alpha, alpha):
            await templates.commit(record, base=None)
        listed = await templates.summaries(retired=False)
        assert [summary.name for summary in listed] == ["Alpha", "alpha", "Beta"]
        assert [
            (summary.id, summary.name, summary.revision, summary.groups) for summary in listed
        ] == [
            (ALPHA, "Alpha", 1, ["Results"]),
            (ALPHA_OTHER, "alpha", 1, ["Results"]),
            (BETA, "Beta", 1, ["Results"]),
        ]
