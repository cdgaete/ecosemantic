"""The report routes: the reports they list, the writes they make and the exports they serve."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastmcp import FastMCP
from starlette.testclient import TestClient

from ecosemantic.mcp.context import ServerContext
from ecosemantic.model.entities import ProductSystem
from ecosemantic.view.app import build_view

NOWHERE = Path("/nonexistent-static")
PDF_TYPE = "application/pdf"
XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
JSON_TYPE = "application/json"
MALLORY = "Mallory"
ADA = "Ada"
BLOCK = {"kind": "source_table", "id": "sources"}
GROUP = {"id": "findings", "title": "Findings", "description": ""}


@pytest.fixture(scope="module")
def client(context: ServerContext, full_server: FastMCP) -> Iterator[TestClient]:
    with TestClient(build_view(context, full_server, static=NOWHERE)) as page:
        yield page


def started(client: TestClient, title: str) -> dict[str, object]:
    """A report started through the route, as the route answered it."""
    answered = client.post(
        "/api/reports",
        json={"actor": MALLORY, "title": title, "description": "a study of the widget"},
    )
    assert answered.status_code == 201, answered.text
    return answered.json()


def source_of(client: TestClient, report_id: str, base: int, system: ProductSystem) -> dict:
    """The widget pinned under its alias, as the route answered the write."""
    answered = client.post(
        f"/api/reports/{report_id}/sources",
        json={
            "actor": MALLORY,
            "base": base,
            "source": {"alias": "widget", "product_system_id": str(system.id)},
        },
    )
    assert answered.status_code == 201, answered.text
    return answered.json()


def written(client: TestClient, path: str, body: dict[str, object]) -> dict:
    """A write the route answers 200, as it answered it."""
    answered = client.post(path, json=body)
    assert answered.status_code == 200, answered.text
    return answered.json()


def test_a_report_is_started_listed_read_and_checked(
    client: TestClient, fixture_system_stored: ProductSystem
) -> None:
    created = started(client, "Widget study")
    report_id = str(created["value"]["id"])
    source_of(client, report_id, created["logged"]["seq"], fixture_system_stored)
    listed = client.get("/api/reports")
    assert listed.status_code == 200, listed.text
    held = next(row for row in listed.json()["value"] if row["id"] == report_id)
    assert held["title"] == "Widget study"
    assert [source["alias"] for source in held["sources"]] == ["widget"]
    assert held["block_count"] == 0
    read = client.get(f"/api/reports/{report_id}")
    assert read.status_code == 200, read.text
    hydrated = read.json()["value"]
    assert hydrated["document"]["title"] == "Widget study"
    assert hydrated["document"]["id"] == report_id
    assert [source["state"] for source in hydrated["sources"]] == ["ok"]
    checked = client.get(f"/api/reports/{report_id}/check")
    assert checked.status_code == 200, checked.text
    assert checked.json()["value"]["id"] == report_id
    assert [source["alias"] for source in checked.json()["value"]["sources"]] == ["widget"]
    assert checked.json()["value"]["passed"] is True


def test_a_source_a_group_and_a_block_are_written_changed_moved_and_removed(
    client: TestClient, fixture_system_stored: ProductSystem
) -> None:
    created = started(client, "Widget study two")
    report_id = str(created["value"]["id"])
    pinned = source_of(client, report_id, created["logged"]["seq"], fixture_system_stored)
    group = client.post(
        f"/api/reports/{report_id}/groups",
        json={"actor": MALLORY, "base": pinned["logged"]["seq"], "group": GROUP, "position": 0},
    )
    assert group.status_code == 201, group.text
    assert [held["id"] for held in group.json()["value"]["groups"]] == ["findings"]
    changed = written(
        client,
        f"/api/reports/{report_id}/groups/findings",
        {
            "actor": MALLORY,
            "base": group.json()["logged"]["seq"],
            "title": "Results",
        },
    )
    assert [held["title"] for held in changed["value"]["groups"]] == ["Results"]
    placed = client.post(
        f"/api/reports/{report_id}/blocks",
        json={
            "actor": MALLORY,
            "base": changed["logged"]["seq"],
            "group_id": "findings",
            "block": BLOCK,
            "position": 0,
        },
    )
    assert placed.status_code == 201, placed.text
    assert placed.json()["value"]["group_id"] == "findings"
    assert placed.json()["value"]["block"] == {**BLOCK, "title": "", "width": "full"}
    replaced = written(
        client,
        f"/api/reports/{report_id}/blocks/sources",
        {
            "actor": MALLORY,
            "base": placed.json()["logged"]["seq"],
            "block": {**BLOCK, "title": "Sources"},
        },
    )
    assert replaced["value"]["block"]["title"] == "Sources"
    source = written(
        client,
        f"/api/reports/{report_id}/sources/widget",
        {
            "actor": MALLORY,
            "base": replaced["logged"]["seq"],
            "quantity": 2.5,
            "role": "baseline",
            "metadata": {"supplier": "the fixture"},
        },
    )
    held = source["value"]["sources"][0]
    assert (held["quantity"], held["role"], held["metadata"]) == (
        2.5,
        "baseline",
        {"supplier": "the fixture"},
    )
    current = client.get(f"/api/product-systems/{fixture_system_stored.id}").json()["value"]["hash"]
    rebased = written(
        client,
        f"/api/reports/{report_id}/rebase",
        {"actor": MALLORY, "base": source["logged"]["seq"]},
    )
    assert [pinned["content_hash"] for pinned in rebased["value"]["sources"]] == [current]
    moved = written(
        client,
        f"/api/reports/{report_id}/blocks/sources/move",
        {"actor": MALLORY, "base": rebased["logged"]["seq"], "group_id": "findings", "position": 0},
    )
    assert [block["id"] for block in moved["value"]["groups"][0]["blocks"]] == ["sources"]
    without_block = written(
        client,
        f"/api/reports/{report_id}/blocks/sources/delete",
        {"actor": MALLORY, "base": moved["logged"]["seq"]},
    )
    assert without_block["value"]["groups"][0]["blocks"] == []
    without_group = written(
        client,
        f"/api/reports/{report_id}/groups/findings/delete",
        {"actor": MALLORY, "base": without_block["logged"]["seq"]},
    )
    assert without_group["value"]["groups"] == []
    without_source = written(
        client,
        f"/api/reports/{report_id}/sources/widget/delete",
        {"actor": MALLORY, "base": without_group["logged"]["seq"]},
    )
    assert without_source["value"]["sources"] == []
    deleted = client.post(
        f"/api/reports/{report_id}/delete",
        json={"actor": MALLORY, "base": without_source["logged"]["seq"]},
    )
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["id"] == report_id
    assert deleted.json()["title"] == "Widget study two"
    gone = client.get(f"/api/reports/{report_id}")
    assert gone.status_code == 404, gone.text
    assert gone.json()["error"] == "not_found"


def test_a_write_based_on_a_seq_the_report_has_moved_past_is_refused(client: TestClient) -> None:
    created = started(client, "Stale study")
    report_id = str(created["value"]["id"])
    base = created["logged"]["seq"]
    retitled = written(
        client,
        f"/api/reports/{report_id}",
        {"actor": MALLORY, "base": base, "title": "Stale study, retitled"},
    )
    assert retitled["value"]["title"] == "Stale study, retitled"
    refused = client.post(
        f"/api/reports/{report_id}",
        json={"actor": ADA, "base": base, "description": "written against a report already moved"},
    )
    assert refused.status_code == 409, refused.text
    assert refused.json()["error"] == "conflict"
    read = client.get(f"/api/reports/{report_id}").json()["value"]["document"]
    assert (read["title"], read["description"]) == (
        "Stale study, retitled",
        "a study of the widget",
    )


def test_the_change_route_holds_a_look_and_a_cover(client: TestClient) -> None:
    created = started(client, "Dressed study")
    report_id = str(created["value"]["id"])
    changed = written(
        client,
        f"/api/reports/{report_id}",
        {
            "actor": MALLORY,
            "base": created["logged"]["seq"],
            "look": "declaration",
            "cover": {"client": "Acme", "author": "Carlos", "version": "2.0", "date": "2026-02"},
        },
    )
    assert changed["value"]["look"] == "declaration"
    assert changed["value"]["cover"] == {
        "client": "Acme",
        "author": "Carlos",
        "version": "2.0",
        "date": "2026-02",
    }
    read = client.get(f"/api/reports/{report_id}").json()["value"]
    assert read["look"] == {
        "name": "declaration",
        "held": True,
        "looks": ["declaration", "plain", "technical"],
    }
    assert read["document"]["cover"]["client"] == "Acme"


def test_the_change_route_refuses_a_cover_holding_an_unknown_key(client: TestClient) -> None:
    created = started(client, "Undressed study")
    report_id = str(created["value"]["id"])
    base = created["logged"]["seq"]
    refused = client.post(
        f"/api/reports/{report_id}",
        json={"actor": MALLORY, "base": base, "cover": {"client": "Acme", "logo": "acme.png"}},
    )
    assert refused.status_code == 400, refused.text
    assert refused.json()["error"] == "invalid"
    assert "logo" in refused.json()["message"]
    read = client.get(f"/api/reports/{report_id}").json()["value"]
    assert read["seq"] == base
    assert read["document"]["cover"]["client"] == ""


def test_the_change_route_refuses_a_look_the_server_holds_not(client: TestClient) -> None:
    created = started(client, "Sepia study")
    report_id = str(created["value"]["id"])
    refused = client.post(
        f"/api/reports/{report_id}",
        json={"actor": MALLORY, "base": created["logged"]["seq"], "look": "sepia"},
    )
    assert refused.status_code == 404, refused.text
    assert refused.json()["error"] == "not_found"
    assert refused.json()["message"] == (
        "no look sepia; this server holds declaration, plain, technical"
    )


def test_a_write_names_the_person_its_body_states_in_the_log(client: TestClient) -> None:
    created = started(client, "Signed study")
    report_id = str(created["value"]["id"])
    assert created["logged"]["seq"] == 1
    assert created["logged"]["actor"] == {"kind": "person", "id": None, "name": MALLORY}
    assert created["logged"]["message"] == "created the report"
    changed = written(
        client,
        f"/api/reports/{report_id}",
        {"actor": ADA, "base": created["logged"]["seq"], "title": "Signed study, retitled"},
    )
    assert changed["logged"]["seq"] == 2
    assert changed["logged"]["actor"] == {"kind": "person", "id": None, "name": ADA}
    assert changed["logged"]["message"] == "changed the report"
    listed = client.get("/api/reports").json()["value"]
    held = next(row for row in listed if row["id"] == report_id)
    assert held["updated_by"]["name"] == ADA
    assert held["seq"] == 2


def test_each_export_answers_its_media_type_and_file_name(client: TestClient) -> None:
    created = started(client, "Export study")
    report_id = str(created["value"]["id"])
    seq = created["logged"]["seq"]
    for suffix, media_type in (("pdf", PDF_TYPE), ("json", JSON_TYPE), ("xlsx", XLSX_TYPE)):
        answered = client.get(f"/api/reports/{report_id}/export", params={"format": suffix})
        assert answered.status_code == 200, answered.text
        assert answered.headers["content-type"] == media_type
        assert answered.headers["content-disposition"] == (
            f'attachment; filename="export-study-{seq}.{suffix}"'
        )
        if suffix == "pdf":
            assert answered.content.startswith(b"%PDF-")
        elif suffix == "json":
            assert json.loads(answered.content)["schema"] == 1
        else:
            assert answered.content.startswith(b"PK")


def test_the_view_route_is_no_route(client: TestClient) -> None:
    created = started(client, "View study")
    report_id = str(created["value"]["id"])
    answered = client.get(f"/api/reports/{report_id}/view")
    assert answered.status_code == 404, answered.text


def test_a_block_naming_another_id_and_a_format_that_is_none_are_refused(
    client: TestClient,
) -> None:
    created = started(client, "Refusals")
    report_id = str(created["value"]["id"])
    base = created["logged"]["seq"]
    other = client.post(
        f"/api/reports/{report_id}/blocks/sources",
        json={"actor": MALLORY, "base": base, "block": {**BLOCK, "id": "figures"}},
    )
    assert other.status_code == 400, other.text
    assert other.json()["error"] == "invalid"
    for params in ({}, {"format": "html"}):
        refused = client.get(f"/api/reports/{report_id}/export", params=params)
        assert refused.status_code == 400, refused.text
        assert refused.json()["error"] == "invalid"
    named = client.get(f"/api/reports/{report_id}/export", params={"format": "html"})
    assert "pdf, xlsx, json" in named.json()["message"]


def laid_out(client: TestClient, system: ProductSystem, title: str) -> tuple[str, int]:
    """A report holding the widget, one group and one block of it, and the seq it stands at."""
    created = started(client, title)
    report_id = str(created["value"]["id"])
    pinned = source_of(client, report_id, created["logged"]["seq"], system)
    group = client.post(
        f"/api/reports/{report_id}/groups",
        json={"actor": MALLORY, "base": pinned["logged"]["seq"], "group": GROUP, "position": 0},
    )
    assert group.status_code == 201, group.text
    placed = client.post(
        f"/api/reports/{report_id}/blocks",
        json={
            "actor": MALLORY,
            "base": group.json()["logged"]["seq"],
            "group_id": "findings",
            "block": BLOCK,
            "position": 0,
        },
    )
    assert placed.status_code == 201, placed.text
    return report_id, placed.json()["logged"]["seq"]


def test_a_group_posted_with_a_layout_is_refused(client: TestClient) -> None:
    created = started(client, "Laid out")
    report_id = str(created["value"]["id"])
    refused = client.post(
        f"/api/reports/{report_id}/groups",
        json={
            "actor": MALLORY,
            "base": created["logged"]["seq"],
            "group": {**GROUP, "layout": "grid"},
        },
    )
    assert refused.status_code == 400, refused.text
    assert refused.json()["error"] == "invalid"
    assert "layout" in refused.json()["message"]
    read = client.get(f"/api/reports/{report_id}").json()["value"]["document"]
    assert read["groups"] == []


def test_a_change_of_a_group_naming_a_layout_is_refused(
    client: TestClient, fixture_system_stored: ProductSystem
) -> None:
    report_id, base = laid_out(client, fixture_system_stored, "Relaid")
    refused = client.post(
        f"/api/reports/{report_id}/groups/findings",
        json={"actor": MALLORY, "base": base, "layout": "grid"},
    )
    assert refused.status_code == 400, refused.text
    assert refused.json()["error"] == "invalid"
    assert "layout" in refused.json()["message"]
    read = client.get(f"/api/reports/{report_id}").json()["value"]
    assert read["seq"] == base


def test_every_write_route_refuses_a_body_key_it_does_not_read(
    client: TestClient, fixture_system_stored: ProductSystem
) -> None:
    report_id, base = laid_out(client, fixture_system_stored, "Unknown keys")
    system = str(fixture_system_stored.id)
    current = client.get(f"/api/product-systems/{system}").json()["value"]["hash"]
    listed = [row["id"] for row in client.get("/api/reports").json()["value"]]
    bodies = [
        ("/api/reports", {"title": "Another study", "description": ""}),
        (f"/api/reports/{report_id}", {"base": base, "title": "Retitled"}),
        (f"/api/reports/{report_id}/delete", {"base": base, "for_good": False}),
        (f"/api/reports/{report_id}/restore", {"base": base, "seq": 1}),
        (
            f"/api/reports/{report_id}/sources",
            {
                "base": base,
                "source": {
                    "alias": "other",
                    "product_system_id": system,
                    "content_hash": current,
                },
            },
        ),
        (f"/api/reports/{report_id}/sources/widget", {"base": base, "quantity": 2.0}),
        (f"/api/reports/{report_id}/sources/widget/delete", {"base": base}),
        (f"/api/reports/{report_id}/rebase", {"base": base, "alias": "widget"}),
        (
            f"/api/reports/{report_id}/groups",
            {"base": base, "group": {"id": "second", "title": "Second"}, "position": 1},
        ),
        (
            f"/api/reports/{report_id}/groups/findings",
            {"base": base, "title": "Renamed", "position": 0},
        ),
        (f"/api/reports/{report_id}/groups/findings/delete", {"base": base}),
        (
            f"/api/reports/{report_id}/blocks",
            {"base": base, "group_id": "findings", "block": {**BLOCK, "id": "figures"}},
        ),
        (
            f"/api/reports/{report_id}/blocks/sources",
            {"base": base, "block": {**BLOCK, "title": "Sources"}},
        ),
        (
            f"/api/reports/{report_id}/blocks/sources/move",
            {"base": base, "group_id": "findings", "position": 0},
        ),
        (f"/api/reports/{report_id}/blocks/sources/delete", {"base": base}),
    ]
    assert len(bodies) == 15
    for path, body in bodies:
        refused = client.post(path, json={"actor": MALLORY, **body, "colour": "red"})
        assert refused.status_code == 400, (path, refused.text)
        assert refused.json()["error"] == "invalid", path
        assert "colour" in refused.json()["message"], path
    read = client.get(f"/api/reports/{report_id}").json()["value"]
    assert read["seq"] == base
    assert [row["id"] for row in client.get("/api/reports").json()["value"]] == listed


def test_a_route_restores_the_version_before_a_remove(client: TestClient) -> None:
    created = started(client, "Restored study")
    report_id = str(created["value"]["id"])
    group = client.post(
        f"/api/reports/{report_id}/groups",
        json={"actor": MALLORY, "base": created["logged"]["seq"], "group": GROUP, "position": 0},
    )
    assert group.status_code == 201, group.text
    placed = client.post(
        f"/api/reports/{report_id}/blocks",
        json={
            "actor": MALLORY,
            "base": group.json()["logged"]["seq"],
            "group_id": "findings",
            "block": BLOCK,
            "position": 0,
        },
    )
    assert placed.status_code == 201, placed.text
    version = placed.json()["logged"]["seq"]
    removed = written(
        client,
        f"/api/reports/{report_id}/blocks/sources/delete",
        {"actor": MALLORY, "base": version},
    )
    assert removed["value"]["groups"][0]["blocks"] == []
    restored = written(
        client,
        f"/api/reports/{report_id}/restore",
        {"actor": MALLORY, "base": removed["logged"]["seq"], "seq": version},
    )
    assert restored["logged"]["seq"] == removed["logged"]["seq"] + 1
    assert restored["logged"]["message"] == f"restored seq {version}"
    held = client.get(f"/api/reports/{report_id}").json()["value"]["document"]
    assert [block["id"] for block in held["groups"][0]["blocks"]] == ["sources"]
    stale = client.post(
        f"/api/reports/{report_id}/restore",
        json={"actor": MALLORY, "base": removed["logged"]["seq"], "seq": version},
    )
    assert stale.status_code == 409, stale.text
    assert stale.json()["error"] == "conflict"


def test_a_route_lists_a_deleted_report_restores_it_and_removes_it_for_good(
    client: TestClient,
) -> None:
    created = started(client, "Retired by the route")
    report_id = str(created["value"]["id"])
    assert created["logged"]["seq"] == 1
    deleted = written(client, f"/api/reports/{report_id}/delete", {"actor": MALLORY, "base": 1})
    assert deleted["seq"] == 2
    deleted_listing = client.get("/api/reports", params={"deleted": "true"})
    assert deleted_listing.status_code == 200, deleted_listing.text
    assert report_id in [row["id"] for row in deleted_listing.json()["value"]]
    assert report_id not in [row["id"] for row in client.get("/api/reports").json()["value"]]
    again = client.post(f"/api/reports/{report_id}/delete", json={"actor": MALLORY, "base": 2})
    assert again.status_code == 400, again.text
    restored = written(client, f"/api/reports/{report_id}/restore", {"actor": MALLORY, "base": 2})
    assert restored["logged"]["seq"] == 3
    assert report_id in [row["id"] for row in client.get("/api/reports").json()["value"]]
    written(client, f"/api/reports/{report_id}/delete", {"actor": MALLORY, "base": 3})
    for_good = written(
        client,
        f"/api/reports/{report_id}/delete",
        {"actor": MALLORY, "base": 4, "for_good": True},
    )
    assert for_good["id"] == report_id
    assert report_id not in [row["id"] for row in client.get("/api/reports").json()["value"]]
    assert report_id not in [
        row["id"] for row in client.get("/api/reports", params={"deleted": "true"}).json()["value"]
    ]


def test_a_route_refuses_a_flag_or_a_seq_it_cannot_read(client: TestClient) -> None:
    created = started(client, "Unreadable flags")
    report_id = str(created["value"]["id"])
    refused_flag = client.get("/api/reports", params={"deleted": "yes"})
    assert refused_flag.status_code == 400, refused_flag.text
    assert refused_flag.json()["error"] == "invalid"
    refused_seq = client.get(f"/api/reports/{report_id}", params={"seq": "two"})
    assert refused_seq.status_code == 400, refused_seq.text
    assert refused_seq.json()["error"] == "invalid"
    written(client, f"/api/reports/{report_id}/delete", {"actor": MALLORY, "base": 1})
    for flag in ("yes", 1):
        refused = client.post(
            f"/api/reports/{report_id}/delete",
            json={"actor": MALLORY, "base": 2, "for_good": flag},
        )
        assert refused.status_code == 400, refused.text
        assert refused.json()["error"] == "invalid"
    still = [
        row["id"] for row in client.get("/api/reports", params={"deleted": "true"}).json()["value"]
    ]
    assert report_id in still
