"""A product system as an openLCA JSON-LD directory, and back."""

from __future__ import annotations

import re
import shutil
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath

import olca_schema as o
from olca_schema import units as olca_units
from pydantic import ValidationError

from ecosemantic.compute.edits import invalid
from ecosemantic.errors import Invalid, NotFound
from ecosemantic.files import write_whole
from ecosemantic.model import units
from ecosemantic.model.entities import (
    Case,
    Exchange,
    ExchangeType,
    Parameter,
    Process,
    ProductSystem,
    Uncertainty,
)
from ecosemantic.model.refs import (
    BackgroundRef,
    ElementaryFlowRef,
    ForegroundRef,
    SystemRef,
    keygen,
    olca_elementary_flow_id,
    olca_process_id,
    olca_product_flow_id,
    slug,
)
from ecosemantic.model.validation import linked_reference
from ecosemantic.package.olca import (
    bounded,
    bounds_of,
    from_olca_uncertainty,
    to_olca_uncertainty,
)
from ecosemantic.package.sidecar import Sidecar, supplier_key
from ecosemantic.package.wholeness import named_provider
from ecosemantic.ports.records import (
    ExchangeIdentity,
    Identities,
    ProcessIdentity,
    WrittenLognormal,
)
from ecosemantic.ports.resolver import Resolver

DESCRIPTOR = "olca-schema.json"
BASE_TAG = "ecosemantic:base="


@dataclass(frozen=True)
class Stated:
    """The log entry a package's openLCA half was written at, and that entry's result hash."""

    seq: int
    hash: str

    def tag(self) -> str:
        """The product system's tag that names the entry: its hash, then its number."""
        return f"{BASE_TAG}{self.hash}:{self.seq}"


_FOLDERS: dict[type, str] = {
    o.UnitGroup: "unit_groups",
    o.FlowProperty: "flow_properties",
    o.Location: "locations",
    o.Flow: "flows",
    o.Process: "processes",
    o.Parameter: "parameters",
    o.ProductSystem: "product_systems",
}


@dataclass(frozen=True)
class RenderedPackage:
    """The openLCA half of a package as the files it holds: each file's path relative to the
    package root mapped to the exact text written there, beside what openLCA cannot hold of the
    product system."""

    documents: dict[str, str]
    identities: Identities


def parameter_prefix(product_system: ProductSystem) -> str:
    """The prefix keeping this system's global parameters apart in one openLCA database."""
    return slug(product_system.name, "_") + "__"


def rewrite_formula(formula: str, names: set[str], prefix: str) -> str:
    """Prefix every occurrence of a parameter name at a word boundary."""
    if not names:
        return formula
    alternatives = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
    return re.sub(rf"\b({alternatives})\b", lambda m: prefix + m.group(1), formula)


def strip_prefix(text: str, prefix: str) -> str:
    """Remove the prefix wherever it starts a word."""
    return re.sub(r"\b" + re.escape(prefix), "", text)


def _filed_alike(symbol: str, group: str) -> bool:
    filed = olca_units.group_ref(symbol)
    return filed is not None and filed.name == group


def _unit_refs(unit: str) -> tuple[o.Ref, o.Ref, o.Ref]:
    """A unit's openLCA unit, unit group and flow property. openLCA's reference ids stand where
    its reference data files the unit, and the group, under the core's group of that name; ids
    derived from the names stand everywhere else, so a quantity the core keeps apart, such as
    standard volume, stays apart."""
    known = units.by_name(unit)
    symbol = known.symbols[0]
    anchor = units.canonical(known.group).symbols[0]
    if _filed_alike(anchor, known.group):
        group_ref, property_ref = olca_units.group_ref(anchor), olca_units.property_ref(anchor)
    else:
        quantity = known.group.removeprefix("Units of ").capitalize()
        group_ref = _ref(o.RefType.UnitGroup, keygen("unit group", known.group), known.group)
        property_ref = _ref(o.RefType.FlowProperty, keygen("flow property", known.group), quantity)
    unit_ref = olca_units.unit_ref(symbol) if _filed_alike(symbol, known.group) else None
    if unit_ref is None:
        unit_ref = _ref(o.RefType.Unit, keygen("unit", symbol), symbol)
    return unit_ref, group_ref, property_ref


