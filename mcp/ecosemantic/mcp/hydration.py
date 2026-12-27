"""The one place a report is hydrated: each source read at its pin, the tables the engine answers
over it, and the figures its prose cites.

Every figure comes from the engine over the version a report pins, and every state from a check
made before anything is calculated: the store holds the system, its log reaches the hash, the
variant is one of the version's, each link resolves, the database is served, the build is the
installed one, and the version names a reference process. A source that fails one answers it with a
reason, and each block over it answers no row rather than a number nothing computed.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import cast, get_args

from ecosemantic.compute.attribution import attribution_table
from ecosemantic.compute.boundary import (
    CountedState,
    Holding,
    avoided_label_of,
    counted_of,
    decided,
    holding,
    missing_stages,
    nothing_counted,
    separate_of,
)
from ecosemantic.compute.directions import counted_against, opposing_peers
from ecosemantic.compute.headline import headline_of
from ecosemantic.compute.labels import short_hash, short_label, source_labels
from ecosemantic.compute.links import held_version, reachable
from ecosemantic.compute.narrative import (
    Ref,
    cited_refs,
    placeholders,
    source_pins,
    verify_narrative,
)
from ecosemantic.compute.overrides import apply_variant
from ecosemantic.compute.parameter_table import parameter_rows
from ecosemantic.compute.parameters import evaluate, materialize
from ecosemantic.compute.presentation import (
    about_of,
    body_parts,
    caption_of,
    charted,
    draft_of,
    opening_of,
    prose_runs,
    report_figures,
    report_methods,
    sections_of,
    whole_of,
)
from ecosemantic.compute.reports import (
    BlockCause,
    Cited,
    CitedText,
    Comparison,
    Held,
    HydratedBlock,
    HydratedGraph,
    HydratedImage,
    HydratedNarrative,
    HydratedReport,
    HydratedSource,
    HydratedTable,
    MissingValue,
    PlaceholderValue,
    RunDraws,
    SourceBoundary,
    SourceState,
    Unstated,
    cited_side,
    comparison_table,
    contribution_table,
    evaluate_gate,
    family_of,
    graph_of,
    look_state,
    moved_lines,
    report_check,
    rollup_table,
    sensitivity_table,
    separate_names,
    source_table,
    stated_metadata,
    table_values,
    unavailable_graph,
    unavailable_table,
)
from ecosemantic.compute.stage_graph import stage_graph
from ecosemantic.compute.stage_inputs import stage_inputs_table
from ecosemantic.compute.stage_matrix import matrix_table
from ecosemantic.compute.stages import StageSplit, TakenAway, stage_split, taken_away
from ecosemantic.compute.titles import cites, title_of, with_printed_titles
from ecosemantic.compute.words import report_words, said
from ecosemantic.errors import Invalid, build_label
from ecosemantic.mcp.calculation import contributions_of, demand_of, impact_of
from ecosemantic.mcp.calls import Read
from ecosemantic.mcp.context import ServerContext
from ecosemantic.model.canonical import base_pin, stale
from ecosemantic.model.entities import Method, ProductSystem, Side, method_by_id
from ecosemantic.model.refs import Database, DemandItem, ForegroundRef
from ecosemantic.model.separate import Separate, counted_model
from ecosemantic.model.stages import documents, shared_taking
from ecosemantic.model.validation import (
    SIGN_REMEDY,
    WrongWord,
    negative_exchanges,
    no_reference,
    off_build,
    stuck_without_credit,
)
from ecosemantic.ports.reports import (
    AttributionBlock,
    ComparisonBlock,
    ContributionBlock,
    GateBlock,
    KeyResultBlock,
    Language,
    ModelGraphBlock,
    NarrativeBlock,
    ParameterTableBlock,
    ProductImageBlock,
    ReportBlock,
    ReportDocument,
    RollupBlock,
    SensitivityBlock,
    SourceRef,
    SourceTableBlock,
    StageMatrixBlock,
    StoredReport,
)
from ecosemantic.ports.types import OwnParts, Run, Score, System
from ecosemantic.tables.looks import held_looks

DIFFERENCE_ATTRIBUTION = (
    "attributing a difference to the matrices is a calculation the calculation port does not offer"
)


def _outside_the_port(what: str, noun: str) -> str:
    """Why a block asking for `what` answers no rows: the calculation port computes nothing of that
    kind."""
    return f"a {what} {noun} is a calculation the calculation port does not offer"


@dataclass(frozen=True)
class Hydrating:
    """One source of a report as the store and the engine answered it, and, once it is `ok`, what
    every block over it reads: the counted system with its counted links, the whole with its own
    links, the holding and the choice, its demand and its database's methods by id."""

    source: HydratedSource
    base: ProductSystem | None = None
    counted_linked: dict[uuid.UUID, ProductSystem] = field(default_factory=dict)
    whole: ProductSystem | None = None
    linked: dict[uuid.UUID, ProductSystem] = field(default_factory=dict)
    holding: Holding | None = None
    separate: Separate | None = None
    items: list[DemandItem] = field(default_factory=list)
    methods: dict[str, Method] = field(default_factory=dict)
    unmarked: list[str] = field(default_factory=list)


@dataclass
class _Splits:
    """The splits by stage one hydration has computed, by source alias and method, so a
    report asking one source under one method for its stages twice computes them once."""

    staged: dict[tuple[str, str], StageSplit] = field(default_factory=dict)
    asked: dict[tuple[str, str], OwnParts] = field(default_factory=dict)

    async def split(
        self,
        context: ServerContext,
        alias: str,
        source: Hydrating,
        method: Method,
        language: Language,
    ) -> StageSplit:
        """One source's stage split for the choice it states, computed once in this hydration."""
        if (
            source.base is None
            or source.whole is None
            or source.holding is None
            or source.separate is None
        ):
            raise Invalid(f"the source {alias} is {source.source.state} and holds no system")
        key = (alias, method.id)
        if key not in self.staged:
            if key not in self.asked:
                self.asked[key] = await context.calculation.own_parts(
                    System.of(source.whole, source.linked),
                    source.items,
                    method,
                    source.separate,
                )
            self.staged[key] = stage_split(
                self.asked[key],
                source.holding,
                source.source.reported_separately,
                language,
            )
        return self.staged[key]


