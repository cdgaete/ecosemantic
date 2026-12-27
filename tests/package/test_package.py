from __future__ import annotations

import json
import math
import shutil
import uuid
from pathlib import Path

import pytest

from ecosemantic.conformance.dict_resolver import DictResolver
from ecosemantic.errors import Conflict, Invalid, NotFound
from ecosemantic.model.canonical import content_hash
from ecosemantic.model.entities import Actor, ProductSystem, Uncertainty
from ecosemantic.model.refs import BackgroundRef
from ecosemantic.package.log import read_log
from ecosemantic.package.package import (
    VERSIONS_DIR,
    commit_of,
    read_head,
    read_history,
    read_package,
    read_summary,
    read_version,
    returned,
    unzip_package,
    write_commit,
    write_history,
    write_package,
    zip_package,
)
from ecosemantic.package.requests import next_request, write_requests
from ecosemantic.package.sidecar import SIDECAR_DIR, write_layout
from ecosemantic.ports.records import Head
from ecosemantic.ports.types import Layout, RequestDraft, Spot
from tests.folder_storage import folder_storage
from tests.package.test_jsonld_write import bounded

AGENT = Actor(kind="agent", id="claude")
PERSON = Actor(kind="person", name="reviewer")


def returned_from(
    retained: Path, exported: Path, at_entry: int | None = None
) -> ProductSystem | None:
    """The state a returned export carries, checked over the retained package's head and log."""
    return returned(read_head(retained), read_log(retained), exported, at_entry)


def test_write_then_read(
    product_system: ProductSystem, resolver: DictResolver, tmp_path: Path
) -> None:
    entry = write_package(product_system, tmp_path, AGENT, "created", resolver)
    assert entry.seq == 1 and entry.result_hash == content_hash(product_system)
    back, log = read_package(tmp_path)
    assert back.hash == entry.result_hash
    assert content_hash(back) == entry.result_hash
    assert log == [entry]
    assert read_version(tmp_path, product_system.id, entry.result_hash).hash == entry.result_hash
    with pytest.raises(NotFound):
        read_version(tmp_path, product_system.id, "0" * 64)


def test_the_record_states_whether_the_reference_process_treats_waste(
    product_system: ProductSystem, resolver: DictResolver, tmp_path: Path
) -> None:
    treating = product_system.model_copy(deep=True)
    treating.process(treating.reference_process).treats_waste = True
    write_package(treating, tmp_path, AGENT, "created", resolver)
    record_path = tmp_path / SIDECAR_DIR / "product_system.json"
    record = json.loads(record_path.read_text(encoding="utf-8"))
    assert record["treats_waste"] is True
    assert read_summary(tmp_path).treats_waste is True
    del record["treats_waste"]
    record_path.write_text(json.dumps(record), encoding="utf-8")
    assert read_summary(tmp_path).treats_waste is False


def test_second_write_needs_the_current_hash(
    product_system: ProductSystem, resolver: DictResolver, tmp_path: Path
) -> None:
    first = write_package(product_system, tmp_path, AGENT, "created", resolver)
    stale = product_system.model_copy(deep=True)
    stale.parameters[1].value = 0.12
    with pytest.raises(Conflict):
        write_package(stale, tmp_path, AGENT, "stale", resolver)
    current, _ = read_package(tmp_path)
    current.parameters[1].value = 0.12
    second = write_package(current, tmp_path, AGENT, "waste rate", resolver)
    assert second.seq == 2 and second.base_hash == first.result_hash
    assert [c.field for c in second.changes] == ["value"]
    _, log = read_package(tmp_path)
    assert [e.seq for e in log] == [1, 2]
    assert read_version(tmp_path, product_system.id, first.result_hash).parameters[1].value == 0.1


