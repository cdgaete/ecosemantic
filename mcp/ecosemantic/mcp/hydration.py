"""The one place a report is hydrated: each source read at its pin, the tables the engine answers
over it, and the figures its prose cites.

Every figure comes from the engine over the version a report pins, and every state from a check
made before anything is calculated: the store holds the system, its log reaches the hash, the
variant is one of the version's, each link resolves, the database is served, the build is the
installed one, and the version names a reference process. A source that fails one answers it with a
reason, and each block over it answers no row rather than a number nothing computed.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import cast

from ecosemantic.compute.labels import short_hash, source_labels
from ecosemantic.compute.links import held_version, reachable
from ecosemantic.compute.narrative import placeholders, verify_narrative
from ecosemantic.compute.overrides import apply_variant
from ecosemantic.compute.parameters import materialize
from ecosemantic.compute.presentation import (
    about_of,
    body_parts,
    caption_of,
    prose_runs,
    report_figures,
    report_methods,
    sections_of,
)
from ecosemantic.compute.reports import (
    Comparison,
    HydratedBlock,
    HydratedNarrative,
    HydratedReport,
    HydratedSource,
    HydratedTable,
    PlaceholderValue,
    SourceState,
    comparison_table,
    contribution_table,
    evaluate_gate,
    look_state,
    moved_lines,
    report_check,
    rollup_table,
    sensitivity_table,
    source_table,
    table_values,
    unavailable_table,
)
from ecosemantic.compute.results import ContributionResult
from ecosemantic.errors import Invalid, build_label
from ecosemantic.mcp.calculation import contributions_of, demand_of, impact_of
from ecosemantic.mcp.context import ServerContext
from ecosemantic.mcp.treatments import treatments_of
from ecosemantic.model.canonical import base_pin, stale
from ecosemantic.model.entities import Method, ProductSystem
from ecosemantic.model.refs import BackgroundRef, Database, DemandItem, ForegroundRef
from ecosemantic.model.validation import no_reference, off_build
from ecosemantic.ports.reports import (
    AttributionBlock,
    ComparisonBlock,
    ContributionBlock,
    GateBlock,
    NarrativeBlock,
    ReportBlock,
    ReportDocument,
    RollupBlock,
    SensitivityBlock,
    SourceRef,
    SourceTableBlock,
    StoredReport,
)
from ecosemantic.ports.types import Score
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
    every block over it reads: the version materialised, the systems it links, the treatments among
    its background inputs, its demand and its database's methods by id."""

    source: HydratedSource
    base: ProductSystem | None = None
    linked: dict[uuid.UUID, ProductSystem] = field(default_factory=dict)
    treatments: frozenset[BackgroundRef] | None = None
    items: list[DemandItem] = field(default_factory=list)
    methods: dict[str, Method] = field(default_factory=dict)


def _pinned_hash(source: SourceRef) -> str:
    """The content hash a source pins; Invalid naming the source that names none."""
    if source.content_hash is None:
        raise Invalid(f"source {source.alias} names no content hash")
    return source.content_hash


def _answered(
    source: SourceRef,
    state: SourceState,
    reason: str | None,
    *,
    label: str,
    name: str | None = None,
    current_hash: str | None = None,
    database: Database | None = None,
    unit: str | None = None,
    reference_product: str | None = None,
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
    )


