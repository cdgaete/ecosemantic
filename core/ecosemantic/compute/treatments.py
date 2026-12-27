"""The treatments among a product system's background inputs, asked of the inventory port."""

from __future__ import annotations

from collections.abc import Sequence

from ecosemantic.compute.edits import background_references
from ecosemantic.model.entities import ProductSystem
from ecosemantic.model.refs import BackgroundRef
from ecosemantic.ports.inventory import InventoryPort


async def treatments_in(
    inventory: InventoryPort, documents: Sequence[ProductSystem]
) -> frozenset[BackgroundRef] | None:
    """The treatments among the background inputs these documents name on the first one's
    database, or None when the store does not serve that database, so no case of waste sent to
    a treatment can be stated for it."""
    database = documents[0].database.name
    if database not in {d.name for d in await inventory.list_databases()}:
        return None
    sent = [
        ref
        for document in documents
        for _, _, ref in background_references(document)
        if isinstance(ref, BackgroundRef) and ref.database == database
    ]
    return frozenset(await inventory.treatments(sent))
