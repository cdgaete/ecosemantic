"""Edits to a product system as pure functions: each takes a document and returns a new one."""

from __future__ import annotations

import math
import re
import uuid
from collections.abc import Mapping, Sequence
from typing import Literal, overload

from pydantic import JsonValue, ValidationError

from ecosemantic.compute.links import pins
from ecosemantic.compute.overrides import apply_scenario
from ecosemantic.compute.parameters import (
    followed,
    materialize,
    refuse_double_spread,
    refuse_unfollowed_cases,
    require_centred,
)
from ecosemantic.errors import Conflict, Invalid, build_label, error_line
from ecosemantic.model.canonical import base_pin, stale
from ecosemantic.model.entities import (
    Case,
    Exchange,
    ExchangeOverride,
    ExchangeType,
    Override,
    Parameter,
    ParameterPatch,
    Process,
    ProductSystem,
    Scenario,
    Uncertainty,
)
from ecosemantic.model.refs import (
    BackgroundRef,
    Database,
    ElementaryFlowRef,
    ExchangeInput,
    ForegroundRef,
    ProcessInput,
    SystemRef,
)
from ecosemantic.model.validation import linked_reference

ProcessClearable = Literal["comment"]
ExchangeClearable = Literal["formula", "comment", "uncertainty"]


def invalid(error: ValidationError) -> Invalid:
    """The model's validation failure as the typed error a tool renders."""
    return Invalid("; ".join(error_line(e["loc"], e["msg"]) for e in error.errors()))


def _stated(value: str, what: str) -> str:
    """The value as given; Invalid for one that holds nothing but space."""
    if not value.strip():
        raise Invalid(f"{what} is blank")
    return value


def new_product_system(
    name: str, database: Database, description: str, notes: str
) -> ProductSystem:
    """An empty document on one database, with a fresh id and no hash; its name is not blank."""
    return ProductSystem(
        id=uuid.uuid4(),
        name=_stated(name, "the name of a product system"),
        description=description,
        notes=notes,
        database=database,
    )


def patch_product_system(
    system: ProductSystem,
    name: str | None = None,
    description: str | None = None,
    notes: str | None = None,
    reference_process: str | None = None,
    protected: bool | None = None,
) -> ProductSystem:
    """The document with the given fields replaced; at least one must be given, a name is not
    blank, and a reference process must name a process of the document. `protected` is outside
    the content hash, so setting it leaves the system's version where it is."""
    if name is not None:
        _stated(name, "the name of a product system")
    fields = {
        "name": name,
        "description": description,
        "notes": notes,
        "reference_process": reference_process,
        "protected": protected,
    }
    given = {key: value for key, value in fields.items() if value is not None}
    if not given:
        raise Invalid(
            "name at least one of name, description, notes, reference_process or protected"
        )
    try:
        return ProductSystem.model_validate({**system.model_dump(), **given})
    except ValidationError as error:
        raise invalid(error) from error


Placed = tuple[str, str, BackgroundRef | ElementaryFlowRef]


def background_references(system: ProductSystem) -> list[Placed]:
    """Every background and elementary-flow reference of the document, each with where it
    stands: the process code and the exchange name, or the scenario and the exchange id its
    override names."""
    found: list[Placed] = []
    for process in system.processes:
        for exchange in process.exchanges:
            if isinstance(exchange.input, BackgroundRef | ElementaryFlowRef):
                found.append((process.code, exchange.name, exchange.input))
    for scenario in system.scenarios:
        for override in scenario.overrides:
            if isinstance(override, ExchangeOverride) and isinstance(override.input, BackgroundRef):
                found.append(
                    (f"scenario {scenario.name}", str(override.exchange_id), override.input)
                )
    return found


@overload
def _onto(ref: ProcessInput, installed: Database) -> ProcessInput: ...


@overload
def _onto(ref: ExchangeInput | None, installed: Database) -> ExchangeInput | None: ...


def _onto(ref: ExchangeInput | None, installed: Database) -> ExchangeInput | None:
    if isinstance(ref, BackgroundRef):
        return BackgroundRef(database=installed.name, id=ref.id)
    if isinstance(ref, ElementaryFlowRef):
        return ElementaryFlowRef(database=installed.elementary_flows, id=ref.id)
    return ref


