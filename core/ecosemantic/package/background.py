"""An openLCA JSON-LD package as datasets, elementary flows and methods, read with olca-schema
alone."""

from __future__ import annotations

import zipfile
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, cast, get_args

import olca_schema as o
from olca_schema.zipio import ZipReader

from ecosemantic.errors import Invalid, NotSupported
from ecosemantic.model import units
from ecosemantic.model.entities import Method
from ecosemantic.package.canonical import (
    UNSTATED,
    UNSTATED_NAME,
    Placement,
    cas_number,
    method_parts,
    place,
    unrooted_path,
)
from ecosemantic.package.manifest import MANIFEST, Caveat, read_manifest
from ecosemantic.package.olca import from_olca_uncertainty
from ecosemantic.package.wholeness import makes, named_provider, provider_of, providers, treats
from ecosemantic.ports.classifications import CATEGORY_SCHEME
from ecosemantic.ports.types import Side, directed, side_of

Key = tuple[str, str]
Dataset = dict[str, object]
ExchangeKind = Literal["production", "technosphere", "biosphere"]
ALLOCATED = (
    o.AllocationType.PHYSICAL_ALLOCATION,
    o.AllocationType.ECONOMIC_ALLOCATION,
    o.AllocationType.CAUSAL_ALLOCATION,
)
_DIRECTION_SIDES: dict[o.Direction, Side] = {
    o.Direction.INPUT: "input",
    o.Direction.OUTPUT: "output",
}


@dataclass(frozen=True)
class Unlinked:
    """A product or waste input no dataset in the package provides, and the dataset that would
    have carried its exchange."""

    process: str
    process_id: str
    flow: str
    flow_id: str
    provider_id: str | None
    reason: str
    dataset: str
    position: int
    is_input: bool
    amount: float
    unit: str


@dataclass(frozen=True)
class ImportedMethod:
    """One impact category: its key of database, family, category and indicator, its unit and
    factors, the side its direction names or none where the category states no direction, and how
    many factors it set apart by naming a location, with the caveat a person reads about the
    category or none."""

    key: tuple[str, str, str, str]
    unit: str
    factors: list[tuple[Key, float]]
    direction: Side | None
    caveat: str | None
    set_apart: int = 0

    def method(self) -> Method:
        """The method this category becomes for the engine."""
        return Method.of(self.key, self.unit, direction=self.direction, caveat=self.caveat)


@dataclass(frozen=True)
class ImportedWeighting:
    """One normalisation and weighting set of a method family: its name, none where the bundle
    names none, its weighted score unit, and a factor per category it names, as that category's
    method key with the normalisation and the weight the bundle states for it."""

    family: str
    name: str | None
    unit: str | None
    factors: list[tuple[tuple[str, str, str, str], float | None, float | None]]


@dataclass(frozen=True)
class Import:
    """What a package becomes: datasets, elementary flows, methods, their normalisation and
    weighting sets, what could not link, how many flows carried text that is no CAS number, and
    the locations its processes name."""

    database: str
    biosphere: str
    datasets: dict[Key, Dataset]
    flows: dict[Key, Dataset]
    methods: list[ImportedMethod]
    processes: int
    weightings: list[ImportedWeighting] = field(default_factory=list)
    unlinked: list[Unlinked] = field(default_factory=list)
    cas_set_aside: int = 0
    locations: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class _Flow:
    entity: o.Flow
    reference_property: str
    stored: units.Unit


def _ref_id(ref: o.Ref | None, what: str) -> str:
    if ref is None or ref.id is None:
        raise Invalid(f"{what} carries no reference")
    return ref.id


def _ref_name(ref: o.Ref | None, what: str) -> str:
    if ref is None or ref.name is None:
        raise Invalid(f"{what} has no unit")
    return ref.name


def _distribution(process: o.Process, e: o.Exchange, flow: _Flow, factor: float) -> Dataset:
    """The distribution of an exchange whose amount was multiplied by factor, as the model's
    `Uncertainty`, under the row's `uncertainty` key; none when the exchange has none."""
    uncertainty = from_olca_uncertainty(
        e.uncertainty,
        e.amount or 0.0,
        owner=f"{process.name!r}, exchange of {flow.entity.name!r}",
    )
    return {"uncertainty": uncertainty.scaled(factor) if uncertainty else None}


