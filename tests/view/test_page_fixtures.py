from __future__ import annotations

import json
from collections.abc import AsyncIterator

import pytest

from ecosemantic.conformance.background import install_fixtures
from ecosemantic.local import build_context
from scripts.record_page_fixtures import FIXTURES, record_fixtures


def shape(value: object) -> object:
    if isinstance(value, dict):
        return {key: shape(item) for key, item in sorted(value.items())}
    if isinstance(value, list):
        return sorted({json.dumps(shape(item), sort_keys=True) for item in value})
    return None


@pytest.fixture(scope="module")
async def recorded_page_fixtures(
    tmp_path_factory: pytest.TempPathFactory,
) -> AsyncIterator[dict[str, object]]:
    folder = tmp_path_factory.mktemp("page_fixtures")
    data, systems, sources = folder / "data", folder / "systems", folder / "sources"
    data.mkdir()
    systems.mkdir()
    sources.mkdir()
    install_fixtures(data, sources)
    fresh = build_context(data, systems)
    try:
        yield await record_fixtures(fresh)
    finally:
        fresh.close()


async def test_every_committed_fixture_has_the_shape_of_a_fresh_recording(
    recorded_page_fixtures: dict[str, object],
) -> None:
    recorded = recorded_page_fixtures
    committed = {
        path.stem: json.loads(path.read_text(encoding="utf-8")) for path in FIXTURES.glob("*.json")
    }
    assert sorted(committed) == sorted(recorded)
    for name, payload in recorded.items():
        assert shape(committed[name]) == shape(payload), name


async def test_the_panel_fixtures_hold_the_answers_their_panels_draw(
    recorded_page_fixtures: dict[str, object],
) -> None:
    recorded = json.loads(json.dumps(recorded_page_fixtures))
    impact = recorded["panel_impact"]
    contribution = recorded["panel_contribution"]
    contribution_stage = recorded["panel_contribution_stage"]
    contribution_path = recorded["panel_contribution_path"]
    contribution_avoided = recorded["panel_contribution_avoided"]
    comparison = recorded["panel_comparison"]
    inventory = recorded["panel_inventory"]
    inventory_more = recorded["panel_inventory_more"]
    report = recorded["panel_report"]
    assert set(report) == {"_meta"}
    for one in (
        impact,
        contribution,
        contribution_stage,
        contribution_path,
        contribution_avoided,
        comparison,
        inventory,
        inventory_more,
    ):
        assert set(one) == {"structuredContent", "_meta"}
        assert set(one["_meta"]) == {"ecosemantic/panel"}
        assert one["_meta"]["ecosemantic/panel"]["body"] is not None
    assert impact["structuredContent"]["value"]["variants"][0]["name"] == "heavy"
    assert impact["structuredContent"]["value"]["uncertainty"] is not None
    assert contribution["structuredContent"]["value"]["by"] == "process"
    assert contribution_stage["structuredContent"]["value"]["by"] == "stage"
    assert contribution_path["structuredContent"]["value"]["by"] == "path"
    assert contribution_avoided["structuredContent"]["value"]["avoided_products"]
    assert (
        contribution_avoided["_meta"]["ecosemantic/panel"]["body"]["words"]["total"]
        == "Without avoided products"
    )
    assert [one["variant"] for one in comparison["structuredContent"]["value"]["sources"]] == [
        None,
        "heavy",
    ]
    assert len(inventory["structuredContent"]["items"]) == 2
    assert inventory["structuredContent"]["has_more"] is False
    assert len(inventory_more["structuredContent"]["items"]) == 1
    assert inventory_more["structuredContent"]["has_more"] is True
    again = inventory_more["_meta"]["ecosemantic/panel"]["again"]
    assert again["name"] == "calculate_inventory"
    assert again["arguments"]["limit"] == 1
    assert again["arguments"]["cursor"] == inventory_more["structuredContent"]["next_cursor"]
    assert "product_system_id" in again["arguments"]
    assert report["_meta"]["ecosemantic/panel"]["result"] is None


def test_the_recorded_report_names_the_links_to_its_history_and_its_pdf() -> None:
    held = json.loads((FIXTURES / "report.json").read_text(encoding="utf-8"))
    assert (held["history_url"], held["pdf_url"]) == (None, None)


def test_the_recorded_narrative_answers_runs_that_rejoin_into_its_rendered_text() -> None:
    held = json.loads((FIXTURES / "report.json").read_text(encoding="utf-8"))
    [prose] = [
        block
        for block in held["value"]["blocks"].values()
        if block["form"] == "prose" and block["runs"] is not None
    ]
    assert [run["kind"] for run in prose["runs"]] == ["text", "figure", "text"]
    assert "".join(run["text"] for run in prose["runs"]) == prose["check"]["rendered"]
    assert prose["check"]["rendered"] == "Electricity and steel make 97.6\u202f% of the footprint."
    figures = [run for run in prose["runs"] if run["kind"] == "figure"]
    assert [figure["derivation"] for figure in figures] == [
        "sum of share of electricity production [GLO] 77.0\u202f% and share of steel production "
        "[GLO] 20.6\u202f%",
    ]
    assert [cite["key"] for figure in figures for cite in figure["cites"]] == [
        "share:processes:4a018168_2ca8_56de_a7f7_c7ce8f6a5040_81c36885_6d13_58e3_ba9a_869123a0f84c",
        "share:processes:4f4cd935_e76c_526e_ab03_7655288e357a_492f207c_0a66_5f26_acf9_c12ac5accb4c",
    ]