def _refuse_path_id(entity: o.RootEntity) -> None:
    """Invalid for an entity whose id would name a path as its file. An installed database's ids
    are its publisher's text, and a package is refused before any of its files is replaced."""
    filed = f"{entity.id}.json"
    if PureWindowsPath(filed).name != filed:
        raise Invalid(
            f"the id {entity.id!r} of {entity.name!r} is a path, and an entity's id names its file"
        )


def _ref(entity_type: o.RefType, entity_id: str, name: str, **extra: object) -> o.Ref:
    return o.Ref(ref_type=entity_type, id=entity_id, name=name, **extra)


def _factor(property_ref: o.Ref) -> o.FlowPropertyFactor:
    return o.FlowPropertyFactor(
        flow_property=property_ref, conversion_factor=1.0, is_ref_flow_property=True
    )


def _refuse_waste_to_product(
    process: Process, exchange: Exchange, supplier: Process, supplier_name: str
) -> None:
    """Invalid for a waste sent to a supplier whose reference flow is a product; otherwise
    nothing."""
    if exchange.type == "waste" and not supplier.treats_waste:
        raise Invalid(
            f"exchange {exchange.name!r} of process {process.name!r} sends waste to "
            f"{supplier_name!r}, which makes a product"
        )


class UnitTable:
    """The unit groups and flow properties a set of model units needs; each group lists every
    unit used of its quantity against the canonical one."""

    def __init__(self) -> None:
        self.groups: dict[str, o.UnitGroup] = {}
        self.properties: dict[str, o.FlowProperty] = {}

    def refs(self, name: str) -> tuple[o.Ref, o.Ref]:
        """The openLCA unit and flow property references of a model unit."""
        unit = units.by_name(name)
        canonical = units.canonical(unit.group)
        reference, group_ref, property_ref = _unit_refs(canonical.name)
        unit_ref = reference if unit == canonical else _unit_refs(name)[0]
        group = self.groups.setdefault(
            group_ref.id,
            o.UnitGroup(
                id=group_ref.id,
                name=group_ref.name,
                default_flow_property=property_ref,
                units=[
                    o.Unit(
                        id=reference.id,
                        name=reference.name,
                        conversion_factor=1.0,
                        is_ref_unit=True,
                    )
                ],
            ),
        )
        if all(u.id != unit_ref.id for u in group.units or []):
            group.units = [
                *(group.units or []),
                o.Unit(id=unit_ref.id, name=unit_ref.name, conversion_factor=unit.factor),
            ]
        self.properties.setdefault(
            property_ref.id,
            o.FlowProperty(
                id=property_ref.id,
                name=property_ref.name,
                flow_property_type=o.FlowPropertyType.PHYSICAL_QUANTITY,
                unit_group=group_ref,
            ),
        )
        return unit_ref, property_ref

    def entities(self) -> list[o.RootEntity]:
        """The unit groups, then the flow properties."""
        return [*self.groups.values(), *self.properties.values()]


def location_entity(code: str, name: str) -> tuple[o.Ref, o.Location]:
    """The reference to a location code and the location it names, under openLCA's name-based id."""
    return (
        _ref(o.RefType.Location, keygen(code), code),
        o.Location(id=keygen(code), name=name, code=code),
    )


