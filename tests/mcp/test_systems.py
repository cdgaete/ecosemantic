from __future__ import annotations

import asyncio
import json
import uuid
import zipfile
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError

from ecosemantic.backends.native.install import install
from ecosemantic.conformance.background import LOOP_DB, install_fixtures
from ecosemantic.conformance.data import (
    CODES,
    FIXTURE_BIO,
    FIXTURE_DATABASE,
    FIXTURE_DB,
    FIXTURE_FINGERPRINT,
    FLOW_IDS,
)
from ecosemantic.conformance.systems import fixture_system, uid
from ecosemantic.local import build_context
from ecosemantic.mcp import systems
from ecosemantic.mcp.context import ServerContext
from ecosemantic.mcp.server import build_server
from ecosemantic.mcp.system_replies import PARAMETERS_PAGE, PROCESSES_PAGE, compact_system
from ecosemantic.model.canonical import base_pin
from ecosemantic.model.entities import (
    Case,
    CopiedFrom,
    Exchange,
    ExchangeOverride,
    Parameter,
    ParameterOverride,
    Process,
    ProductSystem,
    Scenario,
    Uncertainty,
)
from ecosemantic.model.refs import BackgroundRef, ElementaryFlowRef
from ecosemantic.model.stages import stage_of
from ecosemantic.package.background import read_background
from ecosemantic.ports.types import MonteCarloConfig, ProductSystemSummary, RunDraft, RunPatch
from tests.registered import registered


@pytest.fixture(scope="module")
def server(context: ServerContext) -> FastMCP:
    return registered(context, systems)


@pytest.fixture(scope="module")
async def stored(fixture_system_stored: ProductSystem) -> uuid.UUID:
    return fixture_system_stored.id


async def test_the_roster_is_the_group_in_contracts_order(server: FastMCP) -> None:
    async with Client(server) as client:
        assert [t.name for t in await client.list_tools()] == [
            "list_product_systems",
            "get_product_system",
            "create_product_system",
            "update_product_system",
            "rebase_database",
            "delete_product_system",
            "validate_product_system",
            "export_product_system",
            "import_product_system",
            "get_product_system_log",
        ]


async def test_list_and_get(server: FastMCP, stored: uuid.UUID) -> None:
    async with Client(server) as client:
        out = (await client.call_tool("list_product_systems", {})).structured_content
        assert str(stored) in [s["id"] for s in out["value"]]
        one = (
            await client.call_tool(
                "get_product_system", {"product_system_id": str(stored), "detail": "full"}
            )
        ).structured_content["value"]
        assert one["name"] == "widget"
        assert {p["code"] for p in one["processes"]} == {"widget", "frame"}


async def test_log_names_the_first_write(server: FastMCP, stored: uuid.UUID) -> None:
    async with Client(server) as client:
        out = (
            await client.call_tool("get_product_system_log", {"product_system_id": str(stored)})
        ).structured_content["items"]
        assert out[0]["seq"] == 1 and out[0]["message"] == "created"


async def test_validate_reports_each_case(server: FastMCP, stored: uuid.UUID) -> None:
    async with Client(server) as client:
        out = (
            await client.call_tool(
                "validate_product_system",
                {"product_system_id": str(stored), "target": "widget"},
            )
        ).structured_content["value"]
        assert out["is_valid"] is True and out["roots"] == ["widget"]
        assert {c["id"] for c in out["cases"]} >= {
            "reference_process_set",
            "no_islands",
            "database_build",
            "treatments_take_waste",
        }


async def test_export_writes_a_model_package(
    server: FastMCP, stored: uuid.UUID, tmp_path: Path
) -> None:
    target = tmp_path / "widget.zip"
    async with Client(server) as client:
        out = (
            await client.call_tool(
                "export_product_system",
                {"product_system_id": str(stored), "path": str(target)},
            )
        ).structured_content["value"]
    assert Path(out["path"]) == target and target.is_file()
    assert len(out["hash"]) == 64
    with zipfile.ZipFile(target) as zipped:
        assert any(n.endswith("olca-schema.json") for n in zipped.namelist())


async def test_an_unknown_id_arrives_as_the_envelope(server: FastMCP) -> None:
    async with Client(server) as client:
        with pytest.raises(ToolError) as caught:
            await client.call_tool("get_product_system", {"product_system_id": str(uuid.uuid4())})
        assert json.loads(str(caught.value))["error"] == "not_found"


