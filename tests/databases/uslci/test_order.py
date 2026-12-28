"""The exchange order a release's profile names: its reading, its application to a process, and
the build's use of it for the release alone."""

from __future__ import annotations

import json
import zipfile
from datetime import UTC, datetime
from pathlib import Path

import pytest

from ecosemantic.databases.scores import score_every_dataset
from ecosemantic.databases.uslci import profile as uslci_profile
from ecosemantic.databases.uslci.build import Built, build
from ecosemantic.databases.uslci.order import Order, order_of, ordered, read_order
from ecosemantic.databases.uslci.profile import RELEASES, read_profile, recorded
from ecosemantic.errors import Invalid
from ecosemantic.package.background import read_background
from tests.databases.uslci_fixture import (
    BRIDGED_NAME,
    BRIDGED_PROCESSES,
    INVENTORY_NAME,
    METHOD_NAME,
    write_bridged,
    write_inventory,
    write_method,
)

VERSION = "1.2026-09.0"
NOW = datetime(2026, 1, 1, tzinfo=UTC)


def _process() -> dict[str, object]:
    return {
        "@id": "process-alpha",
        "name": "alpha",
        "lastInternalId": 3,
        "exchanges": [
            {"internalId": 1, "amount": 1.0},
            {"internalId": 2, "amount": 2.0},
            {"internalId": 3, "amount": 3.0},
        ],
    }


def _ids(process: dict[str, object]) -> list[int]:
    return [exchange["internalId"] for exchange in process["exchanges"]]


def _write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def test_ordered_puts_a_process_s_exchanges_in_the_listed_order_without_mutating_it() -> None:
    process = _process()
    result = ordered(process, {"process-alpha": (3, 1, 2)})
    assert _ids(result) == [3, 1, 2]
    assert _ids(process) == [1, 2, 3]
    assert result is not process
    assert result["exchanges"] is not process["exchanges"]
    assert {key: value for key, value in result.items() if key != "exchanges"} == {
        key: value for key, value in process.items() if key != "exchanges"
    }
    assert result["exchanges"][0] == process["exchanges"][2]


def test_ordered_refuses_a_process_the_list_lacks_naming_it() -> None:
    with pytest.raises(Invalid) as refused:
        ordered(_process(), {})
    assert "process-alpha" in str(refused.value)


def test_ordered_refuses_a_listed_id_the_process_lacks_naming_both() -> None:
    with pytest.raises(Invalid) as refused:
        ordered(_process(), {"process-alpha": (1, 4)})
    message = str(refused.value)
    assert "process-alpha" in message and "4" in message


def test_ordered_refuses_an_exchange_the_list_lacks_naming_both() -> None:
    with pytest.raises(Invalid) as refused:
        ordered(_process(), {"process-alpha": (1, 2)})
    message = str(refused.value)
    assert "process-alpha" in message and "3" in message


def test_ordered_refuses_a_process_holding_an_id_twice_naming_both() -> None:
    process = _process()
    process["exchanges"] = [
        *process["exchanges"],
        {"internalId": 2, "amount": 4.0},
    ]
    with pytest.raises(Invalid) as refused:
        ordered(process, {"process-alpha": (1, 2, 3)})
    message = str(refused.value)
    assert "process-alpha" in message and "2" in message


def test_read_order_reads_each_process_s_exchange_ids(tmp_path: Path) -> None:
    path = _write(tmp_path / "order.csv", "process_id,exchange_ids\nalpha,3 1 2\nbeta,4\n")
    assert read_order(path) == {"alpha": (3, 1, 2), "beta": (4,)}


def test_read_order_refuses_a_process_listed_twice_naming_it(tmp_path: Path) -> None:
    path = _write(tmp_path / "order.csv", "process_id,exchange_ids\nalpha,1\nalpha,2\n")
    with pytest.raises(Invalid) as refused:
        read_order(path)
    assert "alpha" in str(refused.value)


def test_read_order_refuses_an_id_listed_twice_in_one_process_naming_both(tmp_path: Path) -> None:
    path = _write(tmp_path / "order.csv", "process_id,exchange_ids\nalpha,1 2 1\n")
    with pytest.raises(Invalid) as refused:
        read_order(path)
    message = str(refused.value)
    assert "alpha" in message and "1" in message


def test_read_order_refuses_a_header_of_another_shape_naming_it(tmp_path: Path) -> None:
    path = _write(tmp_path / "order.csv", "process_id,ids\nalpha,1\n")
    with pytest.raises(Invalid) as refused:
        read_order(path)
    assert "header" in str(refused.value)


