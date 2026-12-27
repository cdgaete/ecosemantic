"""The labels a report is read by and the keys it cites them under: a method's short and full
name, the columns of a table told apart, a content hash shortened, the name each source of a
report is told apart by, and the key of a row or of a life-cycle stage."""

from __future__ import annotations

import re
import uuid
from collections import Counter
from collections.abc import Mapping, Sequence

from ecosemantic.compute.words import STAGE_MODULES, WORDS, said
from ecosemantic.model.entities import Method
from ecosemantic.model.refs import slug
from ecosemantic.ports.reports import Language, SourceRef

NO_STAGE_KEY = "no_stage"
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


def row_key(identifier: str) -> str:
    """The key a row is cited by: the identifier as a slug, and `row` where it holds no letter or
    digit."""
    return slug(identifier, "_") or "row"


def avoided_word(stage: str) -> bool:
    """Whether a stage carries the word avoided products is read by in any language."""
    return stage in WORDS["avoided_products"].values()


def stage_key(stage: str | None) -> str:
    """The key a stage's node is held by, `no_stage` for the processes stating no stage and
    `avoided_products` for the word avoided products is read by in any language."""
    if stage is None:
        return NO_STAGE_KEY
    if avoided_word(stage):
        return "avoided_products"
    return row_key(stage)


def stage_label(stage: str | None, language: Language) -> str:
    """The label a stage's node states."""
    return said("no_stage", language) if stage is None else stage


def explained_stages(stages: Sequence[str | None], language: Language) -> list[str]:
    """The labels of a decomposition's stages for a reader of a chat: a stage named by a module
    code, or by a range of them written with either dash, followed by what the code stands for,
    and any other as its author wrote it. `D` is a code beside another one alone, being a letter
    an author may count stages with. A report prints `stage_label`, the bare code its readers
    look for."""
    labels = [stage_label(stage, language) for stage in stages]
    modules = [STAGE_MODULES.get(label.replace("\u2013", "-")) for label in labels]
    coded = any(
        module is not None and label != "D" for label, module in zip(labels, modules, strict=True)
    )
    return [
        f"{label} · {module[language]}" if module is not None and coded else label
        for label, module in zip(labels, modules, strict=True)
    ]


def separate_label(stage: str | None, language: Language) -> str:
    """The label a part reported separately states: its stage's label and the words for reported
    separately."""
    return said("separate_row", language, stage=stage_label(stage, language))


def distinct_keys(keys: Sequence[str]) -> list[str]:
    """The keys with those two of them that share one told apart: the first of a key keeps it and
    each later one takes the suffix `_2`, `_3` and so on, in order."""
    counts: dict[str, int] = {}
    for key in keys:
        counts[key] = counts.get(key, 0) + 1
    taken: dict[str, int] = {}
    answer: list[str] = []
    for key in keys:
        if counts[key] == 1:
            answer.append(key)
            continue
        taken[key] = taken.get(key, 0) + 1
        order = taken[key]
        answer.append(key if order == 1 else f"{key}_{order}")
    return answer


def short_hash(content_hash: str) -> str:
    """A content hash as the page prints it: its first six characters and its last four."""
    return f"{content_hash[:6]}…{content_hash[-4:]}"


def source_labels(sources: Sequence[SourceRef], names: Mapping[uuid.UUID, str]) -> dict[str, str]:
    """Each source's label, by alias: its own label where it holds one, else its variant, else the
    name the names mapping holds for its system, else its alias; two sources answering one label
    are each told apart by their alias in brackets."""
    found = {
        source.alias: source.label
        or source.variant
        or names.get(source.product_system_id)
        or source.alias
        for source in sources
    }
    shared = Counter(found.values())
    return {
        source.alias: f"{found[source.alias]} ({source.alias})"
        if shared[found[source.alias]] > 1
        else found[source.alias]
        for source in sources
    }