def _classifications(process: o.Process) -> list[tuple[str, str] | str]:
    """The classifications a dataset carries: its category under openLCA's own system, then each
    tag as the package writes it; a process with neither carries none."""
    categorised: list[tuple[str, str] | str] = []
    if process.category:
        categorised.append((CATEGORY_SCHEME, process.category))
    return [*categorised, *(process.tags or [])]


def exchange_kind(row: Dataset, dataset: str) -> ExchangeKind:
    """The kind an exchange row names, and NotSupported for a kind the port does not name."""
    kind = str(row["type"])
    if kind not in get_args(ExchangeKind):
        raise NotSupported(f"exchange type {kind!r} in {dataset!r} is not one the port names")
    return cast(ExchangeKind, kind)


def exchange_refusal(e: o.Exchange, flow: o.Flow) -> str | None:
    """Why the importer cannot hold this exchange, or None. A waste flow taken in by a process
    that does not treat it as its own reference is not one the core can link to a treater."""
    if flow.flow_type == o.FlowType.WASTE_FLOW and e.is_input and not treats(e, flow.flow_type):
        return "a waste input that is not its process's reference"
    return None


def _direction_side(category: o.ImpactCategory) -> Side | None:
    """The side a category's direction names, or none where the category states no direction."""
    if category.direction is None:
        return None
    return _DIRECTION_SIDES[category.direction]


def _flow_side(flow: _Flow) -> Side | None:
    """The side an elementary flow sits on as the placement of its category names it, or none
    for a flow that is not elementary or whose category no rule places or names no side."""
    if flow.entity.flow_type != o.FlowType.ELEMENTARY_FLOW:
        return None
    placement = place(flow.entity.category)
    if placement is None:
        return None
    return side_of(placement.flow_type, placement.sub_compartment)


