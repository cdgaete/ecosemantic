"""What a score counts and what it reports separately."""

from __future__ import annotations

import uuid
from collections.abc import Mapping

from pydantic import BaseModel, ConfigDict

from ecosemantic.errors import Invalid
from ecosemantic.model.entities import Exchange, ProductSystem
from ecosemantic.model.refs import ForegroundRef
from ecosemantic.model.stages import passing, shared_taking, stage_of, stage_order


class Separate(BaseModel):
    """What stands outside the counted score: every avoided product, the named stages, or
    both."""

    model_config = ConfigDict(frozen=True)

    avoided_products: bool = False
    stages: tuple[str, ...] = ()


def _changed(
    document: ProductSystem,
    passed: bool,
    separate: Separate,
) -> ProductSystem:
    """The document with avoided exchanges and stage processes left out as the split asks."""
    names = set(separate.stages)
    processes = []
    changed = False
    for process in document.processes:
        apart = passed and stage_of(process) in names
        kept: list[Exchange] = []
        for exchange in process.exchanges:
            if exchange.avoided and (separate.avoided_products or apart):
                continue
            if apart and not (
                exchange.type == "production" or isinstance(exchange.input, ForegroundRef)
            ):
                continue
            kept.append(exchange)
        if len(kept) == len(process.exchanges):
            processes.append(process)
            continue
        processes.append(process.model_copy(update={"exchanges": kept}))
        changed = True
    if not changed:
        return document
    return document.model_copy(update={"processes": processes})


def counted_model(
    system: ProductSystem,
    linked: Mapping[uuid.UUID, ProductSystem],
    separate: Separate,
) -> tuple[ProductSystem, dict[uuid.UUID, ProductSystem]]:
    """The system and linked systems with what is reported separately left out. The documents
    answer a calculation alone: their hashes and the pins of their links stay as they stand."""
    held = stage_order(system, linked)
    missing = [name for name in separate.stages if name not in held]
    if missing:
        named = ", ".join(repr(name) for name in missing)
        raise Invalid(f"{system.name} holds no stage {named}; it holds {', '.join(held) or 'none'}")
    shared = shared_taking(system, linked, separate.stages, separate.avoided_products)
    if shared is not None:
        raise Invalid(
            f"{shared.system} is taken by {shared.taker} too, so what it holds of the stage "
            f"'{shared.stage}' cannot be reported separately"
        )
    held_ids = passing(system, linked)
    root = _changed(document=system, passed=system.id in held_ids, separate=separate)
    others = {
        key: _changed(document=doc, passed=doc.id in held_ids, separate=separate)
        for key, doc in linked.items()
    }
    if root is system and all(others[key] is linked[key] for key in linked):
        return system, linked if isinstance(linked, dict) else dict(linked)
    return root, others
