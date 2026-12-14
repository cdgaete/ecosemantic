"""What a store keeps of a product system, and the port every store of them answers."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from typing import Protocol, TypeVar, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field, JsonValue, TypeAdapter, ValidationError

from ecosemantic.errors import Conflict, UnreadableLayout, unreadable, unreadable_message
from ecosemantic.model.entities import ProductSystem
from ecosemantic.model.refs import BackgroundRef, ElementaryFlowRef, SystemRef
from ecosemantic.ports.types import (
    DeletionRecord,
    Layout,
    LogEntry,
    ProductSystemSummary,
    Request,
    StoreChange,
)

VERSION_HINT = "open this product system with the version of ecosemantic that wrote it"


class WrittenLognormal(BaseModel):
    """A lognormal's parameters as they were written, which the geometric mean and deviation
    return only within their last place."""

    loc: float
    scale: float


class Bounds(BaseModel):
    """The range openLCA writes for a uniform and a triangular and holds nowhere for a lognormal
    and a normal, either end None where the distribution states none."""

    minimum: float | None = None
    maximum: float | None = None


class ProcessIdentity(BaseModel):
    id: uuid.UUID
    code: str


class ExchangeIdentity(BaseModel):
    id: uuid.UUID
    label: str


class Identities(BaseModel):
    """openLCA ids to the product system's own ids and references.

    An elementary flow is named by its flow id. A background input is named by its supplier:
    the provider process and the product flow together, as openLCA names it, because one
    product flow has as many providers as the database has producers of that product."""

    processes: dict[str, ProcessIdentity] = Field(default_factory=dict)
    exchanges: dict[str, ExchangeIdentity] = Field(default_factory=dict)
    elementary_flows: dict[str, ElementaryFlowRef] = Field(default_factory=dict)
    suppliers: dict[str, BackgroundRef] = Field(default_factory=dict)
    product_flows: dict[str, uuid.UUID] = Field(default_factory=dict)
    links: dict[str, SystemRef] = Field(default_factory=dict)
    lognormals: dict[str, WrittenLognormal] = Field(default_factory=dict)
    exchange_bounds: dict[str, Bounds] = Field(default_factory=dict)
    locations: dict[str, str] = Field(default_factory=dict)
    parameter_units: dict[str, str] = Field(default_factory=dict)
    parameter_bounds: dict[str, Bounds] = Field(default_factory=dict)
    parameter_lognormals: dict[str, WrittenLognormal] = Field(default_factory=dict)
    parameter_prefix: str


class Head(BaseModel):
    """The current state of a stored product system: the state, its openLCA identities and its
    last log entry. The state is the one the package reads back as, which a commit decided."""

    model_config = ConfigDict(frozen=True)

    product_system: ProductSystem
    identities: Identities
    entry: LogEntry


class Commit(BaseModel):
    """One write of a product system: the files the service rendered for it, the state those
    files read back as at the entry's hash, and the head's seq it was built on."""

    model_config = ConfigDict(frozen=True)

    product_system: ProductSystem
    identities: Identities
    documents: dict[str, str]
    entry: LogEntry
    base: int | None


class History(BaseModel):
    """A product system whole: its head and the files that head's commit carried, its log, each
    version keyed by the hash it is held under, its requests and its layout."""

    model_config = ConfigDict(frozen=True)

    head: Head
    documents: dict[str, str]
    log: list[LogEntry]
    versions: dict[str, ProductSystem]
    requests: list[Request]
    layout: Layout


def moved(product_system_id: uuid.UUID) -> Conflict:
    """The refusal every store raises for a write based on a head the store has moved past."""
    return Conflict(
        f"the head of product system {product_system_id} changed since it was read; read it again"
    )


def held(product_system_id: uuid.UUID) -> Conflict:
    """The refusal every store raises for a commit with no base, or an adoption, of a system it
    holds."""
    return Conflict(
        f"product system {product_system_id} is held already; a commit that names no base adds "
        "a new system only"
    )


def stale_requests(product_system_id: uuid.UUID) -> Conflict:
    """The refusal every store raises for requests put over a read the store has moved past."""
    return Conflict(
        f"the requests of {product_system_id} changed since they were read; read them again"
    )


STATE: TypeAdapter[ProductSystem] = TypeAdapter(ProductSystem)
IDENTITIES: TypeAdapter[Identities] = TypeAdapter(Identities)
ENTRY: TypeAdapter[LogEntry] = TypeAdapter(LogEntry)
SUMMARY: TypeAdapter[ProductSystemSummary] = TypeAdapter(ProductSystemSummary)
REQUESTS: TypeAdapter[list[Request]] = TypeAdapter(list[Request])
LAYOUT: TypeAdapter[Layout] = TypeAdapter(Layout)
DELETION: TypeAdapter[DeletionRecord] = TypeAdapter(DeletionRecord)

T = TypeVar("T")


def dumped(adapter: TypeAdapter[T], value: T) -> str:
    """The one text a store writes for a record, a str because a database driver binds bytes as
    binary data and not as JSON."""
    return adapter.dump_json(value).decode("utf-8")


def stored(
    adapter: TypeAdapter[T],
    subject: str,
    record: bytes | JsonValue,
    *,
    hint: str = VERSION_HINT,
) -> T:
    """A record a store kept as JSON: bytes read as JSON text and anything else as a decoded
    value. A record this version cannot read raises Unavailable naming its subject and `hint`,
    and a layout raises UnreadableLayout, which carries no hint."""
    try:
        if isinstance(record, bytes):
            return adapter.validate_json(record)
        return adapter.validate_python(record)
    except ValidationError as error:
        if adapter is LAYOUT:
            raise UnreadableLayout(unreadable_message(subject, error)) from error
        raise unreadable(subject, error, hint) from error


@runtime_checkable
class SystemRecords(Protocol):
    """What a store keeps of product systems. A store validates, hashes and renders nothing: it
    answers what the service committed, awaited on the event loop, so a store on an asynchronous
    pool carries one. Every read of a system it does not hold but `head` raises
    `no_product_system`."""

    async def summaries(self) -> list[ProductSystemSummary]: ...

    async def head(self, product_system_id: uuid.UUID) -> Head | None: ...

    async def commit(self, commit: Commit) -> None: ...

    async def log(self, product_system_id: uuid.UUID) -> list[LogEntry]: ...

    async def version(self, product_system_id: uuid.UUID, content_hash: str) -> ProductSystem: ...

    async def requests(self, product_system_id: uuid.UUID) -> list[Request]: ...

    async def put_requests(
        self,
        product_system_id: uuid.UUID,
        requests: list[Request],
        *,
        expected: list[Request],
    ) -> None: ...

    async def layout(self, product_system_id: uuid.UUID) -> Layout: ...

    async def put_layout(
        self, product_system_id: uuid.UUID, layout: Layout, *, expected: Layout | None
    ) -> Layout: ...

    async def delete(
        self, product_system_id: uuid.UUID, record: DeletionRecord, *, base: int
    ) -> None: ...

    async def deletions(self) -> list[DeletionRecord]: ...

    async def history(self, product_system_id: uuid.UUID) -> History: ...

    async def adopt(self, history: History) -> None: ...

    def changes(self) -> AsyncIterator[StoreChange]: ...