class _Reader:
    def __init__(
        self,
        reader: ZipReader,
        name: str,
        foreground: frozenset[str],
        caveats: list[Caveat],
    ) -> None:
        self.reader = reader
        self.database = name
        self.biosphere = f"{name}-biosphere"
        self.reference_symbols = {
            g.id: next(u.name for u in g.units or [] if u.is_ref_unit)
            for g in reader.read_each(o.UnitGroup)
        }
        self.property_groups = {
            p.id: _ref_id(p.unit_group, f"flow property {p.name!r}")
            for p in reader.read_each(o.FlowProperty)
        }
        self.locations = {loc.id: (loc.code, loc.name) for loc in reader.read_each(o.Location)}
        self.named_at: Counter[str] = Counter()
        self.location_names: dict[str, str] = {}
        self.shared_names: dict[str, tuple[str, str]] = {}
        self.sources = {s.id: s.url for s in reader.read_each(o.Source)}
        self.flows = {f.id: self._flow(f) for f in reader.read_each(o.Flow)}
        self.sides: dict[str, Side | None] = {
            flow_id: _flow_side(flow) for flow_id, flow in self.flows.items()
        }
        self.processes = [p for p in reader.read_each(o.Process) if p.id not in foreground]
        self._declared()
        self.producers, self.treaters = providers(
            self.processes, {i: f.entity.flow_type for i, f in self.flows.items()}
        )
        self.unlinked: list[Unlinked] = []
        self.misfits: Counter[str] = Counter()
        self.off_sides: dict[str, dict[str, Side]] = {}
        self.cas_set_aside = 0
        self.listed: dict[str, list[tuple[str, o.ImpactCategory, Key]]] = {}
        self.caveats = caveats
        self.caveat_at: dict[tuple[str, str], tuple[int, str]] = {}
        self.caveat_duplicate: set[int] = set()
        for at, caveat in enumerate(caveats):
            key = (caveat.method, caveat.category)
            if key in self.caveat_at:
                self.caveat_duplicate.add(at)
                self.misfits[
                    f"more than one caveat names {caveat.method!r} > {caveat.category!r}"
                ] += 1
                continue
            self.caveat_at[key] = (at, caveat.text)
        self.caveat_attached: set[int] = set()

    def _location(self, process: o.Process) -> str:
        """The code of the process's location, at the reserved code when it names none. Invalid
        when the package does not hold the location the process names, or holds it without a code
        and a name."""
        if process.location is None:
            self._named(UNSTATED, UNSTATED_NAME)
            return UNSTATED
        at = process.location.id or ""
        if at not in self.locations:
            raise Invalid(
                f"{process.name!r} names location {at!r}, which the package does not hold"
            )
        code, name = self.locations[at]
        if not (code or "").strip() or not (name or "").strip():
            raise Invalid(f"{process.name!r} names location {at!r}, which has no code or no name")
        self._named(code, name)
        return code

    def _named(self, code: str, name: str) -> None:
        """Count the process that names a location at its code, and hold the first name the code
        is named under and the first other name it is also named under."""
        self.named_at[code] += 1
        first = self.location_names.setdefault(code, name)
        if first != name:
            self.shared_names.setdefault(code, (first, name))

    def locations_named(self) -> dict[str, str]:
        """The locations the processes name, code to name, in code order, each code two named
        locations share counted as a misfit once per process that names it."""
        for code, (first, other) in self.shared_names.items():
            self.misfits[f"location code {code!r} named {first!r} and {other!r}"] += self.named_at[
                code
            ]
        return dict(sorted(self.location_names.items()))

    def _url(self, process: o.Process) -> dict[str, str]:
        """The dataset's publication link, when its documentation names one."""
        publication = (
            process.process_documentation.publication if process.process_documentation else None
        )
        if publication is None:
            return {}
        if publication.id not in self.sources:
            raise Invalid(
                f"{process.name!r} names a publication the package lacks: {publication.id}"
            )
        url = self.sources[publication.id]
        return {"url": url} if url else {}

    def _flow(self, flow: o.Flow) -> _Flow:
        reference = next((fp for fp in flow.flow_properties or [] if fp.is_ref_flow_property), None)
        if reference is None:
            raise Invalid(f"flow {flow.name!r} has no reference flow property")
        property_id = _ref_id(reference.flow_property, f"flow {flow.name!r}")
        symbol = self.reference_symbols[self.property_groups[property_id]]
        return _Flow(flow, property_id, units.canonical(units.by_symbol(symbol).group))

    def _declared(self) -> None:
        """Store each product and treated waste in the unit its producers declare on it, so a
        dataset keeps the unit its author gave it; producers that disagree, or declare a unit of
        another quantity, leave the quantity's canonical unit."""
        declared: dict[str, set[str]] = {}
        for process in self.processes:
            for e in process.exchanges or []:
                if e.flow is None or e.flow.id not in self.flows or e.unit is None:
                    continue
                kind = self.flows[e.flow.id].entity.flow_type
                if makes(e, kind) or treats(e, kind):
                    declared.setdefault(e.flow.id, set()).add(e.unit.name or "")
        for flow_id, symbols in declared.items():
            flow = self.flows[flow_id]
            if len(symbols) != 1:
                continue
            unit = units.by_symbol(symbols.pop())
            if unit.group == flow.stored.group:
                self.flows[flow_id] = _Flow(flow.entity, flow.reference_property, unit)

    def _amount(self, process: o.Process, e: o.Exchange, flow: _Flow) -> tuple[float, float]:
        """The exchange amount in the unit the flow is stored in, and the factor that got it
        there."""
        owner = f"an exchange of {process.name!r}"
        if _ref_id(e.flow_property, owner) != flow.reference_property:
            raise NotSupported(
                f"{process.name!r} measures {flow.entity.name!r} in flow property "
                f"{_ref_name(e.flow_property, owner)!r}, not its reference property"
            )
        unit = units.by_symbol(_ref_name(e.unit, owner))
        if unit.group != flow.stored.group:
            raise Invalid(
                f"{process.name!r} measures {flow.entity.name!r} in {unit.name!r}, "
                f"a unit of another quantity"
            )
        factor = unit.factor / flow.stored.factor
        return (e.amount or 0.0) * factor, factor

    def _provider(
        self,
        process: o.Process,
        e: o.Exchange,
        flow: _Flow,
        *,
        dataset: str,
        position: int,
        amount: float,
    ) -> str | None:
        """The provider of an input, and the record of the dataset's exchange when none provides
        it."""
        provider, reason = provider_of(e, flow.entity.flow_type, self.producers, self.treaters)
        named = named_provider(e)
        if provider is None:
            self.unlinked.append(
                Unlinked(
                    process=process.name or process.id,
                    process_id=process.id,
                    flow=flow.entity.name or flow.entity.id,
                    flow_id=flow.entity.id,
                    provider_id=named,
                    reason=reason,
                    dataset=dataset,
                    position=position,
                    is_input=bool(e.is_input),
                    amount=amount,
                    unit=flow.stored.name,
                )
            )
        return provider

    def _factors(
        self, process: o.Process, products: list[o.Exchange]
    ) -> dict[tuple[str, int | None], float]:
        """The share each reference's dataset takes of each exchange that is not a product's own
        output: 1.0 for a lone reference, the product's own factor under physical and economic
        allocation, and the value of the causal factor that names the pair under causal
        allocation."""
        own = {e.internal_id for e in products}
        others = [e for e in process.exchanges or [] if e.internal_id not in own]
        ids = [_ref_id(p.flow, process.name or "") for p in products]
        if len(products) == 1:
            return {(ids[0], e.internal_id): 1.0 for e in others}
        method = process.default_allocation_method
        if method not in ALLOCATED:
            raise Invalid(
                f"{process.name!r} has {len(products)} products and its default allocation "
                f"is {method.value if method else 'none'}, "
                "which is not physical, economic or causal"
            )
        listed = [f for f in process.allocation_factors or [] if f.allocation_type == method]
        if method == o.AllocationType.CAUSAL_ALLOCATION:
            named = {
                (
                    _ref_id(f.product, f"an allocation factor of {process.name!r}"),
                    f.exchange.internal_id if f.exchange is not None else None,
                ): float(f.value or 0.0)
                for f in listed
            }
            for product, product_id in zip(products, ids, strict=True):
                for e in others:
                    if (product_id, e.internal_id) in named:
                        continue
                    raise Invalid(
                        f"{process.name!r} has no causal factor for product "
                        f"{product.flow.name if product.flow else None!r} and exchange "
                        f"{e.flow.name if e.flow else None!r}"
                    )
            return named
        factors = {
            _ref_id(f.product, f"an allocation factor of {process.name!r}"): float(f.value or 0.0)
            for f in listed
        }
        missing = [p.flow.name for p in products if _ref_id(p.flow, "") not in factors]
        if missing:
            raise Invalid(f"{process.name!r} has no {method.value} factor for {missing}")
        shares: dict[tuple[str, int | None], float] = {}
        for product_id in ids:
            for e in others:
                shares[(product_id, e.internal_id)] = factors[product_id]
        return shares

    def datasets(self, process: o.Process) -> dict[Key, Dataset]:
        """One dataset per product of the process, or one for the waste it treats."""
        exchanges = process.exchanges or []
        flows = {e.internal_id: self.flows[_ref_id(e.flow, process.name or "")] for e in exchanges}
        products = [e for e in exchanges if makes(e, flows[e.internal_id].entity.flow_type)]
        treated = [e for e in exchanges if treats(e, flows[e.internal_id].entity.flow_type)]
        if not products and not treated:
            raise Invalid(f"{process.name!r} produces nothing and treats nothing")
        out: dict[Key, Dataset] = {}
        factors = self._factors(process, products or treated)
        product_ids = {e.internal_id for e in products}
        treated_ids = {e.internal_id for e in treated}
        location = self._location(process)
        for reference in products or treated:
            flow = flows[reference.internal_id]
            amount, scale = self._amount(process, reference, flow)
            sign = -1.0 if reference.internal_id in treated_ids else 1.0
            production = sign * amount
            code = f"{process.id}_{flow.entity.id}"
            rows: list[Dataset] = [
                {
                    "input": (self.database, code),
                    "amount": production,
                    "type": "production",
                    "side": "input" if reference.internal_id in treated_ids else "output",
                    "position": 0,
                    "name": flow.entity.name,
                    "unit": flow.stored.name,
                }
                | _distribution(process, reference, flow, sign * scale)
            ]
            at = 1
            for e in exchanges:
                if e.internal_id == reference.internal_id or e.internal_id in product_ids:
                    continue
                factor = factors[(flow.entity.id, e.internal_id)]
                rows.extend(
                    self._rows(process, e, flows[e.internal_id], factor, dataset=code, position=at)
                )
                at += 1
            out[(self.database, code)] = {
                "name": process.name,
                "reference product": flow.entity.name,
                "unit": flow.stored.name,
                "location": location,
                "classifications": _classifications(process),
                "type": "process",
                "comment": process.description,
                "exchanges": rows,
            } | self._url(process)
        return out

    def _rows(
        self,
        process: o.Process,
        e: o.Exchange,
        flow: _Flow,
        factor: float,
        *,
        dataset: str,
        position: int,
    ) -> list[Dataset]:
        if reason := exchange_refusal(e, flow.entity):
            raise NotSupported(f"{process.name!r} takes {flow.entity.name!r} as {reason}")
        amount, scale = self._amount(process, e, flow)
        kind = flow.entity.flow_type
        if kind == o.FlowType.ELEMENTARY_FLOW:
            side: Side = "input" if e.is_input else "output"
            own = self.sides[flow.entity.id]
            if own is not None and side != own:
                self.off_sides.setdefault(flow.entity.id, {})[process.name or process.id] = side
            return [
                {
                    "input": (self.biosphere, flow.entity.id),
                    "amount": amount * factor,
                    "type": "biosphere",
                    "side": side,
                    "position": position,
                    "name": flow.entity.name,
                    "unit": flow.stored.name,
                }
                | _distribution(process, e, flow, scale * factor)
            ]
        provider = self._provider(
            process, e, flow, dataset=dataset, position=position, amount=amount
        )
        if provider is None:
            return []
        sign = -1.0 if (kind == o.FlowType.WASTE_FLOW) != bool(e.is_avoided_product) else 1.0
        return [
            {
                "input": (self.database, f"{provider}_{flow.entity.id}"),
                "amount": amount * factor * sign,
                "type": "technosphere",
                "side": "input" if e.is_input else "output",
                "position": position,
                "name": flow.entity.name,
                "unit": flow.stored.name,
            }
            | _distribution(process, e, flow, scale * factor * sign)
        ]

    def biosphere_flows(self) -> dict[Key, Dataset]:
        """The elementary flows as biosphere datasets, each placed in a compartment of the closed
        vocabulary, with its CAS number where the field holds one and the text as published where
        it does not. A flow whose category no rule places, or whose placement names no side, is a
        misfit and left out; so is every flow of a name placed together from two different
        paths."""
        out: dict[Key, Dataset] = {}
        shared: dict[tuple[str | None, str, str | None], list[str]] = {}
        for flow in self.flows.values():
            if flow.entity.flow_type != o.FlowType.ELEMENTARY_FLOW:
                continue
            path = unrooted_path(flow.entity.category)
            placement = place(flow.entity.category)
            if placement is None:
                self.misfits[f"compartment {path!r}"] += 1
                continue
            if not self._names_a_side(placement):
                continue
            number, published = cas_number(flow.entity.cas)
            if published is not None:
                self.cas_set_aside += 1
            shared.setdefault(
                (flow.entity.name, placement.compartment, placement.sub_compartment), []
            ).append(path)
            out[(self.biosphere, flow.entity.id)] = {
                "name": flow.entity.name,
                "unit": flow.stored.name,
                "compartment": placement.compartment,
                "sub_compartment": placement.sub_compartment,
                "type": placement.flow_type,
                "CAS number": number,
                "CAS as published": published,
                "synonyms": list(flow.entity.synonyms or []),
            }
        self._refuse_shared_names(shared)
        return out

    def _names_a_side(self, placement: Placement) -> bool:
        """Whether the flow's type and sub-compartment name a side; a pair the table does not name
        is counted as a misfit."""
        if side_of(placement.flow_type, placement.sub_compartment) is not None:
            return True
        self.misfits[
            f"{placement.flow_type} flow in {placement.compartment}/"
            f"{placement.sub_compartment} names no side"
        ] += 1
        return False

    def _refuse_shared_names(
        self, shared: Mapping[tuple[str | None, str, str | None], list[str]]
    ) -> None:
        """Count each flow of a name placed in one compartment and sub-compartment from more than
        one category path, so the mapping that put them together is refused."""
        for (name, _compartment, _sub), paths in shared.items():
            if len(set(paths)) < 2:
                continue
            first = paths[0]
            other = next(path for path in paths if path != first)
            for _ in paths:
                self.misfits[
                    f"flows named {name!r} placed together from {first!r} and {other!r}"
                ] += 1

    def _categories(
        self, family: str, method: o.ImpactMethod
    ) -> list[tuple[str, o.ImpactCategory, Key]]:
        """Each category a method lists, its id, the category itself and the key it is registered
        under, in the method's order; a category whose name holds no indicator is counted as a
        misfit and left out, and a reference the package does not hold is refused."""
        if method.id is not None and method.id in self.listed:
            return self.listed[method.id]
        found: list[tuple[str, o.ImpactCategory, Key]] = []
        for ref in method.impact_categories or []:
            category_id = _ref_id(ref, family)
            category = self.reader.read(o.ImpactCategory, category_id)
            if category is None:
                raise Invalid(f"method {family!r} names a category the package lacks")
            named, indicator = method_parts(category.name or "")
            if not named.strip() or not indicator.strip():
                self.misfits[f"category without a name in {family!r}"] += 1
                continue
            found.append((category_id, category, (self.database, family, named, indicator)))
        if method.id is not None:
            self.listed[method.id] = found
        return found

    def methods(self) -> list[ImportedMethod]:
        """Every impact category of every method, each factor in canonical units as the category's
        direction applies it, with the side that direction names or none; a factor on a flow whose
        category no rule places or whose placement names no side stays as stored, since
        `biosphere_flows` counts that flow as a misfit and refuses the install. A method whose
        name is blank and a category whose category or indicator is blank are counted as misfits
        and left out. Each caveat a manifest carries attaches to every category of its method
        family and published name, one naming none is counted as a misfit, and a second caveat
        naming one already named is counted as a misfit too. A factor that names a location is set
        apart and counted, and the category applies the factor without a location to every process;
        a flow the category characterises only with factors that name a location has no factor to
        apply and is not supported. An elementary exchange on the side opposite its flow counts a
        misfit for each process that carries it and each flow the category characterises, where
        the category states a direction."""
        out: list[ImportedMethod] = []
        for method in self.reader.read_each(o.ImpactMethod):
            family = method.name or ""
            if not family.strip():
                self.misfits[f"method without a family in {self.database}"] += 1
                continue
            for _category_id, category, key in self._categories(family, method):
                owner = f"a factor of {category.name!r}"
                direction = _direction_side(category)
                match = self.caveat_at.get((family, category.name or ""))
                if match is not None:
                    at, caveat_text = match
                    self.caveat_attached.add(at)
                else:
                    caveat_text = None
                factors: list[tuple[Key, float]] = []
                located: dict[Key, str] = {}
                characterised: dict[str, str] = {}
                set_apart = 0
                for f in category.impact_factors or []:
                    flow = self.flows[_ref_id(f.flow, owner)]
                    if _ref_id(f.flow_property, owner) != flow.reference_property:
                        raise NotSupported(
                            f"{category.name!r} gives {flow.entity.name!r} in flow property "
                            f"{_ref_name(f.flow_property, owner)!r}, not its reference property"
                        )
                    at_flow = (self.biosphere, flow.entity.id)
                    characterised.setdefault(flow.entity.id, flow.entity.name)
                    if f.location is not None:
                        located.setdefault(at_flow, flow.entity.name)
                        set_apart += 1
                        continue
                    unit = units.by_symbol(_ref_name(f.unit, owner))
                    stored = float(f.value or 0.0) / unit.factor
                    side = self.sides[flow.entity.id]
                    factors.append(
                        (
                            at_flow,
                            directed(stored, direction=direction, side=side)
                            if side is not None
                            else stored,
                        )
                    )
                applied = {flow_key for flow_key, _ in factors}
                for flow_key, flow_name in located.items():
                    if flow_key not in applied:
                        raise NotSupported(
                            f"{family!r} > {category.name!r} characterises "
                            f"{flow_name!r} only with factors that name a location"
                        )
                if direction is not None:
                    for flow_id, flow_name in characterised.items():
                        if flow_id not in self.off_sides:
                            continue
                        for process_name, put_side in sorted(self.off_sides[flow_id].items()):
                            self.misfits[
                                f"{process_name!r} puts {flow_name!r} on its {put_side} side, "
                                f"opposite the flow's own, and {family!r} > {category.name!r}, "
                                "which states a direction, characterises it"
                            ] += 1
                out.append(
                    ImportedMethod(
                        key=key,
                        unit=category.ref_unit or "",
                        factors=factors,
                        direction=direction,
                        caveat=caveat_text,
                        set_apart=set_apart,
                    )
                )
        for at, caveat in enumerate(self.caveats):
            if at not in self.caveat_attached and at not in self.caveat_duplicate:
                self.misfits[
                    f"caveat of {caveat.method!r} names no category {caveat.category!r}"
                ] += 1
        return out

    def weightings(self) -> list[ImportedWeighting]:
        """Every normalisation and weighting set of every method, each factor the method key of
        the category it names with that category's normalisation and weight, and the set's name,
        none of them where the bundle states none, in the bundle's order of families, sets and
        factors. A factor naming a category its family does not list is counted as a misfit, once
        per factor."""
        out: list[ImportedWeighting] = []
        for method in self.reader.read_each(o.ImpactMethod):
            family = method.name or ""
            if not family.strip():
                continue
            keys = {
                category_id: key for category_id, _category, key in self._categories(family, method)
            }
            for nw_set in method.nw_sets or []:
                name = nw_set.name
                factors: list[tuple[tuple[str, str, str, str], float | None, float | None]] = []
                for f in nw_set.factors or []:
                    category_id = _ref_id(
                        f.impact_category, f"weighting set {name!r} of {family!r}"
                    )
                    key = keys.get(category_id)
                    if key is None:
                        self.misfits[
                            f"weighting set {name!r} of {family!r} names a category the family "
                            "lacks"
                        ] += 1
                        continue
                    factors.append((key, f.normalisation_factor, f.weighting_factor))
                out.append(
                    ImportedWeighting(
                        family=family,
                        name=name,
                        unit=nw_set.weighted_score_unit,
                        factors=factors,
                    )
                )
        return out


