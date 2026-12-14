"""The placeholder grammar a narrative cites its figures through.

A narrative types no figure: each one stands in its body as a placeholder, `{{term}}`, which the
server resolves from the values a hydrated report holds. A term is a ref, or an operator over two
refs, and the suffix `|N` states the significant figures it renders with.

The rest of the module reads such a narrative against those values: it resolves each term, names
why one does not resolve, finds the numbers the prose types rather than cites, checks the ranks and
signs it declares, and grades how far its pinned figures and the hashes of the sources they were
read from have moved.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from collections.abc import Mapping
from typing import Literal, cast, get_args

from pydantic import BaseModel, ConfigDict

from ecosemantic.compute.reports import (
    DIGITS,
    BareNumberFinding,
    MovedFigure,
    MovedSource,
    NarrativeCheck,
    PlaceholderValue,
    StalenessGrade,
    rendered,
)
from ecosemantic.errors import Invalid
from ecosemantic.model.entities import NAME_RE
from ecosemantic.ports.reports import (
    NarrativeBlock,
    RankOrder,
    ReportBlock,
    ReportDocument,
    Sign,
    aliases_of,
)

Operator = Literal["sum", "difference", "percent", "change", "factor"]
RefKind = Literal["score", "part", "share", "total"]
REVIEW_SHIFT = 0.01
REWRITE_SHIFT = 0.10
SHARE_BANDS = (1.0, 5.0, 10.0, 25.0, 50.0, 75.0)

_METHOD_RE = re.compile(r"^[A-Za-z0-9_]+$")
_ROW_RE = re.compile(r"^[a-z0-9_]+$")
_SUFFIX_RE = re.compile(r"^[1-6]$")
_CALL_RE = re.compile(r"^(?P<operator>[a-z]+)\((?P<operands>[^()]*)\)$")
_NUMBER_RE = re.compile(r"(?<![\w.])[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?%?(?![\w])")
_EXPONENT_RE = re.compile(r"[eE]")
_REF_FORMS = (
    "score:<alias>:<method_id>, total:<block_id>, part:<block_id>:<row_key> or "
    "share:<block_id>:<row_key>"
)


class Ref(BaseModel):
    """One figure a term reads: what it is, the source alias or block id it belongs to, and the
    method it was scored under or the row it is."""

    model_config = ConfigDict(frozen=True)

    text: str
    kind: RefKind
    owner: str
    method_id: str | None = None
    part: str | None = None


class Term(BaseModel):
    """What a placeholder states: the refs it reads, the operator over them where it states one,
    and the significant figures it renders with.

    `text` is the ref or the operator call as the placeholder writes it, without the `|N` suffix,
    and is the key the term's value is held under."""

    model_config = ConfigDict(frozen=True)

    text: str
    operator: Operator | None = None
    refs: list[Ref]
    digits: int = DIGITS


class Placed(BaseModel):
    """A term and the offsets its placeholder stands at in a body: `start` at its first brace and
    `end` past its last."""

    start: int
    end: int
    term: Term


def _refusal(text: str) -> Invalid:
    """The refusal of a text that states no ref, naming the forms a ref takes."""
    return Invalid(f"{text} is no ref; a ref takes the form {_REF_FORMS}")


def _row_ref(kind: RefKind, text: str, rest: str) -> Ref:
    """A ref to one row of a block, `kind` naming the row's score or its share of the total."""
    owner, _, part = rest.partition(":")
    if not NAME_RE.match(owner) or not _ROW_RE.match(part):
        raise _refusal(text)
    return Ref(text=text, kind=kind, owner=owner, part=part)


def parse_ref(text: str) -> Ref:
    """The ref a text states, refused for one no form answers."""
    head, _, rest = text.partition(":")
    if head == "score":
        alias, _, method_id = rest.partition(":")
        if not NAME_RE.match(alias) or not _METHOD_RE.match(method_id):
            raise _refusal(text)
        return Ref(text=text, kind="score", owner=alias, method_id=method_id)
    if head == "total":
        if not NAME_RE.match(rest):
            raise _refusal(text)
        return Ref(text=text, kind="total", owner=rest)
    if head == "part":
        return _row_ref("part", text, rest)
    if head == "share":
        return _row_ref("share", text, rest)
    raise _refusal(text)


def _figures(suffix: str, text: str) -> int:
    """The significant figures a `|N` suffix names."""
    if not _SUFFIX_RE.match(suffix):
        raise Invalid(f"{text} names no significant figures; | takes 1, 2, 3, 4, 5 or 6 after it")
    return int(suffix)


