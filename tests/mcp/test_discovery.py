from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import pytest
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError

from ecosemantic.backends.native.install import install
from ecosemantic.conformance.background import fixture_bundle
from ecosemantic.conformance.data import CODES, FIXTURE_DB, FLOW_IDS, GWP
from ecosemantic.errors import NotFound
from ecosemantic.local import build_context
from ecosemantic.mcp import discovery
from ecosemantic.mcp.context import ServerContext
from ecosemantic.mcp.discovery import NO_DATABASE, list_factors
from ecosemantic.mcp.envelopes import families_hint
from ecosemantic.model.entities import method_id
from ecosemantic.package.background import read_background
from ecosemantic.package.manifest import Caveat
from ecosemantic.ports.types import WeightingFactor, WeightingSet
from tests.memory_background import MemoryInventory
from tests.openlca_fixture import METHOD, attach_manifest, build_package
from tests.registered import registered


@pytest.fixture(scope="module")
def server(context: ServerContext) -> FastMCP:
    return registered(context, discovery)


async def test_the_roster_is_the_eight_in_order(server: FastMCP) -> None:
    async with Client(server) as client:
        assert [t.name for t in await client.list_tools()] == [
            "list_databases",
            "search_processes",
            "search_elementary_flows",
            "search_methods",
            "list_factors",
            "get_background_process",
            "get_elementary_flow",
            "list_vocabulary",
        ]


async def test_list_databases(server: FastMCP) -> None:
    async with Client(server) as client:
        out = (await client.call_tool("list_databases", {})).structured_content
        assert FIXTURE_DB in [d["name"] for d in out["value"]]
        assert out["hint"] is None