async def test_create_update_delete_a_product_system(server: FastMCP) -> None:
    async with Client(server) as client:
        made = (
            await client.call_tool(
                "create_product_system",
                {"name": "bottle", "database": FIXTURE_DB, "description": "one bottle"},
            )
        ).structured_content
        assert made["entry"]["seq"] == 1 and made["value"]["database"] == FIXTURE_DB
        system_id = made["value"]["id"]

        patched = (
            await client.call_tool(
                "update_product_system", {"product_system_id": system_id, "notes": "checked"}
            )
        ).structured_content
        assert patched["entry"]["seq"] == 2
        assert patched["entry"]["changes"] == [
            {
                "op": "update",
                "entity": "product_system",
                "id": system_id,
                "field": "notes",
                "before": "",
                "after": "checked",
            }
        ]
        whole = (
            await client.call_tool(
                "get_product_system", {"product_system_id": system_id, "detail": "full"}
            )
        ).structured_content["value"]
        assert whole["notes"] == "checked" and whole["processes"] == []

        gone = (
            await client.call_tool("delete_product_system", {"product_system_id": system_id})
        ).structured_content["value"]
        assert gone["id"] == system_id and gone["hash"] == made["entry"]["result_hash"]
        with pytest.raises(ToolError) as caught:
            await client.call_tool("get_product_system", {"product_system_id": system_id})
        assert json.loads(str(caught.value))["error"] == "not_found"


async def test_update_product_system_protects_a_system_without_moving_its_hash(
    server: FastMCP, context: ServerContext
) -> None:
    async with Client(server) as client:
        made = (
            await client.call_tool(
                "create_product_system", {"name": "reference", "database": FIXTURE_DB}
            )
        ).structured_content
        system_id = made["value"]["id"]
        assert made["value"]["protected"] is False

        protected = (
            await client.call_tool(
                "update_product_system", {"product_system_id": system_id, "protected": True}
            )
        ).structured_content
        assert protected["value"]["protected"] is True
        assert protected["entry"]["changes"] == [
            {
                "op": "update",
                "entity": "product_system",
                "id": system_id,
                "field": "protected",
                "before": False,
                "after": True,
            }
        ]
        assert protected["entry"]["result_hash"] == made["entry"]["result_hash"]
        whole = (
            await client.call_tool(
                "get_product_system", {"product_system_id": system_id, "detail": "full"}
            )
        ).structured_content["value"]
        assert whole["protected"] is True
        assert whole["hash"] == made["entry"]["result_hash"]

        with pytest.raises(
            ToolError,
            match="reference is protected; clear protected with update_product_system first",
        ):
            await client.call_tool("delete_product_system", {"product_system_id": system_id})
        assert (await context.storage.get_product_system(uuid.UUID(system_id))).protected is True

        cleared = (
            await client.call_tool(
                "update_product_system", {"product_system_id": system_id, "protected": False}
            )
        ).structured_content
        assert cleared["value"]["protected"] is False
        assert cleared["entry"]["result_hash"] == made["entry"]["result_hash"]

        gone = (
            await client.call_tool("delete_product_system", {"product_system_id": system_id})
        ).structured_content["value"]
        assert gone["id"] == system_id and gone["protected"] is False

    recorded = [
        (r.id, r.name, r.database.name, r.last_hash)
        for r in await context.storage.deletions()
        if r.id == uuid.UUID(system_id)
    ]
    assert recorded == [
        (uuid.UUID(system_id), "reference", FIXTURE_DB, made["entry"]["result_hash"])
    ]


async def test_update_product_system_sets_the_reference_and_logs_it(
    full_server: FastMCP, bottle: str
) -> None:
    async with Client(full_server) as client:
        await client.call_tool(
            "create_process",
            {
                "product_system_id": bottle,
                "code": "bottle",
                "name": "bottle",
                "unit": "kilogram",
                "reference_product": "bottle",
            },
        )
        out = await client.call_tool(
            "update_product_system", {"product_system_id": bottle, "reference_process": "bottle"}
        )
        system = await client.call_tool(
            "get_product_system", {"product_system_id": bottle, "detail": "full"}
        )
        with pytest.raises(ToolError, match="names no process"):
            await client.call_tool(
                "update_product_system", {"product_system_id": bottle, "reference_process": "cap"}
            )
    assert out.structured_content["entry"]["changes"] == [
        {
            "op": "update",
            "entity": "product_system",
            "id": bottle,
            "field": "reference_process",
            "before": None,
            "after": "bottle",
        }
    ]
    assert system.structured_content["value"]["reference_process"] == "bottle"


async def test_an_unknown_database_is_not_found(server: FastMCP) -> None:
    async with Client(server) as client:
        with pytest.raises(ToolError) as caught:
            await client.call_tool("create_product_system", {"name": "x", "database": "nothing"})
        payload = json.loads(str(caught.value))
        assert payload["error"] == "not_found" and FIXTURE_DB in payload["message"]


async def test_an_empty_patch_is_invalid(server: FastMCP, stored: uuid.UUID) -> None:
    async with Client(server) as client:
        with pytest.raises(ToolError) as caught:
            await client.call_tool("update_product_system", {"product_system_id": str(stored)})
        assert json.loads(str(caught.value))["error"] == "invalid"