def rebase_database(system: ProductSystem, installed: Database) -> ProductSystem:
    """The document on an installed database: its record becomes the installed one, and every
    background and elementary-flow reference of its exchanges and its scenario overrides names
    that database and its elementary flows. Invalid for the record the document holds already."""
    if system.database == installed:
        raise Invalid(
            f"{system.name} is on {build_label(installed.fingerprint)} of "
            f"{installed.name!r} already"
        )
    moved = system.model_copy(deep=True, update={"database": installed})
    for process in moved.processes:
        for exchange in process.exchanges:
            exchange.input = _onto(exchange.input, installed)
    for scenario in moved.scenarios:
        for override in scenario.overrides:
            if isinstance(override, ExchangeOverride) and override.input is not None:
                override.input = _onto(override.input, installed)
    return moved


def _references(ref: ExchangeInput | None, code: str) -> bool:
    return isinstance(ref, ForegroundRef) and ref.code == code


def consumers_of(system: ProductSystem, code: str) -> list[str]:
    """Codes of the processes whose exchanges reference this code."""
    return sorted(
        a.code for a in system.processes if any(_references(e.input, code) for e in a.exchanges)
    )


def _swapping_scenarios(system: ProductSystem, code: str) -> list[str]:
    return sorted(
        s.name
        for s in system.scenarios
        if any(isinstance(o, ExchangeOverride) and _references(o.input, code) for o in s.overrides)
    )


def _overriding_scenarios(system: ProductSystem, exchange_ids: set[uuid.UUID]) -> list[str]:
    return sorted(
        s.name
        for s in system.scenarios
        if any(
            isinstance(o, ExchangeOverride) and o.exchange_id in exchange_ids for o in s.overrides
        )
    )


def add_process(
    system: ProductSystem,
    *,
    code: str,
    name: str,
    unit: str,
    reference_product: str,
    location: str = "GLO",
    comment: str | None = None,
    metadata: dict[str, JsonValue] | None = None,
    production_amount: float = 1.0,
) -> tuple[ProductSystem, Process]:
    """The document with a new process and its production exchange; the code must be free, and
    neither the name nor the reference product blank."""
    if any(a.code == code for a in system.processes):
        raise Conflict(f"process {code!r} already exists in {system.name!r}")
    _stated(name, f"the name of process {code!r}")
    _stated(reference_product, f"the reference product of process {code!r}")
    try:
        process = Process(
            id=uuid.uuid4(),
            code=code,
            name=name,
            unit=unit,
            location=location,
            reference_product=reference_product,
            comment=comment,
            metadata=metadata,
            exchanges=[
                Exchange(
                    id=uuid.uuid4(),
                    type="production",
                    name=reference_product,
                    amount=production_amount,
                    unit=unit,
                )
            ],
        )
    except ValidationError as error:
        raise invalid(error) from error
    out = system.model_copy(deep=True)
    out.processes.append(process)
    return out, process


def patch_process(
    system: ProductSystem,
    code: str,
    *,
    name: str | None = None,
    location: str | None = None,
    reference_product: str | None = None,
    comment: str | None = None,
    metadata: dict[str, JsonValue] | None = None,
    unit: str | None = None,
    clear: Sequence[ProcessClearable] = (),
) -> tuple[ProductSystem, Process]:
    """The document with a process's fields replaced; the unit only while nothing consumes it,
    and neither the name nor the reference product with a blank."""
    if name is not None:
        _stated(name, f"the name of process {code!r}")
    if reference_product is not None:
        _stated(reference_product, f"the reference product of process {code!r}")
    fields = {
        "name": name,
        "location": location,
        "reference_product": reference_product,
        "comment": comment,
    }
    given = {key: value for key, value in fields.items() if value is not None}
    if not given and metadata is None and unit is None and not clear:
        raise Invalid("name at least one field to change")
    out = system.model_copy(deep=True)
    process = out.process(code)
    for key, value in given.items():
        setattr(process, key, value)
    if metadata is not None:
        process.metadata = {**process.metadata, **metadata}
    if "comment" in clear:
        process.comment = None
    if unit is not None:
        consumers = consumers_of(out, code)
        if consumers:
            raise Invalid(f"{code!r} is consumed by {consumers}; its unit cannot change")
        process.unit = unit
        for exchange in process.exchanges:
            if exchange.type == "production":
                exchange.unit = unit
    return out, process