async def hydrate_source(context: ServerContext, source: SourceRef, label: str) -> Hydrating:
    """One source of a report, read at the hash it pins and materialised under the variant it
    names, labelled by the name it is told apart by in the report. The state it answers is the
    first check that fails, and nothing is calculated for it; Invalid for a source that names no
    content hash."""
    at = _pinned_hash(source)
    listed = {summary.id: summary for summary in await context.storage.list_product_systems()}
    summary = listed.get(source.product_system_id)
    if summary is None:
        return Hydrating(
            _answered(
                source,
                "system_missing",
                f"the store holds no product system {source.product_system_id}",
                label=label,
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
                name=version.name,
                current_hash=current_hash,
                database=version.database,
            )
        )
    base = (
        materialize(version) if source.variant is None else apply_variant(version, source.variant)
    )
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
                name=version.name,
                current_hash=current_hash,
                database=version.database,
            )
        )
    reference = version.process(cast("str", version.reference_process))
    return Hydrating(
        source=_answered(
            source,
            "ok",
            None,
            label=label,
            name=version.name,
            current_hash=current_hash,
            database=version.database,
            unit=reference.unit,
            reference_product=reference.reference_product,
        ),
        base=base,
        linked=reach.linked,
        treatments=await treatments_of(context.inventory, base, reach.linked),
        items=demand_of(base, None),
        methods={
            method.id: method
            for method in await context.inventory.list_methods(version.database.name)
        },
    )


def _added(into: list[str], names: Iterable[str]) -> None:
    """Each name this list holds not, in the order given."""
    into.extend(name for name in names if name not in into)


def _wanted(document: ReportDocument) -> dict[str, list[str]]:
    """The methods each source is scored under: those a comparison naming it asks for and those a
    figure of its own narratives cites, each once, in the order they stand."""
    wanted: dict[str, list[str]] = {source.alias: [] for source in document.sources}
    blocks = document.blocks()
    for block in blocks:
        if isinstance(block, ComparisonBlock):
            for alias in block.aliases:
                _added(wanted[alias], block.method_ids)
    for block in blocks:
        if not isinstance(block, NarrativeBlock):
            continue
        for placed in placeholders(block.body):
            for ref in placed.term.refs:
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
            linked=source.linked,
            treatments=source.treatments,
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
    context: ServerContext, block: RollupBlock, hydrated: Mapping[str, Hydrating]
) -> HydratedTable:
    """A source's score summed under the block's method, decomposed by stage at no cut-off, which
    states the stages, the processes' own shares and the inputs each one draws."""
    methods = _methods_of(block.aliases, hydrated)
    method = methods.get(block.method_id)
    decomposed: dict[str, ContributionResult] = {}
    if method is not None:
        for alias in block.aliases:
            source = hydrated[alias]
            if source.base is None:
                continue
            decomposed[alias] = await contributions_of(
                context.calculation,
                source.treatments,
                source.base,
                source.linked,
                method,
                source.items,
                by="stage",
                cutoff=0.0,
                variant=source.source.variant,
            )
    return rollup_table(
        block,
        {alias: hydrated[alias].source for alias in block.aliases},
        decomposed,
        method,
    )


async def _contribution(
    context: ServerContext, block: ContributionBlock, hydrated: Mapping[str, Hydrating]
) -> HydratedTable:
    """One source's score decomposed over the view its block names, or the state the view or the
    source answers."""
    if block.by == "sankey":
        return unavailable_table(block, "not_available", _outside_the_port("sankey", "view"))
    source = hydrated[block.alias]
    if source.base is None:
        return unavailable_table(block, "unavailable", _unread(block.alias, source))
    method = source.methods.get(block.method_id)
    if method is None:
        return unavailable_table(
            block,
            "unavailable",
            f"the database of {block.alias} holds no method {block.method_id}",
        )
    result = await contributions_of(
        context.calculation,
        source.treatments,
        source.base,
        source.linked,
        method,
        source.items,
        by=block.by,
        top_n=block.top_n,
        max_level=block.max_level,
        max_nodes=block.max_nodes,
        cutoff=block.cutoff,
        variant=source.source.variant,
    )
    return contribution_table(block, source.source, result, method)


def _sampled(item: DemandItem) -> str:
    """A demand item as a reason names it: the process it asks for and how much of it."""
    ref = item.ref
    return f"{item.amount:g} of {ref.code if isinstance(ref, ForegroundRef) else ref.id}"


