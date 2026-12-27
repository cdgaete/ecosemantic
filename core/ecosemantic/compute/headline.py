"""The one number a headline block answers, and what it is per.

The figure is the score the engine answered under the block's method, times the source's
quantity as a table's cells are. What the result is per reads either in the words of a key the
author names, the source's quantity before it where that quantity is not one, or in the demand's
amount and the product's own name. A key the source lacks leaves the number answered and makes the
block partial, naming the key.
"""

from __future__ import annotations

from collections.abc import Sequence

from ecosemantic.compute.labels import short_label
from ecosemantic.compute.reports import (
    BlockCause,
    HydratedHeadline,
    HydratedSource,
    PrintedFact,
    Unstated,
    separate_notes,
    stated_metadata,
    taken_note,
)
from ecosemantic.compute.stages import StageSplit, taken_away
from ecosemantic.compute.words import printed_amount, printed_literal, printed_number, said
from ecosemantic.errors import Invalid
from ecosemantic.model.entities import Method
from ecosemantic.model.refs import DemandItem
from ecosemantic.ports.reports import KeyResultBlock, Language
from ecosemantic.ports.types import Score


def _stated(source: HydratedSource, key: str, language: Language) -> tuple[str, str | None]:
    """The words a source's metadata states under this key, a number printed as it stands, and why
    it states none: the source holds no such key, or holds no text and no number under it."""
    stated = stated_metadata(source, key)
    if isinstance(stated, Unstated):
        return "", stated.reason
    if isinstance(stated, str):
        return stated, None
    return printed_literal(stated, language), None


def _demand_amount(source: HydratedSource, items: Sequence[DemandItem]) -> float:
    """The amount the one item of a source's demand states; Invalid naming the source where the
    demand holds none or several items, whose products a per line cannot word as one."""
    if len(items) != 1:
        raise Invalid(
            f"the demand of {source.alias} holds {len(items)} items where a headline words one "
            "product"
        )
    return items[0].amount


def _named(value: str | None, what: str) -> str:
    """A word of the source a per line prints, refused where the source states none."""
    if value is None:
        raise Invalid(f"the source states no {what} to word its result per")
    return value


def _per_line(
    block: KeyResultBlock,
    source: HydratedSource,
    items: Sequence[DemandItem],
    language: Language,
) -> tuple[str, str | None]:
    """What the result is per, in the words of the key the block names, the multiple of the
    source's quantity before them where that quantity is not one, or in the demand's amount and
    the product's own name; with the reason the source states no such key."""
    if block.per is None:
        amount = _demand_amount(source, items) * source.quantity
        what = product_amount(
            amount,
            _named(source.unit, "unit"),
            _named(source.reference_product, "reference product"),
            language,
        )
        return said("per", language, what=what), None
    what, why = _stated(source, block.per, language)
    if why is not None:
        return "", why
    if source.quantity == 1:
        return said("per", language, what=what), None
    multiple = printed_amount(source.quantity, language)
    return said("per", language, what=said("multiple", language, n=multiple, what=what)), None


def product_amount(amount: float, unit: str, product: str, language: Language) -> str:
    """An amount of a product with its unit and product name, as a per line names one."""
    return f"{printed_amount(amount, language)} {unit} {product}"


def method_line(method: Method) -> str:
    """The method a result is read under: its family and the short label of its category, and the
    label alone where the category's label starts with the family's own name."""
    label = short_label(method)
    return label if label.startswith(method.impact_method) else f"{method.impact_method}: {label}"


def _unavailable(
    block: KeyResultBlock,
    causes: list[BlockCause],
    reason: str,
    separate: str = "",
) -> HydratedHeadline:
    """A headline that answers no number: the causes it names, and why it answers none."""
    return HydratedHeadline(
        kind=block.kind,
        id=block.id,
        title=block.title,
        state="unavailable",
        causes=causes,
        reason=reason,
        method_id=block.method_id,
        separate=separate,
    )


def headline_of(
    block: KeyResultBlock,
    source: HydratedSource,
    items: Sequence[DemandItem],
    score: Score | None,
    method: Method | None,
    language: Language,
    split: StageSplit | None,
) -> HydratedHeadline:
    """The number a source's score answers under the block's method, times the source's quantity,
    printed at the digits the block states, with what it is per, its case, its method
    and each fact its metadata states."""
    if source.state != "ok":
        return _unavailable(
            block, ["source_unread"], f"{source.alias} is {source.state}: {source.reason}"
        )
    if method is None:
        return _unavailable(
            block,
            ["method_missing"],
            f"the database of {source.alias} holds no method {block.method_id}",
        )
    if score is None:
        return _unavailable(
            block,
            ["score_missing"],
            f"the engine answered no score for {source.alias}:{block.method_id}",
        )
    if split is None:
        raise Invalid("a headline with a score reads no stage split")
    stage_split = split
    notes = separate_notes(stage_split, source.quantity, method.unit, block.digits, language)
    separate = " ".join(notes)
    taken = taken_away(stage_split)
    value = score.value * source.quantity
    per, per_missing = _per_line(block, source, items, language)
    facts: list[PrintedFact] = []
    missing = [] if per_missing is None else [per_missing]
    for fact in block.facts:
        stated, why = _stated(source, fact.key, language)
        if why is not None:
            missing.append(why)
            continue
        facts.append(PrintedFact(label=fact.label, value=stated))
    return HydratedHeadline(
        kind=block.kind,
        id=block.id,
        title=block.title,
        state="partial" if missing else "ok",
        causes=["metadata_missing"] if missing else [],
        reason="; ".join(missing) or None,
        method_id=block.method_id,
        value=value,
        unit=method.unit,
        printed=printed_number(value, block.digits, language),
        per=per,
        separate=separate,
        taken=taken_note(
            taken,
            source.quantity,
            method.unit,
            block.digits,
            language,
        ),
        case=source.label,
        method=method_line(method),
        facts=facts,
    )