class _Writer:
    def __init__(
        self,
        product_system: ProductSystem,
        resolver: Resolver,
        linked: Mapping[uuid.UUID, ProductSystem],
        state: Stated | None,
    ) -> None:
        self.product_system = product_system
        self.resolver = resolver
        self.linked = linked
        self.state = state
        self.scheme = product_system.database.scheme
        self.prefix = parameter_prefix(product_system)
        self.identities = Identities(parameter_prefix=self.prefix)
        self.units = UnitTable()
        self.locations: dict[str, o.Location] = {}
        self.elementary_flows: dict[str, o.Flow] = {}
        self.links: list[o.ProcessLink] = []
        self.waste_backgrounds: set[BackgroundRef] = {
            exchange.input
            for process in product_system.processes
            for exchange in process.exchanges
            if exchange.type == "waste" and isinstance(exchange.input, BackgroundRef)
        }

    def unit(self, name: str) -> tuple[o.Ref, o.Ref]:
        return self.units.refs(name)

    def location(self, code: str) -> o.Ref:
        ref, entity = location_entity(code, code)
        if code not in self.locations:
            self.locations[code] = entity
            self.identities.locations[keygen(code)] = code
        return ref

    def _flow(self, process: Process, owner: str) -> o.Ref:
        flow_id = str(uuid.uuid5(process.id, "product"))
        flow_type = o.FlowType.WASTE_FLOW if process.treats_waste else o.FlowType.PRODUCT_FLOW
        if flow_id not in self.elementary_flows:
            _, property_ref = self.unit(process.unit)
            self.elementary_flows[flow_id] = o.Flow(
                id=flow_id,
                name=process.reference_product,
                flow_type=flow_type,
                category=f"ecosemantic/{slug(owner, '_')}",
                location=self.location(process.location),
                flow_properties=[_factor(property_ref)],
            )
        return _ref(o.RefType.Flow, flow_id, process.reference_product, flow_type=flow_type)

    def product_flow(self, process: Process) -> o.Ref:
        ref = self._flow(process, self.product_system.name)
        self.identities.product_flows[str(uuid.uuid5(process.id, "product"))] = process.id
        return ref

    def linked_provider(
        self, ref: SystemRef, process: Process, exchange: Exchange
    ) -> tuple[o.Ref, o.Ref]:
        """The flow of the linked system's reference product and the system as openLCA's
        provider, from the system as it stood at the pin; Invalid for a waste sent to a system
        whose reference process makes a product."""
        linked = self.linked.get(ref.product_system_id)
        if linked is None or linked.hash != ref.at_hash:
            raise NotFound(
                f"{process.code} links product system {ref.product_system_id} at {ref.at_hash}, "
                "which the write was not given"
            )
        target = linked_reference(linked, process.code)
        _refuse_waste_to_product(process, exchange, target, linked.name)
        return (
            self._flow(target, linked.name),
            _ref(o.RefType.ProductSystem, str(linked.id), linked.name),
        )

    def background(self, ref: BackgroundRef) -> tuple[o.Ref, o.Ref]:
        info = self.resolver.background(ref)
        flow_id = olca_product_flow_id(self.scheme, ref.id)
        process_id = olca_process_id(self.scheme, ref.id)
        flow_type = (
            o.FlowType.WASTE_FLOW if ref in self.waste_backgrounds else o.FlowType.PRODUCT_FLOW
        )
        if flow_id not in self.elementary_flows:
            _, property_ref = self.unit(info.unit)
            self.elementary_flows[flow_id] = o.Flow(
                id=flow_id,
                name=info.reference_product,
                flow_type=flow_type,
                category=f"{ref.database}/products",
                flow_properties=[_factor(property_ref)],
            )
        self.identities.suppliers[supplier_key(process_id, flow_id)] = ref
        return (
            _ref(o.RefType.Flow, flow_id, info.reference_product, flow_type=flow_type),
            _ref(
                o.RefType.Process,
                process_id,
                info.name,
                location=info.location,
                process_type=o.ProcessType.UNIT_PROCESS,
            ),
        )

    def elementary(self, ref: ElementaryFlowRef) -> tuple[o.Ref, bool]:
        info = self.resolver.flow(ref)
        flow_id = olca_elementary_flow_id(self.scheme, ref.id)
        if flow_id not in self.elementary_flows:
            _, property_ref = self.unit(info.unit)
            category = "Elementary flows/" + info.compartment
            if info.sub_compartment:
                category += f"/{info.sub_compartment}"
            self.elementary_flows[flow_id] = o.Flow(
                id=flow_id,
                name=info.name,
                flow_type=o.FlowType.ELEMENTARY_FLOW,
                category=category,
                flow_properties=[_factor(property_ref)],
            )
            self.identities.elementary_flows[flow_id] = ref
        flow_ref = _ref(o.RefType.Flow, flow_id, info.name, flow_type=o.FlowType.ELEMENTARY_FLOW)
        return flow_ref, info.side == "input"

    def exchange(
        self, process: Process, number: int, exchange: Exchange, names: set[str]
    ) -> o.Exchange:
        unit_ref, property_ref = self.unit(exchange.unit)
        out = o.Exchange(
            internal_id=number,
            amount=exchange.amount,
            unit=unit_ref,
            flow_property=property_ref,
            description=exchange.comment,
            uncertainty=to_olca_uncertainty(exchange.uncertainty),
            amount_formula=(
                rewrite_formula(exchange.formula, names, self.prefix) if exchange.formula else None
            ),
        )
        if exchange.type == "production":
            out.flow = self.product_flow(process)
            out.is_input = process.treats_waste
            out.is_quantitative_reference = True
        elif isinstance(exchange.input, ElementaryFlowRef):
            out.flow, out.is_input = self.elementary(exchange.input)
        elif isinstance(exchange.input, BackgroundRef):
            out.flow, out.default_provider = self.background(exchange.input)
            out.is_input = exchange.type != "waste"
        elif isinstance(exchange.input, ForegroundRef):
            target = self.product_system.process(exchange.input.code)
            _refuse_waste_to_product(process, exchange, target, target.name)
            out.flow = self.product_flow(target)
            out.default_provider = _ref(o.RefType.Process, str(target.id), target.name)
            out.is_input = exchange.type != "waste"
            self.links.append(
                o.ProcessLink(
                    provider=out.default_provider,
                    flow=out.flow,
                    process=_ref(o.RefType.Process, str(process.id), process.name),
                    exchange=o.ExchangeRef(internal_id=number),
                )
            )
        elif isinstance(exchange.input, SystemRef):
            out.flow, provider = self.linked_provider(exchange.input, process, exchange)
            out.is_input = exchange.type != "waste"
            self.links.append(
                o.ProcessLink(
                    provider=provider,
                    flow=out.flow,
                    process=_ref(o.RefType.Process, str(process.id), process.name),
                    exchange=o.ExchangeRef(internal_id=number),
                )
            )
            self.identities.links[f"{process.id}:{number}"] = exchange.input
        else:
            raise Invalid(
                f"exchange {exchange.name!r} references {exchange.input!r}, "
                "which the package cannot carry"
            )
        if exchange.avoided:
            out.is_avoided_product = True
        self.identities.exchanges[f"{process.id}:{number}"] = ExchangeIdentity(
            id=exchange.id, label=exchange.name
        )
        uncertainty = exchange.uncertainty
        if uncertainty is not None:
            bounds = bounds_of(uncertainty)
            if bounds is not None:
                self.identities.exchange_bounds[f"{process.id}:{number}"] = bounds
            if uncertainty.type == "lognormal":
                self.identities.lognormals[f"{process.id}:{number}"] = WrittenLognormal(
                    loc=float(uncertainty.params["loc"]),
                    scale=float(uncertainty.params["scale"]),
                )
        return out

    def parameter(self, parameter: Parameter, names: set[str]) -> o.Parameter:
        """A parameter as openLCA writes it, the bounds openLCA holds nowhere and a lognormal's
        parameters as written kept in the sidecar beside it."""
        spread = parameter.uncertainty
        if spread is not None:
            bounds = bounds_of(spread)
            if bounds is not None:
                self.identities.parameter_bounds[parameter.name] = bounds
            if spread.type == "lognormal":
                self.identities.parameter_lognormals[parameter.name] = WrittenLognormal(
                    loc=float(spread.params["loc"]), scale=float(spread.params["scale"])
                )
        formula = parameter.formula
        return o.Parameter(
            id=str(uuid.uuid5(self.product_system.id, parameter.name)),
            name=self.prefix + parameter.name,
            parameter_scope=o.ParameterScope.GLOBAL_SCOPE,
            is_input_parameter=formula is None,
            value=parameter.value,
            formula=rewrite_formula(formula, names, self.prefix) if formula else None,
            description=parameter.description,
            uncertainty=to_olca_uncertainty(spread),
        )

    def reference(self) -> tuple[Process, int] | None:
        """The reference process and its production exchange's internal id, or None without
        one."""
        code = self.product_system.reference_process
        if code is None:
            return None
        process = self.product_system.process(code)
        for n, exchange in enumerate(process.exchanges, start=1):
            if exchange.type == "production":
                return process, n
        return None

    def render(self) -> RenderedPackage:
        names = {p.name for p in self.product_system.parameters}
        self.identities.parameter_units = {p.name: p.unit for p in self.product_system.parameters}
        processes: list[o.Process] = []
        for process in self.product_system.processes:
            exchanges = [
                self.exchange(process, n, e, names)
                for n, e in enumerate(process.exchanges, start=1)
            ]
            processes.append(
                o.Process(
                    id=str(process.id),
                    name=process.name,
                    description=process.comment,
                    process_type=o.ProcessType.UNIT_PROCESS,
                    category=f"ecosemantic/{slug(self.product_system.name, '_')}",
                    location=self.location(process.location),
                    exchanges=exchanges,
                    last_internal_id=len(exchanges),
                )
            )
            self.identities.processes[str(process.id)] = ProcessIdentity(
                id=process.id, code=process.code
            )
        parameters = [self.parameter(p, names) for p in self.product_system.parameters]
        system = o.ProductSystem(
            id=str(self.product_system.id),
            name=self.product_system.name,
            description=self.product_system.description,
            processes=[
                _ref(o.RefType.Process, str(a.id), a.name) for a in self.product_system.processes
            ],
            process_links=self.links,
            tags=[self.state.tag()] if self.state is not None else None,
            parameter_sets=[
                o.ParameterRedefSet(
                    name=c.name,
                    description=c.description,
                    is_baseline=False,
                    parameters=[
                        o.ParameterRedef(name=self.prefix + k, value=v) for k, v in c.values.items()
                    ],
                )
                for c in self.product_system.cases
            ],
        )
        reference = self.reference()
        if reference is not None:
            root_activity, production = reference
            unit_ref, property_ref = self.unit(root_activity.unit)
            system.ref_process = _ref(o.RefType.Process, str(root_activity.id), root_activity.name)
            system.ref_exchange = o.ExchangeRef(internal_id=production)
            system.target_amount = 1.0
            system.target_flow_property = property_ref
            system.target_unit = unit_ref
        entities = [
            *self.units.entities(),
            *self.locations.values(),
            *self.elementary_flows.values(),
            *processes,
            *parameters,
            system,
        ]
        for entity in entities:
            _refuse_path_id(entity)
        documents = {DESCRIPTOR: '{"version": 2}'}
        for entity in entities:
            documents[f"{_FOLDERS[type(entity)]}/{entity.id}.json"] = entity.to_json()
        return RenderedPackage(documents=documents, identities=self.identities)