async def test_create_stamps_the_installed_build_and_export_carries_it(
    server: FastMCP, context: ServerContext, tmp_path: Path
) -> None:
    installed = await context.inventory.get_database(FIXTURE_DB)
    assert installed.fingerprint is not None
    async with Client(server) as client:
        made = (
            await client.call_tool("create_product_system", {"name": "cup", "database": FIXTURE_DB})
        ).structured_content
        system_id = made["value"]["id"]
        whole = (
            await client.call_tool(
                "get_product_system", {"product_system_id": system_id, "detail": "full"}
            )
        ).structured_content["value"]
        assert whole["database"]["fingerprint"] == installed.fingerprint
        zipped = tmp_path / "cup.zip"
        await client.call_tool(
            "export_product_system", {"product_system_id": system_id, "path": str(zipped)}
        )
        await client.call_tool("delete_product_system", {"product_system_id": system_id})
        await client.call_tool("import_product_system", {"path": str(zipped)})
        back = (
            await client.call_tool(
                "get_product_system", {"product_system_id": system_id, "detail": "full"}
            )
        ).structured_content["value"]
        assert back["database"]["fingerprint"] == installed.fingerprint


async def test_import_refuses_a_stored_id_and_restores_a_deleted_one(
    server: FastMCP, tmp_path: Path
) -> None:
    async with Client(server) as client:
        made = (
            await client.call_tool("create_product_system", {"name": "jar", "database": FIXTURE_DB})
        ).structured_content
        system_id = made["value"]["id"]
        zipped = tmp_path / "jar.zip"
        await client.call_tool(
            "export_product_system", {"product_system_id": system_id, "path": str(zipped)}
        )

        with pytest.raises(ToolError) as caught:
            await client.call_tool("import_product_system", {"path": str(zipped)})
        payload = json.loads(str(caught.value))
        assert payload["error"] == "conflict"
        assert f"product system {system_id} is stored already" in payload["message"]

        await client.call_tool("delete_product_system", {"product_system_id": system_id})
        back = (
            await client.call_tool("import_product_system", {"path": str(zipped)})
        ).structured_content
        assert back["value"]["id"] == system_id and back["value"]["name"] == "jar"
        assert back["entry"]["seq"] == 1 and back["entry"]["source"] == "import"
        log = (
            await client.call_tool("get_product_system_log", {"product_system_id": system_id})
        ).structured_content["items"]
        assert [e["source"] for e in log] == ["import"]


async def test_parallel_imports_of_one_native_store_it_once(
    server: FastMCP, tmp_path: Path
) -> None:
    async with Client(server) as client:
        made = (
            await client.call_tool("create_product_system", {"name": "jug", "database": FIXTURE_DB})
        ).structured_content
        system_id = made["value"]["id"]
        zipped = tmp_path / "jug.zip"
        await client.call_tool(
            "export_product_system", {"product_system_id": system_id, "path": str(zipped)}
        )
        await client.call_tool("delete_product_system", {"product_system_id": system_id})
        answers = await asyncio.gather(
            *(
                client.call_tool(
                    "import_product_system", {"path": str(zipped)}, raise_on_error=False
                )
                for _ in range(4)
            )
        )
        outcomes = sorted(
            json.loads(a.content[0].text)["error"] if a.is_error else "stored" for a in answers
        )
        assert outcomes == ["conflict", "conflict", "conflict", "stored"]
        log = (
            await client.call_tool("get_product_system_log", {"product_system_id": system_id})
        ).structured_content["items"]
        assert [e["source"] for e in log] == ["import"]


async def test_export_carries_each_linked_system_at_its_pin(
    server: FastMCP, linked_stored: tuple[ProductSystem, ProductSystem], tmp_path: Path
) -> None:
    widget, frame = linked_stored
    zipped = tmp_path / "widget.zip"
    async with Client(server) as client:
        await client.call_tool(
            "export_product_system", {"product_system_id": str(widget.id), "path": str(zipped)}
        )
    names = zipfile.ZipFile(zipped).namelist()
    assert f"linked/{frame.id}/ecosemantic/product_system.json" in names
    assert f"product_systems/{frame.id}.json" in names


async def test_import_of_a_missing_file_is_invalid(server: FastMCP, tmp_path: Path) -> None:
    async with Client(server) as client:
        with pytest.raises(ToolError) as caught:
            await client.call_tool("import_product_system", {"path": str(tmp_path / "no.zip")})
        assert json.loads(str(caught.value))["error"] == "invalid"


async def test_import_of_a_file_that_is_no_zip_is_invalid_naming_it(
    server: FastMCP, tmp_path: Path
) -> None:
    held = tmp_path / "notes.txt"
    held.write_text("no package", encoding="utf-8")
    async with Client(server) as client:
        with pytest.raises(ToolError) as caught:
            await client.call_tool("import_product_system", {"path": str(held)})
    refused = json.loads(str(caught.value))
    assert (refused["error"], refused["message"]) == ("invalid", f"{str(held)!r} is not a zip file")