def parse_term(text: str) -> Term:
    """The term a placeholder's content states, refused for a space, an unknown operator, an
    operator over anything but two refs, or a ref no form answers."""
    if any(character.isspace() for character in text):
        raise Invalid(f"{text} holds a space; a placeholder holds none")
    body, bar, suffix = text.rpartition("|")
    if bar:
        digits = _figures(suffix, text)
    else:
        body, digits = text, DIGITS
    call = _CALL_RE.match(body)
    if call is None:
        if "(" in body or ")" in body:
            raise Invalid(
                f"{text} is no term; an operator takes two refs, as operator(ref,ref), and "
                "operators do not nest"
            )
        return Term(text=body, refs=[parse_ref(body)], digits=digits)
    operator = call.group("operator")
    if operator not in get_args(Operator):
        raise Invalid(f"{text} names no operator; it takes one of {', '.join(get_args(Operator))}")
    operands = call.group("operands").split(",")
    if len(operands) != 2:
        raise Invalid(f"{text} takes {len(operands)} refs and an operator takes two")
    return Term(
        text=body,
        operator=cast(Operator, operator),
        refs=[parse_ref(operand) for operand in operands],
        digits=digits,
    )


def placeholders(body: str) -> list[Placed]:
    """Every placeholder of a body, in the order it stands, refused for an unclosed `{{` and for a
    term no form answers."""
    found: list[Placed] = []
    start = body.find("{{")
    while start >= 0:
        close = body.find("}}", start + 2)
        if close < 0:
            raise Invalid(f"the placeholder at {start} of the body is closed with no }}}}")
        found.append(Placed(start=start, end=close + 2, term=parse_term(body[start + 2 : close])))
        start = body.find("{{", close + 2)
    return found


def placeholder_of(term: str) -> str:
    """The placeholder that cites a term: the one writer of the syntax `placeholders` parses."""
    return "{{" + term + "}}"


def unresolved(term: Term, values: Mapping[str, PlaceholderValue]) -> str | None:
    """Why the term answers no figure from these values, and None when it resolves: a ref the
    values do not hold, operands of two methods, a sum or difference of a share and a value that
    is no share, a share operand of `percent`, `change` or `factor`, or a zero divisor."""
    for ref in term.refs:
        if ref.text not in values:
            return f"the report holds no value for {ref.text}"
    if term.operator is None:
        return None
    left = values[term.refs[0].text]
    right = values[term.refs[1].text]
    if left.method_id != right.method_id:
        return f"{term.text} joins operands of two methods: {left.method_id}, {right.method_id}"
    shared = [ref.kind == "share" for ref in term.refs]
    if term.operator in ("sum", "difference"):
        if shared[0] != shared[1]:
            return f"{term.text} takes the {term.operator} of a share and a value that is no share"
        return None
    if any(shared):
        return f"{term.text} takes the {term.operator} of a share"
    divisor = left.value if term.operator == "change" else right.value
    if divisor == 0:
        return f"{term.text} divides by zero"
    return None


def term_value(term: Term, values: Mapping[str, PlaceholderValue]) -> PlaceholderValue:
    """The figure a term states over these values, keyed by the term's text; Invalid naming why
    when the term does not resolve."""
    reason = unresolved(term, values)
    if reason is not None:
        raise Invalid(reason)
    left = values[term.refs[0].text]
    if term.operator is None:
        return PlaceholderValue(
            key=term.text, value=left.value, unit=left.unit, method_id=left.method_id
        )
    right = values[term.refs[1].text]
    shared = all(ref.kind == "share" for ref in term.refs)
    if term.operator == "sum":
        value, unit = left.value + right.value, "%" if shared else left.unit
    elif term.operator == "difference":
        value, unit = left.value - right.value, "pp" if shared else left.unit
    elif term.operator == "percent":
        value, unit = 100 * left.value / right.value, "%"
    elif term.operator == "change":
        value, unit = 100 * (right.value - left.value) / abs(left.value), "%"
    else:
        value, unit = left.value / right.value, "×"
    return PlaceholderValue(key=term.text, value=value, unit=unit, method_id=left.method_id)


def _step(number: str) -> float:
    """The step a printed number is read at: ten to minus its written decimals, or ten to the
    zeros its integer part ends in."""
    whole, dot, fraction = _EXPONENT_RE.split(number)[0].lstrip("+-").partition(".")
    if dot:
        return 10.0 ** -len(fraction)
    return 10.0 ** (len(whole) - len(whole.rstrip("0")))