@dataclass
class _Runs:
    """The runs of each product system one hydration has listed, once, by product system id."""

    listed: dict[uuid.UUID, list[Run]] = field(default_factory=dict)

    async def of(self, context: ServerContext, product_system_id: uuid.UUID) -> list[Run]:
        """Every run of this product system, listed once in this hydration."""
        if product_system_id not in self.listed:
            self.listed[product_system_id] = await context.runs.list_runs(product_system_id)
        return self.listed[product_system_id]

    async def find(
        self,
        context: ServerContext,
        product_system_id: uuid.UUID,
        run_id: uuid.UUID | None,
    ) -> Run | None:
        """The run under this id among the system's runs, and none where the store lists none."""
        runs = await self.of(context, product_system_id)
        return next((found for found in runs if found.id == run_id), None)


@dataclass
class _Parameters:
    """The parameters of each source one hydration has evaluated, once, by source alias."""

    evaluated: dict[str, dict[str, float]] = field(default_factory=dict)

    def of(self, alias: str, source: Hydrating) -> dict[str, float]:
        """One source's parameter values, evaluated once in this hydration."""
        if source.base is None:
            raise Invalid(f"the source {alias} is {source.source.state} and holds no system")
        if alias not in self.evaluated:
            self.evaluated[alias], _ = evaluate(source.base.parameters, {})
        return self.evaluated[alias]


FACTOR_PAGE = 1000


@dataclass
class _Directions:
    """The applied factors of each category one hydration has read, and the short label of the
    peer each input category is counted against."""

    factors: dict[str, dict[str, float]] = field(default_factory=dict)
    labels: dict[str, str | None] = field(default_factory=dict)

    async def factors_of(self, context: ServerContext, method: Method) -> dict[str, float]:
        """The applied factor of every flow this method characterises, every page read once."""
        if method.id not in self.factors:
            applied: dict[str, float] = {}
            cursor: str | None = None
            while True:
                page = await context.inventory.factors(
                    method.tuple[0], method.id, limit=FACTOR_PAGE, cursor=cursor
                )
                for factor in page.items:
                    applied[factor.flow.id] = factor.factor
                if not page.has_more:
                    break
                cursor = page.next_cursor
            self.factors[method.id] = applied
        return self.factors[method.id]

    async def label_of(
        self, context: ServerContext, method: Method, peers: Sequence[Method]
    ) -> str | None:
        """The short label of the first peer this input category is counted against, or None."""
        if method.id not in self.labels:
            candidates = opposing_peers(method, peers)
            if not candidates:
                self.labels[method.id] = None
                return None
            applied: dict[str, dict[str, float]] = {
                method.id: await self.factors_of(context, method),
            }
            for peer in candidates:
                applied[peer.id] = await self.factors_of(context, peer)
            peer = counted_against(method, applied, candidates)
            self.labels[method.id] = None if peer is None else short_label(peer)
        return self.labels[method.id]


def _pinned_hash(source: SourceRef) -> str:
    """The content hash a source pins; Invalid naming the source that names none."""
    if source.content_hash is None:
        raise Invalid(f"source {source.alias} names no content hash")
    return source.content_hash


def _named_only(source: SourceRef) -> CountedState:
    """The choice of a source not read: the stages it names, counting and separating none."""
    choice = source.reported_separately
    stages = [] if choice is None or choice.stages is None else list(choice.stages)
    return CountedState(
        stages_out=stages,
        counted=[],
        counts_avoided=False,
        separates_avoided=False,
    )


def _choice_decided(source: SourceRef) -> bool:
    """Whether a source not read states the stages of its choice."""
    choice = source.reported_separately
    return choice is not None and choice.stages is not None


def _answered(
    source: SourceRef,
    state: SourceState,
    reason: str | None,
    *,
    label: str,
    states: CountedState,
    decided: bool,
    name: str | None = None,
    current_hash: str | None = None,
    database: Database | None = None,
    unit: str | None = None,
    reference_product: str | None = None,
    avoided: list[str] | None = None,
    avoided_label: str | None = None,
) -> HydratedSource:
    """A source as the checks answered it, carrying every field of the report's own source and
    whether the hash it pins is the one its system holds now."""
    at = _pinned_hash(source)
    return HydratedSource(
        alias=source.alias,
        label=label,
        product_system_id=source.product_system_id,
        content_hash=at,
        short_hash=short_hash(at),
        variant=source.variant,
        quantity=source.quantity,
        role=source.role,
        metadata=dict(source.metadata),
        name=name,
        current_hash=current_hash,
        current=current_hash is not None and current_hash == at,
        unit=unit,
        reference_product=reference_product,
        database=database,
        state=state,
        reason=reason,
        reported_separately=source.reported_separately,
        avoided=[] if avoided is None else avoided,
        avoided_label=avoided_label,
        stages_out=states.stages_out,
        counted=states.counted,
        counts_avoided=states.counts_avoided,
        separates_avoided=states.separates_avoided,
        decided=decided,
    )


def _unmarked_negative(
    whole: ProductSystem, linked: Mapping[uuid.UUID, ProductSystem]
) -> list[str]:
    """Each non-elementary exchange below zero in the system or a linked system that carries no
    avoided word, named as WrongWord names it."""
    others = sorted(linked.values(), key=lambda doc: str(doc.id))
    documents = [(None, whole), *((doc.name, doc) for doc in others if doc.id != whole.id)]
    return [
        WrongWord(
            owner=owner,
            process=process.code,
            exchange=exchange.name,
            amount=exchange.amount,
            remedy=SIGN_REMEDY,
        ).named
        for owner, process, exchange in negative_exchanges(documents)
        if not exchange.avoided
    ]