async def test_an_export_refuses_a_path_that_holds_a_file_unless_it_replaces(
    server: FastMCP, stored: uuid.UUID, tmp_path: Path
) -> None:
    held = tmp_path / "notes.txt"
    held.write_text("kept", encoding="utf-8")
    call = {"product_system_id": str(stored), "path": str(held)}
    async with Client(server) as client:
        with pytest.raises(ToolError) as caught:
            await client.call_tool("export_product_system", call)
        assert json.loads(str(caught.value))["error"] == "conflict"
        assert held.read_text(encoding="utf-8") == "kept"
        await client.call_tool("export_product_system", {**call, "replace": True})
    assert zipfile.is_zipfile(held)


async def test_an_export_onto_a_directory_is_invalid_whether_or_not_it_replaces(
    server: FastMCP, stored: uuid.UUID, tmp_path: Path
) -> None:
    call = {"product_system_id": str(stored), "path": str(tmp_path)}
    async with Client(server) as client:
        for replace in (False, True):
            with pytest.raises(ToolError) as caught:
                await client.call_tool("export_product_system", {**call, "replace": replace})
            refused = json.loads(str(caught.value))
            assert refused["error"] == "invalid" and "is a directory" in refused["message"]


async def test_an_export_names_a_parent_that_is_not_a_directory(
    server: FastMCP, stored: uuid.UUID, tmp_path: Path
) -> None:
    missing = tmp_path / "missing"
    call = {"product_system_id": str(stored), "path": str(missing / "package.zip")}
    async with Client(server) as client:
        with pytest.raises(ToolError) as caught:
            await client.call_tool("export_product_system", call)
    refused = json.loads(str(caught.value))
    assert (refused["error"], refused["message"]) == (
        "invalid",
        f"{str(missing)!r} does not exist",
    )
    assert not missing.exists()


async def test_a_move_onto_another_database_names_the_link_it_leaves_across_databases(
    full_server: FastMCP,
) -> None:
    async with Client(full_server) as client:

        async def made(name: str) -> str:
            system = (
                await client.call_tool(
                    "create_product_system", {"name": name, "database": FIXTURE_DB}
                )
            ).structured_content["value"]["id"]
            await client.call_tool(
                "create_process",
                {
                    "product_system_id": system,
                    "code": "p",
                    "name": name,
                    "unit": "kilogram",
                    "reference_product": name,
                },
            )
            await client.call_tool(
                "update_product_system", {"product_system_id": system, "reference_process": "p"}
            )
            return system

        part, whole = await made("part"), await made("whole")
        await client.call_tool(
            "create_exchange",
            {
                "product_system_id": whole,
                "code": "p",
                "type": "product",
                "amount": 1.0,
                "input": {"kind": "system", "product_system_id": part},
            },
        )
        moved = (
            await client.call_tool(
                "rebase_database", {"product_system_id": whole, "database": LOOP_DB}
            )
        ).structured_content
    assert [issue["code"] for issue in moved["consequences"]["issues"]] == ["database_mismatch"]


async def test_validate_without_a_target_fails_while_no_reference_is_set(
    server: FastMCP, bottle: str
) -> None:
    async with Client(server) as client:
        out = (
            await client.call_tool("validate_product_system", {"product_system_id": bottle})
        ).structured_content["value"]
    assert out["is_valid"] is False and out["target"] is None and out["roots"] == []
    [issue] = [e for e in out["errors"] if e["code"] == "reference_process_missing"]
    # an empty system has no single root to suggest
    assert issue["suggestion"] == (
        "set reference_process to the process whose product is the functional unit"
    )


async def test_create_on_the_flows_name_resolves_to_the_owner(server: FastMCP) -> None:
    async with Client(server) as client:
        made = (
            await client.call_tool(
                "create_product_system", {"name": "tin", "database": FIXTURE_BIO}
            )
        ).structured_content
        assert made["value"]["database"] == FIXTURE_DB


async def test_deleting_a_product_system_removes_its_runs(
    full_server: FastMCP, context: ServerContext
) -> None:
    async with Client(full_server) as client:
        made = await client.call_tool(
            "create_product_system", {"name": "short_lived", "database": FIXTURE_DB}
        )
        system_id = uuid.UUID(made.structured_content["value"]["id"])
        run = await context.runs.post_run(
            RunDraft(
                product_system_id=system_id,
                at_hash="0" * 64,
                demand=[],
                methods=[],
                config=MonteCarloConfig(),
            )
        )
        await context.runs.update_run(run.id, RunPatch(status="done"))
        await client.call_tool("delete_product_system", {"product_system_id": str(system_id)})
        listed = await client.call_tool("list_runs", {"product_system_id": str(system_id)})
    assert listed.structured_content["value"] == []