def read_background(path: Path, name: str, *, foreground: frozenset[str]) -> Import:
    """Read an openLCA package into the datasets, flows and methods of a database called name;
    the processes named in foreground install nothing, and a package that does not fit the
    canonical shape is refused."""
    with ZipReader(str(path)) as reader:
        state = _Reader(reader, name, foreground, _caveats(path))
        datasets: dict[Key, Dataset] = {}
        for process in state.processes:
            datasets.update(state.datasets(process))
        imported = Import(
            database=name,
            biosphere=state.biosphere,
            datasets=datasets,
            flows=state.biosphere_flows(),
            methods=state.methods(),
            processes=len(state.processes),
            weightings=state.weightings(),
            unlinked=state.unlinked,
            cas_set_aside=state.cas_set_aside,
            locations=state.locations_named(),
        )
        require_canonical(name, state.misfits)
    return imported


def _caveats(path: Path) -> list[Caveat]:
    """The caveats a package's manifest carries, and none when the zip carries no manifest."""
    with zipfile.ZipFile(path) as zipped:
        if MANIFEST not in zipped.namelist():
            return []
    return read_manifest(path).caveats


def require_canonical(name: str, misfits: Mapping[str, int]) -> None:
    """Invalid while the import holds anything the canonical shape does not, naming each misfit
    and how many rows carry it."""
    if not misfits:
        return
    found = "; ".join(f"{what} ({count} rows)" for what, count in sorted(misfits.items()))
    raise Invalid(f"{name} does not fit the canonical shape: {found}")


def require_linked(imported: Import) -> None:
    """Invalid while any input of the import has no provider, naming each."""
    if imported.unlinked:
        named = "; ".join(
            f"{u.process!r} takes {u.flow!r} and {u.reason}" for u in imported.unlinked
        )
        raise Invalid(f"{len(imported.unlinked)} inputs are unlinked: {named}")