async def hydrate_source(
    context: ServerContext, source: SourceRef, label: str, language: Language
) -> Hydrating:
    """One source of a report, read at the hash it pins and materialised under the variant it
    names, labelled by the name it is told apart by in the report. The state it answers is the
    first check that fails, and nothing is calculated for it; Invalid for a source that names no
    content hash."""
    at = _pinned_hash(source)
    not_read = _named_only(source)
    not_read_decided = _choice_decided(source)
    listed = {summary.id: summary for summary in await context.storage.list_product_systems()}
    summary = listed.get(source.product_system_id)
    if summary is None:
        return Hydrating(
            _answered(
                source,
                "system_missing",
                f"the store holds no product system {source.product_system_id}",
                label=label,
                states=not_read,
                decided=not_read_decided,
            )
        )
    current_hash = (await context.storage.log(source.product_system_id))[-1].result_hash
    version = await held_version(context.storage, source.product_system_id, at)
    if version is None:
        return Hydrating(
            _answered(
                source,
                "version_missing",
                f"{summary.name} holds no version {at}; it is at {current_hash}",
                label=label,
                states=not_read,
                decided=not_read_decided,
                name=summary.name,
                current_hash=current_hash,
            )
        )
    named = [scenario.name for scenario in version.scenarios]
    named += [case.name for case in version.cases]
    if source.variant is not None and source.variant not in named:
        return Hydrating(
            _answered(
                source,
                "variant_missing",
                f"{version.name} names no scenario or case {source.variant!r}; it has {named}",
                label=label,
                states=not_read,
                decided=not_read_decided,
                name=version.name,
                current_hash=current_hash,
                database=version.database,
            )
        )
    scenario = next((s for s in version.scenarios if s.name == source.variant), None)
    if scenario is not None and stale(version, scenario):
        return Hydrating(
            _answered(
                source,
                "variant_stale",
                f"scenario {scenario.name!r} is pinned to {scenario.base_hash}, and "
                f"{version.name} stands at {base_pin(version)}; rebase_scenario rebases it",
                label=label,
                states=not_read,
                decided=not_read_decided,
                name=version.name,
                current_hash=current_hash,
                database=version.database,
            )
        )
    reach = await reachable(version, context.storage)
    if reach.missing is not None:
        return Hydrating(
            _answered(
                source,
                "link_missing",
                reach.missing,
                label=label,
                states=not_read,
                decided=not_read_decided,
                name=version.name,
                current_hash=current_hash,
                database=version.database,
            )
        )
    if reach.refused is not None:
        return Hydrating(
            _answered(
                source,
                "link_invalid",
                reach.refused,
                label=label,
                states=not_read,
                decided=not_read_decided,
                name=version.name,
                current_hash=current_hash,
                database=version.database,
            )
        )
    whole = (
        materialize(version) if source.variant is None else apply_variant(version, source.variant)
    )
    found = holding(whole, reach.linked)
    choice = source.reported_separately
    missing = missing_stages(found, choice, version.name, language)
    if missing is not None:
        return Hydrating(
            _answered(
                source,
                "stage_missing",
                missing,
                label=label,
                states=not_read,
                decided=not_read_decided,
                name=version.name,
                current_hash=current_hash,
                database=version.database,
            )
        )
    separate = separate_of(found, choice)
    shared = shared_taking(
        whole,
        reach.linked,
        separate.stages,
        separate.avoided_products,
    )
    if shared is not None:
        return Hydrating(
            _answered(
                source,
                "shared_taking",
                said(
                    "reason_shared_taking",
                    language,
                    system=shared.system,
                    taker=shared.taker,
                    stage=shared.stage,
                ),
                label=label,
                states=not_read,
                decided=not_read_decided,
                name=version.name,
                current_hash=current_hash,
                database=version.database,
            )
        )
    stuck = stuck_without_credit(whole, reach.linked)
    if stuck:
        if len(stuck) == 1:
            named = stuck[0]
        elif language == "es":
            named = f"{', '.join(stuck[:-1])} y {stuck[-1]}"
        else:
            named = f"{', '.join(stuck[:-1])} and {stuck[-1]}"
        return Hydrating(
            _answered(
                source,
                "loop_without_credit",
                said("reason_loop_without_credit", language, named=named),
                label=label,
                states=not_read,
                decided=not_read_decided,
                name=version.name,
                current_hash=current_hash,
                database=version.database,
            )
        )
    base, counted_linked = counted_model(whole, reach.linked, separate)
    states = counted_of(found, choice)
    answered = decided(found, choice)
    if answered:
        nothing = nothing_counted(found, choice, version.name, language)
        if nothing is not None:
            return Hydrating(
                _answered(
                    source,
                    "nothing_counted",
                    nothing,
                    label=label,
                    states=not_read,
                    decided=not_read_decided,
                    name=version.name,
                    current_hash=current_hash,
                    database=version.database,
                )
            )
    avoided_label = avoided_label_of(found, choice, language)
    served = {database.name: database for database in await context.inventory.list_databases()}
    installed = served.get(version.database.name)
    if installed is None:
        return Hydrating(
            _answered(
                source,
                "database_missing",
                f"this server serves no database {version.database.name!r}; "
                "list_databases names the ones it does",
                label=label,
                states=not_read,
                decided=not_read_decided,
                name=version.name,
                current_hash=current_hash,
                database=version.database,
            )
        )
    off = off_build([version, *reach.linked.values()], installed)
    if off:
        return Hydrating(
            _answered(
                source,
                "other_build",
                f"{', '.join(document.name for document in off)} name a build of "
                f"{installed.name} other than the installed {build_label(installed.fingerprint)}",
                label=label,
                states=not_read,
                decided=not_read_decided,
                name=version.name,
                current_hash=current_hash,
                database=version.database,
            )
        )
    stopped = no_reference(version, source.alias)
    if stopped is not None:
        return Hydrating(
            _answered(
                source,
                "no_reference_process",
                stopped,
                label=label,
                states=not_read,
                decided=not_read_decided,
                name=version.name,
                current_hash=current_hash,
                database=version.database,
            )
        )
    reference = whole.process(cast("str", whole.reference_process))
    unit = reference.unit
    return Hydrating(
        source=_answered(
            source,
            "ok",
            None,
            label=label,
            states=states,
            decided=answered,
            name=version.name,
            current_hash=current_hash,
            database=version.database,
            unit=unit,
            reference_product=reference.reference_product,
            avoided=list(found.avoided),
            avoided_label=avoided_label,
        ),
        base=base,
        counted_linked=counted_linked,
        whole=whole,
        linked=reach.linked,
        holding=found,
        separate=separate,
        items=demand_of(base, None),
        unmarked=_unmarked_negative(version, reach.linked),
        methods={
            method.id: method
            for method in await context.inventory.list_methods(version.database.name)
        },
    )


