"""The report template routes and the template and preview routes of a report."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastmcp import FastMCP
from starlette.testclient import TestClient

from ecosemantic.mcp.context import ServerContext
from ecosemantic.model.entities import Person
from ecosemantic.view.app import build_view
from tests.callers import PERSON, Host

NOWHERE = Path("/nonexistent-static")
PDF_TYPE = "application/pdf"
MALLORY = "Mallory"
ANA = Person(id="ana", name="Ana")
LOOKS = ["briefing", "declaration", "editorial", "plain", "sheet", "technical"]


@pytest.fixture(scope="module")
def page(context: ServerContext, full_server: FastMCP) -> Iterator[TestClient]:
    with TestClient(build_view(context, full_server, static=NOWHERE)) as client:
        yield client


def made_template(page: TestClient, name: str, **fields: object) -> dict:
    answered = page.post("/api/report-templates", json={"actor": MALLORY, "name": name, **fields})
    assert answered.status_code == 201, answered.text
    return answered.json()


def test_the_report_looks_route_answers_the_looks_held(page: TestClient) -> None:
    answered = page.get("/api/report-looks")
    assert answered.status_code == 200, answered.text
    assert answered.json() == {"looks": LOOKS}


def test_the_report_looks_route_refuses_a_caller_the_host_does_not_know(
    context: ServerContext, full_server: FastMCP
) -> None:
    host = Host({"ana": (context, ANA)})
    with TestClient(build_view(host, full_server, static=NOWHERE)) as client:
        answered = client.get("/api/report-looks", headers={PERSON: "mallory"})
        assert answered.status_code == 401, answered.text
        assert answered.json()["error"] == "unauthorised"


def test_template_routes_create_list_read_change_and_refuse(page: TestClient) -> None:
    created = made_template(
        page,
        "Firm route",
        description="one",
        language="es",
        look="technical",
        settings={"paper": "letter"},
        outline={"methods": [], "groups": []},
    )
    template_id = str(created["value"]["id"])
    assert (created["value"]["name"], created["value"]["description"]) == (
        "Firm route",
        "one",
    )
    assert (created["value"]["language"], created["value"]["look"]) == ("es", "technical")
    assert created["logged"]["seq"] == 1
    assert created["logged"]["message"] == "created the template"
    assert (created["logged"]["actor"]["kind"], created["logged"]["actor"]["name"]) == (
        "person",
        MALLORY,
    )
    listed = page.get("/api/report-templates")
    assert listed.status_code == 200, listed.text
    found = next(row for row in listed.json()["value"] if row["id"] == template_id)
    assert (found["name"], found["revision"]) == ("Firm route", 1)
    read = page.get(f"/api/report-templates/{template_id}")
    assert read.status_code == 200, read.text
    assert read.json()["value"]["document"] == created["value"]
    assert len(read.json()["value"]["log"]) == 1
    earlier = page.get(f"/api/report-templates/{template_id}?revision=1")
    assert earlier.status_code == 200, earlier.text
    assert earlier.json()["value"]["document"] == created["value"]
    changed = page.post(
        f"/api/report-templates/{template_id}",
        json={"actor": MALLORY, "base": 1, "name": "Renamed"},
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["value"]["name"] == "Renamed"
    assert changed.json()["logged"]["message"] == "changed the template"
    assert changed.json()["logged"]["actor"]["name"] == MALLORY
    retired = page.post(
        f"/api/report-templates/{template_id}",
        json={"actor": MALLORY, "base": 2, "retired": True},
    )
    assert retired.status_code == 200, retired.text
    live = page.get("/api/report-templates")
    assert template_id not in [row["id"] for row in live.json()["value"]]
    gone = page.get("/api/report-templates?retired=true")
    assert template_id in [row["id"] for row in gone.json()["value"]]
    unknown = page.post(
        "/api/report-templates",
        json={"actor": MALLORY, "name": "Bad", "colour": "red"},
    )
    assert unknown.status_code == 400, unknown.text
    assert unknown.json()["message"] == ("the body names what the write does not read: colour")
    based = page.post(
        "/api/report-templates",
        json={"actor": MALLORY, "name": "Based", "base": 1},
    )
    assert based.status_code == 400, based.text
    assert based.json()["message"] == ("the body names what the write does not read: base")
    stale = page.post(
        f"/api/report-templates/{template_id}",
        json={"actor": MALLORY, "base": 1, "description": "stale"},
    )
    assert stale.status_code == 409, stale.text
    assert stale.json()["message"] == (
        f"report template {template_id} changed since it was read; read it again"
    )


def test_report_routes_take_a_template_fill_its_sections_and_preview_in_pdf(
    page: TestClient,
) -> None:
    spanish = made_template(page, "Informe", language="es", outline={"methods": [], "groups": []})
    started = page.post(
        "/api/reports",
        json={"actor": MALLORY, "title": "Estudio", "template": spanish["value"]["id"]},
    )
    assert started.status_code == 201, started.text
    assert started.json()["value"]["language"] == "es"
    assert started.json()["value"]["template"]["id"] == spanish["value"]["id"]
    assert started.json()["logged"]["message"] == "created the report from the template Informe"
    sections = made_template(
        page,
        "Sections",
        outline={
            "methods": [],
            "groups": [
                {
                    "id": "findings",
                    "title": "Findings",
                    "description": "",
                    "place": "section",
                    "entries": [{"kind": "source_table", "id": "sources"}],
                }
            ],
        },
    )
    report = page.post(
        "/api/reports",
        json={"actor": MALLORY, "title": "Sections study", "template": sections["value"]["id"]},
    )
    assert report.status_code == 201, report.text
    report_id = str(report.json()["value"]["id"])
    filled = page.post(
        f"/api/reports/{report_id}/template-sections",
        json={"actor": MALLORY, "base": report.json()["logged"]["seq"], "method_ids": []},
    )
    assert filled.status_code == 200, filled.text
    assert [entry["block_id"] for entry in filled.json()["value"]["placed"]] == ["sources"]
    assert filled.json()["value"]["logged"]["message"] == (
        "added 1 block from the template Sections"
    )
    assert filled.json()["value"]["logged"]["actor"]["name"] == MALLORY
    other = page.post("/api/reports", json={"actor": MALLORY, "title": "Later taker"})
    assert other.status_code == 201, other.text
    other_id = str(other.json()["value"]["id"])
    taken = page.post(
        f"/api/reports/{other_id}",
        json={"actor": MALLORY, "template": sections["value"]["id"]},
    )
    assert taken.status_code == 200, taken.text
    assert taken.json()["value"]["template"]["id"] == sections["value"]["id"]
    before = page.get(f"/api/reports/{other_id}").json()["value"]["log"]
    preview = page.post(
        f"/api/reports/{other_id}/preview",
        json={"look": "editorial", "settings": {"text_size": "large"}},
    )
    assert preview.status_code == 200, preview.text
    assert preview.headers["content-type"].startswith(PDF_TYPE)
    assert preview.content.startswith(b"%PDF-")
    after = page.get(f"/api/reports/{other_id}").json()["value"]["log"]
    assert after == before


def test_each_field_a_template_route_takes_is_written(page: TestClient) -> None:
    first = {
        "name": "Field template",
        "description": "first description",
        "language": "es",
        "look": "technical",
        "settings": {
            "text_size": "small",
            "margins": "wide",
            "spacing": "narrow",
            "paper": "letter",
            "primary": None,
            "accent": None,
            "contents": True,
            "section_page": False,
            "appendix": None,
        },
        "outline": {
            "methods": ["gwp: Climate change"],
            "groups": [
                {
                    "id": "findings",
                    "title": "Findings",
                    "description": "",
                    "place": "section",
                    "entries": [
                        {"kind": "source_table", "id": "sources", "title": "", "width": "full"}
                    ],
                }
            ],
        },
    }
    created = page.post("/api/report-templates", json={"actor": MALLORY, **first})
    assert created.status_code == 201, created.text
    template_id = str(created.json()["value"]["id"])
    read = page.get(f"/api/report-templates/{template_id}").json()["value"]["document"]
    for field, value in first.items():
        assert read[field] == value, field
    second = {
        "name": "Changed field template",
        "description": "second description",
        "language": "en",
        "look": "editorial",
        "settings": {
            "text_size": "large",
            "margins": "narrow",
            "spacing": "wide",
            "paper": "a4",
            "primary": None,
            "accent": None,
            "contents": False,
            "section_page": True,
            "appendix": None,
        },
        "outline": {
            "methods": ["gwp: Climate change"],
            "groups": [
                {
                    "id": "findings",
                    "title": "Results",
                    "description": "",
                    "place": "section",
                    "entries": [
                        {"kind": "source_table", "id": "sources", "title": "", "width": "full"}
                    ],
                }
            ],
        },
    }
    changed = page.post(
        f"/api/report-templates/{template_id}",
        json={"actor": MALLORY, "base": 1, **second},
    )
    assert changed.status_code == 200, changed.text
    reading = page.get(f"/api/report-templates/{template_id}").json()["value"]
    for field, value in second.items():
        assert reading["document"][field] == value, field
    assert reading["retired"] is False
    retired = page.post(
        f"/api/report-templates/{template_id}",
        json={"actor": MALLORY, "base": changed.json()["logged"]["seq"], "retired": True},
    )
    assert retired.status_code == 200, retired.text
    assert page.get(f"/api/report-templates/{template_id}").json()["value"]["retired"] is True
