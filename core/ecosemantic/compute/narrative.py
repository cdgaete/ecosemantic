"""The placeholder grammar a narrative cites its figures through.

A narrative types no figure: each one stands in its body as a placeholder, `{{term}}`, which the
server resolves from the values a hydrated report holds. A term is a ref, or an operator over its
refs, and the suffix `|N` states the significant figures it renders with.

The rest of the module reads such a narrative against those values: it resolves each term, names
why one does not resolve, finds the numbers the prose types rather than cites, checks the ranks and
signs it declares, and grades how far its pinned figures and the hashes of the sources they were
read from have moved.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from collections.abc import Mapping, Sequence
from typing import Literal, cast, get_args

from pydantic import BaseModel, ConfigDict

from ecosemantic.compute.boundary import count_alike
from ecosemantic.compute.reports import (
    DIGITS,
    BareNumberFinding,
    BlockCause,
    Cited,
    CitedText,
    Held,
    MissingValue,
    MovedFigure,
    MovedSource,
    NarrativeCheck,
    PlaceholderValue,
    RunColumn,
    Side,
    StalenessGrade,
)
from ecosemantic.compute.words import printed_literal, rendered
from ecosemantic.errors import Invalid
from ecosemantic.model.entities import NAME_RE
from ecosemantic.ports.reports import (
    Language,
    NarrativeBlock,
    PinnedSource,
    RankOrder,
    ReportBlock,
    ReportDocument,
    Sign,
    aliases_of,
)

Operator = Literal["sum", "difference", "percent", "change", "factor"]
OPERATOR_REFS: dict[Operator, tuple[int, int]] = {
    "sum": (2, 12),
    "difference": (2, 2),
    "percent": (2, 2),
    "change": (2, 2),
    "factor": (2, 2),
}
RefKind = Literal["score", "meta", "param", "part", "share", "total", "run"]
ALIAS_REF_KINDS: tuple[RefKind, ...] = ("score", "meta", "param")
REVIEW_SHIFT = 0.01
REWRITE_SHIFT = 0.10
SHARE_BANDS = (1.0, 5.0, 10.0, 25.0, 50.0, 75.0)
PROSE_RULE = (
    "A narrative is plain text: no Markdown, one paragraph per line, a blank line between "
    "paragraphs."
)

_METHOD_RE = re.compile(r"^[A-Za-z0-9_]+$")
_ROW_RE = re.compile(r"^[a-z0-9_]+$")
_KEY_RE = re.compile(r"^[^ :|,{}()]+$")
_SUFFIX_RE = re.compile(r"^[1-6]$")
_CALL_RE = re.compile(r"^(?P<operator>[a-z]+)\((?P<operands>[^()]*)\)$")
_NUMBER_RE = re.compile(r"(?<![\w.])[-+\u2212]?\d+(?:\.\d+)?(?:[eE][-+\u2212]?\d+)?%?(?![\w])")
_IDENTIFIER_RE = re.compile(r"[^\W\d_]-[0-9][\w-]*")
_EXPONENT_RE = re.compile(r"[eE]")
_LINK_RE = re.compile(r"\[[^\]\n]*\]\([^)\n]*\)")
_REF_FORMS = (
    "score:<alias>:<method_id>, meta:<alias>:<key>, param:<alias>:<name>, total:<block_id> "
    "or total:<block_id>:<method_id>, part:<block_id>:<row_key>, "
    "part:<block_id>:<method_id>:<stage_key>, share:<block_id>:<row_key> or "
    "run:<block_id>:<row_key>:<column>"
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
    name: str | None = None
    column: RunColumn | None = None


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


class Unresolved(BaseModel):
    """Why a term answers no figure: the cause a reader is told and the reason the engine holds."""

    cause: BlockCause
    reason: str


def _refusal(text: str) -> Invalid:
    """The refusal of a text that states no ref, naming the forms a ref takes."""
    return Invalid(f"{text} is no ref; a ref takes the form {_REF_FORMS}")


def _row_ref(kind: RefKind, text: str, rest: str) -> Ref:
    """A ref to one row of a block, `kind` naming the row's score or its share of the total, or
    to a stage matrix's cell by its method and stage key."""
    owner, _, tail = rest.partition(":")
    if not NAME_RE.match(owner):
        raise _refusal(text)
    head, inner, part = tail.partition(":")
    if kind == "part" and inner:
        if not _METHOD_RE.match(head) or not _ROW_RE.match(part):
            raise _refusal(text)
        return Ref(text=text, kind=kind, owner=owner, method_id=head, part=part)
    if inner or not _ROW_RE.match(head):
        raise _refusal(text)
    return Ref(text=text, kind=kind, owner=owner, part=head)


