"""A resolver over an inventory port; the package writer calls it synchronously."""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Coroutine
from typing import Any, TypeVar

from ecosemantic.errors import Unavailable
from ecosemantic.model.refs import BackgroundRef, ElementaryFlowRef
from ecosemantic.ports.inventory import InventoryPort
from ecosemantic.ports.resolver import BackgroundInfo, FlowInfo

T = TypeVar("T")


def _running() -> asyncio.AbstractEventLoop | None:
    """The loop the calling thread is running, or none when it runs none."""
    try:
        return asyncio.get_running_loop()
    except RuntimeError:
        return None


class InventoryResolver:
    """A resolver over an inventory port; one loop serves every lookup, whoever the caller.

    Given the loop its inventory belongs to, it hands each lookup to that loop and waits for it,
    which serves an inventory that awaits what its host's loop owns. Without one it runs each
    lookup on a loop of its own, which serves an inventory that belongs to no loop.
    """

    def __init__(
        self, inventory: InventoryPort, loop: asyncio.AbstractEventLoop | None = None
    ) -> None:
        self._inventory = inventory
        self._given = loop
        self._lock = threading.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None

    def _run(self, lookup: Coroutine[Any, Any, T]) -> T:
        """One lookup to completion: on the loop this resolver was given, or on the one it makes,
        which the lock keeps to a single user at a time."""
        given = self._given
        if given is not None:
            if _running() is given:
                lookup.close()
                raise Unavailable(
                    "the resolver was called on the thread of the loop it resolves through, "
                    "where the wait for its inventory would never end"
                )
            return asyncio.run_coroutine_threadsafe(lookup, given).result()
        with self._lock:
            if self._loop is None or self._loop.is_closed():
                self._loop = asyncio.new_event_loop()
            return self._loop.run_until_complete(lookup)

    def close(self) -> None:
        """Close the loop this resolver made, so a lookup after this builds a fresh one, and never
        the loop it was given."""
        with self._lock:
            if self._loop is not None:
                self._loop.close()
                self._loop = None

    def background(self, ref: BackgroundRef) -> BackgroundInfo:
        process = self._run(self._inventory.get_process(ref))
        return BackgroundInfo(
            name=process.name,
            reference_product=process.reference_product,
            location=process.location,
            unit=process.unit,
        )

    def flow(self, ref: ElementaryFlowRef) -> FlowInfo:
        flow = self._run(self._inventory.get_elementary_flow(ref))
        return FlowInfo(
            name=flow.name,
            compartment=flow.compartment,
            sub_compartment=flow.sub_compartment,
            unit=flow.unit,
            flow_type=flow.flow_type,
        )
