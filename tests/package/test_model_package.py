from __future__ import annotations

import asyncio
import json
import zipfile
from pathlib import Path

import pytest

from ecosemantic.conformance.api import is_public
from ecosemantic.conformance.dict_resolver import DictResolver
from ecosemantic.conformance.systems import frame_system, widget_linking
from ecosemantic.errors import Conflict, Invalid
from ecosemantic.mcp.context import ServerContext
from ecosemantic.model.canonical import content_hash
from ecosemantic.model.entities import Actor, CopiedFrom, ProductSystem
from ecosemantic.package.jsonld import Stated
from ecosemantic.package.model_package import (
    export_model_package,
    export_stored_model,
    import_model_package,
    read_model_package,
    stated_at,
)
from tests.folder_storage import folder_storage

AGENT = Actor(kind="agent", id="claude")


def _linked_pair() -> tuple[ProductSystem, ProductSystem]:
    """The widget linking the frame, and the frame as it stands at the widget's pin."""
    frame = frame_system()
    frame = frame.model_copy(update={"hash": content_hash(frame)})
    return widget_linking(frame), frame


def _rezipped(source: Path, target: Path, member: str, body: bytes) -> None:
    with zipfile.ZipFile(source) as read, zipfile.ZipFile(target, "w") as out:
        for name in read.namelist():
            out.writestr(name, body if name == member else read.read(name))


async def test_a_model_package_round_trips_through_a_storage_port(
    product_system: ProductSystem, resolver: DictResolver, tmp_path: Path
) -> None:
    zipped = tmp_path / "shirt.zip"
    exported = export_model_package(product_system, zipped, AGENT, resolver)
    storage = folder_storage(tmp_path / "store", resolver)
    system, entry = await import_model_package(zipped, storage, AGENT)
    assert system.id == product_system.id and entry.seq == 1 and entry.source == "import"
    assert entry.result_hash == exported.result_hash
    assert (await storage.get_product_system(system.id)).hash == exported.result_hash


async def test_a_missing_model_package_is_invalid(resolver: DictResolver, tmp_path: Path) -> None:
    storage = folder_storage(tmp_path / "store", resolver)
    with pytest.raises(Invalid):
        await import_model_package(tmp_path / "nothing.zip", storage, AGENT)


async def test_a_model_package_carries_each_linked_system_and_imports_it_first(
    context: ServerContext, tmp_path: Path
) -> None:
    widget, frame = _linked_pair()
    zipped = tmp_path / "widget.zip"
    await asyncio.to_thread(
        export_model_package, widget, zipped, AGENT, context.resolver, linked={frame.id: frame}
    )
    names = zipfile.ZipFile(zipped).namelist()
    assert f"product_systems/{frame.id}.json" in names
    assert f"linked/{frame.id}/ecosemantic/product_system.json" in names
    storage = folder_storage(tmp_path / "store", context.resolver)
    system, entry = await import_model_package(zipped, storage, AGENT)
    # the widget's reader takes its own process, not the frame's beside it
    assert [p.code for p in system.processes] == ["widget"]
    assert entry.source == "import"
    assert (await storage.get_product_system(frame.id)).hash == frame.hash
    assert [e.source for e in await storage.log(frame.id)] == ["import"]
    assert (await storage.get_product_system(widget.id)).hash == entry.result_hash


async def test_an_export_of_a_stored_system_carries_the_system_it_links(
    context: ServerContext, tmp_path: Path
) -> None:
    widget, frame = _linked_pair()
    storage = folder_storage(tmp_path / "store", context.resolver)
    await storage.put_product_system(
        frame.model_copy(update={"hash": None}), AGENT, "created", source="mcp"
    )
    await storage.put_product_system(
        widget.model_copy(update={"hash": None}), AGENT, "created", source="mcp"
    )
    zipped = tmp_path / "widget.zip"
    system, entry = await export_stored_model(storage, widget.id, zipped, AGENT, context.resolver)
    assert system.id == widget.id
    assert entry.result_hash == (await storage.get_product_system(widget.id)).hash
    names = zipfile.ZipFile(zipped).namelist()
    assert f"product_systems/{frame.id}.json" in names
    assert f"linked/{frame.id}/ecosemantic/product_system.json" in names
    copy = folder_storage(tmp_path / "copy", context.resolver)
    await import_model_package(zipped, copy, AGENT)
    assert (await copy.get_product_system(frame.id)).hash == frame.hash


async def test_a_read_model_package_answers_each_system_at_its_content_hash(
    context: ServerContext, tmp_path: Path
) -> None:
    widget, frame = _linked_pair()
    zipped = tmp_path / "widget.zip"
    entry = await asyncio.to_thread(
        export_model_package, widget, zipped, AGENT, context.resolver, linked={frame.id: frame}
    )
    system, linked = await asyncio.to_thread(read_model_package, zipped)
    assert system.id == widget.id and system.hash == entry.result_hash
    assert [(document.id, document.hash) for document in linked] == [(frame.id, frame.hash)]


def test_a_read_model_package_refuses_a_path_that_is_not_a_file(tmp_path: Path) -> None:
    with pytest.raises(Invalid, match="is not a file"):
        read_model_package(tmp_path / "nothing.zip")


async def test_a_linked_system_held_at_its_pin_is_left_as_it_is(
    context: ServerContext, tmp_path: Path
) -> None:
    widget, frame = _linked_pair()
    zipped = tmp_path / "widget.zip"
    await asyncio.to_thread(
        export_model_package, widget, zipped, AGENT, context.resolver, linked={frame.id: frame}
    )
    storage = folder_storage(tmp_path / "store", context.resolver)
    await storage.put_product_system(
        frame.model_copy(update={"hash": None}), AGENT, "created", source="mcp"
    )
    await import_model_package(zipped, storage, AGENT)
    assert [e.source for e in await storage.log(frame.id)] == ["mcp"]
    assert (await storage.get_product_system(widget.id)).processes[0].code == "widget"


