"""How a block's title cites figures: which terms it names, what it prints, and the pins a write
sets."""

from __future__ import annotations

from collections.abc import Mapping

from pydantic import BaseModel, Field

from ecosemantic.compute.narrative import (
    grade_staleness,
    moved_figures,
    moved_source_grade,
    moved_sources,
    pinned_of,
    placeholders,
    printed_value,
    term_value,
    unresolved,
)
from ecosemantic.compute.reports import (
    BlockCause,
    Cited,
    Held,
    MovedFigure,
    MovedSource,
    StalenessGrade,
)
from ecosemantic.errors import Invalid
from ecosemantic.ports.reports import Language, PinnedSource, ReportDocument, TitlePins


class TitleRead(BaseModel):
    """A block's title read against the report's values: what it prints, each term that does not
    resolve and why, the grade of its pinned figures and the figures that moved."""

    printed: str | None
    missing: list[str] = Field(default_factory=list)
    causes: list[BlockCause] = Field(default_factory=list)
    staleness: StalenessGrade
    moved: list[MovedFigure] = Field(default_factory=list)
    moved_sources: list[MovedSource] = Field(default_factory=list)


def cites(title: str) -> bool:
    """Whether a title cites any figure through a placeholder."""
    return bool(placeholders(title))


def with_printed_titles(
    document: ReportDocument, titles: Mapping[str, TitleRead]
) -> ReportDocument:
    """The document with each block's title its printed one, or none where its title does not
    resolve."""
    groups = [
        group.model_copy(
            update={
                "blocks": [
                    block.model_copy(update={"title": titles[block.id].printed or ""})
                    for block in group.blocks
                ]
            }
        )
        for group in document.groups
    ]
    return document.model_copy(update={"groups": groups})


def _resolved(
    title: str, values: Mapping[str, Held], language: Language
) -> tuple[dict[str, Cited], list[str], list[BlockCause]]:
    """Each cited term that resolves to its value, the terms that do not as verify_narrative
    words them, and the distinct causes."""
    terms: dict[str, Cited] = {}
    missing: list[str] = []
    causes: list[BlockCause] = []
    for placed in placeholders(title):
        why = unresolved(placed.term, values)
        if why is None:
            terms[placed.term.text] = term_value(placed.term, values, language)
        elif f"{placed.term.text}: {why.reason}" not in missing:
            missing.append(f"{placed.term.text}: {why.reason}")
            if why.cause not in causes:
                causes.append(why.cause)
    return terms, missing, causes


def title_of(
    title: str,
    values: Mapping[str, Held],
    pins: TitlePins | None,
    hashes: Mapping[str, str],
    sources: Mapping[str, PinnedSource],
    language: Language,
) -> TitleRead:
    """A title read against these values: itself when it cites nothing, each placeholder replaced
    by its figure printed with its term's digits when every term resolves, and unprinted with
    grade broken while one does not."""
    found = placeholders(title)
    if not found:
        return TitleRead(printed=title, staleness="none")
    terms, missing, causes = _resolved(title, values, language)
    pinned = {} if pins is None else pins.figures
    pinned_hashes = {} if pins is None else pins.hashes
    pinned_sources = {} if pins is None else pins.sources
    moved = moved_figures(pinned, terms)
    sources_moved = moved_sources(pinned_hashes, hashes, pinned_sources, sources)
    if missing:
        return TitleRead(
            printed=None,
            missing=missing,
            causes=causes,
            staleness="broken",
            moved=moved,
            moved_sources=sources_moved,
        )
    text = title
    for placed in reversed(found):
        value = terms[placed.term.text]
        printed = printed_value(value, placed.term.digits, language)
        text = f"{text[: placed.start]}{printed}{text[placed.end :]}"
    staleness = grade_staleness(pinned, terms)
    if moved_source_grade(sources_moved) == "review" and staleness == "none":
        staleness = "review"
    return TitleRead(
        printed=text,
        staleness=staleness,
        moved=moved,
        moved_sources=sources_moved,
    )


def pins_of(
    title: str,
    values: Mapping[str, Held],
    hashes: Mapping[str, str],
    sources: Mapping[str, PinnedSource],
    language: Language,
) -> TitlePins:
    """The pins a write of this title sets: each cited figure it resolves to, the hashes of the
    sources it was read from and what each source counted and per what it was stated. Invalid
    names every term that does not resolve."""
    if not cites(title):
        return TitlePins()
    terms, missing, _ = _resolved(title, values, language)
    if missing:
        raise Invalid("; ".join(missing))
    return TitlePins(
        figures={key: pinned_of(value) for key, value in terms.items()},
        hashes=dict(hashes),
        sources=dict(sources),
    )
