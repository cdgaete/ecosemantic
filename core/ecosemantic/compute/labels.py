"""The labels a report is read by: a method's short and full name, the columns of a table told
apart, a content hash shortened, and the name each source of a report is told apart by."""

from __future__ import annotations

import re
import uuid
from collections import Counter
from collections.abc import Mapping, Sequence

from ecosemantic.model.entities import Method
from ecosemantic.ports.reports import SourceRef

PARENTHESISED = re.compile(r"\(([^()]*)\)")
ACRONYM = re.compile(r"[A-Za-z0-9]*[A-Z][A-Za-z0-9]*")


def _acronym(indicator: str) -> str | None:
    """The first token in brackets of an indicator that is an acronym, and None where it holds
    none."""
    for token in PARENTHESISED.findall(indicator):
        if ACRONYM.fullmatch(token):
            return token
    return None


def short_label(method: Method) -> str:
    """A method's impact category, its first letter upper cased, and the acronym its indicator
    names in brackets where it names one."""
    category = f"{method.impact_category[:1].upper()}{method.impact_category[1:]}"
    acronym = _acronym(method.indicator)
    return category if acronym is None else f"{category}, {acronym}"


def full_label(method: Method) -> str:
    """A method's family, category and indicator, without the database they were read from."""
    return " > ".join(method.tuple[1:])


def column_labels(methods: Sequence[Method]) -> list[str]:
    """Each method's short label, told apart by its family where two methods share one, and by
    its full label where the family is shared too."""
    shorts = [short_label(method) for method in methods]
    shared = Counter(shorts)
    families = [
        f"{short} ({method.impact_method})" if shared[short] > 1 else short
        for short, method in zip(shorts, methods, strict=True)
    ]
    counts = Counter(families)
    return [
        full_label(method) if counts[label] > 1 else label
        for label, method in zip(families, methods, strict=True)
    ]


def short_hash(content_hash: str) -> str:
    """A content hash as the page prints it: its first six characters and its last four."""
    return f"{content_hash[:6]}…{content_hash[-4:]}"


def source_labels(sources: Sequence[SourceRef], names: Mapping[uuid.UUID, str]) -> dict[str, str]:
    """Each source's label, by alias: a source sharing its product system with another source of
    the sequence is labelled by its variant, or by its alias where it names none, and one alone on
    its system by the name the names mapping holds for it, or by its alias where it holds none."""
    shared = Counter(source.product_system_id for source in sources)
    return {
        source.alias: (source.variant or source.alias)
        if shared[source.product_system_id] > 1
        else names.get(source.product_system_id, source.alias)
        for source in sources
    }