def test_read_order_refuses_a_row_with_no_exchange_ids_column_naming_the_process(
    tmp_path: Path,
) -> None:
    path = _write(tmp_path / "order.csv", "process_id,exchange_ids\nalpha\n")
    with pytest.raises(Invalid) as refused:
        read_order(path)
    assert "alpha" in str(refused.value)


def test_read_order_accepts_a_process_with_no_exchanges(tmp_path: Path) -> None:
    path = _write(tmp_path / "order.csv", "process_id,exchange_ids\nalpha,\nbeta,2\n")
    assert read_order(path) == {"alpha": (), "beta": (2,)}


def test_the_shipped_list_holds_every_process_and_every_exchange() -> None:
    order = read_order(RELEASES / f"exchange-order-{VERSION}.csv")
    assert len(order) == 1434
    assert sum(len(ids) for ids in order.values()) == 79831


def test_the_shipped_profile_names_the_order_list() -> None:
    profile = read_profile(VERSION)
    assert profile.exchange_order == f"exchange-order-{VERSION}.csv"
    assert recorded(profile.exchange_order or "") == RELEASES / f"exchange-order-{VERSION}.csv"


def test_order_of_answers_none_for_a_profile_naming_no_list() -> None:
    profile = read_profile(VERSION).model_copy(update={"exchange_order": None})
    assert order_of(profile) is None


def test_order_of_refuses_a_profile_naming_a_list_the_package_lacks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    profile = read_profile(VERSION).model_copy(update={"exchange_order": "missing-order.csv"})
    monkeypatch.setattr(uslci_profile, "RELEASES", tmp_path)
    with pytest.raises(Invalid) as refused:
        order_of(profile)
    assert "missing-order.csv" in str(refused.value)


def test_order_of_reads_the_list_a_profile_names(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write(tmp_path / "order.csv", "process_id,exchange_ids\nalpha,2 1\n")
    profile = read_profile(VERSION).model_copy(update={"exchange_order": "order.csv"})
    monkeypatch.setattr(uslci_profile, "RELEASES", tmp_path)
    assert order_of(profile) == {"alpha": (2, 1)}


def _exchanges_by_process(path: Path) -> dict[str, list[int]]:
    found: dict[str, list[int]] = {}
    with zipfile.ZipFile(path) as archive:
        for name in archive.namelist():
            if not (name.startswith("processes/") and name.endswith(".json")):
                continue
            record = json.loads(archive.read(name))
            found[record["@id"]] = [exchange["internalId"] for exchange in record["exchanges"]]
    return found


def _written(built: Built, process_id: str) -> list[int]:
    with zipfile.ZipFile(built.bundle) as archive:
        record = json.loads(archive.read(f"processes/{process_id}.json"))
    return [exchange["internalId"] for exchange in record["exchanges"]]


def _scores(built: Built) -> dict[tuple[str, str, str, str], float]:
    imported = read_background(built.bundle, f"uslci-{VERSION}", foreground=frozenset())
    return score_every_dataset(imported, name=f"uslci-{VERSION}").values


def test_build_applies_the_order_to_the_release_and_not_to_a_bridged_repository(
    tmp_path: Path,
) -> None:
    inventory = write_inventory(tmp_path / INVENTORY_NAME)
    method = write_method(tmp_path / METHOD_NAME)
    bridged = write_bridged(tmp_path / BRIDGED_NAME)
    source = _exchanges_by_process(inventory)
    bridged_source = _exchanges_by_process(bridged)
    order: Order = {process_id: tuple(reversed(ids)) for process_id, ids in source.items()}
    plain = build(
        inventory,
        (method,),
        version=VERSION,
        revision=1,
        corrections=(),
        now=NOW,
        out_dir=tmp_path / "plain",
        bridged=(bridged,),
    )
    reversed_build = build(
        inventory,
        (method,),
        version=VERSION,
        revision=1,
        corrections=(),
        now=NOW,
        out_dir=tmp_path / "ordered",
        bridged=(bridged,),
        order=order,
    )
    for process_id, ids in source.items():
        written = _written(reversed_build, process_id)
        assert written == [exchange for exchange in reversed(ids) if exchange in written]
    for process_id, ids in bridged_source.items():
        assert _written(reversed_build, process_id) == ids
        assert _written(reversed_build, process_id) == _written(plain, process_id)
    assert set(_written(plain, BRIDGED_PROCESSES["grid mix"])) == set(
        _written(reversed_build, BRIDGED_PROCESSES["grid mix"])
    )
    plain_scores = _scores(plain)
    reversed_scores = _scores(reversed_build)
    assert set(reversed_scores) == set(plain_scores)
    for key, value in plain_scores.items():
        assert reversed_scores[key] == pytest.approx(value, rel=1e-12, abs=0.0)