def test_a_write_the_package_refuses_leaves_the_stored_state_whole(
    product_system: ProductSystem, resolver: DictResolver, tmp_path: Path
) -> None:
    write_package(product_system, tmp_path, AGENT, "created", resolver)
    stored, _ = read_package(tmp_path)
    refused = stored.model_copy(deep=True)
    unknown = BackgroundRef(database=stored.database.name, id="nothing")
    refused.process("tshirt").exchanges[2].input = unknown
    with pytest.raises(NotFound):
        write_package(refused, tmp_path, AGENT, "refused", resolver)
    after, log = read_package(tmp_path)
    assert after.processes == stored.processes and [e.seq for e in log] == [1]
    noted = write_package(
        after.model_copy(update={"notes": "checked"}), tmp_path, AGENT, "noted", resolver
    )
    assert noted.seq == 2


def test_new_package_rejects_a_project_that_claims_a_base(
    product_system: ProductSystem, resolver: DictResolver, tmp_path: Path
) -> None:
    claimed = product_system.model_copy(update={"hash": "0" * 64})
    with pytest.raises(Conflict):
        write_package(claimed, tmp_path, AGENT, "created", resolver)


def test_a_returned_export_carries_the_state_openlca_wrote(
    product_system: ProductSystem, resolver: DictResolver, tmp_path: Path
) -> None:
    retained = tmp_path / "retained"
    write_package(product_system, retained, AGENT, "created", resolver)
    exported = tmp_path / "exported"
    shutil.copytree(retained, exported)
    shutil.rmtree(exported / SIDECAR_DIR)
    (exported / "olca-schema.json").unlink()
    (exported / "openlca.json").write_text('{"schemaVersion": 2}', encoding="utf-8")
    path = exported / "processes" / f"{product_system.process('fabric').id}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["name"] = "cotton fabric, woven"
    path.write_text(json.dumps(data), encoding="utf-8")
    after = returned_from(retained, exported)
    assert after is not None
    assert after.process("fabric").name == "cotton fabric, woven"
    assert after.hash == read_head(retained).product_system.hash


def _exported_then_written(
    product_system: ProductSystem, resolver: DictResolver, tmp_path: Path, notes_only: bool
) -> tuple[Path, Path]:
    """A retained package and the openLCA export taken from it at entry 1; the retained package
    then takes one more write, entry 2, which changes the notes alone or a parameter too."""
    retained = tmp_path / "retained"
    first = write_package(product_system, retained, AGENT, "created", resolver)
    exported = tmp_path / "exported"
    shutil.copytree(retained, exported)
    shutil.rmtree(exported / SIDECAR_DIR)
    later = product_system.model_copy(update={"hash": first.result_hash, "notes": "later"})
    if not notes_only:
        later = later.model_copy(deep=True)
        later.parameter("fabric_mass").value = 0.3
    write_package(later, retained, AGENT, "noted" if notes_only else "heavier fabric", resolver)
    return retained, exported


def test_a_stored_package_names_its_state_in_a_base_tag(
    product_system: ProductSystem, resolver: DictResolver, tmp_path: Path
) -> None:
    entry = write_package(product_system, tmp_path, AGENT, "created", resolver)
    document = json.loads(
        (tmp_path / "product_systems" / f"{product_system.id}.json").read_text(encoding="utf-8")
    )
    assert document["tags"] == [f"ecosemantic:base={entry.result_hash}:1"]


@pytest.mark.parametrize(("notes_only", "message"), [(False, "heavier fabric"), (True, "noted")])
def test_a_return_exported_before_any_later_write_is_refused_naming_the_write(
    product_system: ProductSystem,
    resolver: DictResolver,
    tmp_path: Path,
    notes_only: bool,
    message: str,
) -> None:
    retained, exported = _exported_then_written(product_system, resolver, tmp_path, notes_only)
    expected = f"moved since the export at entry #1: #2 {message}; it is at entry #2"
    with pytest.raises(Conflict, match=expected):
        returned_from(retained, exported)
    assert len(read_log(retained)) == 2


def test_a_return_stated_at_the_current_state_returns_over_the_later_write(
    product_system: ProductSystem, resolver: DictResolver, tmp_path: Path
) -> None:
    retained, exported = _exported_then_written(product_system, resolver, tmp_path, False)
    after = returned_from(retained, exported, at_entry=2)
    assert after is not None
    assert after.parameter("fabric_mass").value == product_system.parameter("fabric_mass").value