async def test_rebase_database_moves_a_system_onto_the_installed_build(
    server: FastMCP, context: ServerContext, fixture_system_stored: ProductSystem
) -> None:
    system = fixture_system_stored.model_copy(deep=True, update={"hash": None})
    system.id = uuid.uuid5(system.id, "rebased")
    system.name = "widget_rebased"
    system.database = system.database.model_copy(update={"fingerprint": None})
    steel = system.process("widget").exchanges[1]
    system.scenarios = [
        Scenario(
            name="doubled",
            overrides=[ExchangeOverride(exchange_id=steel.id, multiplier=2.0)],
            base_hash=base_pin(system),
        )
    ]
    await context.storage.put_product_system(system, context.actor, "created")
    installed = await context.inventory.get_database(FIXTURE_DB)
    assert installed.fingerprint is not None
    async with Client(server) as client:
        moved = (
            await client.call_tool("rebase_database", {"product_system_id": str(system.id)})
        ).structured_content
        assert moved["entry"]["message"] == (
            f"moved product system widget_rebased from 'fixture' at no build to 'fixture' at "
            f"build {installed.fingerprint[:12]}"
        )
        assert moved["consequences"]["scenarios_staled"] == ["doubled"]
        whole = (
            await client.call_tool(
                "get_product_system", {"product_system_id": str(system.id), "detail": "full"}
            )
        ).structured_content["value"]
        assert whole["database"]["fingerprint"] == installed.fingerprint
        with pytest.raises(ToolError) as caught:
            await client.call_tool("rebase_database", {"product_system_id": str(system.id)})
        assert json.loads(str(caught.value))["error"] == "invalid"


@pytest.fixture(scope="module")
async def renamed(tmp_path_factory: pytest.TempPathFactory) -> AsyncIterator[ServerContext]:
    """The fixture bundle installed twice, as fixture and as fixture-copy, beside the looped
    background."""
    data = tmp_path_factory.mktemp("renamed")
    sources = tmp_path_factory.mktemp("renamed-sources")
    install_fixtures(data, sources)
    bundle = sources / "fixture.zip"
    copy = read_background(bundle, "fixture-copy", foreground=frozenset())
    install(data, copy, bundle, version="1", system_model="unit process")
    built = build_context(data, tmp_path_factory.mktemp("renamed-systems"))
    yield built
    built.close()


async def test_rebase_database_onto_a_renamed_install_keeps_every_score(
    renamed: ServerContext,
) -> None:
    system = fixture_system().product_system
    assert system is not None
    await renamed.storage.put_product_system(system, renamed.actor, "created")
    args = {"product_system_id": str(system.id), "impact_method": "gwp"}
    async with Client(build_server(renamed)) as client:
        before = (await client.call_tool("calculate_impact", args)).structured_content["value"]
        moved = (
            await client.call_tool(
                "rebase_database",
                {"product_system_id": str(system.id), "database": "fixture-copy"},
            )
        ).structured_content
        after = (await client.call_tool("calculate_impact", args)).structured_content["value"]
        whole = (
            await client.call_tool(
                "get_product_system", {"product_system_id": str(system.id), "detail": "full"}
            )
        ).structured_content["value"]
    # one build installed under another name keeps its fingerprint
    copy = await renamed.inventory.get_database("fixture-copy")
    assert copy.fingerprint == FIXTURE_FINGERPRINT
    assert moved["entry"]["message"] == (
        f"moved product system widget from 'fixture' at build {FIXTURE_FINGERPRINT[:12]} to "
        f"'fixture-copy' at build {FIXTURE_FINGERPRINT[:12]}"
    )
    assert [s["value"] for s in after["scores"]] == [s["value"] for s in before["scores"]]
    assert after["database"] == copy.model_dump(mode="json")
    inputs = [e["input"] for p in whole["processes"] for e in p["exchanges"] if e["input"]]
    assert {i["database"] for i in inputs if i["kind"] == "background"} == {"fixture-copy"}
    assert {i["database"] for i in inputs if i["kind"] == "elementary_flow"} == {
        "fixture-copy-biosphere"
    }


async def test_rebase_database_onto_a_database_lacking_references_writes_nothing(
    renamed: ServerContext,
) -> None:
    system = fixture_system().product_system
    assert system is not None
    system = system.model_copy(update={"id": uuid.uuid5(system.id, "lacking"), "name": "lacking"})
    await renamed.storage.put_product_system(system, renamed.actor, "created")
    async with Client(build_server(renamed)) as client:
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "rebase_database", {"product_system_id": str(system.id), "database": LOOP_DB}
            )
    payload = json.loads(str(caught.value))
    assert payload["error"] == "not_found"
    assert payload["message"].startswith(f"{LOOP_DB!r} lacks 3 references lacking names:")
    widget = system.process("widget")
    steel = next(e for e in widget.exchanges if e.name == "steel")
    assert f"widget · steel · {steel.input.id}" in payload["message"]  # type: ignore[union-attr]
    assert len(await renamed.storage.log(system.id)) == 1