async def _sensitivity(
    context: ServerContext, block: SensitivityBlock, hydrated: Mapping[str, Hydrating]
) -> HydratedTable:
    """One source's spread under the study its block names: the categories of the Monte Carlo run
    it reads, or the state that keeps it from reading one."""
    if block.mode != "monte_carlo":
        return unavailable_table(block, "not_available", _outside_the_port(block.mode, "study"))
    source = hydrated[block.alias]
    if source.source.variant is not None:
        return unavailable_table(
            block,
            "unavailable",
            f"{block.alias} is read under variant {source.source.variant!r}, which a run holds not",
        )
    if source.base is None:
        return unavailable_table(block, "unavailable", _unread(block.alias, source))
    runs = await context.runs.list_runs(source.source.product_system_id)
    run = next((found for found in runs if found.id == block.run_id), None)
    if run is None:
        return unavailable_table(
            block,
            "unavailable",
            f"the store lists no run {block.run_id} of {source.source.product_system_id}",
        )
    if run.at_hash != source.source.content_hash:
        return unavailable_table(
            block,
            "unavailable",
            f"run {run.id} was computed at {run.at_hash}, and the source pins "
            f"{source.source.content_hash}",
        )
    if run.status != "done" or run.result is None:
        return unavailable_table(
            block, "unavailable", f"run {run.id} is {run.status} with no result"
        )
    if run.demand != source.items:
        sampled = ", ".join(_sampled(item) for item in run.demand)
        return unavailable_table(
            block,
            "unavailable",
            f"run {run.id} sampled {sampled or 'nothing'}, not the demand the source pins",
        )
    return sensitivity_table(block, source.source, run)


async def _table(
    context: ServerContext,
    block: ReportBlock,
    hydrated: Mapping[str, Hydrating],
    scores: Mapping[str, Mapping[str, Score]],
) -> HydratedTable:
    """The table one block answers from what the engine computed over the sources it names."""
    if isinstance(block, ComparisonBlock):
        return comparison_table(
            block,
            {alias: hydrated[alias].source for alias in block.aliases},
            scores,
            _methods_of(block.aliases, hydrated),
        )
    if isinstance(block, SourceTableBlock):
        return source_table(block, [one.source for one in hydrated.values()])
    if isinstance(block, RollupBlock):
        return await _rollup(context, block, hydrated)
    if isinstance(block, ContributionBlock):
        return await _contribution(context, block, hydrated)
    if isinstance(block, AttributionBlock):
        return unavailable_table(block, "not_available", DIFFERENCE_ATTRIBUTION)
    if isinstance(block, SensitivityBlock):
        return await _sensitivity(context, block, hydrated)
    raise Invalid(f"a {block.kind} block answers prose or a gate, not a table")


def _cited_scores(
    document: ReportDocument,
    hydrated: Mapping[str, Hydrating],
    scores: Mapping[str, Mapping[str, Score]],
) -> dict[str, PlaceholderValue]:
    """Each figure a narrative cites by `score:<alias>:<method_id>`, over the score the engine
    answered at the source's quantity, whatever tables the report holds."""
    found: dict[str, PlaceholderValue] = {}
    for block in document.blocks():
        if not isinstance(block, NarrativeBlock):
            continue
        for placed in placeholders(block.body):
            for ref in placed.term.refs:
                if ref.kind != "score" or ref.method_id is None or ref.text in found:
                    continue
                source = hydrated.get(ref.owner)
                score = scores.get(ref.owner, {}).get(ref.method_id)
                if source is None or score is None:
                    continue
                method = source.methods.get(ref.method_id)
                if method is None:
                    continue
                found[ref.text] = PlaceholderValue(
                    key=ref.text,
                    value=score.value * source.source.quantity,
                    unit=method.unit,
                    method_id=ref.method_id,
                )
    return found