async def test_list_databases_answers_the_revision_an_install_was_made_at(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    systems = tmp_path / "systems"
    systems.mkdir()
    sources = tmp_path / "sources"
    sources.mkdir()
    bundle = fixture_bundle(sources)
    install(
        data,
        read_background(bundle, FIXTURE_DB, foreground=frozenset()),
        bundle,
        version="1",
        system_model="unit process",
        revision=2,
    )
    context = build_context(data, systems)
    try:
        built = registered(context, discovery)
        async with Client(built) as client:
            out = (await client.call_tool("list_databases", {})).structured_content
    finally:
        context.close()
    assert [(d["name"], d["revision"]) for d in out["value"]] == [(FIXTURE_DB, 2)]


def _water_directed(tmp_path: Path, caveats: list[Caveat] | None = None) -> ServerContext:
    """The openLCA fixture installed with water's direction opposite its flow's side."""
    data = tmp_path / "data"
    data.mkdir()
    systems = tmp_path / "systems"
    systems.mkdir()
    bundle = build_package(tmp_path / "fixture.zip", directions={"water": "OUTPUT"})
    if caveats is not None:
        attach_manifest(bundle, caveats)
    imported = read_background(bundle, FIXTURE_DB, foreground=frozenset())
    install(
        data,
        dataclasses.replace(imported, unlinked=[]),
        bundle,
        version="1",
        system_model="unit process",
        dropped=imported.unlinked,
    )
    return build_context(data, systems)


async def test_a_search_hit_carries_its_category_direction_and_caveat(tmp_path: Path) -> None:
    context = _water_directed(
        tmp_path, [Caveat(method=METHOD, category="water use", text="Read with care.")]
    )
    try:
        hit = (await discovery.search_methods(context, FIXTURE_DB, "water")).items[0]
    finally:
        context.close()
    assert hit.direction == "output" and hit.caveat == "Read with care."


async def test_list_factors_answers_the_applied_factor_and_the_publishers(
    tmp_path: Path,
) -> None:
    context = _water_directed(tmp_path)
    try:
        method = (await discovery.search_methods(context, FIXTURE_DB, "water")).items[0]
        listing = await list_factors(context, FIXTURE_DB, method.id)
    finally:
        context.close()
    row = next(f for f in listing.items if f.name == "Water, river")
    assert (row.factor, row.published) == (-1.0, 1.0)
    assert listing.direction == "output" and listing.caveat is None


async def test_list_factors_states_the_categorys_caveat(tmp_path: Path) -> None:
    context = _water_directed(
        tmp_path, [Caveat(method=METHOD, category="water use", text="Read with care.")]
    )
    try:
        method = (await discovery.search_methods(context, FIXTURE_DB, "water")).items[0]
        listing = await list_factors(context, FIXTURE_DB, method.id)
    finally:
        context.close()
    assert listing.direction == "output" and listing.caveat == "Read with care."


async def test_list_factors_on_a_method_the_database_lacks_names_it(
    context: ServerContext,
) -> None:
    with pytest.raises(NotFound, match="no-such-method"):
        await list_factors(context, FIXTURE_DB, "no-such-method")


async def test_list_databases_on_an_empty_engine_points_to_the_sources(
    tmp_path: Path,
) -> None:
    data = tmp_path / "data"
    data.mkdir()
    systems = tmp_path / "systems"
    systems.mkdir()
    empty = build_context(data, systems)
    try:
        built = registered(empty, discovery)
        async with Client(built) as client:
            out = (await client.call_tool("list_databases", {})).structured_content
    finally:
        empty.close()
    assert out["value"] == []
    assert out["hint"] == NO_DATABASE


async def test_search_processes_pages_and_hints(server: FastMCP) -> None:
    async with Client(server) as client:
        first = (
            await client.call_tool(
                "search_processes", {"database": FIXTURE_DB, "query": "production", "limit": 4}
            )
        ).structured_content
        assert len(first["items"]) == 4 and first["has_more"] is True
        assert "cursor" in first["hint"]
        empty = (
            await client.call_tool(
                "search_processes",
                {"database": FIXTURE_DB, "query": "production", "location": "CH"},
            )
        ).structured_content
        assert empty["items"] == [] and "location" in empty["hint"]


async def test_get_background_process_and_flow(server: FastMCP) -> None:
    async with Client(server) as client:
        steel = (
            await client.call_tool(
                "get_background_process",
                {"database": FIXTURE_DB, "process_id": CODES["steel"], "exchanges": True},
            )
        ).structured_content["value"]
        assert steel["name"] == "steel production"
        assert steel["treats_waste"] is False
        assert {e["type"] for e in steel["exchanges"]} == {"production", "product", "elementary"}
        flow = (
            await client.call_tool(
                "get_elementary_flow",
                {"database": FIXTURE_DB, "flow_id": FLOW_IDS["water_in"]},
            )
        ).structured_content["value"]
        assert flow["compartment"] == "natural resource"


async def test_a_search_hit_and_a_dataset_say_whether_it_treats_waste(server: FastMCP) -> None:
    async with Client(server) as client:
        treatment = (
            await client.call_tool(
                "search_processes",
                {"database": FIXTURE_DB, "query": "scrap metal"},
            )
        ).structured_content
        board = (
            await client.call_tool(
                "search_processes",
                {"database": FIXTURE_DB, "query": "fibreboard"},
            )
        ).structured_content
        landfill = (
            await client.call_tool(
                "get_background_process",
                {"database": FIXTURE_DB, "process_id": CODES["landfill"], "exchanges": True},
            )
        ).structured_content["value"]
    assert [(h["ref"]["id"], h["treats_waste"]) for h in treatment["items"]] == [
        (CODES["landfill"], True)
    ]
    assert [(h["ref"]["id"], h["treats_waste"]) for h in board["items"]] == [
        (CODES["board"], False)
    ]
    assert landfill["treats_waste"] is True
    reference = landfill["exchanges"][0]
    assert (reference["type"], reference["side"], reference["amount"]) == (
        "production",
        "input",
        1.0,
    )


async def test_get_background_process_names_each_supplier_s_location(server: FastMCP) -> None:
    async with Client(server) as client:
        steel = (
            await client.call_tool(
                "get_background_process",
                {"database": FIXTURE_DB, "process_id": CODES["steel"], "exchanges": True},
            )
        ).structured_content["value"]
    assert [(e["type"], e["supplier"], e["supplier_location"]) for e in steel["exchanges"]] == [
        ("production", None, None),
        ("product", "electricity production", "GLO"),
        ("elementary", None, None),
        ("elementary", None, None),
    ]


async def test_list_vocabulary_answers_the_four_original_kinds(server: FastMCP) -> None:
    async with Client(server) as client:

        async def kind(k: str) -> list[dict[str, object]]:
            out = await client.call_tool("list_vocabulary", {"database": FIXTURE_DB, "kind": k})
            return out.structured_content["value"]

        assert [t["value"] for t in await kind("units")] == [
            "kilogram",
            "kilowatt hour",
            "ton kilometer",
        ]
        assert [(t["value"], t["detail"]) for t in await kind("locations")] == [("GLO", "Global")]
        air = next(t for t in await kind("compartments") if t["value"] == "air")
        assert air["detail"] == "3 flows"
        # a bundle's category name "climate change > GWP100" holds the indicator after " > "
        categories = [t["value"] for t in await kind("impact_categories")]
        assert "gwp > climate change" in categories


async def test_list_vocabulary_compartments_answers_the_same_terms(server: FastMCP) -> None:
    recorded = json.loads(
        (
            Path(__file__).resolve().parents[2] / "page/tests/fixtures/vocabulary_compartments.json"
        ).read_text(encoding="utf-8")
    )
    async with Client(server) as client:
        out = (
            await client.call_tool(
                "list_vocabulary", {"database": FIXTURE_DB, "kind": "compartments"}
            )
        ).structured_content
    assert out["value"] == recorded["value"]


async def test_a_typed_error_arrives_as_the_envelope(server: FastMCP) -> None:
    async with Client(server) as client:
        with pytest.raises(ToolError) as caught:
            await client.call_tool("list_vocabulary", {"database": "nothing", "kind": "units"})
        payload = json.loads(str(caught.value))
        assert payload["error"] == "not_found" and "nothing" in payload["message"]


async def test_a_search_on_a_database_the_store_does_not_serve_is_not_found(
    server: FastMCP,
) -> None:
    async with Client(server) as client:
        with pytest.raises(ToolError) as caught:
            await client.call_tool("search_processes", {"database": "nowhere", "query": "widget"})
        payload = json.loads(str(caught.value))
        assert payload["error"] == "not_found" and "'nowhere'" in payload["message"]


async def test_the_elementary_flows_database_is_addressable(server: FastMCP) -> None:
    async with Client(server) as client:
        hits = (
            await client.call_tool(
                "search_elementary_flows", {"database": "fixture-biosphere", "query": "carbon"}
            )
        ).structured_content["items"]
        assert [h["name"] for h in hits] == ["Carbon dioxide, fossil"]
        flow = (
            await client.call_tool(
                "get_elementary_flow",
                {"database": "fixture-biosphere", "flow_id": FLOW_IDS["co2"]},
            )
        ).structured_content["value"]
        assert flow["ref"]["database"] == "fixture-biosphere"


async def test_list_vocabulary_names_the_impact_methods(server: FastMCP) -> None:
    async with Client(server) as client:
        out = await client.call_tool(
            "list_vocabulary", {"database": FIXTURE_DB, "kind": "impact_methods"}
        )
        assert [(t["value"], t["detail"]) for t in out.structured_content["value"]] == [
            ("gwp", "1 method"),
            ("water", "1 method"),
        ]


async def test_an_empty_method_search_names_the_families_to_search(server: FastMCP) -> None:
    async with Client(server) as client:
        out = (
            await client.call_tool("search_methods", {"database": FIXTURE_DB, "query": "nothing"})
        ).structured_content
        assert out["items"] == []
        assert out["hint"] == (
            f"no method matches 'nothing'; the impact method families of {FIXTURE_DB!r} are "
            "gwp; water: search one of these names"
        )


def test_an_empty_method_search_says_when_a_database_holds_no_method() -> None:
    assert families_hint("bare", []) == "'bare' holds no impact method"


async def test_search_elementary_flows_filters_by_the_port_vocabulary(server: FastMCP) -> None:
    async with Client(server) as client:
        hits = (
            await client.call_tool(
                "search_elementary_flows",
                {"database": FIXTURE_DB, "query": "water", "flow_type": "natural resource"},
            )
        ).structured_content["items"]
        assert [h["name"] for h in hits] == ["Water, river"]
        with pytest.raises(ToolError):
            await client.call_tool(
                "search_elementary_flows",
                {"database": FIXTURE_DB, "query": "water", "flow_type": "resource"},
            )


async def test_a_filtered_search_whose_words_match_blames_the_filter(server: FastMCP) -> None:
    async with Client(server) as client:
        out = (
            await client.call_tool(
                "search_processes",
                {"database": FIXTURE_DB, "query": "steel", "unit": "kilowatt hour"},
            )
        ).structured_content
        assert out["items"] == []
        assert "unit" in out["hint"] and "the words alone match" in out["hint"]


async def test_a_filtered_search_whose_one_word_matches_nothing_is_told_to_try_another_word(
    server: FastMCP,
) -> None:
    async with Client(server) as client:
        out = (
            await client.call_tool(
                "search_processes",
                {"database": FIXTURE_DB, "query": "unobtainium", "unit": "kilogram"},
            )
        ).structured_content
        assert out["items"] == []
        assert "unit" not in out["hint"]
        assert out["hint"] is not None and "no entry holds 'unobtainium'" in out["hint"]


async def test_a_filter_value_the_vocabulary_lacks_is_named_with_the_vocabulary_that_lists_it(
    server: FastMCP,
) -> None:
    async with Client(server) as client:
        processes = (
            await client.call_tool(
                "search_processes",
                {"database": FIXTURE_DB, "query": "steel", "unit": "kg", "location": "Chile"},
            )
        ).structured_content
        flows = (
            await client.call_tool(
                "search_elementary_flows",
                {
                    "database": FIXTURE_DB,
                    "query": "water",
                    "compartment": "Emission to air",
                    "sub_compartment": "nowhere",
                },
            )
        ).structured_content
    lists = "list_vocabulary with kind"
    assert processes["items"] == [] and flows["items"] == []
    assert processes["hint"] == (
        f"location 'Chile' is not one 'fixture' names: {lists} 'locations' lists them; "
        f"unit 'kg' is not one 'fixture' names: {lists} 'units' lists them"
    )
    assert flows["hint"] == (
        f"compartment 'Emission to air' is not one 'fixture' names: {lists} 'compartments' "
        f"lists them; sub_compartment 'nowhere' is not one 'fixture' names: {lists} "
        "'compartments' lists them"
    )


async def test_an_unfiltered_search_that_matches_nothing_says_to_try_another_word(
    server: FastMCP,
) -> None:
    async with Client(server) as client:
        out = (
            await client.call_tool(
                "search_processes", {"database": FIXTURE_DB, "query": "unobtainium"}
            )
        ).structured_content
        assert out["items"] == []
        assert out["hint"] == (
            "no entry holds 'unobtainium'; try another word, or the start of one followed by *"
        )


async def test_a_search_for_two_words_that_matches_nothing_says_to_name_fewer_words(
    server: FastMCP,
) -> None:
    async with Client(server) as client:
        out = (
            await client.call_tool(
                "search_processes", {"database": FIXTURE_DB, "query": "unobtainium supply"}
            )
        ).structured_content
        assert out["items"] == []
        assert out["hint"] == "no entry holds every word of the query; name fewer words"


async def test_a_flow_search_whose_words_match_blames_the_flow_type(server: FastMCP) -> None:
    async with Client(server) as client:
        out = (
            await client.call_tool(
                "search_elementary_flows",
                {"database": FIXTURE_DB, "query": "water", "flow_type": "emission"},
            )
        ).structured_content
        assert out["items"] == []
        assert "flow_type" in out["hint"] and "the words alone match" in out["hint"]


async def test_a_flow_search_whose_one_word_matches_nothing_is_told_to_try_another_word(
    server: FastMCP,
) -> None:
    async with Client(server) as client:
        out = (
            await client.call_tool(
                "search_elementary_flows",
                {"database": FIXTURE_DB, "query": "unobtainium", "flow_type": "emission"},
            )
        ).structured_content
        assert out["items"] == []
        assert "flow_type" not in out["hint"]
        assert out["hint"] is not None and "no entry holds 'unobtainium'" in out["hint"]


async def test_search_tools_refuse_a_query_of_no_term_with_a_filter(server: FastMCP) -> None:
    async with Client(server) as client:
        for tool, filters in (
            ("search_elementary_flows", {"compartment": "air"}),
            ("search_processes", {"location": "GLO"}),
        ):
            with pytest.raises(ToolError) as caught:
                await client.call_tool(tool, {"database": FIXTURE_DB, "query": "", **filters})
            payload = json.loads(str(caught.value))
            assert payload["error"] == "invalid"
            assert "a search needs at least one term" in payload["message"]


@pytest.mark.parametrize("query", ["", "*"])
async def test_a_method_search_of_no_term_names_the_families_to_search(
    server: FastMCP, query: str
) -> None:
    async with Client(server) as client:
        with pytest.raises(ToolError) as caught:
            await client.call_tool("search_methods", {"database": FIXTURE_DB, "query": query})
    payload = json.loads(str(caught.value))
    assert payload["error"] == "invalid"
    assert payload["message"] == (
        f"a search needs at least one term; the impact method families of {FIXTURE_DB!r} are "
        "gwp; water: search one of these names"
    )


async def test_a_familys_weighting_sets_are_named(context: ServerContext) -> None:
    gwp = method_id(" > ".join(GWP))
    inventory = MemoryInventory(
        weighting_sets=[
            WeightingSet(
                impact_method="gwp",
                name="weighted",
                unit="Pt",
                factors=[WeightingFactor(method_id=gwp, normalisation=None, weighting=2.0)],
            ),
            WeightingSet(
                impact_method="gwp",
                name=None,
                unit=None,
                factors=[WeightingFactor(method_id=gwp, normalisation=None, weighting=1.0)],
            ),
        ]
    )
    built = registered(dataclasses.replace(context, inventory=inventory), discovery)
    async with Client(built) as client:
        vocabulary = (
            await client.call_tool(
                "list_vocabulary", {"database": FIXTURE_DB, "kind": "impact_methods"}
            )
        ).structured_content["value"]
        hits = (
            await client.call_tool("search_methods", {"database": FIXTURE_DB, "query": "fixture"})
        ).structured_content
    assert [(term["value"], term["detail"]) for term in vocabulary] == [
        ("gwp", "1 method; weighting sets: weighted; an unnamed set"),
        ("water", "1 method"),
    ]
    assert hits["weighting_sets"] == {"gwp": ["weighted", None], "water": []}


async def test_a_method_hit_carries_the_short_label_it_is_picked_by(server: FastMCP) -> None:
    async with Client(server) as client:
        hits = (
            await client.call_tool("search_methods", {"database": FIXTURE_DB, "query": "fixture"})
        ).structured_content["items"]
    assert {(hit["impact_method"], hit["short_label"]) for hit in hits} == {
        ("gwp", "Climate change"),
        ("water", "Water use"),
    }