async def test_a_linked_system_held_only_at_other_states_is_refused(
    context: ServerContext, tmp_path: Path
) -> None:
    widget, frame = _linked_pair()
    zipped = tmp_path / "widget.zip"
    await asyncio.to_thread(
        export_model_package, widget, zipped, AGENT, context.resolver, linked={frame.id: frame}
    )
    storage = folder_storage(tmp_path / "store", context.resolver)
    moved = frame.model_copy(update={"hash": None, "notes": "moved"}, deep=True)
    moved.processes[0].exchanges[1].amount *= 2
    await storage.put_product_system(moved, AGENT, "created", source="mcp")
    with pytest.raises(Conflict, match=f"never reached {frame.hash}"):
        await import_model_package(zipped, storage, AGENT)
    assert widget.id not in {s.id for s in await storage.list_product_systems()}


async def test_a_linked_system_that_does_not_hash_to_its_pin_is_invalid(
    context: ServerContext, tmp_path: Path
) -> None:
    widget, frame = _linked_pair()
    zipped = tmp_path / "widget.zip"
    await asyncio.to_thread(
        export_model_package, widget, zipped, AGENT, context.resolver, linked={frame.id: frame}
    )
    member = f"processes/{frame.processes[0].id}.json"
    process = json.loads(zipfile.ZipFile(zipped).read(member))
    produced = next(e for e in process["exchanges"] if not e.get("isQuantitativeReference"))
    produced["amount"] = produced["amount"] * 3
    tampered = tmp_path / "tampered.zip"
    _rezipped(zipped, tampered, member, json.dumps(process).encode())
    storage = folder_storage(tmp_path / "store", context.resolver)
    with pytest.raises(Invalid, match=f"its link pins {frame.hash}"):
        await import_model_package(tampered, storage, AGENT)
    assert await storage.list_product_systems() == []


async def test_an_export_names_the_stored_entry_and_refuses_a_log_that_moved(
    product_system: ProductSystem, resolver: DictResolver, tmp_path: Path
) -> None:
    storage = folder_storage(tmp_path / "store", resolver)
    await storage.put_product_system(product_system, AGENT, "created")
    first = await storage.get_product_system(product_system.id)
    noted = first.model_copy(update={"notes": "later"})
    await storage.put_product_system(noted, AGENT, "noted")
    log = await storage.log(product_system.id)
    assert stated_at(first, log) == Stated(seq=2, hash=first.hash or "")
    moved = first.model_copy(deep=True)
    moved.parameter("fabric_mass").value = 0.3
    moved.hash = content_hash(moved)
    with pytest.raises(Conflict, match="moved while it was read for export"):
        stated_at(moved, log)


async def test_a_model_package_round_trips_each_copy_origin_with_its_linked_systems(
    context: ServerContext, tmp_path: Path
) -> None:
    widget, frame = _linked_pair()
    frame_origin = CopiedFrom(place="cloud", source="kimel-tech", id=frame.id, hash=str(frame.hash))
    frame = frame.model_copy(update={"copied_from": frame_origin})
    widget_origin = CopiedFrom(
        place="engine", source="a4f1c0de", id=widget.id, hash=content_hash(widget)
    )
    widget = widget.model_copy(update={"copied_from": widget_origin})
    zipped = tmp_path / "widget.zip"
    await asyncio.to_thread(
        export_model_package, widget, zipped, AGENT, context.resolver, linked={frame.id: frame}
    )
    storage = folder_storage(tmp_path / "store", context.resolver)
    system, _ = await import_model_package(zipped, storage, AGENT)
    assert (await storage.get_product_system(widget.id)).copied_from == widget_origin
    assert (await storage.get_product_system(frame.id)).copied_from == frame_origin
    assert (await storage.get_product_system(system.id)).processes[0].code == "widget"


async def test_an_import_stores_the_copy_origin_it_is_given_and_logs_where_it_came_from(
    product_system: ProductSystem, resolver: DictResolver, tmp_path: Path
) -> None:
    zipped = tmp_path / "shirt.zip"
    export_model_package(product_system, zipped, AGENT, resolver)
    plain, without = await import_model_package(
        zipped, folder_storage(tmp_path / "plain", resolver), AGENT
    )
    assert without.message == f"imported product system {product_system.name}"
    given = CopiedFrom(place="cloud", source="acme", id=product_system.id, hash="b" * 64)
    storage = folder_storage(tmp_path / "store", resolver)
    system, entry = await import_model_package(zipped, storage, AGENT, copied_from=given)
    assert system.copied_from == given and plain.copied_from is None
    assert entry.message == f"imported product system {product_system.name} from cloud acme"
    assert (await storage.get_product_system(product_system.id)).copied_from == given


async def test_the_package_functions_are_public(
    product_system: ProductSystem, resolver: DictResolver, tmp_path: Path
) -> None:
    assert is_public("ecosemantic.package.model_package.export_model_package")
    assert is_public("ecosemantic.package.model_package.import_model_package")
    assert is_public("ecosemantic.package.model_package.export_stored_model")
    assert is_public("ecosemantic.package.model_package.read_model_package")
    zipped = tmp_path / "shirt.zip"
    export_model_package(product_system, zipped, AGENT, resolver)
    storage = folder_storage(tmp_path / "store", resolver)
    origin = CopiedFrom(place="engine", source="a4f1c0de", id=product_system.id, hash="c" * 64)
    system, entry = await import_model_package(zipped, storage, AGENT, copied_from=origin)
    assert entry.source == "import"
    assert (await storage.get_product_system(system.id)).copied_from == origin