def remove_process(system: ProductSystem, code: str) -> ProductSystem:
    """The document without the process; refused while a process or a scenario depends on it."""
    out = system.model_copy(deep=True)
    process = out.process(code)
    if out.reference_process == code:
        raise Invalid(f"{code!r} is the reference process of {out.name}; set another first")
    consumers = consumers_of(out, code)
    if consumers:
        raise Invalid(f"{code!r} is consumed by {consumers}; delete those exchanges first")
    scenarios = sorted(
        set(_swapping_scenarios(out, code))
        | set(_overriding_scenarios(out, {e.id for e in process.exchanges}))
    )
    if scenarios:
        raise Invalid(f"scenarios {scenarios} reference {code!r}; delete them first")
    out.processes = [a for a in out.processes if a.code != code]
    return out


def same_unit(given: str | None, expected: str, owner: str) -> str:
    """The provider's unit, which a given unit must equal."""
    if given is not None and given != expected:
        raise Invalid(f"{owner!r} is in {expected!r}, not {given!r}")
    return expected


def _link(
    system: ProductSystem,
    ref: SystemRef,
    linked: ProductSystem | None,
    unit: str | None,
    name: str | None,
) -> tuple[str, str]:
    """The unit and name of a link to another system's functional unit, checked against that
    system as it stood at the pin."""
    if ref.product_system_id == system.id:
        raise Invalid(f"{system.name} cannot link itself")
    if linked is None or linked.id != ref.product_system_id or linked.hash != ref.at_hash:
        raise Invalid("a link needs the linked system as it stood at the pin")
    if linked.database.name != system.database.name:
        raise Invalid(f"{linked.name} is on {linked.database.name!r}, not {system.database.name!r}")
    target = linked_reference(linked, system.name)
    if ref.case is not None:
        linked.case(ref.case)
    return (
        same_unit(unit, target.unit, linked.name),
        name if name is not None else target.reference_product,
    )


def _materialised(system: ProductSystem, exchange_id: uuid.UUID) -> tuple[ProductSystem, Exchange]:
    out = materialize(system)
    _, exchange = out.exchange(exchange_id)
    return out, exchange


def _agreeing(
    system: ProductSystem, exchange_id: uuid.UUID, amount: float | None, remedy: str
) -> tuple[ProductSystem, Exchange]:
    """The document materialised, an amount given beside the exchange's formula being the one
    the formula evaluates to, within a relative 1e-12, and Invalid naming both and the remedy
    otherwise."""
    out, exchange = _materialised(system, exchange_id)
    if (
        amount is not None
        and exchange.formula is not None
        and not math.isclose(exchange.amount, amount, rel_tol=1e-12)
    ):
        raise Invalid(
            f"amount {amount!r} is not what formula {exchange.formula!r} evaluates to, "
            f"{exchange.amount!r}: give the amount it evaluates to, or {remedy}"
        )
    return out, exchange


