"""One source's parameters as a table: each value, what it is, its spread and the cases that set
it."""

from __future__ import annotations

from collections.abc import Mapping
from typing import assert_never

from ecosemantic.compute.labels import row_key
from ecosemantic.compute.reports import (
    BlockCause,
    HydratedSource,
    HydratedTable,
    TableColumn,
    TableRow,
    cited,
    keyed,
    printed_rows,
    unavailable_table,
)
from ecosemantic.compute.words import printed_amount, said
from ecosemantic.model.entities import Parameter, ProductSystem
from ecosemantic.ports.reports import Language, ParameterTableBlock


def _ends_sentence(text: str, index: int) -> bool:
    """Whether the mark at this index is followed by white space or the end of the text."""
    if index + 1 == len(text):
        return True
    return text[index + 1].isspace()


def first_sentence(text: str) -> str:
    """A description up to its first full stop or colon followed by white space or the end outside
    a parenthesis, or its first line break, the mark left out, and the whole text where it holds
    none."""
    depth = 0
    for index, char in enumerate(text):
        if char in "\r\n":
            return text[:index].strip()
        if char == "(":
            depth += 1
            continue
        if char == ")":
            if depth > 0:
                depth -= 1
            continue
        if depth == 0 and char in ".:" and _ends_sentence(text, index):
            return text[:index].strip()
    return text.strip()


def spread_words(parameter: Parameter, language: Language) -> str:
    """A parameter's spread in words: its distribution's words, `calculated` for a formula and
    `fixed` for a literal with no distribution."""
    if parameter.formula is not None:
        return said("spread_calculated", language)
    uncertainty = parameter.uncertainty
    if uncertainty is None:
        return said("spread_fixed", language)
    params = uncertainty.params
    match uncertainty.type:
        case "lognormal":
            scale = printed_amount(float(params["scale"]), language)
            return said("spread_lognormal", language, scale=scale)
        case "normal":
            scale = printed_amount(float(params["scale"]), language)
            return said("spread_normal", language, scale=scale)
        case "triangular":
            low = printed_amount(float(params["minimum"]), language)
            high = printed_amount(float(params["maximum"]), language)
            return said("spread_triangular", language, low=low, high=high)
        case "uniform":
            low = printed_amount(float(params["minimum"]), language)
            high = printed_amount(float(params["maximum"]), language)
            return said("spread_uniform", language, low=low, high=high)
        case _:
            assert_never(uncertainty.type)


def _columns(language: Language) -> list[TableColumn]:
    """The five columns a parameter table carries."""
    return [
        TableColumn(key=key, label=said(word, language), short_label=said(word, language))
        for key, word in (
            ("what", "parameter_what"),
            ("value", "parameter_value"),
            ("unit", "parameter_unit"),
            ("spread", "parameter_spread"),
            ("cases", "parameter_cases"),
        )
    ]


def _cases_setting(parameter: Parameter, system: ProductSystem) -> str:
    """The names of the cases that set this parameter, in the system's case order."""
    return ", ".join(case.name for case in system.cases if parameter.name in case.values)


def _row(
    block: ParameterTableBlock,
    parameter: Parameter,
    system: ProductSystem,
    values: Mapping[str, float],
    language: Language,
) -> TableRow:
    """One parameter's row before its cells are printed."""
    what = block.labels.get(parameter.name, first_sentence(parameter.description))
    unit = parameter.unit
    return TableRow(
        key=row_key(parameter.name),
        label=parameter.name,
        cells=[
            what,
            values[parameter.name],
            None if unit in ("", "-") else unit,
            spread_words(parameter, language),
            _cases_setting(parameter, system),
        ],
        printed=[],
        terms=[None, f"param:{block.alias}:{parameter.name}", None, None, None],
        unit=unit,
    )


def _shown(
    block: ParameterTableBlock, system: ProductSystem, held: Mapping[str, Parameter]
) -> list[Parameter]:
    """The parameters the block shows, in their order, kept by the filter it names."""
    names = block.names if block.names is not None else [p.name for p in system.parameters]
    parameters = [held[name] for name in names if name in held]
    if block.only == "uncertain":
        return [parameter for parameter in parameters if parameter.uncertainty is not None]
    if block.only == "changed":
        changed = {name for case in system.cases for name in case.values}
        return [parameter for parameter in parameters if parameter.name in changed]
    return parameters


def _missing(block: ParameterTableBlock, held: Mapping[str, Parameter]) -> list[str]:
    """The names the block names that the system holds not, from `names` then `labels`."""
    names = list(block.names) if block.names is not None else []
    for key in block.labels:
        if key not in names:
            names.append(key)
    return [name for name in names if name not in held]


def parameter_rows(
    block: ParameterTableBlock,
    source: HydratedSource,
    system: ProductSystem,
    values: Mapping[str, float],
    language: Language,
) -> HydratedTable:
    """One source's parameters as a table, one row each in the order of `names` or the system's:
    what the parameter is, its value, unit, spread and the cases that set it. A value's cell
    cites `param:<alias>:<name>`. A name the system holds not is missing and leaves the rest
    drawn."""
    if source.state != "ok":
        return unavailable_table(
            block,
            "unavailable",
            ["source_unread"],
            f"{block.alias} is {source.state}: {source.reason}",
        )
    held = {parameter.name: parameter for parameter in system.parameters}
    missing = _missing(block, held)
    columns = _columns(language)
    rows = [
        _row(block, parameter, system, values, language)
        for parameter in _shown(block, system, held)
    ]
    unique = keyed(rows)
    causes: list[BlockCause] = []
    reasons: list[str] = []
    if missing:
        causes.append("parameter_missing")
        reasons.append(f"{system.name} holds no parameter {', '.join(missing)}")
    if not unique:
        causes.append("no_rows")
        if block.only == "uncertain":
            if block.names is not None:
                names = ", ".join(block.names)
                reasons.append(f"none of the parameters named ({names}) carries a distribution")
            else:
                reasons.append(f"no parameter of {system.name} carries a distribution")
        elif block.only == "changed":
            if block.names is not None:
                names = ", ".join(block.names)
                reasons.append(
                    f"no case of {system.name} sets any of the parameters named ({names})"
                )
            else:
                reasons.append(f"no case of {system.name} sets a parameter")
        elif not missing:
            reasons.append(f"{system.name} holds no parameter")
        state = "unavailable"
    elif missing:
        state = "partial"
    else:
        state = "ok"
    return cited(
        HydratedTable(
            kind=block.kind,
            id=block.id,
            title=block.title,
            state=state,
            causes=causes,
            reason="; ".join(reasons) or None,
            columns=columns,
            rows=printed_rows(unique, columns, block.digits, language),
            missing=missing,
        )
    )