def parse_ref(text: str) -> Ref:
    """The ref a text states, refused for one no form answers."""
    head, _, rest = text.partition(":")
    if head == "score":
        alias, _, method_id = rest.partition(":")
        if not NAME_RE.match(alias) or not _METHOD_RE.match(method_id):
            raise _refusal(text)
        return Ref(text=text, kind="score", owner=alias, method_id=method_id)
    if head == "meta":
        alias, _, key = rest.partition(":")
        if not NAME_RE.match(alias) or not _KEY_RE.match(key):
            raise _refusal(text)
        return Ref(text=text, kind="meta", owner=alias, name=key)
    if head == "param":
        alias, _, name = rest.partition(":")
        if not NAME_RE.match(alias) or not NAME_RE.match(name):
            raise _refusal(text)
        return Ref(text=text, kind="param", owner=alias, name=name)
    if head == "total":
        owner, sep, method_id = rest.partition(":")
        if not NAME_RE.match(owner) or (sep and not _METHOD_RE.match(method_id)):
            raise _refusal(text)
        return Ref(
            text=text,
            kind="total",
            owner=owner,
            method_id=method_id or None,
        )
    if head == "part":
        return _row_ref("part", text, rest)
    if head == "share":
        return _row_ref("share", text, rest)
    if head == "run":
        owner, _, remainder = rest.partition(":")
        row, _, column = remainder.partition(":")
        if not NAME_RE.match(owner) or not _ROW_RE.match(row) or column not in get_args(RunColumn):
            raise _refusal(text)
        return Ref(
            text=text,
            kind="run",
            owner=owner,
            part=row,
            column=cast(RunColumn, column),
        )
    raise _refusal(text)


def _figures(suffix: str, text: str) -> int:
    """The significant figures a `|N` suffix names."""
    if not _SUFFIX_RE.match(suffix):
        raise Invalid(f"{text} names no significant figures; | takes 1, 2, 3, 4, 5 or 6 after it")
    return int(suffix)


def _operator_count(operator: Operator) -> str:
    """The range of refs an operator takes, as its refusal states it."""
    least, most = OPERATOR_REFS[operator]
    if least == most:
        return f"{operator} takes {least}"
    return f"{operator} takes {least} to {most}"