async def _parts(
    context: ServerContext, document: ReportDocument
) -> tuple[list[Hydrating], list[HydratedTable], dict[str, PlaceholderValue]]:
    """Every source of the report read at its pin, every table it answers, and every figure its
    prose may cite: those of each table and each score a narrative cites."""
    names = {summary.id: summary.name for summary in await context.storage.list_product_systems()}
    labels = source_labels(document.sources, names)
    hydrated = [
        await hydrate_source(context, source, labels[source.alias]) for source in document.sources
    ]
    by_alias = {one.source.alias: one for one in hydrated}
    scores = await _scored(context, _wanted(document), by_alias)
    tables: list[HydratedTable] = []
    for block in document.blocks():
        if isinstance(block, NarrativeBlock | GateBlock):
            continue
        tables.append(await _table(context, block, by_alias, scores))
    values: dict[str, PlaceholderValue] = {}
    for table in tables:
        values.update(table_values(table))
    values.update(_cited_scores(document, by_alias, scores))
    return hydrated, tables, values


async def narrative_values(
    context: ServerContext, document: ReportDocument
) -> dict[str, PlaceholderValue]:
    """The figures a narrative of this report may cite when it is written: every value of every
    table the engine answers for its sources and every score a narrative cites."""
    _, _, values = await _parts(context, document)
    return values


async def hydrate_report(context: ServerContext, record: StoredReport) -> HydratedReport:
    """A stored report with each source's state, each table the engine answers over it, each
    narrative read against the figures and drawn as the runs of text and cited figures it holds,
    each gate evaluated over all of them, the sections it is read in, the line it introduces
    itself by and what checking it found."""
    document = record.document
    hydrated, tables, values = await _parts(context, document)
    sources = [one.source for one in hydrated]
    by_hydrating = {one.source.alias: one for one in hydrated}
    by_alias = {alias: one.source for alias, one in by_hydrating.items()}
    methods = _methods_of(list(by_alias), by_hydrating)
    held = {block.id: block for block in document.blocks()}
    captions = {block.id: caption_of(block, by_alias, methods) for block in held.values()}
    drawn = {table.id: table for table in tables}
    built: dict[str, HydratedBlock] = dict(drawn)
    hashes = {source.alias: source.content_hash for source in sources}
    for block in held.values():
        if isinstance(block, NarrativeBlock):
            check = verify_narrative(block, values, hashes)
            built[block.id] = HydratedNarrative(
                kind=block.kind,
                id=block.id,
                title=block.title,
                check=check,
                runs=prose_runs(block, values, held, drawn, by_alias, methods, captions),
                parts=body_parts(block, values),
                moved=moved_lines(check),
            )
    narratives = [one for one in built.values() if isinstance(one, HydratedNarrative)]
    for block in document.blocks():
        if isinstance(block, GateBlock):
            built[block.id] = evaluate_gate(block, sources, tables, narratives)
    ordered = {block.id: built[block.id] for block in document.blocks()}
    return HydratedReport(
        document=document,
        look=look_state(document.look, held_looks()),
        seq=record.seq,
        log=list(record.log),
        sources=sources,
        blocks=ordered,
        values=values,
        figures=report_figures(values, held, drawn, by_alias, methods, captions),
        methods=report_methods(document, methods),
        sections=sections_of(document, ordered, by_alias, methods),
        about=about_of(document, sources, methods),
        check=report_check(document, record.seq, sources, ordered),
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
) -> Comparison:
    """Each source hydrated at the hash it pins, or at the one its system holds now where it names
    none, and one table comparing their scores under these methods."""
    pinned = [await _current(context, source) for source in sources]
    names = {summary.id: summary.name for summary in await context.storage.list_product_systems()}
    labels = source_labels(pinned, names)
    hydrated = [await hydrate_source(context, source, labels[source.alias]) for source in pinned]
    by_alias = {one.source.alias: one for one in hydrated}
    block = ComparisonBlock(
        id="comparison", aliases=[source.alias for source in pinned], method_ids=list(method_ids)
    )
    scores = await _scored(context, {source.alias: method_ids for source in pinned}, by_alias)
    return Comparison(
        sources=[one.source for one in hydrated],
        table=comparison_table(
            block,
            {one.source.alias: one.source for one in hydrated},
            scores,
            _methods_of(block.aliases, by_alias),
        ),
    )