def add_exchange(
    system: ProductSystem,
    code: str,
    *,
    type: ExchangeType,
    input: ExchangeInput | None = None,
    amount: float | None = None,
    formula: str | None = None,
    unit: str | None = None,
    name: str | None = None,
    comment: str | None = None,
    uncertainty: Uncertainty | None = None,
    linked: ProductSystem | None = None,
) -> tuple[ProductSystem, Exchange]:
    """The document with a new exchange on the process, its amount materialised; an amount given
    beside a formula is the one the formula evaluates to, so an exchange as a read answers it
    writes back. A link takes `linked`, the linked system as it stood at the pin."""
    if amount is None and formula is None:
        raise Invalid("give an amount, a formula or both")
    out = system.model_copy(deep=True)
    process = out.process(code)
    if type == "production":
        if input is not None:
            raise Invalid("a production exchange takes no input")
        if any(e.type == "production" for e in process.exchanges):
            raise Invalid(f"{code!r} already has a production exchange")
        unit = same_unit(unit, process.unit, code)
        name = name if name is not None else process.reference_product
    elif type == "product":
        if isinstance(input, ForegroundRef):
            target = out.process(input.code)
            unit = same_unit(unit, target.unit, target.code)
            name = name if name is not None else target.reference_product
        elif isinstance(input, SystemRef):
            unit, name = _link(out, input, linked, unit, name)
        elif isinstance(input, BackgroundRef):
            if input.database != out.database.name:
                raise Invalid(
                    f"{input.database!r} is not this product system's {out.database.name!r}"
                )
            if unit is None or name is None:
                raise Invalid("a background input needs its unit and name resolved")
        else:
            raise Invalid("a product exchange needs a process reference")
    else:
        if not isinstance(input, ElementaryFlowRef):
            raise Invalid("an elementary exchange needs an elementary flow reference")
        if input.database != out.database.elementary_flows:
            raise Invalid(
                f"{input.database!r} is not this product system's {out.database.elementary_flows!r}"
            )
        if unit is None or name is None:
            raise Invalid("an elementary flow input needs its unit and name resolved")
    try:
        exchange = Exchange(
            id=uuid.uuid4(),
            type=type,
            name=name,
            amount=amount if amount is not None else 1.0,
            unit=unit,
            input=input,
            formula=formula,
            comment=comment,
            uncertainty=uncertainty,
        )
    except ValidationError as error:
        raise invalid(error) from error
    process.exchanges.append(exchange)
    out, exchange = _agreeing(out, exchange.id, amount, "give the formula alone")
    refuse_double_spread(out)
    if exchange.uncertainty is not None:
        require_centred(
            exchange.uncertainty, exchange.amount, f"exchange {out.exchange_named(exchange.id)}"
        )
    return out, exchange


def patch_exchange(
    system: ProductSystem,
    exchange_id: uuid.UUID,
    *,
    amount: float | None = None,
    formula: str | None = None,
    name: str | None = None,
    unit: str | None = None,
    comment: str | None = None,
    uncertainty: Uncertainty | None = None,
    clear: Sequence[ExchangeClearable] = (),
) -> tuple[ProductSystem, Exchange]:
    """The document with an exchange's fields replaced; type and input are fixed. An amount on
    an exchange that keeps a formula is the one the formula evaluates to."""
    given = [amount, formula, name, unit, comment, uncertainty]
    if all(value is None for value in given) and not clear:
        raise Invalid("name at least one field to change")
    out = system.model_copy(deep=True)
    process, exchange = out.exchange(exchange_id)
    if "formula" in clear:
        exchange.formula = None
    if "comment" in clear:
        exchange.comment = None
    if "uncertainty" in clear:
        exchange.uncertainty = None
    if formula is not None:
        exchange.formula = formula
    if amount is not None:
        exchange.amount = amount
    if unit is not None:
        if exchange.type == "production":
            raise Invalid("a production unit is the process unit; update the process")
        if isinstance(exchange.input, ForegroundRef):
            target = out.process(exchange.input.code)
            unit = same_unit(unit, target.unit, target.code)
        exchange.unit = unit
    if name is not None:
        exchange.name = name
    if comment is not None:
        exchange.comment = comment
    if uncertainty is not None:
        exchange.uncertainty = uncertainty
    out, exchange = _agreeing(
        out, exchange_id, amount, "clear the formula to set an amount of its own"
    )
    refuse_double_spread(out)
    owner = f"exchange {out.exchange_named(exchange.id)}"
    if uncertainty is not None:
        require_centred(uncertainty, exchange.amount, owner)
    elif amount is not None or formula is not None:
        exchange.uncertainty = followed(exchange.uncertainty, exchange.amount, owner)
    return out, exchange