def _added(into: list[str], names: Iterable[str]) -> None:
    """Each name this list holds not, in the order given."""
    into.extend(name for name in names if name not in into)


def _wanted(
    document: ReportDocument, distribution: Mapping[str, Run | None]
) -> dict[str, list[str]]:
    """The methods each source is scored under: those a comparison naming it asks for, the one a
    headline of it states, those a figure of its title or narrative body cites, and those the
    categories of a distribution run score, each once, in the order they stand."""
    wanted: dict[str, list[str]] = {source.alias: [] for source in document.sources}
    for block in document.blocks():
        if isinstance(block, ComparisonBlock):
            for alias in block.aliases:
                _added(wanted[alias], block.method_ids)
        if isinstance(block, KeyResultBlock):
            _added(wanted[block.alias], [block.method_id])
        if isinstance(block, SensitivityBlock) and block.draw == "distribution":
            run = distribution.get(block.id)
            if run is not None and run.result is not None and block.alias in wanted:
                for category in run.result.categories:
                    _added(wanted[block.alias], [category.method_id])
        for ref in cited_refs(block):
            if ref.kind == "score" and ref.method_id is not None and ref.owner in wanted:
                _added(wanted[ref.owner], [ref.method_id])
    return wanted


async def _scored(
    context: ServerContext,
    wanted: Mapping[str, Sequence[str]],
    hydrated: Mapping[str, Hydrating],
) -> dict[str, dict[str, Score]]:
    """Each source's scores under the methods named for it, from one calculation over those its
    database holds; a source that was not read has none."""
    found: dict[str, dict[str, Score]] = {}
    for alias, method_ids in wanted.items():
        source = hydrated[alias]
        if source.base is None:
            continue
        methods = [source.methods[one] for one in method_ids if one in source.methods]
        if not methods:
            continue
        result = await impact_of(
            context.calculation,
            source.base,
            methods,
            demand=source.items,
            linked=source.counted_linked,
        )
        found[alias] = {score.method_id: score for score in result.scores}
    return found


def _methods_of(aliases: Sequence[str], hydrated: Mapping[str, Hydrating]) -> dict[str, Method]:
    """Every method the named sources' databases hold, by id."""
    return {method.id: method for alias in aliases for method in hydrated[alias].methods.values()}


def _unread(alias: str, source: Hydrating) -> str:
    """Why a block over this source answers nothing: the source is in a state the engine cannot
    read, and the reason the check gave."""
    return f"{alias} is {source.source.state}: {source.source.reason}"


async def _rollup(
    context: ServerContext,
    block: RollupBlock,
    hydrated: Mapping[str, Hydrating],
    splits: _Splits,
    language: Language,
) -> HydratedTable:
    """A source's score summed under the block's method, decomposed by stage at no cut-off, which
    states the stages, the processes' own shares and the inputs each one draws."""
    methods = _methods_of(block.aliases, hydrated)
    method = methods.get(block.method_id)
    split_results: dict[str, StageSplit] = {}
    if method is not None:
        for alias in block.aliases:
            source = hydrated[alias]
            if source.base is None:
                continue
            split_results[alias] = await splits.split(context, alias, source, method, language)
    return rollup_table(
        block,
        {alias: hydrated[alias].source for alias in block.aliases},
        split_results,
        method,
        language,
    )


async def _contribution(
    context: ServerContext,
    block: ContributionBlock,
    hydrated: Mapping[str, Hydrating],
    splits: _Splits,
    language: Language,
) -> HydratedTable:
    """One source's score decomposed over the view its block names, or the state the view or the
    source answers."""
    if block.by == "sankey":
        return unavailable_table(
            block, "not_available", ["outside_the_engine"], _outside_the_port("sankey", "view")
        )
    source = hydrated[block.alias]
    if source.base is None:
        return unavailable_table(
            block, "unavailable", ["source_unread"], _unread(block.alias, source)
        )
    method = source.methods.get(block.method_id)
    if method is None:
        return unavailable_table(
            block,
            "unavailable",
            ["method_missing"],
            f"the database of {block.alias} holds no method {block.method_id}",
        )
    if block.by == "stage":
        split = await splits.split(context, block.alias, source, method, language)
        return contribution_table(block, source.source, split, method, language)
    if block.stage is not None:
        split = await splits.split(context, block.alias, source, method, language)
        return stage_inputs_table(block, source.source, split, method, language)
    result = await contributions_of(
        context.calculation,
        source.base,
        source.counted_linked,
        method,
        source.items,
        separate=Separate(),
        by=block.by,
        top_n=block.top_n,
        max_level=block.max_level,
        max_nodes=block.max_nodes,
        cutoff=block.cutoff,
        variant=source.source.variant,
    )
    stage_split = None
    if separate_names(source.source):
        stage_split = await splits.split(context, block.alias, source, method, language)
    return contribution_table(
        block, source.source, result, method, language, stage_split=stage_split
    )


def _sampled(item: DemandItem) -> str:
    """A demand item as a reason names it: the process it asks for and how much of it."""
    ref = item.ref
    return f"{item.amount:g} of {ref.code if isinstance(ref, ForegroundRef) else ref.id}"


