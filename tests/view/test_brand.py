"""The brand routes: the organisation's name and colours, and the logo it draws."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastmcp import FastMCP
from starlette.testclient import TestClient

from ecosemantic.mcp.context import ServerContext
from ecosemantic.model.entities import Person
from ecosemantic.ports.brand import LOGO_BYTES
from ecosemantic.ports.images import PNG_HEAD
from ecosemantic.view.app import build_view
from tests.callers import PERSON, Host

NOWHERE = Path("/nonexistent-static")
ANA = Person(id="ana", name="Ana")
NAME = "Kimel Tech SpA"
PRIMARY = "#112233"
ACCENT = "#445566"
PNG = PNG_HEAD + b"\x00" * 64
TEXT = b"not an image at all"
TOO_LONG = PNG_HEAD + b"\x00" * (LOGO_BYTES + 1 - len(PNG_HEAD))
ROUTES = (
    ("GET", "/api/brand"),
    ("POST", "/api/brand"),
    ("POST", "/api/brand/logo"),
    ("POST", "/api/brand/logo/delete"),
    ("GET", "/api/brand/logo"),
)


@pytest.fixture
def page(ports_only: ServerContext, ports_only_server: FastMCP) -> Iterator[TestClient]:
    with TestClient(build_view(ports_only, ports_only_server, static=NOWHERE)) as client:
        yield client


def identity(page: TestClient) -> None:
    """An identity the route answers 200, as it answered it."""
    answered = page.post("/api/brand", json={"name": NAME, "primary": PRIMARY, "accent": ACCENT})
    assert answered.status_code == 200, answered.text


def uploaded(page: TestClient) -> dict:
    """A PNG uploaded as the logo, as the route answered it."""
    answered = page.post("/api/brand/logo", files={"file": ("logo.png", PNG, "image/png")})
    assert answered.status_code == 200, answered.text
    return answered.json()


def test_an_identity_is_posted_and_read_back(page: TestClient) -> None:
    identity(page)
    answered = page.get("/api/brand")
    assert answered.status_code == 200, answered.text
    assert answered.json()["name"] == NAME
    assert answered.json()["primary"] == PRIMARY
    assert answered.json()["accent"] == ACCENT


def test_a_colour_that_is_no_colour_is_refused(page: TestClient) -> None:
    answered = page.post("/api/brand", json={"name": NAME, "primary": "red", "accent": ACCENT})
    assert answered.status_code == 400, answered.text
    assert answered.json()["error"] == "invalid"
    assert page.get("/api/brand").json()["primary"] == "#3a5680"


def test_a_key_the_write_does_not_read_is_refused(page: TestClient) -> None:
    stated = {"name": NAME, "primary": PRIMARY, "accent": ACCENT, "logo": "x"}
    answered = page.post("/api/brand", json=stated)
    assert answered.status_code == 400, answered.text
    assert "logo" in answered.json()["message"]


def test_an_identity_that_leaves_a_field_out_is_refused(page: TestClient) -> None:
    answered = page.post("/api/brand", json={"name": NAME})
    assert answered.status_code == 400, answered.text
    assert "accent, primary" in answered.json()["message"]
    assert page.get("/api/brand").json()["name"] == ""


def test_a_png_is_uploaded_and_served_as_a_png(page: TestClient) -> None:
    held = uploaded(page)
    assert held["logo"]["kind"] == "png"
    answered = page.get("/api/brand/logo")
    assert answered.status_code == 200, answered.text
    assert answered.headers["content-type"] == "image/png"
    assert answered.content == PNG


def test_a_file_that_is_no_image_is_refused_and_the_logo_kept(page: TestClient) -> None:
    uploaded(page)
    answered = page.post("/api/brand/logo", files={"file": ("logo.png", TEXT, "image/png")})
    assert answered.status_code == 400, answered.text
    assert repr(TEXT[:8]) in answered.json()["message"]
    assert page.get("/api/brand/logo").content == PNG


def test_a_logo_past_the_bytes_a_logo_holds_is_refused(page: TestClient) -> None:
    uploaded(page)
    answered = page.post("/api/brand/logo", files={"file": ("logo.png", TOO_LONG, "image/png")})
    assert answered.status_code == 400, answered.text
    assert str(len(TOO_LONG)) in answered.json()["message"]
    assert str(LOGO_BYTES) in answered.json()["message"]
    assert page.get("/api/brand/logo").content == PNG


def test_the_delete_route_clears_the_logo_and_the_image_is_a_miss(page: TestClient) -> None:
    uploaded(page)
    answered = page.post("/api/brand/logo/delete")
    assert answered.status_code == 200, answered.text
    assert answered.json()["logo"] is None
    missed = page.get("/api/brand/logo")
    assert missed.status_code == 404, missed.text
    assert missed.json()["error"] == "not_found"


def test_every_brand_route_refuses_a_caller_the_host_does_not_know(
    ports_only: ServerContext, ports_only_server: FastMCP
) -> None:
    host = Host({"ana": (ports_only, ANA)})
    with TestClient(build_view(host, ports_only_server, static=NOWHERE)) as page:
        for method, path in ROUTES:
            answered = page.request(method, path, headers={PERSON: "mallory"})
            assert answered.status_code == 401, (method, path)
            assert answered.json()["error"] == "unauthorised", (method, path)