async def _bottle_with_parameters(client: Client, system_id: str, parameters: list[dict]) -> None:
    """A bottle process on the fixture background whose parameters the list names."""
    await client.call_tool(
        "create_process",
        {
            "product_system_id": system_id,
            "code": "bottle",
            "name": "bottle",
            "unit": "unit",
            "reference_product": "bottle",
        },
    )
    await client.call_tool(
        "update_product_system", {"product_system_id": system_id, "reference_process": "bottle"}
    )
    await client.call_tool(
        "set_parameters", {"product_system_id": system_id, "parameters": parameters}
    )


async def _steel_exchange(client: Client, system_id: str, formula: str) -> str:
    """A steel input on the bottle whose amount its formula gives; returns the exchange id."""
    made = await client.call_tool(
        "create_exchange",
        {
            "product_system_id": system_id,
            "code": "bottle",
            "type": "product",
            "formula": formula,
            "input": {"kind": "background", "database": FIXTURE_DB, "id": CODES["steel"]},
        },
    )
    return made.structured_content["value"]["id"]


async def test_uncertain_reads_names_what_each_formula_inherits(
    full_server: FastMCP, bottle: str
) -> None:
    async with Client(full_server) as client:
        await _bottle_with_parameters(
            client,
            bottle,
            [
                {
                    "name": "mass",
                    "value": 0.5,
                    "unit": "kilogram",
                    "uncertainty": {"type": "uniform", "params": {"minimum": 0.4, "maximum": 0.6}},
                },
                {
                    "name": "share",
                    "value": 0.25,
                    "uncertainty": {"type": "uniform", "params": {"minimum": 0.2, "maximum": 0.3}},
                },
                {"name": "plain", "value": 2.0},
                {"name": "twice", "formula": "mass * 2"},
            ],
        )
        both = await _steel_exchange(client, bottle, "mass * share")
        through = await _steel_exchange(client, bottle, "twice")
        await _steel_exchange(client, bottle, "plain")
        await client.call_tool(
            "create_exchange",
            {
                "product_system_id": bottle,
                "code": "bottle",
                "type": "product",
                "amount": 1.0,
                "input": {"kind": "background", "database": FIXTURE_DB, "id": CODES["steel"]},
            },
        )
        out = (
            await client.call_tool(
                "get_product_system", {"product_system_id": bottle, "detail": "full"}
            )
        ).structured_content
    assert out["uncertain_reads"] == {both: ["mass", "share"], through: ["mass"]}


async def test_uncertain_reads_is_empty_when_no_parameter_carries_a_spread(
    full_server: FastMCP, bottle: str
) -> None:
    async with Client(full_server) as client:
        await _bottle_with_parameters(
            client,
            bottle,
            [{"name": "mass", "value": 0.5}, {"name": "twice", "formula": "mass * 2"}],
        )
        await _steel_exchange(client, bottle, "twice")
        out = (
            await client.call_tool(
                "get_product_system", {"product_system_id": bottle, "detail": "full"}
            )
        ).structured_content
    assert out["uncertain_reads"] == {}


def paged_system() -> ProductSystem:
    """A system of 20 processes, 30 parameters, a case and a scenario; its first process holds 30
    exchanges and reads one uncertain parameter, and its second reads it too."""
    steel = BackgroundRef(database=FIXTURE_DB, id=CODES["steel"])
    co2 = ElementaryFlowRef(database=FIXTURE_BIO, id=FLOW_IDS["co2"])

    def exchanges_for(code: str, count: int) -> list[Exchange]:
        made = [
            Exchange(
                id=uid("paged", code, "0"), type="production", name=code, amount=1.0, unit="unit"
            )
        ]
        for n in range(1, count):
            made.append(
                Exchange(
                    id=uid("paged", code, str(n)),
                    type="product" if n % 2 else "elementary",
                    name=f"flow {n}",
                    amount=1.0,
                    unit="kilogram",
                    input=steel if n % 2 else co2,
                    formula="mass" if n == 1 else None,
                )
            )
        return made

    processes = [
        Process(
            id=uid("paged", "process", code),
            code=code,
            name=f"process {code}",
            unit="unit",
            location="GLO",
            reference_product=code,
            metadata={"life_cycle_stage": "Manufacturing"} if code == "p0" else {},
            exchanges=exchanges_for(code, 30 if code == "p0" else 2),
        )
        for code in (f"p{index}" for index in range(20))
    ]
    parameters = [
        Parameter(
            name="mass",
            value=2.0,
            unit="kilogram",
            description="mass of one widget, from the supplier's sheet",
            uncertainty=Uncertainty(type="uniform", params={"minimum": 1.9, "maximum": 2.1}),
        )
    ] + [Parameter(name=f"share{index}", value=float(index)) for index in range(29)]
    system = ProductSystem(
        id=uid("paged-product_system"),
        name="paged",
        description="twenty processes",
        notes="read in pages",
        database=FIXTURE_DATABASE,
        processes=processes,
        parameters=parameters,
        cases=[Case(name="lean", values={"mass": 1.0})],
        reference_process="p0",
    )
    return system.model_copy(
        update={
            "scenarios": [
                Scenario(
                    name="heavy",
                    overrides=[ParameterOverride(name="mass", value=3.0)],
                    base_hash=base_pin(system),
                )
            ]
        }
    )


