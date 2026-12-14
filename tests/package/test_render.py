from __future__ import annotations

import re
import uuid
from pathlib import Path

from ecosemantic.conformance.dict_resolver import DictResolver
from ecosemantic.conformance.systems import BACKGROUNDS, FLOWS, ex, uid
from ecosemantic.model.canonical import content_hash
from ecosemantic.model.entities import Process, ProductSystem
from ecosemantic.package.jsonld import (
    read_documents,
    read_jsonld,
    read_rendered,
    render_package,
    write_documents,
    write_jsonld,
)
from ecosemantic.package.sidecar import (
    ActivityRecord,
    ProjectRecord,
    Sidecar,
)
from ecosemantic.ports.records import Identities

BASELINE = Path(__file__).parent.parent / "fixtures" / "rendered"

STAMP = re.compile(r'"lastChange": "[^"]*"')


def _files(root: Path) -> dict[str, str]:
    """Every file under root, by the path the package root holds it at."""
    return {
        path.relative_to(root).as_posix(): path.read_text(encoding="utf-8")
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def _but_for_the_time(text: str) -> str:
    """The document with the time olca_schema stamps on an entity built without a lastChange."""
    return STAMP.sub('"lastChange": ""', text)


def _sidecar(product_system: ProductSystem, identities: Identities) -> Sidecar:
    return Sidecar(
        product_system=ProjectRecord(
            id=product_system.id,
            name=product_system.name,
            description=product_system.description,
            notes=product_system.notes,
            database=product_system.database,
            hash=content_hash(product_system),
            processes=[ActivityRecord(id=a.id, code=a.code) for a in product_system.processes],
        ),
        identities=identities,
        scenarios=product_system.scenarios,
        metadata={a.id: a.metadata for a in product_system.processes},
    )


def test_render_writes_nothing_and_names_every_file_write_jsonld_writes(
    product_system: ProductSystem, tmp_path: Path
) -> None:
    resolver = DictResolver(BACKGROUNDS, FLOWS)
    rendered = render_package(product_system, resolver)
    root = tmp_path / "package"
    assert not root.exists()
    write_jsonld(product_system, root, resolver)
    assert set(rendered.documents) == set(_files(root))


def test_written_files_are_what_the_baseline_writes_but_for_the_time_of_writing(
    product_system: ProductSystem, tmp_path: Path
) -> None:
    write_jsonld(product_system, tmp_path, DictResolver(BACKGROUNDS, FLOWS))
    written = _files(tmp_path)
    baseline = _files(BASELINE)
    assert set(written) == set(baseline)
    assert [path for path, text in written.items() if STAMP.search(text)]
    for path, text in written.items():
        assert _but_for_the_time(text) == _but_for_the_time(baseline[path]), path


def test_identities_are_the_same_rendered_or_written(
    product_system: ProductSystem, tmp_path: Path
) -> None:
    resolver = DictResolver(BACKGROUNDS, FLOWS)
    rendered = render_package(product_system, resolver)
    assert rendered.identities == write_jsonld(product_system, tmp_path, resolver)


def test_documents_read_back_are_the_documents_written(
    product_system: ProductSystem, tmp_path: Path
) -> None:
    rendered = render_package(product_system, DictResolver(BACKGROUNDS, FLOWS))
    write_documents(tmp_path, rendered.documents)
    assert read_documents(tmp_path) == rendered.documents


def test_a_second_write_leaves_no_file_of_the_first(
    product_system: ProductSystem, tmp_path: Path
) -> None:
    resolver = DictResolver(BACKGROUNDS, FLOWS)
    spare = Process(
        id=uid("act", "spare"),
        code="spare",
        name="spare part",
        unit="kilogram",
        location="CH",
        reference_product="spare part",
        exchanges=[ex("spare", 0, "production", "spare part", 1.0, "kilogram")],
    )
    wider = product_system.model_copy(update={"processes": [*product_system.processes, spare]})
    write_jsonld(wider, tmp_path, resolver)
    assert (tmp_path / "processes" / f"{spare.id}.json").is_file()
    write_jsonld(product_system, tmp_path, resolver)
    assert set(read_documents(tmp_path)) == set(render_package(product_system, resolver).documents)
    assert not (tmp_path / "processes" / f"{spare.id}.json").exists()
    assert not (tmp_path / "flows" / f"{uuid.uuid5(spare.id, 'product')}.json").exists()


def test_a_system_written_out_of_id_order_reads_back_in_the_order_written(
    product_system: ProductSystem, tmp_path: Path
) -> None:
    ordered = product_system.model_copy(
        update={"processes": list(reversed(product_system.processes))}
    )
    assert [str(p.id) for p in ordered.processes] != sorted(str(p.id) for p in ordered.processes)
    identities = write_jsonld(ordered, tmp_path, DictResolver(BACKGROUNDS, FLOWS))
    back = read_jsonld(tmp_path, _sidecar(ordered, identities))
    assert [p.code for p in back.processes] == [p.code for p in ordered.processes]
    assert back.model_dump(exclude={"hash"}) == ordered.model_dump(exclude={"hash"})


def test_the_rendered_documents_read_as_the_written_files_do(
    product_system: ProductSystem, tmp_path: Path
) -> None:
    resolver = DictResolver(BACKGROUNDS, FLOWS)
    rendered = render_package(product_system, resolver)
    write_jsonld(product_system, tmp_path / "written", resolver)
    sidecar = _sidecar(product_system, rendered.identities)
    from_documents = read_rendered(rendered.documents, sidecar)
    from_files = read_jsonld(tmp_path / "written", sidecar)
    assert from_documents.model_dump() == from_files.model_dump()