def render_package(
    product_system: ProductSystem,
    resolver: Resolver,
    linked: Mapping[uuid.UUID, ProductSystem] | None = None,
    state: Stated | None = None,
) -> RenderedPackage:
    """The openLCA half of a package as the files it holds, with each system it links as it stood
    at the pin, and the log entry it is written at named in the product system's base tag, which
    openLCA keeps through its import and export. Every entity is built before any file is written,
    so a package the render refuses leaves nothing written."""
    return _Writer(product_system, resolver, linked or {}, state).render()


def write_documents(root: Path, documents: Mapping[str, str]) -> None:
    """Write a package's openLCA half into root whole, each document through the write every file
    of a package lands by, once what an older write left under the entity folders is cleared."""
    for folder in _FOLDERS.values():
        shutil.rmtree(root / folder, ignore_errors=True)
    root.mkdir(parents=True, exist_ok=True)
    for path, text in documents.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        write_whole(target, text.encode("utf-8"))


def read_documents(root: Path) -> dict[str, str]:
    """Every document of a package's openLCA half: the descriptor and each file under the entity
    folders, keyed as render_package names them."""
    documents: dict[str, str] = {}
    if (root / DESCRIPTOR).is_file():
        documents[DESCRIPTOR] = (root / DESCRIPTOR).read_text(encoding="utf-8")
    for folder in _FOLDERS.values():
        held = root / folder
        if not held.is_dir():
            continue
        for path in sorted(held.glob("*.json")):
            documents[f"{folder}/{path.name}"] = path.read_text(encoding="utf-8")
    return documents


