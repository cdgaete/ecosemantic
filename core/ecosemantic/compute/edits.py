"""Edits to a product system as pure functions: each takes a document and returns a new one."""

from __future__ import annotations

import math
import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal, overload

from pydantic import JsonValue, ValidationError

from ecosemantic.compute.links import pins
from ecosemantic.compute.overrides import apply_scenario
from ecosemantic.compute.parameters import (
    followed,
    materialize,
    negated,
    refuse_double_spread,
    refuse_unfollowed_cases,
    require_centred,
)
from ecosemantic.errors import Conflict, Invalid, build_label, error_line
from ecosemantic.model.canonical import base_pin, stale
from ecosemantic.model.direction import agrees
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
from ecosemantic.model.validation import linked_reference, sign_remedy, supplier_treats

ProcessClearable = Literal["comment"]
ExchangeClearable = Literal["formula", "comment", "uncertainty"]


@dataclass(frozen=True)
class Supplier:
    """What a write needs of a supplier: its own name, unit and whether it treats waste."""

    name: str
    unit: str
    treats_waste: bool


_NO_SUPPLIERS: Mapping[BackgroundRef, Supplier] = MappingProxyType({})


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
    treats_waste: bool = False,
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
            treats_waste=treats_waste,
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
    positive_at_base(out, new=process.exchanges[0].id)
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
    treats_waste: bool | None = None,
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
    if not given and metadata is None and unit is None and treats_waste is None and not clear:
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
    if treats_waste is not None:
        consumers = consumers_of(out, code)
        if consumers:
            raise Invalid(
                f"{code!r} is consumed by {consumers}; whether it treats waste cannot change"
            )
        scenarios = _swapping_scenarios(out, code)
        if scenarios:
            raise Invalid(
                f"scenarios {scenarios} swap {code!r} in; whether it treats waste cannot change"
            )
        process.treats_waste = treats_waste
        positive_at_base(out)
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


def agreeing(exchange: Exchange, supplier: str, treats: bool) -> None:
    """Invalid where the exchange's type disagrees with whether its supplier treats waste."""
    if agrees(exchange.type, treats=treats):
        return
    if treats:
        raise Invalid(
            f"{supplier!r} treats waste: send waste to it with type waste, and a positive amount"
        )
    raise Invalid(
        f"{supplier!r} makes a product: take it with type product, avoided where the "
        "process's output replaces it. A material that leaves for recycling in a cut-off "
        "database carries no burden and needs no exchange"
    )


def _carries_minus(amount: float) -> bool:
    """Whether an amount carries a minus: a formula that evaluates to zero keeps the sign its
    written form gave it, so -0.0 is a negative amount too."""
    return math.copysign(1.0, amount) < 0


def _turned_positive(exchange: Exchange, base_amount: float) -> None:
    exchange.amount = 0.0 if base_amount == 0 else -base_amount
    if exchange.formula is not None:
        exchange.formula = negated(exchange.formula)
    if exchange.uncertainty is not None:
        exchange.uncertainty = exchange.uncertainty.scaled(-1.0)


