"""The exchange order a USLCI release's profile ships: each process's exchanges by their internal
ids, read from its CSV list and applied to a process record before the build reads it."""

from __future__ import annotations

import csv
from collections.abc import Mapping
from pathlib import Path
from typing import cast

from ecosemantic.databases.uslci.profile import Profile, recorded
from ecosemantic.errors import Invalid

Record = dict[str, object]
Order = Mapping[str, tuple[int, ...]]
_HEADER = ("process_id", "exchange_ids")


def _exchange_ids(path: Path, process_id: str, text: str) -> tuple[int, ...]:
    """The exchange ids a row lists for one process, refusing an entry that is not an integer."""
    try:
        return tuple(int(part) for part in text.split())
    except ValueError as error:
        raise Invalid(f"{path} holds a non-integer exchange id for process {process_id}") from error


def read_order(path: Path) -> Order:
    """The process and exchange ids an order list holds, refused when it names a process twice,
    names an exchange twice in one process, or carries a header of another shape."""
    found: dict[str, tuple[int, ...]] = {}
    with path.open(newline="", encoding="utf-8") as read:
        rows = csv.DictReader(read)
        if rows.fieldnames is None or tuple(rows.fieldnames) != _HEADER:
            raise Invalid(f"{path} has header {rows.fieldnames!r}; expected {list(_HEADER)!r}")
        for record in rows:
            process_id = record["process_id"]
            if process_id in found:
                raise Invalid(f"{path} lists process {process_id} more than once")
            text = record["exchange_ids"]
            if text is None:
                raise Invalid(f"{path} holds process {process_id} with no exchange_ids column")
            ids = _exchange_ids(path, process_id, text)
            seen: set[int] = set()
            for exchange_id in ids:
                if exchange_id in seen:
                    raise Invalid(
                        f"{path} lists exchange {exchange_id} twice for process {process_id}"
                    )
                seen.add(exchange_id)
            found[process_id] = ids
    return found


def order_of(profile: Profile) -> Order | None:
    """The order a profile's list holds, or nothing for a profile that names none; a list it names
    and the package lacks is refused."""
    if profile.exchange_order is None:
        return None
    path = recorded(profile.exchange_order)
    if path is None:
        raise Invalid(
            f"{profile.version} names {profile.exchange_order}, which the releases directory lacks"
        )
    return read_order(path)


def ordered(process: Record, order: Order) -> Record:
    """A copy of a process whose exchanges follow the list, refused when the list lacks the
    process or an exchange, or lists an exchange the process lacks."""
    process_id = cast(str, process["@id"])
    if process_id not in order:
        raise Invalid(f"process {process_id} is not in the exchange order")
    listed = order[process_id]
    exchanges = [cast(Record, exchange) for exchange in cast(list[object], process["exchanges"])]
    by_id: dict[int, Record] = {}
    for exchange in exchanges:
        exchange_id = int(cast(int, exchange["internalId"]))
        if exchange_id in by_id:
            raise Invalid(f"process {process_id} holds exchange {exchange_id} more than once")
        by_id[exchange_id] = exchange
    for exchange_id in listed:
        if exchange_id not in by_id:
            raise Invalid(
                f"process {process_id} lacks exchange {exchange_id} the exchange order lists"
            )
    listed_ids = set(listed)
    for exchange_id in by_id:
        if exchange_id not in listed_ids:
            raise Invalid(
                f"process {process_id} holds exchange {exchange_id} the exchange order lacks"
            )
    return {**process, "exchanges": [by_id[exchange_id] for exchange_id in listed]}