def write_jsonld(
    product_system: ProductSystem,
    root: Path,
    resolver: Resolver,
    linked: Mapping[uuid.UUID, ProductSystem] | None = None,
    state: Stated | None = None,
) -> Identities:
    """Write the openLCA half of a package into root, with each system it links as it stood at
    the pin, and the log entry it is written at named in the product system's base tag, which
    openLCA keeps through its import and export. Every entity is built before what an older write
    left is cleared, so a write the package refuses leaves that one whole."""
    rendered = render_package(product_system, resolver, linked, state)
    write_documents(root, rendered.documents)
    return rendered.identities


def stated_base(root: Path, product_system_id: uuid.UUID) -> Stated | None:
    """The log entry the openLCA half's product system names in its base tag; None when it
    carries none, Invalid for a base tag that names no entry."""
    for system in _entities(read_documents(root), o.ProductSystem):
        if system.id == str(product_system_id):
            for tag in system.tags or []:
                if tag.startswith(BASE_TAG):
                    named, _, seq = tag[len(BASE_TAG) :].rpartition(":")
                    if not named or not seq.isdigit():
                        raise Invalid(f"the base tag {tag!r} names no entry")
                    return Stated(seq=int(seq), hash=named)
    return None


def _entities(documents: Mapping[str, str], entity_type: type) -> list[o.RootEntity]:
    """Each document of a package's openLCA half under the entity type's folder, in the order the
    package names them."""
    folder = _FOLDERS[entity_type]
    return [
        entity_type.from_json(text)
        for path, text in sorted(documents.items())
        if PurePosixPath(path).parent.as_posix() == folder
    ]