async def _graph(
    context: ServerContext,
    block: ModelGraphBlock,
    hydrated: Mapping[str, Hydrating],
    splits: _Splits,
    language: Language,
) -> HydratedGraph:
    """One source's model as its stages and arrows under the block's method, or the state the
    source, the method or a model stating no stage answers."""
    source = hydrated[block.alias]
    if source.base is None or source.whole is None:
        return unavailable_graph(block, ["source_unread"], _unread(block.alias, source))
    method = source.methods.get(block.method_id)
    if method is None:
        return unavailable_graph(
            block,
            ["method_missing"],
            f"the database of {block.alias} holds no method {block.method_id}",
        )
    split = await splits.split(context, block.alias, source, method, language)
    scale = source.source.quantity
    graph = stage_graph(source.whole, source.linked, split, method.unit, scale, language)
    if graph is None:
        return unavailable_graph(
            block,
            ["no_stages"],
            f"no process of {source.source.name} states a life_cycle_stage; "
            "state life_cycle_stage on the processes of the model",
        )
    return graph_of(block, graph, split, scale, language)


def run_fault(run: Run, source: Hydrating, language: Language) -> tuple[BlockCause, str] | None:
    """Why a run cannot be shown over this source, or none where it fits."""
    if run.at_hash != source.source.content_hash:
        return (
            "run_moved",
            f"run {run.id} was computed at {run.at_hash}, and the source pins "
            f"{source.source.content_hash}",
        )
    if run.status != "done" or run.result is None:
        return ("run_unfinished", f"run {run.id} is {run.status} with no result")
    if run.demand != source.items:
        sampled = ", ".join(_sampled(item) for item in run.demand)
        return (
            "run_other_demand",
            f"run {run.id} sampled {sampled or 'nothing'}, not the demand the source pins",
        )
    if source.separate is None:
        return ("source_unread", _unread(source.source.alias, source))
    if run.separate != source.separate:
        run_choice = json.dumps(run.separate.model_dump())
        source_choice = json.dumps(source.separate.model_dump())
        return (
            "run_other_boundary",
            said(
                "reason_run_other_boundary",
                language,
                run=str(run.id),
                run_choice=run_choice,
                source_choice=source_choice,
            ),
        )
    return None


async def fitting_run(context: ServerContext, source: Hydrating) -> uuid.UUID | None:
    """The newest finished run of the source's product system that it may show, or none."""
    if source.source.variant is not None or source.base is None:
        return None
    runs = await context.runs.list_runs(source.source.product_system_id)
    return next((run.id for run in runs if run_fault(run, source, "en") is None), None)


async def _sensitivity(
    context: ServerContext,
    block: SensitivityBlock,
    hydrated: Mapping[str, Hydrating],
    runs: _Runs,
    language: Language,
) -> HydratedTable:
    """One source's spread under the study its block names: the categories of the Monte Carlo run
    it reads, or the state that keeps it from reading one."""
    if block.mode != "monte_carlo":
        return unavailable_table(
            block, "not_available", ["outside_the_engine"], _outside_the_port(block.mode, "study")
        )
    source = hydrated[block.alias]
    if source.source.variant is not None:
        return unavailable_table(
            block,
            "unavailable",
            ["variant_without_run"],
            f"{block.alias} is read under variant {source.source.variant!r}, which a run holds not",
        )
    base = source.base
    if base is None:
        return unavailable_table(
            block, "unavailable", ["source_unread"], _unread(block.alias, source)
        )
    run = await runs.find(context, source.source.product_system_id, block.run_id)
    if run is None:
        return unavailable_table(
            block,
            "unavailable",
            ["run_missing"],
            f"the store lists no run {block.run_id} of {source.source.product_system_id}",
        )
    fault = run_fault(run, source, language)
    if fault is not None:
        cause, reason = fault
        return unavailable_table(
            block,
            "unavailable",
            [cause],
            reason,
        )
    return sensitivity_table(block, source.source, run, language)


async def _table(
    context: ServerContext,
    block: ReportBlock,
    hydrated: Mapping[str, Hydrating],
    scores: Mapping[str, Mapping[str, Score]],
    splits: _Splits,
    runs: _Runs,
    parameters: _Parameters,
    language: Language,
) -> HydratedTable:
    """The table one block answers from what the engine computed over the sources it names."""
    if isinstance(block, ComparisonBlock):
        return comparison_table(
            block,
            {alias: hydrated[alias].source for alias in block.aliases},
            scores,
            _methods_of(block.aliases, hydrated),
            language,
        )
    if isinstance(block, SourceTableBlock):
        return source_table(block, [one.source for one in hydrated.values()], language)
    if isinstance(block, StageMatrixBlock):
        source = hydrated[block.alias]
        if source.base is None:
            return unavailable_table(
                block, "unavailable", ["source_unread"], _unread(block.alias, source)
            )
        methods: dict[str, Method] = {}
        split_results: dict[str, StageSplit] = {}
        for method_id in block.method_ids:
            method = source.methods.get(method_id)
            if method is None:
                continue
            methods[method_id] = method
            split_results[method_id] = await splits.split(
                context, block.alias, source, method, language
            )
        return matrix_table(block, source.source, split_results, methods, language)
    if isinstance(block, ParameterTableBlock):
        source = hydrated[block.alias]
        if source.base is None or source.whole is None:
            return unavailable_table(
                block, "unavailable", ["source_unread"], _unread(block.alias, source)
            )
        return parameter_rows(
            block,
            source.source,
            source.whole,
            parameters.of(block.alias, source),
            language,
        )
    if isinstance(block, RollupBlock):
        return await _rollup(context, block, hydrated, splits, language)
    if isinstance(block, ContributionBlock):
        return await _contribution(context, block, hydrated, splits, language)
    if isinstance(block, AttributionBlock):
        if block.by is None:
            return unavailable_table(
                block, "not_available", ["outside_the_engine"], DIFFERENCE_ATTRIBUTION
            )
        base = hydrated[block.base_alias]
        other = hydrated[block.other_alias]
        for alias, source in ((block.base_alias, base), (block.other_alias, other)):
            if source.base is None:
                return unavailable_table(
                    block, "unavailable", ["source_unread"], _unread(alias, source)
                )
        method = base.methods.get(block.method_id)
        if method is None:
            return unavailable_table(
                block,
                "unavailable",
                ["method_missing"],
                f"the database of {block.base_alias} holds no method {block.method_id}",
            )
        other_method = other.methods.get(block.method_id)
        if other_method is None:
            return unavailable_table(
                block,
                "unavailable",
                ["method_missing"],
                f"the database of {block.other_alias} holds no method {block.method_id}",
            )
        base_split = await splits.split(context, block.base_alias, base, method, language)
        other_split = await splits.split(context, block.other_alias, other, other_method, language)
        return attribution_table(
            block, base.source, other.source, base_split, other_split, method, language
        )
    if isinstance(block, SensitivityBlock):
        return await _sensitivity(context, block, hydrated, runs, language)
    raise Invalid(f"a {block.kind} block answers prose, a gate or a headline, not a table")