def worded(system: ProductSystem, treating: frozenset[BackgroundRef]) -> ProductSystem:
    """The system with a negative production or product from a treatment of one of treating or
    the system written positive as its supplier's word; Invalid naming any other negative
    amount."""
    base = materialize(system)
    amounts = {e.id: e.amount for p in base.processes for e in p.exchanges}
    current = {scenario.name for scenario in system.scenarios if not stale(system, scenario)}
    out = system.model_copy(deep=True)
    changed = False
    turned: set[uuid.UUID] = set()
    for process in out.processes:
        for exchange in process.exchanges:
            if (
                exchange.type == "production"
                and not process.treats_waste
                and _carries_minus(amounts[exchange.id])
            ):
                process.treats_waste = True
                _turned_positive(exchange, amounts[exchange.id])
                turned.add(exchange.id)
                changed = True
    processes = {process.code: process for process in out.processes}
    for process in out.processes:
        for exchange in process.exchanges:
            if (
                exchange.type == "product"
                and (
                    _carries_minus(amounts[exchange.id])
                    or (exchange.formula is None and amounts[exchange.id] == 0)
                )
                and supplier_treats(exchange.input, processes, (), treating) is True
            ):
                exchange.type = "waste"
                _turned_positive(exchange, amounts[exchange.id])
                turned.add(exchange.id)
                changed = True
    turned_types = {
        exchange.id: exchange.type
        for process in out.processes
        for exchange in process.exchanges
        if exchange.id in turned
    }
    for scenario in out.scenarios:
        for override in scenario.overrides:
            if (
                isinstance(override, ExchangeOverride)
                and override.exchange_id in turned
                and override.amount is not None
                and override.amount != 0
            ):
                raise Invalid(
                    f"scenario {scenario.name!r} sets amount {override.amount!r} on exchange "
                    f"{out.exchange_named(override.exchange_id)}: "
                    f"{sign_remedy(turned_types[override.exchange_id])}"
                )
    if changed:
        pin = base_pin(out)
        for scenario in out.scenarios:
            if scenario.name in current:
                scenario.base_hash = pin
    positive_at_base(materialize(out))
    return out if changed else system


def positive_at_base(system: ProductSystem, *, new: uuid.UUID | None = None) -> ProductSystem:
    """The system as given, or Invalid naming every production, product and waste whose amount
    at the base values is below zero; the exchange a write itself makes is named by its name and
    its process."""
    productions: list[str] = []
    others: list[str] = []
    for process in system.processes:
        for exchange in process.exchanges:
            if exchange.type == "elementary" or exchange.amount >= 0:
                continue
            named = (
                f"{exchange.name} ({process.name})"
                if exchange.id == new
                else system.exchange_named(exchange.id)
            )
            (productions if exchange.type == "production" else others).append(named)
    parts: list[str] = []
    if productions:
        parts.append(f"{'; '.join(productions)}: {sign_remedy('production')}")
    if others:
        parts.append(f"{'; '.join(others)}: {sign_remedy('product')}")
    if parts:
        raise Invalid("; ".join(parts))
    return system


def _link(
    system: ProductSystem,
    ref: SystemRef,
    linked: ProductSystem | None,
    unit: str | None,
    name: str | None,
) -> tuple[str, str, Supplier]:
    """The unit, name and supplier of a link to another system's functional unit,
    checked against that system as it stood at the pin."""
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
        Supplier(
            name=linked.name,
            unit=target.unit,
            treats_waste=target.treats_waste,
        ),
    )


def _materialised(system: ProductSystem, exchange_id: uuid.UUID) -> tuple[ProductSystem, Exchange]:
    out = materialize(system)
    _, exchange = out.exchange(exchange_id)
    return out, exchange


