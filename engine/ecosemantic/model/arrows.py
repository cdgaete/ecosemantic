"""The arrows a drawing draws from one card to another: the provider and consumer each one
joins, and the key a linked system's card is held by."""

from __future__ import annotations

import uuid

from pydantic import BaseModel

from ecosemantic.model.entities import ProductSystem
from ecosemantic.model.refs import ForegroundRef, SystemRef

LINKED = "system:"


def linked_code(ref: SystemRef) -> str:
    """The key a linked system's card is drawn and held by."""
    return f"{LINKED}{ref.product_system_id}"


class Link(BaseModel):
    """One arrow of a drawing: the card that provides, the card that consumes, and the input
    exchange it feeds."""

    provider: str
    consumer: str
    exchange_id: uuid.UUID


def links(system: ProductSystem) -> list[Link]:
    """Every arrow of a drawing, one per foreground or linked input, in the system's order."""
    codes = {p.code for p in system.processes}
    found: list[Link] = []
    for process in system.processes:
        for e in process.exchanges:
            if isinstance(e.input, ForegroundRef) and e.input.code in codes:
                found.append(Link(provider=e.input.code, consumer=process.code, exchange_id=e.id))
            elif isinstance(e.input, SystemRef):
                found.append(
                    Link(provider=linked_code(e.input), consumer=process.code, exchange_id=e.id)
                )
    return found