def parse_term(text: str) -> Term:
    """The term a placeholder's content states, refused for a space, an unknown operator, an
    operator over the wrong count or kind of refs, or a ref no form answers."""
    if any(character.isspace() for character in text):
        raise Invalid(f"{text} holds a space; a placeholder holds none")
    body, bar, suffix = text.rpartition("|")
    if not bar:
        body = text
    call = _CALL_RE.match(body)
    if call is None:
        if "(" in body or ")" in body:
            raise Invalid(
                f"{text} is no term; an operator takes two refs, as operator(ref,ref), and "
                "operators do not nest"
            )
        ref = parse_ref(body)
        if ref.kind == "meta" and bar:
            raise Invalid(f"{ref.text} is a text and takes no significant figures")
        digits = _figures(suffix, text) if bar else DIGITS
        return Term(text=body, refs=[ref], digits=digits)
    named = call.group("operator")
    if named not in get_args(Operator):
        raise Invalid(f"{text} names no operator; it takes one of {', '.join(get_args(Operator))}")
    operator = cast(Operator, named)
    operands = call.group("operands").split(",")
    least, most = OPERATOR_REFS[operator]
    if not least <= len(operands) <= most:
        raise Invalid(f"{text} takes {len(operands)} refs and {_operator_count(operator)}")
    refs = [parse_ref(operand) for operand in operands]
    text_ref = next((ref for ref in refs if ref.kind == "meta"), None)
    if text_ref is not None:
        raise Invalid(f"{text_ref.text} is a text and no operator takes one")
    run_ref = next((ref for ref in refs if ref.kind == "run"), None)
    if run_ref is not None:
        raise Invalid(f"{run_ref.text} is a run's figure, which is read, not calculated with")
    param_ref = next((ref for ref in refs if ref.kind == "param"), None)
    if param_ref is not None:
        raise Invalid(f"{param_ref.text} is a parameter and no operator takes one")
    digits = _figures(suffix, text) if bar else DIGITS
    return Term(
        text=body,
        operator=operator,
        refs=refs,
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


def prose_fault(body: str) -> str | None:
    """The first Markdown or hard-wrap fault of a body with its placeholders masked, naming its
    line and column, and None when the body holds none."""
    masked = list(body)
    for placed in placeholders(body):
        for index in range(placed.start, placed.end):
            masked[index] = "a"
    text = "".join(masked)
    faults: list[tuple[int, str]] = []
    for index, character in enumerate(text):
        if character == "*":
            faults.append((index, "an asterisk"))
        elif character == "`":
            faults.append((index, "a backtick"))
        elif character == "_":
            left = index > 0 and text[index - 1].isalnum()
            right = index + 1 < len(text) and text[index + 1].isalnum()
            if left != right:
                faults.append((index, "an underscore at a word's edge"))
    for match in _LINK_RE.finditer(text):
        faults.append((match.start(), "a link"))
    offset = 0
    for line in text.split("\n"):
        start = offset
        spaces = len(line) - len(line.lstrip(" "))
        content = start + spaces
        if content < len(text):
            first = text[content]
            if first == "#":
                faults.append((content, "a heading"))
            elif first == ">":
                faults.append((content, "a quote"))
            elif text[content : content + 2] in ("- ", "+ "):
                faults.append((content, "a list item"))
        offset += len(line) + 1
    index = 0
    while index < len(text):
        if text[index] != "\n":
            index += 1
            continue
        end = index
        while end < len(text) and text[end] == "\n":
            end += 1
        run = end - index
        if run == 1:
            faults.append((index, "a single line break"))
        elif run >= 3:
            faults.append((index, "more than one blank line"))
        index = end
    if not faults:
        return None
    position, what = min(faults)
    line = body.count("\n", 0, position) + 1
    last = body.rfind("\n", 0, position)
    column = position + 1 if last < 0 else position - last
    return f"line {line}, column {column}: {what}"


def unresolved(term: Term, values: Mapping[str, Held]) -> Unresolved | None:
    """Why the term answers no figure from these values, and None when it resolves: a ref the
    values do not hold, operands of two families, units or methods, a sum or difference of a share
    and a value that is no share, a share operand of `percent`, `change` or `factor`, or a zero
    divisor. The cause is
    `figure_missing` for a ref the values hold not, and `figure_unstated` for every other
    reason."""
    for ref in term.refs:
        held = values.get(ref.text)
        if held is None:
            return Unresolved(
                cause="figure_missing", reason=f"the report holds no value for {ref.text}"
            )
        if isinstance(held, MissingValue):
            return Unresolved(cause=held.cause, reason=held.reason)
    if term.operator is None:
        return None
    figures: list[PlaceholderValue] = []
    for ref in term.refs:
        held = values[ref.text]
        if not isinstance(held, PlaceholderValue):
            return Unresolved(
                cause="figure_unstated",
                reason=f"{term.text} joins operands that are no figures",
            )
        figures.append(held)
    boundary_fault = _unresolved_boundaries(term, figures)
    if boundary_fault is not None:
        return boundary_fault
    shared = [ref.kind == "share" for ref in term.refs]
    if term.operator in ("sum", "difference"):
        if any(shared) and not all(shared):
            return Unresolved(
                cause="figure_unstated",
                reason=(
                    f"{term.text} takes the {term.operator} of a share and a value that is no share"
                ),
            )
        if all(shared):
            return _join_fault(term.text, [figure.method_id for figure in figures], "methods", ", ")
        fault = _join_faults(term, figures)
        if fault is not None:
            return fault
        if term.operator == "sum":
            return _unresolved_sum(term, figures)
        return None
    if any(shared):
        return Unresolved(
            cause="figure_unstated", reason=f"{term.text} takes the {term.operator} of a share"
        )
    fault = _join_faults(term, figures)
    if fault is not None:
        return fault
    divisor = figures[0].value if term.operator == "change" else figures[1].value
    if divisor == 0:
        return Unresolved(cause="figure_unstated", reason=f"{term.text} divides by zero")
    return None


def _first_difference(values: list[str | None]) -> tuple[str | None, str | None] | None:
    """The first value and the first later value that differs from it, and None when all agree."""
    first = values[0]
    for other in values[1:]:
        if other != first:
            return first, other
    return None


def _join_fault(
    text: str, values: list[str | None], noun: str, conjunction: str
) -> Unresolved | None:
    """Why these values do not all state one of the noun, naming the first two that differ."""
    difference = _first_difference(values)
    if difference is None:
        return None
    first, other = difference
    return Unresolved(
        cause="figure_unstated",
        reason=f"{text} joins operands of two {noun}: {first}{conjunction}{other}",
    )


def _join_faults(term: Term, figures: list[PlaceholderValue]) -> Unresolved | None:
    """Why the operands' families or units differ, naming the first two that differ."""
    fault = _join_fault(term.text, [figure.family for figure in figures], "families", " and ")
    if fault is not None:
        return fault
    return _join_fault(term.text, [figure.unit for figure in figures], "units", " and ")


def _unresolved_boundaries(term: Term, figures: list[PlaceholderValue]) -> Unresolved | None:
    """Why two sides the operands hold are not joined, naming the first two that differ, and None
    where every pair joins."""
    sides = [side for figure in figures for side in figure.sides]
    fault = _side_join_fault(term.text, sides)
    if fault is None:
        return None
    return Unresolved(cause="figure_unstated", reason=fault)


def _spoken_side(side: Side) -> str:
    """One side's boundary as a refusal names it: the stages it leaves out, its avoided products
    reported separately or counted, joined by and, and every stage counted where none holds."""
    parts: list[str] = []
    if side.stages_out:
        parts.append(f"leaves out {', '.join(side.stages_out)}")
    if side.separates_avoided:
        parts.append("reports its avoided products separately")
    if side.counts_avoided:
        parts.append("counts its avoided products")
    if not parts:
        return f"{side.source} counts every stage"
    return f"{side.source} {' and '.join(parts)}"


def _side_join_fault(text: str, sides: Sequence[Side]) -> str | None:
    """Why these sides are not joined, naming the first two that count differently, and None
    where they join."""
    differing = next(
        (
            (first, other)
            for first in range(len(sides))
            for other in range(first + 1, len(sides))
            if not count_alike(sides[first], sides[other])
        ),
        None,
    )
    if differing is not None:
        first, other = differing
        return (
            f"{text} joins two sources that count differently: "
            f"{_spoken_side(sides[first])}, {_spoken_side(sides[other])}"
        )
    return None


def _unresolved_sum(term: Term, figures: list[PlaceholderValue]) -> Unresolved | None:
    """Why a sum adds a category counted against a peer beside an operand of another direction,
    naming the category and the peer; None where no operand is counted against."""
    if len(figures) < 2:
        return None
    for ref, figure in zip(term.refs, figures, strict=True):
        if figure.counted_against is None:
            continue
        return Unresolved(
            cause="figure_unstated",
            reason=(
                f"{term.text} adds {ref.text}, which states what is taken up and which "
                f"{figure.counted_against} counts as negative; take the difference of the two, "
                f"or cite {figure.counted_against}"
            ),
        )
    return None


def _common_method_id(figures: list[PlaceholderValue]) -> str | None:
    """The method all these figures name, and None where they name several."""
    methods = {figure.method_id for figure in figures}
    return methods.pop() if len(methods) == 1 else None


def _sides_of(figures: list[PlaceholderValue]) -> list[Side]:
    """The sides these figures hold, each source once, in the order met."""
    sides: dict[str, Side] = {}
    for figure in figures:
        for side in figure.sides:
            if side.source not in sides:
                sides[side.source] = side
    return list(sides.values())


def term_value(term: Term, values: Mapping[str, Held], language: Language) -> Cited:
    """The figure a term states over these values, keyed by the term's text; Invalid naming why
    when the term does not resolve."""
    why = unresolved(term, values)
    if why is not None:
        raise Invalid(why.reason)
    left = values[term.refs[0].text]
    if term.operator is None:
        if isinstance(left, CitedText):
            return CitedText(key=term.text, text=left.text, number=left.number)
        if not isinstance(left, PlaceholderValue):
            raise Invalid(f"{term.text} holds no value")
        return left.model_copy(update={"key": term.text})
    figures: list[PlaceholderValue] = []
    for ref in term.refs:
        held = values[ref.text]
        if not isinstance(held, PlaceholderValue):
            raise Invalid(f"{term.text} joins operands that are no figures")
        figures.append(held)
    first, second = figures[0], figures[1]
    shared = all(ref.kind == "share" for ref in term.refs)
    if term.operator == "sum":
        value, unit = sum(figure.value for figure in figures), "%" if shared else first.unit
    elif term.operator == "difference":
        value, unit = first.value - second.value, "pp" if shared else first.unit
    elif term.operator == "percent":
        value, unit = 100 * first.value / second.value, "%"
    elif term.operator == "change":
        value, unit = 100 * (second.value - first.value) / abs(first.value), "%"
    else:
        value, unit = first.value / second.value, "×"
    return PlaceholderValue(
        key=term.text,
        value=value,
        unit=unit,
        method_id=_common_method_id(figures),
        family=first.family,
        sides=_sides_of(figures),
    )


def printed_value(held: Cited, digits: int, language: Language) -> str:
    """A cited value as prose prints it: a metadata text as it stands, a metadata number through
    printed_literal in the language, and a figure through `rendered`."""
    if isinstance(held, CitedText):
        if held.number is None:
            return held.text
        return printed_literal(held.number, language)
    if held.count:
        return printed_literal(int(held.value), language)
    return rendered(held.value, held.unit, digits, language)


def pinned_of(held: Cited) -> float | str:
    """The value a cited term pins: a figure's number or a text as it stands."""
    if isinstance(held, PlaceholderValue):
        return held.value
    return held.text


def _step(number: str) -> float:
    """The step a printed number is read at: ten to minus its written decimals, or ten to the
    zeros its integer part ends in."""
    whole, dot, fraction = _EXPONENT_RE.split(number)[0].lstrip("+-").partition(".")
    if dot:
        return 10.0 ** -len(fraction)
    return 10.0 ** (len(whole) - len(whole.rstrip("0")))


def bare_numbers(body: str, values: Mapping[str, Held]) -> list[BareNumberFinding]:
    """Every number the body types rather than cites, each with the keys of the values it lies
    within a half step of; a `%` number is matched only against `%` values."""
    blanked = list(body)
    for placed in placeholders(body):
        blanked[placed.start : placed.end] = " " * (placed.end - placed.start)
    for match in _IDENTIFIER_RE.finditer("".join(blanked)):
        blanked[match.start() : match.end()] = " " * (match.end() - match.start())
    found: list[BareNumberFinding] = []
    for match in _NUMBER_RE.finditer("".join(blanked)):
        text = match.group(0)
        typed = text.removesuffix("%")
        share = typed != text
        number = typed.replace("\u2212", "-")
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
                    if isinstance(value, PlaceholderValue)
                    and (value.unit == "%") == share
                    and abs(value.value - figure) <= step / 2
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


def claim_errors(block: NarrativeBlock, terms: Mapping[str, Cited]) -> list[str]:
    """Each claim the prose contradicts: one naming a term the body does not cite, a rank over
    terms whose sides join not or whose units differ, a rank the figures do not hold, and a sign
    the figure is not."""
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
        text = next((name for name in claim.terms if isinstance(terms.get(name), CitedText)), None)
        if text is not None:
            errors.append(f"{text} is a text, which takes no rank")
            continue
        sides = [
            side
            for name in claim.terms
            if isinstance((value := terms.get(name)), PlaceholderValue)
            for side in value.sides
        ]
        side_fault = _side_join_fault(f"the declared {claim.order} order of {named}", sides)
        if side_fault is not None:
            errors.append(side_fault)
            continue
        units = {
            value.unit
            for name in claim.terms
            if isinstance((value := terms.get(name)), PlaceholderValue)
        }
        if len(units) > 1:
            errors.append(
                f"the declared {claim.order} order of {named} holds terms of two units: "
                f"{', '.join(sorted(units))}"
            )
            continue
        if any(name not in terms for name in claim.terms):
            continue
        figures = [
            value.value
            for name in claim.terms
            if isinstance((value := terms.get(name)), PlaceholderValue)
        ]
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
        held = terms[claim.term]
        if isinstance(held, CitedText):
            errors.append(f"{claim.term} is a text, which takes no sign")
            continue
        figure = held.value
        if _sign(figure) != claim.sign:
            errors.append(f"{claim.term} is declared {claim.sign} and is {figure}")
    return errors


def _worse(left: StalenessGrade, right: StalenessGrade) -> StalenessGrade:
    """The worse of two grades, in the order none, review, rewrite, broken."""
    grades = get_args(StalenessGrade)
    return right if grades.index(right) > grades.index(left) else left


def _shifted(pinned: float | str, current: Cited) -> StalenessGrade:
    """How far one pinned figure has moved from the value the report holds now."""
    if isinstance(pinned, str):
        if not isinstance(current, CitedText):
            return "rewrite"
        return "none" if pinned == current.text else "review"
    if isinstance(current, CitedText):
        return "rewrite"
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
    pinned: Mapping[str, float | str], current: Mapping[str, Held]
) -> list[MovedFigure]:
    """Each pinned figure whose grade under `_shifted` is not `none`, in pinned order, its value
    and unit None where the report answers it not."""
    moved: list[MovedFigure] = []
    for key, then in pinned.items():
        held = current.get(key)
        if held is None or isinstance(held, MissingValue):
            grade: StalenessGrade = "broken"
            held_value: float | str | None = None
            unit: str | None = None
        else:
            grade = _shifted(then, held)
            held_value = pinned_of(held)
            unit = held.unit if isinstance(held, PlaceholderValue) else None
        if grade == "none":
            continue
        moved.append(
            MovedFigure(
                key=key,
                pinned=then,
                current=held_value,
                unit=unit,
                grade=grade,
            )
        )
    return moved


