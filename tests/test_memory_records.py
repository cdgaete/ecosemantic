from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import TypeAdapter

from ecosemantic.conformance.records import AGENT, SystemRecordsConformance
from ecosemantic.errors import Unavailable, UnreadableLayout
from ecosemantic.model.entities import ProductSystem
from ecosemantic.package.sidecar import LAYOUT_FILE, SIDECAR_DIR, read_layout
from ecosemantic.ports.records import (
    DELETION,
    ENTRY,
    IDENTITIES,
    LAYOUT,
    REQUESTS,
    STATE,
    SUMMARY,
    VERSION_HINT,
    Identities,
    SystemRecords,
    dumped,
    stored,
)
from ecosemantic.ports.types import (
    DeletionRecord,
    Layout,
    LogEntry,
    ProductSystemSummary,
    Request,
    Spot,
)
from tests.memory_storage import MemorySystemRecords


class TestMemorySystemRecords(SystemRecordsConformance):
    @pytest.fixture
    def records(self) -> MemorySystemRecords:
        return MemorySystemRecords()

    def test_satisfies_the_port(self, records: MemorySystemRecords) -> None:
        assert isinstance(records, SystemRecords)


def _record(name: str, product_system: ProductSystem) -> tuple[TypeAdapter, object]:
    """The adapter of one record a store keeps as JSON, and a value of its type."""
    at = datetime(2030, 1, 1, tzinfo=UTC)
    if name == "state":
        return STATE, product_system
    if name == "identities":
        return IDENTITIES, Identities(parameter_prefix="cotton_tshirt__")
    if name == "entry":
        return ENTRY, LogEntry(
            seq=1,
            timestamp=at,
            actor=AGENT,
            source="mcp",
            base_hash=None,
            result_hash="0" * 64,
            changes=[],
            message="created",
        )
    if name == "summary":
        return SUMMARY, ProductSystemSummary.of(product_system, "0" * 64)
    if name == "requests":
        return REQUESTS, [
            Request(
                id=uuid.uuid5(uuid.NAMESPACE_OID, "request 1"),
                seq=1,
                timestamp=at,
                actor=AGENT,
                kind="return",
                at_hash="0" * 64,
                message="too heavy",
            )
        ]
    if name == "layout":
        return LAYOUT, Layout(held={product_system.processes[0].code: Spot(x=1.0, y=2.0)})
    return DELETION, DeletionRecord(
        id=product_system.id,
        name=product_system.name,
        database=product_system.database,
        last_hash="0" * 64,
        actor=AGENT,
        timestamp=at,
    )


@pytest.mark.parametrize(
    "name", ["state", "identities", "entry", "summary", "requests", "layout", "deletion"]
)
def test_a_record_dumped_and_stored_is_the_record(name: str, product_system: ProductSystem) -> None:
    adapter, value = _record(name, product_system)
    text = dumped(adapter, value)
    assert stored(adapter, name, text.encode("utf-8")) == value
    assert stored(adapter, name, json.loads(text)) == value


def test_a_summary_with_no_word_states_it_does_not_treat_waste() -> None:
    raw = {
        "id": str(uuid.uuid4()),
        "name": "old bottle",
        "description": "",
        "database": "fixture",
        "hash": "0" * 64,
    }
    summary = stored(SUMMARY, "product system old bottle", raw)
    assert summary.treats_waste is False


def test_a_record_that_fails_to_read_is_unreadable_naming_its_subject() -> None:
    subject = f"product system {uuid.uuid4()}"
    with pytest.raises(Unavailable) as raised:
        stored(STATE, subject, {})
    assert str(raised.value).startswith(f"{subject} cannot be read by this version")
    assert raised.value.hint == VERSION_HINT


def test_a_layout_that_fails_to_read_is_an_unreadable_layout(tmp_path: Path) -> None:
    refused = b'{"held": {"tshirt": {"x": "a place"}}}'
    root = tmp_path / "package"
    (root / SIDECAR_DIR).mkdir(parents=True)
    (root / SIDECAR_DIR / LAYOUT_FILE).write_bytes(refused)
    with pytest.raises(UnreadableLayout) as from_the_file:
        read_layout(root)
    with pytest.raises(UnreadableLayout) as from_the_record:
        stored(LAYOUT, LAYOUT_FILE, refused)
    assert str(from_the_record.value) == str(from_the_file.value)
    assert from_the_record.value.hint is None