def remove_exchange(system: ProductSystem, exchange_id: uuid.UUID) -> ProductSystem:
    """The document without the exchange; refused for a production exchange, which states what
    its process makes, and while a scenario overrides it."""
    out = system.model_copy(deep=True)
    process, exchange = out.exchange(exchange_id)
    if exchange.type == "production":
        raise Invalid(
            f"{process.code!r} keeps its production exchange; update its amount or delete "
            "the process"
        )
    scenarios = _overriding_scenarios(out, {exchange_id})
    if scenarios:
        raise Invalid(
            f"scenarios {scenarios} override exchange {out.exchange_named(exchange_id)}; "
            "delete them first"
        )
    process.exchanges = [e for e in process.exchanges if e.id != exchange_id]
    return out


def rebase_links(
    system: ProductSystem, current: Mapping[uuid.UUID, str], linked: uuid.UUID | None = None
) -> tuple[ProductSystem, list[SystemRef]]:
    """The document with each link, or each link to one system, pinned to that system's current
    hash, and the links it moved; Invalid when it links no such system or none is behind."""
    if linked is not None and all(ref.product_system_id != linked for ref in pins(system)):
        raise Invalid(f"{system.name} has no link to product system {linked}")
    out = system.model_copy(deep=True)
    moved: list[SystemRef] = []
    for process in out.processes:
        for exchange in process.exchanges:
            ref = exchange.input
            if not isinstance(ref, SystemRef):
                continue
            if linked is not None and ref.product_system_id != linked:
                continue
            now = current[ref.product_system_id]
            if ref.at_hash == now:
                continue
            exchange.input = ref.model_copy(update={"at_hash": now})
            if exchange.input not in moved:
                moved.append(exchange.input)
    if not moved:
        raise Invalid("every link named is already at its system's current hash")
    return out, moved


def _parameter_users(system: ProductSystem, name: str) -> list[str]:
    symbol = re.compile(rf"\b{re.escape(name)}\b")
    users = [
        f"exchange {e.id} on {a.code}"
        for a in system.processes
        for e in a.exchanges
        if e.formula is not None and symbol.search(e.formula)
    ]
    users += [
        f"parameter {p.name}"
        for p in system.parameters
        if p.formula is not None and symbol.search(p.formula)
    ]
    users += [f"case {c.name}" for c in system.cases if name in c.values]
    return users


def _merge_parameter(existing: Parameter | None, patch: Parameter | ParameterPatch) -> Parameter:
    """The parameter a patch makes: each field it gives replaces the existing one's, and each
    field it omits keeps it. A patch that names no existing parameter states a value or a
    formula of its own."""
    if existing is None:
        if isinstance(patch, Parameter):
            return patch
        try:
            return Parameter(
                name=patch.name,
                value=patch.value,
                formula=patch.formula,
                unit=patch.unit or "",
                description=patch.description or "",
                uncertainty=patch.uncertainty,
            )
        except ValidationError as error:
            raise invalid(error) from error
    sent = patch.model_fields_set
    value = existing.value
    formula = existing.formula
    if "value" in sent and patch.value is not None:
        value, formula = patch.value, None
    elif "formula" in sent and patch.formula is not None:
        value, formula = None, patch.formula
    unit = patch.unit if "unit" in sent and patch.unit is not None else existing.unit
    description = (
        patch.description
        if "description" in sent and patch.description is not None
        else existing.description
    )
    if "uncertainty" in sent:
        uncertainty = patch.uncertainty
    elif formula is not None:
        uncertainty = None
    elif value is not None and value != existing.value:
        uncertainty = followed(existing.uncertainty, value, f"parameter {patch.name!r}")
    else:
        uncertainty = existing.uncertainty
    try:
        return Parameter(
            name=patch.name,
            value=value,
            formula=formula,
            unit=unit,
            description=description,
            uncertainty=uncertainty,
        )
    except ValidationError as error:
        raise invalid(error) from error