def grade_staleness(
    pinned: Mapping[str, float | str], current: Mapping[str, Held]
) -> StalenessGrade:
    """The worst grade the pinned figures earn against the values the report holds: `broken` for
    a key the values do not hold, `rewrite` past a tenth or across a share band or a change of
    sign, `review` past a hundredth, and `none` below that."""
    grade: StalenessGrade = "none"
    for figure in moved_figures(pinned, current):
        grade = _worse(grade, figure.grade)
    return grade


def source_pins(document: ReportDocument) -> dict[str, PinnedSource]:
    """What each source of the report counts and reports separately, by alias."""
    found: dict[str, PinnedSource] = {}
    for source in document.sources:
        choice = source.reported_separately
        found[source.alias] = PinnedSource(
            avoided_products=bool(choice.avoided_products) if choice is not None else False,
            stages=list(choice.stages) if choice is not None and choice.stages else [],
            label="" if choice is None else choice.label,
        )
    return found


def moved_sources(
    pinned_hashes: Mapping[str, str],
    hashes: Mapping[str, str],
    pinned_sources: Mapping[str, PinnedSource],
    sources: Mapping[str, PinnedSource],
) -> list[MovedSource]:
    """Each pinned alias whose hash or counted stages differ from the pinned one or which the
    report holds not, in pinned order."""
    moved: list[MovedSource] = []
    for alias, then in pinned_hashes.items():
        current_hash = hashes.get(alias)
        then_source = pinned_sources.get(alias)
        now_source = sources.get(alias)
        counts = (
            then_source is not None
            and now_source is not None
            and (
                then_source.avoided_products != now_source.avoided_products
                or set(then_source.stages) != set(now_source.stages)
            )
        )
        if current_hash == then and not counts:
            continue
        moved.append(
            MovedSource(
                alias=alias,
                pinned_hash=then,
                current_hash=current_hash,
                counts_other_stages=counts,
            )
        )
    return moved