def test_a_return_naming_no_state_is_invalid_and_one_never_reached_is_refused(
    product_system: ProductSystem, resolver: DictResolver, tmp_path: Path
) -> None:
    retained, exported = _exported_then_written(product_system, resolver, tmp_path, False)
    path = exported / "product_systems" / f"{product_system.id}.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    stated = document["tags"][0]
    del document["tags"]
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(Invalid, match="names no entry it was exported at"):
        returned_from(retained, exported)
    with pytest.raises(Conflict, match="has no entry #7; its last is #2"):
        returned_from(retained, exported, at_entry=7)
    document["tags"] = [stated.replace(":1", ":2")]
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(Conflict, match="never reached entry #2 at"):
        returned_from(retained, exported)


def _export(
    product_system: ProductSystem, resolver: DictResolver, tmp_path: Path
) -> tuple[Path, Path]:
    """A retained package and the openLCA export taken from it at entry 1."""
    retained = tmp_path / "retained"
    write_package(product_system, retained, AGENT, "created", resolver)
    exported = tmp_path / "exported"
    shutil.copytree(retained, exported)
    shutil.rmtree(exported / SIDECAR_DIR)
    return retained, exported


def _parameter_file(exported: Path, product_system: ProductSystem, name: str) -> Path:
    return exported / "parameters" / f"{uuid.uuid5(product_system.id, name)}.json"


def test_a_parameters_distribution_survives_an_openlca_package_round_trip(
    product_system: ProductSystem, resolver: DictResolver, tmp_path: Path
) -> None:
    system = bounded(product_system)
    write_package(system, tmp_path, AGENT, "created", resolver)
    back, _ = read_package(tmp_path)
    assert back.parameter("waste_rate").uncertainty == system.parameter("waste_rate").uncertainty
    assert back.parameter("waste_rate").uncertainty.bounds() == (0.05, 0.2)
    assert content_hash(back) == content_hash(system)


async def test_an_exchanges_bounds_survive_a_store_round_trip(
    product_system: ProductSystem, resolver: DictResolver, tmp_path: Path
) -> None:
    storage = folder_storage(tmp_path / "systems", resolver)
    system = bounded(product_system)
    await storage.put_product_system(system, AGENT, "created")
    back = await storage.get_product_system(system.id)
    sewing = back.process("tshirt").exchanges[2]
    assert sewing.uncertainty == system.process("tshirt").exchanges[2].uncertainty
    assert sewing.uncertainty.bounds() == (0.2, 0.45)
    assert back.parameter("waste_rate").uncertainty.bounds() == (0.05, 0.2)


def test_an_openlca_return_breaking_one_spread_per_amount_is_refused(
    product_system: ProductSystem, resolver: DictResolver, tmp_path: Path
) -> None:
    retained, exported = _export(product_system, resolver, tmp_path)
    path = _parameter_file(exported, product_system, "fabric_mass")
    data = json.loads(path.read_text(encoding="utf-8"))
    data["uncertainty"] = {
        "distributionType": "LOG_NORMAL_DISTRIBUTION",
        "geomMean": 0.2,
        "geomSd": 1.2,
    }
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(Invalid, match="an amount takes one spread"):
        returned_from(retained, exported)
    assert len(read_log(retained)) == 1


def test_an_openlca_return_keeping_an_off_centre_distribution_it_does_not_change_is_taken(
    product_system: ProductSystem, resolver: DictResolver, tmp_path: Path
) -> None:
    off_centre = product_system.model_copy(deep=True)
    off_centre.process("tshirt").exchanges[3].uncertainty = Uncertainty(
        type="lognormal", params={"loc": math.log(0.0005) - 1e-5, "scale": 0.3}
    )
    retained, exported = _export(off_centre, resolver, tmp_path)
    assert returned_from(retained, exported) is None
    transport = read_package(retained)[0].process("tshirt").exchanges[3]
    assert transport.uncertainty == off_centre.process("tshirt").exchanges[3].uncertainty
    assert transport.uncertainty.centre() == pytest.approx(0.0005 * math.exp(-1e-5))