def _written_order(processes: list[o.Process], sidecar: Sidecar) -> list[o.Process]:
    """The processes in the order the sidecar's record lists them, and any it does not list, a
    process openLCA added, after them by id."""
    order = {str(a.id): n for n, a in enumerate(sidecar.product_system.processes)}
    return sorted(processes, key=lambda p: (order.get(p.id, len(order)), p.id))


def _in_written_order(
    held: list[tuple[str, o.Parameter]], units: Mapping[str, str]
) -> list[tuple[str, o.Parameter]]:
    """The parameters in the order the sidecar's units name them, and those it does not name after
    them in the order the package's files come in."""
    order = {name: n for n, name in enumerate(units)}
    return sorted(held, key=lambda named: order.get(named[0], len(order)))


def _unit_name(ref: o.Ref | None) -> str:
    if ref is None or ref.name is None:
        raise Invalid("an exchange without a unit")
    return units.by_symbol(ref.name).name


def _unique_code(name: str, taken: set[str]) -> str:
    base = slug(name, "_") or "process"
    code, n = base, 2
    while code in taken:
        code, n = f"{base}_{n}", n + 1
    taken.add(code)
    return code


Ref = BackgroundRef | ElementaryFlowRef | ForegroundRef | SystemRef | None


class _Reader:
    def __init__(self, documents: Mapping[str, str], sidecar: Sidecar) -> None:
        self.documents = documents
        self.sidecar = sidecar
        self.ident = sidecar.identities
        self.elementary_flows = {f.id: f for f in _entities(documents, o.Flow)}
        self.codes: dict[str, str] = {pid: p.code for pid, p in self.ident.processes.items()}
        self.code_of: dict[uuid.UUID, str] = {p.id: p.code for p in self.ident.processes.values()}
        self.new_ids: dict[str, uuid.UUID] = {}
        self.taken = {p.code for p in self.ident.processes.values()}

    def identity_of(self, process: o.Process) -> tuple[uuid.UUID, str]:
        known = self.ident.processes.get(process.id)
        if known:
            return known.id, known.code
        code = self.codes.get(process.id) or _unique_code(process.name, self.taken)
        self.codes[process.id] = code
        self.new_ids.setdefault(process.id, uuid.uuid4())
        return self.new_ids[process.id], code

    def flow_type_of(self, exchange: o.Exchange) -> o.FlowType | None:
        """The type of the exchange's flow, as its own file states it or else its reference."""
        flow_id = exchange.flow.id if exchange.flow else None
        flow = self.elementary_flows.get(flow_id) if flow_id else None
        return flow.flow_type if flow else (exchange.flow.flow_type if exchange.flow else None)

    def input_of(self, process: o.Process, exchange: o.Exchange) -> tuple[ExchangeType, Ref]:
        if exchange.is_quantitative_reference:
            return "production", None
        link = self.ident.links.get(f"{process.id}:{exchange.internal_id}")
        if link is not None:
            return self.technosphere_kind(process, exchange), link
        flow_id = exchange.flow.id if exchange.flow else None
        flow_type = self.flow_type_of(exchange)
        if flow_type == o.FlowType.ELEMENTARY_FLOW:
            known = self.ident.elementary_flows.get(flow_id)
            if known:
                return "elementary", known
            elementary_flows = self.sidecar.product_system.database.elementary_flows
            return "elementary", ElementaryFlowRef(database=elementary_flows, id=flow_id)
        provider_id = named_provider(exchange)
        supplier = (
            self.ident.suppliers.get(supplier_key(provider_id, flow_id))
            if provider_id and flow_id
            else None
        )
        if supplier:
            return self.technosphere_kind(process, exchange), supplier
        owner = self.ident.product_flows.get(flow_id) if flow_id else None
        if owner is not None:
            return self.technosphere_kind(process, exchange), ForegroundRef(
                code=self.code_of[owner]
            )
        if provider_id is not None and provider_id in self.codes:
            return self.technosphere_kind(process, exchange), ForegroundRef(
                code=self.codes[provider_id]
            )
        raise Invalid(
            f"exchange {exchange.internal_id} of {process.name!r} references a flow "
            "the package cannot place"
        )

    def technosphere_kind(self, process: o.Process, exchange: o.Exchange) -> ExchangeType:
        """The kind of a non-reference technosphere exchange: waste where its flow is a waste
        flow and it is an output or flagged avoided, product otherwise. Invalid for a product
        output that is neither the reference nor avoided: a co-product, and the core holds no
        allocation."""
        flow_type = self.flow_type_of(exchange)
        if (
            flow_type != o.FlowType.WASTE_FLOW
            and not exchange.is_input
            and not exchange.is_avoided_product
        ):
            flow = exchange.flow.name if exchange.flow else None
            raise Invalid(
                f"exchange {exchange.internal_id} of {process.name!r} is a co-product, an output "
                f"of {flow!r} neither the reference nor avoided; the core holds no allocation"
            )
        if flow_type == o.FlowType.WASTE_FLOW and (
            not exchange.is_input or exchange.is_avoided_product
        ):
            return "waste"
        return "product"

    def exchange_of(self, process: o.Process, exchange: o.Exchange) -> Exchange:
        if exchange.amount is None:
            raise Invalid(f"exchange {exchange.internal_id} of {process.name!r} has no amount")
        kind, ref = self.input_of(process, exchange)
        known = self.ident.exchanges.get(f"{process.id}:{exchange.internal_id}")
        flow_name = exchange.flow.name if exchange.flow and exchange.flow.name else ""
        if exchange.is_avoided_product and kind in ("production", "elementary"):
            what = "the quantitative reference" if kind == "production" else "an elementary flow"
            raise Invalid(
                f"exchange {exchange.internal_id} ({flow_name!r}) of process {process.name!r} "
                f"is {what} and cannot carry isAvoidedProduct"
            )
        formula = exchange.amount_formula
        spread = from_olca_uncertainty(
            exchange.uncertainty,
            exchange.amount,
            owner=f"{process.name!r}, exchange of {flow_name!r}",
            written=self.ident.lognormals.get(f"{process.id}:{exchange.internal_id}"),
        )
        uncertainty = bounded(
            spread, self.ident.exchange_bounds.get(f"{process.id}:{exchange.internal_id}")
        )
        return Exchange(
            id=known.id if known else uuid.uuid4(),
            type=kind,
            name=known.label if known else flow_name,
            amount=exchange.amount,
            unit=_unit_name(exchange.unit),
            input=ref,
            formula=strip_prefix(formula, self.ident.parameter_prefix) if formula else None,
            comment=exchange.description,
            uncertainty=uncertainty,
            avoided=bool(exchange.is_avoided_product),
        )

    def parameter_uncertainty(self, name: str, parameter: o.Parameter) -> Uncertainty | None:
        """The distribution openLCA holds on a literal parameter, with the bounds and the
        lognormal's own parameters the sidecar keeps beside it."""
        if not parameter.is_input_parameter:
            return None
        held = from_olca_uncertainty(
            parameter.uncertainty,
            parameter.value if parameter.value is not None else 0.0,
            owner=f"parameter {name!r}",
            written=self.ident.parameter_lognormals.get(name),
        )
        return bounded(held, self.ident.parameter_bounds.get(name))

    def read(self) -> ProductSystem:
        own = str(self.sidecar.product_system.id)
        olca_systems = _entities(self.documents, o.ProductSystem)
        olca_system = next((s for s in olca_systems if s.id == own), None)
        listed = {r.id for r in olca_system.processes or []} if olca_system is not None else set()
        theirs = {r.id for s in olca_systems if s.id != own for r in s.processes or []} - listed
        olca_processes = _written_order(
            [p for p in _entities(self.documents, o.Process) if p.id not in theirs], self.sidecar
        )
        for olca in olca_processes:
            self.identity_of(olca)
        processes: list[Process] = []
        for olca in olca_processes:
            process_id, code = self.identity_of(olca)
            reference = next((e for e in olca.exchanges or [] if e.is_quantitative_reference), None)
            if reference is None or reference.flow is None:
                raise Invalid(f"process {olca.name!r} has no quantitative reference")
            treats_waste = bool(
                reference.is_input and self.flow_type_of(reference) == o.FlowType.WASTE_FLOW
            )
            processes.append(
                Process(
                    id=process_id,
                    code=code,
                    name=olca.name,
                    unit=_unit_name(reference.unit),
                    location=olca.location.name if olca.location else "",
                    reference_product=reference.flow.name or "",
                    treats_waste=treats_waste,
                    comment=olca.description,
                    metadata=self.sidecar.metadata.get(process_id, {}),
                    exchanges=[self.exchange_of(olca, e) for e in olca.exchanges or []],
                )
            )
        prefix = self.ident.parameter_prefix
        held = [
            (p.name[len(prefix) :], p)
            for p in _entities(self.documents, o.Parameter)
            if p.parameter_scope == o.ParameterScope.GLOBAL_SCOPE
            and p.name
            and p.name.startswith(prefix)
        ]
        parameters = [
            Parameter(
                name=name,
                value=p.value if p.is_input_parameter else None,
                formula=(
                    strip_prefix(p.formula, prefix)
                    if (p.formula and not p.is_input_parameter)
                    else None
                ),
                unit=self.ident.parameter_units.get(name, ""),
                description=p.description or "",
                uncertainty=self.parameter_uncertainty(name, p),
            )
            for name, p in _in_written_order(held, self.ident.parameter_units)
        ]
        cases = [
            Case(
                name=s.name or "",
                description=s.description or "",
                values={
                    r.name[len(prefix) :]: r.value
                    for r in s.parameters or []
                    if r.name and r.value is not None
                },
            )
            for s in (olca_system.parameter_sets or [] if olca_system is not None else [])
        ]
        record = self.sidecar.product_system
        try:
            return ProductSystem(
                id=record.id,
                name=record.name,
                description=record.description,
                notes=record.notes,
                database=record.database,
                processes=processes,
                parameters=parameters,
                cases=cases,
                scenarios=self.sidecar.scenarios,
                reference_process=(
                    self.codes[olca_system.ref_process.id]
                    if olca_system is not None and olca_system.ref_process is not None
                    else None
                ),
                protected=record.protected,
                copied_from=record.copied_from,
            )
        except ValidationError as error:
            raise invalid(error) from error


def read_rendered(documents: Mapping[str, str], sidecar: Sidecar) -> ProductSystem:
    """Rebuild the product system from the documents of a package's openLCA half and its retained
    sidecar: its processes in the order the sidecar lists them, and those it does not list after
    them by id."""
    return _Reader(documents, sidecar).read()


def read_jsonld(root: Path, sidecar: Sidecar) -> ProductSystem:
    """Rebuild the product system from the openLCA half of a package and its retained sidecar."""
    return read_rendered(read_documents(root), sidecar)