def moved_source_grade(moved: Sequence[MovedSource]) -> StalenessGrade:
    """The grade source setting movements earn: review where a source counts other stages, and
    none otherwise."""
    if any(source.counts_other_stages for source in moved):
        return "review"
    return "none"


def cited_refs(block: ReportBlock) -> list[Ref]:
    """Every ref the block's title cites, then those a narrative's body cites, in the order they
    stand."""
    refs = [ref for placed in placeholders(block.title) for ref in placed.term.refs]
    if isinstance(block, NarrativeBlock):
        refs += [ref for placed in placeholders(block.body) for ref in placed.term.refs]
    return refs


def cited_aliases(document: ReportDocument, text: str) -> list[str]:
    """Every source alias the refs of this text reach, in first appearance: the owner of a `score`
    ref, and of a `total`, `part` or `share` ref the aliases of the block it names. A ref to a
    block the document holds not reaches none."""
    held: dict[str, ReportBlock] = {one.id: one for one in document.blocks()}
    found: list[str] = []
    for placed in placeholders(text):
        for ref in placed.term.refs:
            if ref.kind in ALIAS_REF_KINDS:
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
        else:
            line = (
                f"{line}; cite a standard's number, a release or a year from a source's "
                "metadata, as {{meta:<alias>:<key>}}"
            )
        points.append(line)
    return [*points, *missing, *errors]


