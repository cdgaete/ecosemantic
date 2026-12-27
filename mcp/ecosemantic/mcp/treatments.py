"""The background treatments a process holding an avoided exchange sends waste to."""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence

from ecosemantic.compute.labels import short_label
from ecosemantic.model.entities import Method, Process, ProductSystem
from ecosemantic.model.refs import BackgroundRef, DemandItem
from ecosemantic.ports.calculation import CalculationPort
from ecosemantic.ports.inventory import InventoryPort
from ecosemantic.ports.types import BackgroundProcess, Score, System


async def credits_inside(
    calculation: CalculationPort,
    inventory: InventoryPort,
    base: ProductSystem,
    linked: Mapping[uuid.UUID, ProductSystem],
    methods: Sequence[Method],
) -> list[str]:
    """Each background treatment a process holding an avoided exchange sends waste to, which
    scores below zero per unit treated under any of these categories, named once with the
    process, its system when another, the dataset, and the lowest score per its unit."""
    candidates: list[tuple[str | None, Process, BackgroundRef]] = []
    seen: set[tuple[str | None, str, BackgroundRef]] = set()
    documents = [(None, base), *((document.name, document) for document in linked.values())]
    for owner, document in documents:
        for process in document.processes:
            if not any(exchange.avoided and exchange.amount != 0 for exchange in process.exchanges):
                continue
            for exchange in process.exchanges:
                if exchange.type != "waste" or exchange.avoided or exchange.amount == 0:
                    continue
                ref = exchange.input
                if not isinstance(ref, BackgroundRef) or ref.database != base.database.name:
                    continue
                key = (owner, process.code, ref)
                if key in seen:
                    continue
                seen.add(key)
                candidates.append((owner, process, ref))
    if not candidates:
        return []
    treatments = frozenset(
        await inventory.treatments(list(dict.fromkeys(ref for _, _, ref in candidates)))
    )
    if not treatments:
        return []
    scores: dict[BackgroundRef, dict[str, Score]] = {}
    providers: dict[BackgroundRef, BackgroundProcess] = {}
    found: list[str] = []
    for owner, process, ref in candidates:
        if ref not in treatments:
            continue
        if ref not in scores:
            values = await calculation.scores(
                System(database=base.database.name),
                [DemandItem(ref=ref, amount=1.0)],
                list(methods),
            )
            scores[ref] = {one.method_id: one for one in values}
        by_method = scores[ref]
        chosen = next(
            (method for method in methods if by_method[method.id].value < 0),
            None,
        )
        if chosen is None:
            continue
        score = by_method[chosen.id]
        if ref not in providers:
            providers[ref] = await inventory.get_process(ref)
        provider = providers[ref]
        where = process.name if owner is None else f"{process.name} of {owner}"
        line = f"{where} · {provider.name} at {score.value:g} {score.unit} per {provider.unit}"
        if len(methods) > 1:
            line += f" under {short_label(chosen)}"
        found.append(line)
    return found