def _cited_score(
    ref: Ref,
    hydrated: Mapping[str, Hydrating],
    scores: Mapping[str, Mapping[str, Score]],
) -> PlaceholderValue | None:
    """The figure a `score:<alias>:<method_id>` ref answers over the score the engine read times
    the source's quantity, or none where the report holds no such source or score."""
    if ref.method_id is None:
        return None
    source = hydrated.get(ref.owner)
    score = scores.get(ref.owner, {}).get(ref.method_id)
    if source is None or score is None:
        return None
    method = source.methods.get(ref.method_id)
    if method is None:
        return None
    return PlaceholderValue(
        key=ref.text,
        value=score.value * source.source.quantity,
        unit=method.unit,
        method_id=ref.method_id,
        family=family_of(method),
        sides=[cited_side(source.source)],
    )


def _cited_metadata(ref: Ref, hydrated: Mapping[str, Hydrating]) -> Held | None:
    """The text a `meta:<alias>:<key>` ref answers as it stands, a number as JSON writes it with
    the number it holds, or why the source's metadata states no such text or number."""
    source = hydrated.get(ref.owner)
    if source is None:
        return None
    key = ref.name
    if key is None:
        raise Invalid(f"{ref.text} names no metadata key")
    stated = stated_metadata(source.source, key)
    if isinstance(stated, Unstated):
        return MissingValue(key=ref.text, cause=stated.cause, reason=stated.reason)
    if not isinstance(stated, str):
        return CitedText(key=ref.text, text=json.dumps(stated), number=stated)
    alias = source.source.alias
    if not stated.strip():
        return MissingValue(
            key=ref.text,
            cause="figure_unstated",
            reason=f"{alias} metadata {key} holds no character other than space",
        )
    if "".join(stated.splitlines()) != stated:
        return MissingValue(
            key=ref.text,
            cause="figure_unstated",
            reason=f"{alias} metadata {key} holds a line break",
        )
    if "{{" in stated:
        return MissingValue(
            key=ref.text,
            cause="figure_unstated",
            reason=f"{alias} metadata {key} holds " + "{{",
        )
    return CitedText(key=ref.text, text=stated)


def _cited_parameter(
    ref: Ref,
    hydrated: Mapping[str, Hydrating],
    parameters: _Parameters,
) -> Held | None:
    """The figure a `param:<alias>:<name>` ref answers over the source's parameters, or why the
    source holds no such parameter or was not read."""
    source = hydrated.get(ref.owner)
    if source is None:
        return None
    if source.base is None:
        return MissingValue(
            key=ref.text,
            cause="source_unread",
            reason=_unread(ref.owner, source),
        )
    name = ref.name
    if name is None:
        raise Invalid(f"{ref.text} names no parameter")
    values = parameters.of(ref.owner, source)
    if name not in values:
        return MissingValue(
            key=ref.text,
            cause="figure_missing",
            reason=f"{source.source.name} holds no parameter {name}",
        )
    return PlaceholderValue(
        key=ref.text,
        value=values[name],
        unit=source.base.parameter(name).unit,
        method_id=None,
        family=None,
    )


def _cited_values(
    document: ReportDocument,
    hydrated: Mapping[str, Hydrating],
    scores: Mapping[str, Mapping[str, Score]],
    parameters: _Parameters,
) -> dict[str, Held]:
    """Each value a block's title or narrative body cites by `score:<alias>:<method_id>` or
    `meta:<alias>:<key>` or `param:<alias>:<name>`, each ref read once, whatever tables the report
    holds."""
    found: dict[str, Held] = {}
    for block in document.blocks():
        for ref in cited_refs(block):
            if ref.text in found:
                continue
            if ref.kind == "score":
                held = _cited_score(ref, hydrated, scores)
            elif ref.kind == "meta":
                held = _cited_metadata(ref, hydrated)
            elif ref.kind == "param":
                held = _cited_parameter(ref, hydrated, parameters)
            else:
                continue
            if held is not None:
                found[ref.text] = held
    return found


async def _mark_counted_against(
    context: ServerContext,
    document: ReportDocument,
    values: dict[str, Held],
    methods: Mapping[str, Method],
) -> None:
    """Set on each input operand of a cited sum of two directions whose category a peer counts
    as negative the short label of that peer."""
    directions = _Directions()
    peers = list(methods.values())
    for block in document.blocks():
        texts = [block.title]
        if isinstance(block, NarrativeBlock):
            texts.append(block.body)
        for text in texts:
            for placed in placeholders(text):
                if placed.term.operator != "sum":
                    continue
                operands: list[tuple[Ref, PlaceholderValue, Method]] = []
                for ref in placed.term.refs:
                    held = values.get(ref.text)
                    if not isinstance(held, PlaceholderValue) or held.method_id is None:
                        continue
                    method = methods.get(held.method_id)
                    if method is not None:
                        operands.append((ref, held, method))
                directions_held = {method.direction for _, _, method in operands}
                if not all(direction in directions_held for direction in get_args(Side)):
                    continue
                for ref, held, method in operands:
                    if method.direction != "input":
                        continue
                    label = await directions.label_of(context, method, peers)
                    if label is not None and held.counted_against != label:
                        values[ref.text] = held.model_copy(update={"counted_against": label})