def _prose(block: NarrativeBlock, terms: Mapping[str, Cited]) -> str:
    """The body with each placeholder replaced by the figure it cites."""
    text = block.body
    for placed in reversed(placeholders(block.body)):
        value = terms[placed.term.text]
        printed = printed_value(value, placed.term.digits, "en")
        text = f"{text[: placed.start]}{printed}{text[placed.end :]}"
    return text


def verify_narrative(
    block: NarrativeBlock,
    values: Mapping[str, Held],
    hashes: Mapping[str, str],
    sources: Mapping[str, PinnedSource],
) -> NarrativeCheck:
    """The block read against these values and the report's current hash of each source: each
    resolving term, each term that does not resolve and why, the body rendered, the numbers it
    types, the claims it contradicts, its staleness, the figures and sources it has moved past, and
    every point it leaves open; a prompt is unanswered with its words as its one open point."""
    if block.prompt:
        line = f"the text is still to be written: {block.prompt}"
        return NarrativeCheck(
            rendered=None,
            terms={},
            missing=[line],
            causes=["prompt_unanswered"],
            bare_numbers=[],
            claim_errors=[],
            staleness="none",
            moved=[],
            moved_sources=[],
            open_points=[line],
        )
    terms: dict[str, Cited] = {}
    missing: list[str] = []
    causes: list[BlockCause] = []
    for placed in placeholders(block.body):
        why = unresolved(placed.term, values)
        if why is None:
            terms[placed.term.text] = term_value(placed.term, values, "en")
        elif f"{placed.term.text}: {why.reason}" not in missing:
            missing.append(f"{placed.term.text}: {why.reason}")
            if why.cause not in causes:
                causes.append(why.cause)
    errors = claim_errors(block, terms)
    sources_moved = moved_sources(
        block.pinned_hashes,
        hashes,
        block.pinned_sources,
        sources,
    )
    if missing:
        staleness: StalenessGrade = "broken"
    else:
        staleness = _worse(grade_staleness(block.pinned, terms), moved_source_grade(sources_moved))
        if errors:
            staleness = _worse(staleness, "rewrite")
    printed = bare_numbers(block.body, values)
    return NarrativeCheck(
        rendered=None if missing else _prose(block, terms),
        terms=terms,
        missing=missing,
        causes=causes,
        bare_numbers=printed,
        claim_errors=errors,
        staleness=staleness,
        moved=moved_figures(block.pinned, terms),
        moved_sources=sources_moved,
        open_points=_open_points(printed, missing, errors),
    )


def written_narrative(
    block: NarrativeBlock,
    values: Mapping[str, Held],
    hashes: Mapping[str, str],
    sources: Mapping[str, PinnedSource],
) -> tuple[NarrativeBlock, NarrativeCheck]:
    """The block with each term's figure pinned and the hash of each cited source with it, and its
    check: Invalid naming every term that does not resolve and every claim the prose contradicts,
    and a typed number left an open point; Invalid naming a Markdown or hard-wrap fault. A prompt
    is answered as it stands with its check."""
    if block.prompt:
        return block, verify_narrative(block, values, hashes, sources)
    fault = prose_fault(block.body)
    if fault is not None:
        raise Invalid(f"{fault}. {PROSE_RULE}")
    check = verify_narrative(block, values, hashes, sources)
    if check.missing or check.claim_errors:
        raise Invalid("; ".join([*check.missing, *check.claim_errors]))
    written = block.model_copy(
        update={
            "pinned": {key: pinned_of(held) for key, held in check.terms.items()},
            "pinned_hashes": dict(hashes),
            "pinned_sources": dict(sources),
        }
    )
    return written, verify_narrative(written, values, hashes, sources)