def bare_numbers(body: str, values: Mapping[str, PlaceholderValue]) -> list[BareNumberFinding]:
    """Every number the body types rather than cites, each with the keys of the values it lies
    within a half step of; a `%` number is matched only against `%` values."""
    blanked = list(body)
    for placed in placeholders(body):
        blanked[placed.start : placed.end] = " " * (placed.end - placed.start)
    found: list[BareNumberFinding] = []
    for match in _NUMBER_RE.finditer("".join(blanked)):
        text = match.group(0)
        number = text.removesuffix("%")
        share = number != text
        step = _step(number)
        figure = float(number)
        found.append(
            BareNumberFinding(
                text=text,
                start=match.start(),
                value=figure,
                matches=sorted(
                    key
                    for key, value in values.items()
                    if (value.unit == "%") == share and abs(value.value - figure) <= step / 2
                ),
            )
        )
    return found


def _sign(value: float) -> Sign:
    """Whether a figure is positive, negative or zero."""
    if value > 0:
        return "positive"
    if value < 0:
        return "negative"
    return "zero"


def _in_order(values: list[float], order: RankOrder) -> bool:
    """Whether the figures stand strictly in the order the claim declares."""
    pairs = list(zip(values, values[1:], strict=False))
    if order == "ascending":
        return all(lower < higher for lower, higher in pairs)
    return all(lower > higher for lower, higher in pairs)


def claim_errors(block: NarrativeBlock, terms: Mapping[str, PlaceholderValue]) -> list[str]:
    """Each claim the prose contradicts: one naming a term the body does not cite, a rank over
    terms of two units, a rank the figures do not hold, and a sign the figure is not."""
    cited = {placed.term.text for placed in placeholders(block.body)}
    errors: list[str] = []
    for claim in block.declared_ranks:
        named = ", ".join(claim.terms)
        stray = [name for name in claim.terms if name not in cited]
        if stray:
            errors.append(
                f"the declared {claim.order} order names {stray[0]}, which the body does not cite"
            )
            continue
        units = {terms[name].unit for name in claim.terms if name in terms}
        if len(units) > 1:
            errors.append(
                f"the declared {claim.order} order of {named} holds terms of two units: "
                f"{', '.join(sorted(units))}"
            )
            continue
        if any(name not in terms for name in claim.terms):
            continue
        figures = [terms[name].value for name in claim.terms]
        if not _in_order(figures, claim.order):
            errors.append(
                f"the declared {claim.order} order of {named} does not hold: "
                f"{', '.join(str(figure) for figure in figures)}"
            )
    for claim in block.declared_signs:
        if claim.term not in cited:
            errors.append(f"the declared sign names {claim.term}, which the body does not cite")
            continue
        if claim.term not in terms:
            continue
        figure = terms[claim.term].value
        if _sign(figure) != claim.sign:
            errors.append(f"{claim.term} is declared {claim.sign} and is {figure}")
    return errors


def _worse(left: StalenessGrade, right: StalenessGrade) -> StalenessGrade:
    """The worse of two grades, in the order none, review, rewrite, broken."""
    grades = get_args(StalenessGrade)
    return right if grades.index(right) > grades.index(left) else left


def _shifted(pinned: float, current: PlaceholderValue) -> StalenessGrade:
    """How far one pinned figure has moved from the value the report holds now."""
    if _sign(pinned) != _sign(current.value):
        return "rewrite"
    if pinned == 0:
        return "none"
    shift = abs(current.value - pinned) / abs(pinned)
    if shift >= REWRITE_SHIFT:
        return "rewrite"
    crossed = bisect_right(SHARE_BANDS, abs(pinned)) != bisect_right(
        SHARE_BANDS, abs(current.value)
    )
    if current.unit == "%" and crossed:
        return "rewrite"
    if shift >= REVIEW_SHIFT:
        return "review"
    return "none"


def moved_figures(
    pinned: Mapping[str, float], current: Mapping[str, PlaceholderValue]
) -> list[MovedFigure]:
    """Each pinned figure whose grade under `_shifted` is not `none`, in pinned order, its value
    and unit None where the report answers it not."""
    moved: list[MovedFigure] = []
    for key, then in pinned.items():
        held = current.get(key)
        grade: StalenessGrade = "broken" if held is None else _shifted(then, held)
        if grade == "none":
            continue
        moved.append(
            MovedFigure(
                key=key,
                pinned=then,
                current=None if held is None else held.value,
                unit=None if held is None else held.unit,
                grade=grade,
            )
        )
    return moved