def set_parameter_space(
    system: ProductSystem,
    parameters: Sequence[Parameter | ParameterPatch] = (),
    cases: Sequence[Case] = (),
    delete_parameters: Sequence[str] = (),
    delete_cases: Sequence[str] = (),
) -> ProductSystem:
    """The document with parameters patched by name, cases replaced by name and the named ones
    removed.

    A parameter patch keeps every field it omits, and a value it changes carries the existing
    distribution onto the new value. A deleted name is refused when something that survives the
    write still uses it, so one call can drop a parameter together with the formula and the case
    cells that used it.
    """
    if not (parameters or cases or delete_parameters or delete_cases):
        raise Invalid("name parameters or cases to set or delete")
    out = system.model_copy(deep=True)
    for name in delete_cases:
        out.case(name)
    for name in delete_parameters:
        out.parameter(name)
    by_case = {c.name: c for c in out.cases if c.name not in delete_cases}
    by_name = {p.name: p for p in out.parameters if p.name not in delete_parameters}
    for parameter in parameters:
        by_name[parameter.name] = _merge_parameter(by_name.get(parameter.name), parameter)
    out.parameters = list(by_name.values())
    literal = {p.name for p in out.parameters if p.formula is None}
    for case in cases:
        bad = sorted(set(case.values) - literal)
        if bad:
            raise Invalid(f"case {case.name!r} sets {bad}, which are not literal parameters")
        by_case[case.name] = case
    out.cases = list(by_case.values())
    shared = out.shared_variant_names()
    if shared:
        raise Conflict(
            f"{shared} name scenarios of {system.name!r}; a case takes a name no scenario has"
        )
    for name in delete_parameters:
        users = _parameter_users(out, name)
        if users:
            raise Invalid(f"parameter {name!r} is used by {users}; change those first")
    for parameter in out.parameters:
        if parameter.formula is None and parameter.uncertainty is not None:
            require_centred(
                parameter.uncertainty,
                float(parameter.value or 0.0),
                f"parameter {parameter.name!r}",
            )
    refuse_double_spread(out)
    refuse_unfollowed_cases(out)
    return materialize(out)


def _resolved_swap(system: ProductSystem, override: Override) -> Override:
    """The override with its swapped supplier checked against the exchange and the name it gives
    the exchange: a foreground supplier's reference product, or the one a background swap states.
    A swap of an exchange that is no product is left as given, for the dry run to refuse."""
    if not isinstance(override, ExchangeOverride) or override.input is None:
        return override
    _, exchange = system.exchange(override.exchange_id)
    if exchange.type != "product":
        return override
    if isinstance(override.input, ForegroundRef):
        target = system.process(override.input.code)
        same_unit(exchange.unit, target.unit, target.name)
        if override.name is None:
            return override.model_copy(update={"name": target.reference_product})
        return override
    if override.name is None:
        raise Invalid(
            f"a swap of {exchange.name!r} to a background dataset names the supplier it swaps in"
        )
    return override


def add_scenario(
    system: ProductSystem, *, name: str, description: str, overrides: Sequence[Override]
) -> tuple[ProductSystem, Scenario]:
    """The document with a new scenario, its swaps resolved against the exchanges they change and
    applied once to prove it, pinned to the base pin."""
    if any(s.name == name for s in system.scenarios):
        raise Conflict(f"scenario {name!r} already exists in {system.name!r}")
    try:
        scenario = Scenario(
            name=name,
            description=description,
            overrides=[_resolved_swap(system, o) for o in overrides],
            base_hash=base_pin(system),
        )
    except ValidationError as error:
        raise invalid(error) from error
    out = system.model_copy(deep=True)
    out.scenarios.append(scenario)
    if out.shared_variant_names():
        raise Conflict(
            f"case {name!r} exists in {system.name!r}; a scenario takes a name no case has"
        )
    apply_scenario(system, scenario)
    return out, scenario


def remove_scenario(system: ProductSystem, name: str) -> ProductSystem:
    """The document without the scenario."""
    system.scenario(name)
    out = system.model_copy(deep=True)
    out.scenarios = [s for s in out.scenarios if s.name != name]
    return out


def rebase_scenario(system: ProductSystem, name: str) -> tuple[ProductSystem, Scenario]:
    """The document with the scenario applied once more and pinned to the base pin; Invalid for
    a scenario that is at the base already."""
    out = system.model_copy(deep=True)
    scenario = out.scenario(name)
    if not stale(out, scenario):
        raise Invalid(f"scenario {name!r} is at the base of {system.name} already")
    apply_scenario(out, scenario)
    scenario.base_hash = base_pin(out)
    return out, scenario