@pytest.fixture(scope="module")
async def paged(context: ServerContext) -> ProductSystem:
    """The 20-process system, as stored."""
    system = paged_system()
    await context.storage.put_product_system(system, context.actor, "created")
    return await context.storage.get_product_system(system.id)


async def test_a_read_answers_a_compact_overview_by_default(
    server: FastMCP, context: ServerContext, paged: ProductSystem
) -> None:
    async with Client(server) as client:
        out = (
            await client.call_tool("get_product_system", {"product_system_id": str(paged.id)})
        ).structured_content
    assert out is not None
    assert out["kind"] == "compact"
    assert (out["id"], out["name"]) == (str(paged.id), "paged")
    assert (out["description"], out["notes"]) == ("twenty processes", "read in pages")
    assert (out["hash"], out["protected"], out["variant"]) == (paged.hash, False, None)
    assert out["reference_process"] == "p0" and out["database"]["name"] == FIXTURE_DB
    assert out["open_requests"] == 0 and out["view_url"] == context.deep_link(paged.id)
    assert (out["processes_total"], out["processes_omitted"]) == (20, 5)
    held = {process.code: process for process in paged.processes}
    assert [p["code"] for p in out["processes"]] == list(held)[:PROCESSES_PAGE]
    for overview in out["processes"]:
        process = held[overview["code"]]
        assert (overview["name"], overview["unit"]) == (process.name, process.unit)
        assert overview["location"] == process.location
        assert overview["reference_product"] == process.reference_product
        assert overview["life_cycle_stage"] == stage_of(process)
        counted = overview["exchanges"]
        assert counted["total"] == len(process.exchanges)
        kinds = counted["production"] + counted["product"] + counted["elementary"]
        assert kinds == counted["total"]
    assert (out["parameters_total"], out["parameters_omitted"]) == (30, 5)
    assert len(out["parameters"]) == PARAMETERS_PAGE
    assert [p["name"] for p in out["parameters"]] == [p.name for p in paged.parameters][:25]
    mass = next(p for p in out["parameters"] if p["name"] == "mass")
    assert (mass["value"], mass["unit"]) == (2.0, "kilogram")
    assert mass["description"] == "mass of one widget, from the supplier's sheet"
    assert mass["uncertainty"] == {"type": "uniform", "params": {"minimum": 1.9, "maximum": 2.1}}
    assert [c["name"] for c in out["cases"]] == ["lean"]
    assert [s["name"] for s in out["scenarios"]] == ["heavy"]
    assert out["next_cursor"] == "1"


async def test_the_cursor_reads_the_page_that_follows(
    server: FastMCP, paged: ProductSystem
) -> None:
    async with Client(server) as client:
        out = (
            await client.call_tool(
                "get_product_system", {"product_system_id": str(paged.id), "cursor": "1"}
            )
        ).structured_content
    assert out is not None
    codes = [process.code for process in paged.processes]
    assert [p["code"] for p in out["processes"]] == codes[PROCESSES_PAGE:]
    assert (out["processes_total"], out["processes_omitted"]) == (20, 0)
    names = [parameter.name for parameter in paged.parameters]
    assert [p["name"] for p in out["parameters"]] == names[PARAMETERS_PAGE:]
    assert (out["parameters_total"], out["parameters_omitted"]) == (30, 0)
    assert out["next_cursor"] is None


async def test_a_process_overview_counts_the_exchanges_of_each_type(
    server: FastMCP, paged: ProductSystem
) -> None:
    codes = [process.code for process in paged.processes]
    page = str(codes.index("p0") // PROCESSES_PAGE)
    async with Client(server) as client:
        out = (
            await client.call_tool(
                "get_product_system", {"product_system_id": str(paged.id), "cursor": page}
            )
        ).structured_content
    assert out is not None
    counted = next(p for p in out["processes"] if p["code"] == "p0")
    assert (counted["name"], counted["location"]) == ("process p0", "GLO")
    assert counted["reference_product"] == "p0" and counted["life_cycle_stage"] == "Manufacturing"
    assert counted["exchanges"] == {"production": 1, "product": 15, "elementary": 14, "total": 30}


async def test_a_cursor_past_the_last_page_answers_empty_lists_that_state_their_totals(
    server: FastMCP, paged: ProductSystem
) -> None:
    async with Client(server) as client:
        out = (
            await client.call_tool(
                "get_product_system", {"product_system_id": str(paged.id), "cursor": "7"}
            )
        ).structured_content
    assert out is not None
    assert (out["processes"], out["parameters"]) == ([], [])
    assert (out["processes_total"], out["processes_omitted"]) == (20, 0)
    assert (out["parameters_total"], out["parameters_omitted"]) == (30, 0)
    assert out["next_cursor"] is None
    assert [c["name"] for c in out["cases"]] == ["lean"]


async def test_a_cursor_that_is_no_page_number_is_invalid(
    server: FastMCP, paged: ProductSystem
) -> None:
    async with Client(server) as client:
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "get_product_system", {"product_system_id": str(paged.id), "cursor": "next"}
            )
    refused = json.loads(str(caught.value))
    assert refused["error"] == "invalid" and "cursor 'next' is not an offset" in refused["message"]