async def _parts(
    context: ServerContext, document: ReportDocument, language: Language
) -> tuple[
    list[Hydrating],
    list[HydratedTable],
    dict[str, Held],
    dict[str, dict[str, Score]],
    _Splits,
    dict[str, RunDraws],
]:
    """Every source of the report read at its pin, every table it answers, and every figure its
    prose may cite: those of each table and each score a narrative cites; with the scores the
    engine answered for each source and the splits by stage this hydration has computed."""
    names = {summary.id: summary.name for summary in await context.storage.list_product_systems()}
    labels = source_labels(document.sources, names)
    hydrated = [
        await hydrate_source(context, source, labels[source.alias], language)
        for source in document.sources
    ]
    by_alias = {one.source.alias: one for one in hydrated}
    runs = _Runs()
    distribution: dict[str, Run | None] = {}
    for block in document.blocks():
        if (
            isinstance(block, SensitivityBlock)
            and block.draw == "distribution"
            and block.alias in by_alias
        ):
            source = by_alias[block.alias]
            distribution[block.id] = await runs.find(
                context, source.source.product_system_id, block.run_id
            )
    scores = await _scored(context, _wanted(document, distribution), by_alias)
    splits = _Splits()
    parameters = _Parameters()
    tables: list[HydratedTable] = []
    draws: dict[str, RunDraws] = {}
    for block in document.blocks():
        if isinstance(
            block,
            NarrativeBlock | GateBlock | KeyResultBlock | ModelGraphBlock | ProductImageBlock,
        ):
            continue
        tables.append(
            await _table(context, block, by_alias, scores, splits, runs, parameters, language)
        )
        if isinstance(block, SensitivityBlock) and block.draw == "distribution":
            run = distribution.get(block.id)
            if run is not None and run.result is not None:
                reported: dict[str, float] = {}
                found = scores.get(block.alias, {})
                for category in run.result.categories:
                    score = found.get(category.method_id)
                    if score is not None:
                        reported[category.method_id] = score.value
                units = {
                    category.method_id: method_by_id(run.methods, category.method_id).unit
                    for category in run.result.categories
                }
                draws[block.id] = RunDraws(
                    categories=run.result.categories, reported=reported, units=units
                )
    values: dict[str, Held] = {}
    methods = _methods_of(list(by_alias), by_alias)
    blocks_by_id = {block.id: block for block in document.blocks()}
    held_sources = {alias: one.source for alias, one in by_alias.items()}
    for table in tables:
        values.update(table_values(blocks_by_id[table.id], table, methods, held_sources))
    values.update(_cited_values(document, by_alias, scores, parameters))
    values.update(_unshown_run_values(document, tables))
    await _mark_counted_against(context, document, values, methods)
    return hydrated, tables, values, scores, splits, draws


def _unshown_run_values(
    document: ReportDocument, tables: Sequence[HydratedTable]
) -> dict[str, MissingValue]:
    """Each run term cited over a sensitivity block that shows no figure, refused with the
    block's own cause and reason."""
    by_id = {table.id: table for table in tables}
    found: dict[str, MissingValue] = {}
    for block in document.blocks():
        for ref in cited_refs(block):
            if ref.kind != "run":
                continue
            table = by_id.get(ref.owner)
            if table is None or table.kind != "sensitivity" or table.rows or not table.causes:
                continue
            cause = table.causes[0]
            reason = cast(str, table.reason)
            found[ref.text] = MissingValue(key=ref.text, cause=cause, reason=reason)
    return found


async def narrative_values(context: ServerContext, document: ReportDocument) -> dict[str, Held]:
    """The figures a narrative or a title of this report may cite when it is written: every value
    of every table the engine answers for its sources and every score a title or a narrative
    cites."""
    _, _, values, _, _, _ = await _parts(context, document, document.language)
    return values


def _boundary_methods(document: ReportDocument) -> dict[str, list[str]]:
    """Each source's methods a headline or a block by stage of the report states, once each in
    the order the blocks state them."""
    wanted: dict[str, list[str]] = {source.alias: [] for source in document.sources}
    for block in document.blocks():
        if isinstance(block, KeyResultBlock) or (
            isinstance(block, ContributionBlock) and block.by == "stage"
        ):
            _added(wanted[block.alias], [block.method_id])
        elif isinstance(block, RollupBlock) and block.by == "stage":
            for alias in block.aliases:
                _added(wanted[alias], [block.method_id])
        elif isinstance(block, StageMatrixBlock):
            _added(wanted[block.alias], block.method_ids)
    return wanted


async def _boundaries(
    context: ServerContext,
    document: ReportDocument,
    hydrated: Sequence[Hydrating],
    splits: _Splits,
) -> list[SourceBoundary]:
    """Each source's boundary: what it counts and reports separately, whether anyone decided, and
    each stated method's amounts below zero over the parts the source counts, times the
    source's quantity; a source not read or a method its database holds not is left out of
    taken."""
    methods = _boundary_methods(document)
    answer: list[SourceBoundary] = []
    for one in hydrated:
        source = one.source
        taken: dict[str, list[TakenAway]] = {}
        counted_avoided: list[str] = []
        for method_id in methods[source.alias]:
            method = one.methods.get(method_id)
            if (
                source.state == "ok"
                and one.base is not None
                and one.whole is not None
                and method is not None
            ):
                split = await splits.split(context, source.alias, one, method, document.language)
                names = {
                    exchange.id: exchange.name
                    for doc in documents(one.whole, one.linked)
                    for process in doc.processes
                    for exchange in process.exchanges
                }
                for entry in split.counted_avoided:
                    name = names[entry.exchange_id]
                    if name not in counted_avoided:
                        counted_avoided.append(name)
                taken[method_id] = [
                    TakenAway(
                        label=one.label,
                        score=one.score * source.quantity,
                        credit=one.credit,
                    )
                    for one in taken_away(split)
                ]
        answer.append(
            SourceBoundary(
                alias=source.alias,
                counted=list(source.counted),
                stages_out=list(source.stages_out),
                counts_avoided=source.counts_avoided,
                separates_avoided=source.separates_avoided,
                decided=source.decided,
                taken=taken,
                counted_avoided=counted_avoided,
                unmarked=list(one.unmarked),
            )
        )
    return answer