def _amount_matches_formula(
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
    avoided: bool = False,
    supplier: Supplier | None = None,
    linked: ProductSystem | None = None,
) -> tuple[ProductSystem, Exchange]:
    """The document with a new exchange on the process, its amount materialised; an amount given
    beside a formula is the one the formula evaluates to, so an exchange as a read answers it
    writes back. A link takes `linked`, the linked system as it stood at the pin, and a
    background supplier takes what the write needs of it."""
    if amount is None and formula is None:
        raise Invalid("give an amount, a formula or both")
    if supplier is not None and not isinstance(input, BackgroundRef):
        raise Invalid("a supplier is only for a background dataset")
    out = system.model_copy(deep=True)
    process = out.process(code)
    resolved: Supplier | None = None
    if type == "production":
        if input is not None:
            raise Invalid("a production exchange takes no input")
        if any(e.type == "production" for e in process.exchanges):
            raise Invalid(f"{code!r} already has a production exchange")
        unit = same_unit(unit, process.unit, code)
        name = name if name is not None else process.reference_product
    elif type != "elementary":
        if isinstance(input, ForegroundRef):
            target = out.process(input.code)
            unit = same_unit(unit, target.unit, target.code)
            name = name if name is not None else target.reference_product
            resolved = Supplier(
                name=target.name,
                unit=target.unit,
                treats_waste=target.treats_waste,
            )
        elif isinstance(input, SystemRef):
            unit, name, linked_supplier = _link(out, input, linked, unit, name)
            resolved = linked_supplier
        elif isinstance(input, BackgroundRef):
            if input.database != out.database.name:
                raise Invalid(
                    f"{input.database!r} is not this product system's {out.database.name!r}"
                )
            if unit is None or name is None or supplier is None:
                raise Invalid("a background input needs its unit, name and supplier resolved")
            unit = same_unit(unit, supplier.unit, supplier.name)
            resolved = supplier
        else:
            raise Invalid(f"a {type} exchange needs a process reference")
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
            avoided=avoided,
        )
    except ValidationError as error:
        raise invalid(error) from error
    if resolved is not None:
        agreeing(exchange, resolved.name, resolved.treats_waste)
    process.exchanges.append(exchange)
    out, exchange = _amount_matches_formula(out, exchange.id, amount, "give the formula alone")
    positive_at_base(out, new=exchange.id)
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
    avoided: bool | None = None,
    clear: Sequence[ExchangeClearable] = (),
) -> tuple[ProductSystem, Exchange]:
    """The document with an exchange's fields replaced; type and input are fixed. An amount on
    an exchange that keeps a formula is the one the formula evaluates to."""
    given = [amount, formula, name, unit, comment, uncertainty, avoided]
    if all(value is None for value in given) and not clear:
        raise Invalid("name at least one field to change")
    out = system.model_copy(deep=True)
    process, exchange = out.exchange(exchange_id)
    if avoided is not None:
        if not exchange.supplied():
            raise Invalid(f"avoided marks a product or a waste; this exchange is {exchange.type}")
        exchange.avoided = avoided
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
    if amount is not None or formula is not None or "formula" in clear:
        out, exchange = _amount_matches_formula(
            out, exchange_id, amount, "clear the formula to set an amount of its own"
        )
        positive_at_base(out)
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
    return positive_at_base(materialize(out))


def _resolved_swap(
    system: ProductSystem,
    override: Override,
    suppliers: Mapping[BackgroundRef, Supplier],
) -> Override:
    """The override with its swapped supplier checked against the exchange and the name it gives
    the exchange: a foreground supplier's reference product, or the one a background swap states.
    A swap of an exchange that is neither product nor waste is left as given, for the dry run to
    refuse."""
    if not isinstance(override, ExchangeOverride) or override.input is None:
        return override
    _, exchange = system.exchange(override.exchange_id)
    if not exchange.supplied():
        return override
    if isinstance(override.input, ForegroundRef):
        target = system.process(override.input.code)
        same_unit(exchange.unit, target.unit, target.name)
        resolved = Supplier(
            name=target.name,
            unit=target.unit,
            treats_waste=target.treats_waste,
        )
        agreeing(exchange, resolved.name, resolved.treats_waste)
        if override.name is None:
            return override.model_copy(update={"name": target.reference_product})
        return override
    if override.name is None:
        raise Invalid(
            f"a swap of {exchange.name!r} to a background dataset names the supplier it swaps in"
        )
    supplier = suppliers.get(override.input)
    if supplier is None:
        raise Invalid(
            f"a swap of {exchange.name!r} to a background dataset needs its supplier resolved"
        )
    agreeing(exchange, supplier.name, supplier.treats_waste)
    return override


def add_scenario(
    system: ProductSystem,
    *,
    name: str,
    description: str,
    overrides: Sequence[Override],
    suppliers: Mapping[BackgroundRef, Supplier] = _NO_SUPPLIERS,
) -> tuple[ProductSystem, Scenario]:
    """The document with a new scenario, its swaps resolved against the exchanges they change and
    applied once to prove it, pinned to the base pin."""
    if any(s.name == name for s in system.scenarios):
        raise Conflict(f"scenario {name!r} already exists in {system.name!r}")
    try:
        scenario = Scenario(
            name=name,
            description=description,
            overrides=[_resolved_swap(system, o, suppliers) for o in overrides],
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
