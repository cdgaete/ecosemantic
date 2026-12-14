from __future__ import annotations

import json
from pathlib import Path

from ecosemantic.local import build_context
from ecosemantic.mcp.context import ServerContext
from scripts.record_page_fixtures import FIXTURES, record_fixtures


def shape(value: object) -> object:
    if isinstance(value, dict):
        return {key: shape(item) for key, item in sorted(value.items())}
    if isinstance(value, list):
        return sorted({json.dumps(shape(item), sort_keys=True) for item in value})
    return None


async def test_every_committed_fixture_has_the_shape_of_a_fresh_recording(
    bundle_dir: Path, context: ServerContext, tmp_path: Path
) -> None:
    fresh = build_context(bundle_dir, tmp_path)
    recorded = await record_fixtures(fresh)
    fresh.close()
    committed = {
        path.stem: json.loads(path.read_text(encoding="utf-8")) for path in FIXTURES.glob("*.json")
    }
    assert sorted(committed) == sorted(recorded)
    for name, payload in recorded.items():
        assert shape(committed[name]) == shape(payload), name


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
    assert prose["check"]["rendered"] == "Electricity and steel make 97.6% of the footprint."
    figures = [run for run in prose["runs"] if run["kind"] == "figure"]
    assert [figure["derivation"] for figure in figures] == [
        "sum of share of electricity production [GLO] 77.0% and share of steel production [GLO] "
        "20.6%",
    ]
    assert [cite["key"] for figure in figures for cite in figure["cites"]] == [
        "share:processes:4a018168_2ca8_56de_a7f7_c7ce8f6a5040_81c36885_6d13_58e3_ba9a_869123a0f84c",
        "share:processes:4f4cd935_e76c_526e_ab03_7655288e357a_492f207c_0a66_5f26_acf9_c12ac5accb4c",
    ]