def test_an_openlca_return_moving_an_amount_off_its_distribution_is_refused(
    product_system: ProductSystem, resolver: DictResolver, tmp_path: Path
) -> None:
    retained, exported = _export(product_system, resolver, tmp_path)
    path = exported / "processes" / f"{product_system.process('tshirt').id}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    transport = next(e for e in data["exchanges"] if e["internalId"] == 4)
    transport["amount"] = 0.0006
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(Invalid, match="is 0.0006 and its lognormal is centred on"):
        returned_from(retained, exported)
    assert len(read_log(retained)) == 1


def test_zip_and_unzip_round_trip(
    product_system: ProductSystem, resolver: DictResolver, tmp_path: Path
) -> None:
    root = tmp_path / "pkg"
    write_package(product_system, root, AGENT, "created", resolver)
    zipped = tmp_path / "pkg.zip"
    zip_package(root, zipped)
    out = tmp_path / "out"
    unzip_package(zipped, out)
    assert read_package(out)[0].hash == read_package(root)[0].hash
    assert (out / SIDECAR_DIR / "log.jsonl").is_file()


def test_a_commit_written_is_the_head_read_back(
    product_system: ProductSystem, resolver: DictResolver, tmp_path: Path
) -> None:
    commit = commit_of(None, product_system, AGENT, "created", "mcp", resolver, None)
    assert commit.base is None and commit.entry.seq == 1
    write_commit(tmp_path, commit)
    assert read_head(tmp_path) == Head(
        product_system=commit.product_system,
        identities=commit.identities,
        entry=commit.entry,
    )


def test_a_history_written_and_read_back_is_the_history(
    product_system: ProductSystem, resolver: DictResolver, tmp_path: Path
) -> None:
    root = tmp_path / "package"
    write_package(product_system, root, AGENT, "created", resolver)
    current, _ = read_package(root)
    current.parameters[1].value = 0.12
    write_package(current, root, AGENT, "waste rate", resolver)
    write_requests(
        root,
        [
            next_request(
                [],
                RequestDraft(actor=PERSON, kind="return", at_hash=current.hash, message="heavy"),
            )
        ],
    )
    write_layout(root, Layout(held={product_system.processes[0].code: Spot(x=1.0, y=2.0)}))
    history = read_history(root)
    assert len(history.versions) == 2 and len(history.log) == 2
    assert len(history.requests) == 1 and history.layout.held
    elsewhere = tmp_path / "elsewhere"
    write_history(elsewhere, history)
    assert read_history(elsewhere) == history


def test_a_restore_refuses_a_version_that_does_not_hash_to_its_key(
    product_system: ProductSystem, resolver: DictResolver, tmp_path: Path
) -> None:
    first = write_package(product_system, tmp_path, AGENT, "created", resolver)
    current, _ = read_package(tmp_path)
    current.parameters[1].value = 0.12
    write_package(current, tmp_path, AGENT, "waste rate", resolver)
    elsewhere = product_system.model_copy(deep=True)
    elsewhere.parameters[1].value = 0.5
    (tmp_path / SIDECAR_DIR / VERSIONS_DIR / f"{first.result_hash}.json").write_text(
        elsewhere.model_dump_json(), encoding="utf-8"
    )
    assert read_head(tmp_path).entry.seq == 2
    with pytest.raises(Invalid, match=f"version {first.result_hash} of product system"):
        read_history(tmp_path)


def test_an_openlca_return_turning_an_amount_below_zero_is_refused_by_exchange_name(
    product_system: ProductSystem, resolver: DictResolver, tmp_path: Path
) -> None:
    retained, exported = _export(product_system, resolver, tmp_path)
    tshirt = product_system.process("tshirt")
    path = exported / "processes" / f"{tshirt.id}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    target = next(e for e in data["exchanges"] if e["internalId"] == 2)
    target["amount"] = -float(target["amount"])
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(Invalid) as caught:
        returned_from(retained, exported)
    assert tshirt.exchanges[1].name in str(caught.value)
    assert len(read_log(retained)) == 1