async def test_a_process_read_answers_its_own_exchanges_in_pages(
    server: FastMCP, paged: ProductSystem
) -> None:
    async with Client(server) as client:
        out = (
            await client.call_tool(
                "get_product_system", {"product_system_id": str(paged.id), "process": "p0"}
            )
        ).structured_content
        second = (
            await client.call_tool(
                "get_product_system",
                {"product_system_id": str(paged.id), "process": "p0", "cursor": "1"},
            )
        ).structured_content
    assert out is not None and second is not None
    assert out["kind"] == "process"
    assert (out["id"], out["name"], out["hash"]) == (str(paged.id), "paged", paged.hash)
    assert out["code"] == "p0" and out["process_name"] == "process p0"
    assert (out["unit"], out["location"], out["reference_product"]) == ("unit", "GLO", "p0")
    assert out["metadata"]["life_cycle_stage"] == "Manufacturing"
    assert (out["exchanges_total"], out["exchanges_omitted"]) == (30, 5)
    assert len(out["exchanges"]) == 25 and out["exchanges"][1]["formula"] == "mass"
    assert out["uncertain_reads"] == {str(uid("paged", "p0", "1")): ["mass"]}
    assert out["next_cursor"] == "1"
    assert len(second["exchanges"]) == 5 and second["exchanges_omitted"] == 0
    assert second["next_cursor"] is None and second["uncertain_reads"] == {}


async def test_a_process_code_the_system_lacks_is_not_found(
    server: FastMCP, paged: ProductSystem
) -> None:
    async with Client(server) as client:
        with pytest.raises(ToolError) as caught:
            await client.call_tool(
                "get_product_system", {"product_system_id": str(paged.id), "process": "p99"}
            )
    refused = json.loads(str(caught.value))
    assert refused["error"] == "not_found" and "no process 'p99'" in refused["message"]


async def test_a_full_read_answers_the_whole_document_and_refuses_a_process_or_a_cursor(
    server: FastMCP, stored: uuid.UUID
) -> None:
    async with Client(server) as client:
        whole = (
            await client.call_tool(
                "get_product_system", {"product_system_id": str(stored), "detail": "full"}
            )
        ).structured_content
        for name, arguments in (
            ("process", {"process": "frame"}),
            ("cursor", {"cursor": "0"}),
        ):
            with pytest.raises(ToolError) as caught:
                await client.call_tool(
                    "get_product_system",
                    {"product_system_id": str(stored), "detail": "full", **arguments},
                )
            refused = json.loads(str(caught.value))
            assert refused["error"] == "invalid"
            assert refused["message"] == f'{name} has no meaning under detail="full"'
    assert whole is not None
    assert whole["kind"] == "full"
    assert whole["value"]["name"] == "widget"
    assert {p["code"] for p in whole["value"]["processes"]} == {"widget", "frame"}
    assert whole["uncertain_reads"] == {}


async def test_a_variant_reads_through_the_overview_the_process_and_the_whole(
    server: FastMCP, paged: ProductSystem
) -> None:
    call = {"product_system_id": str(paged.id), "variant": "lean"}
    async with Client(server) as client:
        overview = (await client.call_tool("get_product_system", call)).structured_content
        one = (
            await client.call_tool("get_product_system", {**call, "process": "p0"})
        ).structured_content
        whole = (
            await client.call_tool("get_product_system", {**call, "detail": "full"})
        ).structured_content
    assert overview is not None and one is not None and whole is not None
    mass = next(p for p in overview["parameters"] if p["name"] == "mass")
    assert overview["variant"] == "lean" and mass["value"] == 1.0
    assert mass["uncertainty"]["type"] == "uniform"
    reading = next(e for e in one["exchanges"] if e["formula"] == "mass")
    assert one["variant"] == "lean" and reading["amount"] == 1.0
    resolved = next(p for p in whole["value"]["parameters"] if p["name"] == "mass")
    assert resolved["value"] == 1.0


def test_a_compact_overview_and_its_summary_carry_the_copy_origin(
    product_system: ProductSystem,
) -> None:
    origin = CopiedFrom(place="cloud", source="kimel-tech", id=product_system.id, hash="d" * 64)
    assert compact_system(product_system, open_requests=0).copied_from is None
    copied = product_system.model_copy(update={"copied_from": origin})
    assert compact_system(copied, open_requests=0).copied_from == origin
    assert ProductSystemSummary.of(copied).copied_from == origin