async def hydrate_report(context: ServerContext, record: StoredReport) -> HydratedReport:
    """A stored report with each source's state, each table the engine answers over it, each
    headline result of it, each narrative read against the figures and drawn as the runs of text
    and cited figures it holds, each gate evaluated over all of them, the sections it is read in,
    the line it introduces itself by and what checking it found."""
    document = record.document
    language = document.language
    hydrated, tables, values, scores, splits, draws = await _parts(context, document, language)
    sources = [one.source for one in hydrated]
    hashes = {source.alias: source.content_hash for source in sources}
    current_sources = source_pins(document)
    titles = {
        block.id: title_of(
            block.title,
            values,
            document.title_pins.get(block.id),
            hashes,
            current_sources,
            language,
        )
        for block in document.blocks()
    }
    read = with_printed_titles(document, titles)
    raw = {block.id: block for block in document.blocks()}
    held = {block.id: block for block in read.blocks()}
    by_hydrating = {one.source.alias: one for one in hydrated}
    by_alias = {alias: one.source for alias, one in by_hydrating.items()}
    tables = [
        charted(
            held[table.id],
            table.model_copy(update={"title": held[table.id].title}),
            by_alias,
            language,
            draws.get(table.id),
        )
        for table in tables
    ]
    methods = _methods_of(list(by_alias), by_hydrating)
    captions = {
        block.id: caption_of(
            block.model_copy(update={"title": ""}) if cites(raw[block.id].title) else block,
            by_alias,
            methods,
            language,
        )
        for block in held.values()
    }
    drawn = {table.id: table for table in tables}
    built: dict[str, HydratedBlock] = dict(drawn)
    for block in held.values():
        if isinstance(block, NarrativeBlock):
            check = verify_narrative(block, values, hashes, current_sources)
            built[block.id] = HydratedNarrative(
                kind=block.kind,
                id=block.id,
                title=block.title,
                prompt=block.prompt,
                check=check,
                runs=prose_runs(block, values, held, drawn, by_alias, methods, captions, language),
                parts=body_parts(block, values, language),
                moved=moved_lines(check.moved, check.moved_sources, language),
            )
        elif isinstance(block, ProductImageBlock):
            image = document.images.get(block.id)
            built[block.id] = HydratedImage(
                kind=block.kind,
                id=block.id,
                title=block.title,
                alt=block.alt,
                credit=block.credit,
                image=image,
                awaiting=image is None,
            )
        elif isinstance(block, KeyResultBlock):
            held_source = by_hydrating[block.alias]
            method = held_source.methods.get(block.method_id)
            stage_split = None
            if method is not None and held_source.base is not None:
                stage_split = await splits.split(
                    context, block.alias, held_source, method, language
                )
            built[block.id] = headline_of(
                block,
                held_source.source,
                held_source.items,
                scores.get(block.alias, {}).get(block.method_id),
                method,
                language,
                stage_split,
            )
        elif isinstance(block, ModelGraphBlock):
            built[block.id] = await _graph(context, block, by_hydrating, splits, language)
    narratives = [one for one in built.values() if isinstance(one, HydratedNarrative)]
    for block in read.blocks():
        if isinstance(block, GateBlock):
            built[block.id] = evaluate_gate(
                block, sources, tables, narratives, language, titles=titles
            )
    ordered = {block.id: built[block.id] for block in read.blocks()}
    opening = opening_of(read, ordered, by_alias, methods, language, titles=titles)
    sections = sections_of(read, ordered, by_alias, methods, language, titles=titles)
    boundaries = await _boundaries(context, read, hydrated, splits)
    items = {item.id: item for section in whole_of(opening, sections) for item in section.items}
    check = report_check(
        read, record.seq, sources, ordered, titles, boundaries=boundaries, items=items
    )
    cited_values: dict[str, Cited] = {}
    for key, value in values.items():
        if not isinstance(value, MissingValue):
            cited_values[key] = value
    return HydratedReport(
        document=document,
        words=report_words(language),
        look=look_state(read, held_looks()),
        seq=record.seq,
        log=list(record.log),
        sources=sources,
        blocks=ordered,
        values=cited_values,
        figures=report_figures(cited_values, held, drawn, by_alias, methods, captions, language),
        methods=report_methods(read, methods),
        opening=opening,
        sections=sections,
        about=about_of(read, sources, methods, language),
        check=check,
        draft=draft_of(whole_of(opening, sections), ordered, check, language),
    )


async def _current(context: ServerContext, source: SourceRef) -> SourceRef:
    """A source pinned at its system's current hash when it names none; a source whose system the
    store holds not stays unpinned, and hydrating it names the hash it lacks."""
    if source.content_hash is not None:
        return source
    listed = {summary.id for summary in await context.storage.list_product_systems()}
    if source.product_system_id not in listed:
        return source
    current = (await context.storage.log(source.product_system_id))[-1].result_hash
    return source.model_copy(update={"content_hash": current})


async def comparison(
    context: ServerContext, sources: list[SourceRef], method_ids: list[str]
) -> tuple[Comparison, list[Read]]:
    """Each source hydrated at the hash it pins, or at the one its system holds now where it names
    none, and one table comparing their scores under these methods."""
    pinned = [await _current(context, source) for source in sources]
    names = {summary.id: summary.name for summary in await context.storage.list_product_systems()}
    labels = source_labels(pinned, names)
    hydrated = [
        await hydrate_source(context, source, labels[source.alias], "en") for source in pinned
    ]
    by_alias = {one.source.alias: one for one in hydrated}
    block = ComparisonBlock(
        id="comparison", aliases=[source.alias for source in pinned], method_ids=list(method_ids)
    )
    scores = await _scored(context, {source.alias: method_ids for source in pinned}, by_alias)
    value = Comparison(
        sources=[one.source for one in hydrated],
        table=comparison_table(
            block,
            {one.source.alias: one.source for one in hydrated},
            scores,
            _methods_of(block.aliases, by_alias),
            "en",
        ),
    )
    reads: list[Read] = []
    for one in hydrated:
        if one.source.state != "ok" or one.whole is None:
            continue
        reads.append(
            Read(
                label=one.source.label,
                base=one.whole,
                linked=one.linked,
                demand=one.items,
                quantity=one.source.quantity,
                methods=[
                    one.methods[method_id] for method_id in method_ids if method_id in one.methods
                ],
            )
        )
    return value, reads