def grade_staleness(
    pinned: Mapping[str, float], current: Mapping[str, PlaceholderValue]
) -> StalenessGrade:
    """The worst grade the pinned figures earn against the values the report holds: `broken` for
    a key the values do not hold, `rewrite` past a tenth or across a share band or a change of
    sign, `review` past a hundredth, and `none` below that."""
    grade: StalenessGrade = "none"
    for figure in moved_figures(pinned, current):
        grade = _worse(grade, figure.grade)
    return grade


def moved_sources(pinned_hashes: Mapping[str, str], hashes: Mapping[str, str]) -> list[MovedSource]:
    """Each pinned alias whose hash the report holds now differs, or which it holds not, in pinned
    order."""
    return [
        MovedSource(alias=alias, pinned_hash=then, current_hash=hashes.get(alias))
        for alias, then in pinned_hashes.items()
        if hashes.get(alias) != then
    ]


def cited_aliases(document: ReportDocument, block: NarrativeBlock) -> list[str]:
    """Every source alias the narrative's refs reach, in first appearance: the owner of a `score`
    ref, and of a `total`, `part` or `share` ref the aliases of the block it names. A ref to a
    block the document holds not reaches none."""
    held: dict[str, ReportBlock] = {one.id: one for one in document.blocks()}
    found: list[str] = []
    for placed in placeholders(block.body):
        for ref in placed.term.refs:
            if ref.kind == "score":
                named = [ref.owner]
            else:
                owner = held.get(ref.owner)
                named = [] if owner is None else aliases_of(owner)
            found += [alias for alias in named if alias not in found]
    return found


def _open_points(
    printed: list[BareNumberFinding],
    missing: list[str],
    errors: list[str],
) -> list[str]:
    """Each point a person may read as open: a typed number with what it could mean, a term that
    does not resolve, and a claim the prose contradicts."""
    points: list[str] = []
    for finding in printed:
        line = f"the number {finding.text} at {finding.start} is typed, not cited"
        if finding.matches:
            line = f"{line}; it matches {', '.join(finding.matches)}"
        points.append(line)
    return [*points, *missing, *errors]


def _prose(block: NarrativeBlock, terms: Mapping[str, PlaceholderValue]) -> str:
    """The body with each placeholder replaced by the figure it cites."""
    text = block.body
    for placed in reversed(placeholders(block.body)):
        value = terms[placed.term.text]
        printed = rendered(value.value, value.unit, placed.term.digits)
        text = f"{text[: placed.start]}{printed}{text[placed.end :]}"
    return text


def verify_narrative(
    block: NarrativeBlock,
    values: Mapping[str, PlaceholderValue],
    hashes: Mapping[str, str],
) -> NarrativeCheck:
    """The block read against these values and the report's current hash of each source: each
    resolving term, each term that does not resolve and why, the body rendered, the numbers it
    types, the claims it contradicts, its staleness, the figures and sources it has moved past, and
    every point it leaves open."""
    terms: dict[str, PlaceholderValue] = {}
    missing: list[str] = []
    for placed in placeholders(block.body):
        reason = unresolved(placed.term, values)
        if reason is None:
            terms[placed.term.text] = term_value(placed.term, values)
        elif f"{placed.term.text}: {reason}" not in missing:
            missing.append(f"{placed.term.text}: {reason}")
    errors = claim_errors(block, terms)
    if missing:
        staleness: StalenessGrade = "broken"
    else:
        staleness = grade_staleness(block.pinned, terms)
        if errors:
            staleness = _worse(staleness, "rewrite")
    printed = bare_numbers(block.body, values)
    return NarrativeCheck(
        rendered=None if missing else _prose(block, terms),
        terms=terms,
        missing=missing,
        bare_numbers=printed,
        claim_errors=errors,
        staleness=staleness,
        moved=moved_figures(block.pinned, terms),
        moved_sources=moved_sources(block.pinned_hashes, hashes),
        open_points=_open_points(printed, missing, errors),
    )


def written_narrative(
    block: NarrativeBlock,
    values: Mapping[str, PlaceholderValue],
    hashes: Mapping[str, str],
) -> tuple[NarrativeBlock, NarrativeCheck]:
    """The block with each term's figure pinned and the hash of each cited source with it, and its
    check: Invalid naming every term that does not resolve and every claim the prose contradicts,
    and a typed number left an open point."""
    check = verify_narrative(block, values, hashes)
    if check.missing or check.claim_errors:
        raise Invalid("; ".join([*check.missing, *check.claim_errors]))
    written = block.model_copy(
        update={
            "pinned": {key: held.value for key, held in check.terms.items()},
            "pinned_hashes": dict(hashes),
        }
    )
    return written, verify_narrative(written, values, hashes)
