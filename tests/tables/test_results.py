from __future__ import annotations

import csv
import uuid
from datetime import UTC, datetime
from pathlib import Path

import yaml

from ecosemantic.compute.results import (
    ContributionResult,
    ImpactResult,
    InventoryResult,
    VariantScores,
)
from ecosemantic.compute.stages import StageInput, StagePart, StageProcess
from ecosemantic.conformance.data import FIXTURE_DATABASE
from ecosemantic.model.entities import Method, method_id
from ecosemantic.model.refs import BackgroundRef, DemandItem, ElementaryFlowRef, ForegroundRef
from ecosemantic.ports.types import (
    AvoidedPart,
    Cut,
    Drawn,
    DrawnCount,
    FlowHotspot,
    Hotspot,
    InventoryRow,
    LinkedLoop,
    MonteCarloCategory,
    MonteCarloResult,
    MonteCarloSummary,
    Page,
    Score,
    TreeNode,
)
from ecosemantic.tables.results import (
    ResultKey,
    method_label,
    run_name,
    write_contribution,
    write_impact,
    write_inventory,
)

AT = datetime(2026, 9, 17, 14, 32, 5, tzinfo=UTC)
DEMAND = [DemandItem(ref=ForegroundRef(code="battery"), amount=1.0)]
SPEC = "IPCC · GWP100"
GWP = Method(
    id=method_id(SPEC),
    tuple=("IPCC", "GWP100"),
    spec=SPEC,
    unit="kg CO2-Eq",
    impact_method="IPCC",
    impact_category="climate change",
    indicator="GWP100",
    direction=None,
    caveat=None,
)


def key() -> ResultKey:
    return ResultKey(
        product_system_id=uuid.UUID(int=1),
        hash="9c1d" + "0" * 60,
        method=SPEC,
        demand=[],
        variants=["lean"],
    )


def test_the_run_directory_names_the_instant_and_what_it_scored() -> None:
    assert run_name(AT, "IPCC · GWP100") == "20260917T143205Z-ipcc-gwp100"
    assert run_name(AT, "inventory") == "20260917T143205Z-inventory"


def test_the_scores_table_carries_the_base_and_each_variant(tmp_path: Path) -> None:
    result = ImpactResult(
        database=FIXTURE_DATABASE,
        product_system="Battery pack",
        methods=[GWP],
        demand=DEMAND,
        scores=[Score(value=4.21, unit="kg CO2-Eq", method_id=GWP.id)],
        credit_loops=[],
        variants=[
            VariantScores(
                name="lean",
                scores=[Score(value=3.02, unit="kg CO2-Eq", method_id=GWP.id)],
                deltas=[-1.19],
                total_deltas=[],
                credit_loops=[],
            )
        ],
    )
    folder = write_impact(tmp_path, key(), result, AT)
    schema = yaml.safe_load((folder / "schema.yaml").read_text(encoding="utf-8"))
    assert schema["database"] == FIXTURE_DATABASE.model_dump(mode="json")
    rows = list(csv.DictReader((folder / "scores.csv").open(encoding="utf-8")))
    assert rows[0]["variant"] == "" and rows[0]["score"] == "4.21" and rows[0]["delta"] == ""
    assert rows[0]["method_id"] == method_id(SPEC)
    assert rows[1]["variant"] == "lean" and rows[1]["delta"] == "-1.19"
    assert rows[0]["impact_category"] == "climate change"


def test_the_run_schema_carries_the_key_it_was_computed_on(tmp_path: Path) -> None:
    result = ImpactResult(
        database=FIXTURE_DATABASE,
        product_system="Battery pack",
        methods=[GWP],
        demand=DEMAND,
        scores=[],
        credit_loops=[],
    )
    folder = write_impact(tmp_path, key(), result, AT)
    schema = yaml.safe_load((folder / "schema.yaml").read_text(encoding="utf-8"))
    assert schema["format"] == 1
    assert schema["key"]["hash"] == key().hash
    assert schema["key"]["product_system_id"] == str(uuid.UUID(int=1))
    assert schema["key"]["variants"] == ["lean"]


def test_a_contribution_over_processes_writes_its_own_columns(tmp_path: Path) -> None:
    result = ContributionResult(
        database=FIXTURE_DATABASE,
        by="process",
        method=GWP,
        total=Score(value=4.21, unit="kg CO2-Eq", method_id=GWP.id),
        credit_loops=[],
        processes=[
            Hotspot(
                rank=1,
                ref=BackgroundRef(database="ei", id="transport-rer"),
                name="transport",
                location="RER",
                reference_product="tkm",
                score=2.0,
                fraction=0.48,
            )
        ],
    )
    folder = write_contribution(tmp_path, key(), result, AT)
    rows = list(csv.DictReader((folder / "contributions.csv").open(encoding="utf-8")))
    assert rows[0]["rank"] == "1" and rows[0]["name"] == "transport"
    schema = yaml.safe_load((folder / "schema.yaml").read_text(encoding="utf-8"))
    assert schema["by"] == "process"


def test_a_split_by_stage_writes_one_row_per_stage_process_and_input(tmp_path: Path) -> None:
    result = ContributionResult(
        database=FIXTURE_DATABASE,
        by="stage",
        method=GWP,
        total=Score(value=4.158, unit="kg CO2-Eq", method_id=GWP.id),
        credit_loops=[],
        stages=[
            StagePart(
                stage="assembly",
                score=2.49,
                fraction=2.49 / 4.158,
                processes=[
                    StageProcess(
                        ref=ForegroundRef(code="widget"),
                        name="widget assembly",
                        location="GLO",
                        score=2.49,
                        fraction=2.49 / 4.158,
                        direct=0.1,
                        inputs=[
                            StageInput(
                                kind="process",
                                ref=BackgroundRef(database="ei", id="steel-rer"),
                                name="steel production",
                                location="RER",
                                score=1.39,
                                fraction=1.39 / 4.158,
                            ),
                            StageInput(
                                kind="remainder",
                                ref=None,
                                name="remainder",
                                location=None,
                                score=1.0,
                                fraction=1.0 / 4.158,
                            ),
                        ],
                    )
                ],
            ),
            StagePart(
                stage=None,
                score=1.668,
                fraction=1.668 / 4.158,
                processes=[
                    StageProcess(
                        ref=ForegroundRef(code="frame"),
                        name="frame production",
                        location="GLO",
                        score=1.668,
                        fraction=1.668 / 4.158,
                        direct=0.0,
                        inputs=[],
                    )
                ],
            ),
        ],
    )
    folder = write_contribution(tmp_path, key(), result, AT)
    rows = list(csv.DictReader((folder / "contributions.csv").open(encoding="utf-8")))
    assert list(rows[0]) == [
        "stage",
        "kind",
        "taken_by",
        "ref",
        "name",
        "location",
        "score",
        "fraction",
    ]
    assert [(row["stage"], row["kind"], row["name"]) for row in rows] == [
        ("assembly", "stage", "assembly"),
        ("assembly", "process", "widget assembly"),
        ("assembly", "direct", ""),
        ("assembly", "input", "steel production"),
        ("assembly", "remainder", "remainder"),
        ("", "stage", "no stage"),
        ("", "process", "frame production"),
        ("", "direct", ""),
    ]
    direct = rows[2]
    assert (direct["score"], direct["fraction"], direct["ref"]) == ("0.1", "", "")
    assert rows[3]["ref"] == BackgroundRef(database="ei", id="steel-rer").model_dump_json()
    assert rows[4]["ref"] == "" and rows[4]["location"] == ""
    assert rows[1]["location"] == "GLO" and rows[5]["location"] == ""


def test_a_split_by_stage_writes_avoided_products_as_rows_of_their_own(tmp_path: Path) -> None:
    avoided = AvoidedPart(
        taken_by=ForegroundRef(code="widget"),
        taken_by_name="widget assembly",
        stage="assembly",
        exchange_id=uuid.uuid4(),
        type="product",
        ref=BackgroundRef(database="ei", id="steel-rer"),
        name="steel production",
        location="RER",
        score=-0.278,
        counted=False,
    )
    result = ContributionResult(
        database=FIXTURE_DATABASE,
        by="stage",
        method=GWP,
        total=Score(value=2.462, unit="kg CO2-Eq", method_id=GWP.id),
        credit_loops=[],
        stages=[
            StagePart(
                stage="assembly",
                score=2.74,
                fraction=2.74 / 2.462,
                processes=[
                    StageProcess(
                        ref=ForegroundRef(code="widget"),
                        name="widget assembly",
                        location="GLO",
                        score=2.74,
                        fraction=2.74 / 2.462,
                        direct=0.1,
                        inputs=[],
                    )
                ],
            )
        ],
        avoided_products=[avoided],
        without_avoided=Score(value=2.74, unit="kg CO2-Eq", method_id=GWP.id),
    )
    folder = write_contribution(tmp_path, key(), result, AT)
    rows = list(csv.DictReader((folder / "contributions.csv").open(encoding="utf-8")))
    [row] = [one for one in rows if one["kind"] == "avoided"]
    assert row["stage"] == "assembly"
    assert row["taken_by"] == ForegroundRef(code="widget").model_dump_json()
    assert row["ref"] == BackgroundRef(database="ei", id="steel-rer").model_dump_json()
    assert row["name"] == "steel production" and row["location"] == "RER"
    assert row["score"] == "-0.278"
    assert row["fraction"] == ""
    schema = yaml.safe_load((folder / "schema.yaml").read_text(encoding="utf-8"))
    assert schema["without_avoided"] == 2.74


def test_a_contribution_run_records_the_cut_it_made(tmp_path: Path) -> None:
    result = ContributionResult(
        database=FIXTURE_DATABASE,
        by="process",
        method=GWP,
        total=Score(value=4.21, unit="kg CO2-Eq", method_id=GWP.id),
        credit_loops=[],
        processes=[],
        cut=Cut(
            cutoff=0.01,
            below=2,
            below_burdens=0.0,
            below_credits=-0.004,
            unlisted=3,
            unlisted_burdens=0.2,
            unlisted_credits=-0.05,
        ),
    )
    folder = write_contribution(tmp_path, key(), result, AT)
    schema = yaml.safe_load((folder / "schema.yaml").read_text(encoding="utf-8"))
    assert schema["cut"] == {
        "cutoff": 0.01,
        "below": 2,
        "below_burdens": 0.0,
        "below_credits": -0.004,
        "unlisted": 3,
        "unlisted_burdens": 0.2,
        "unlisted_credits": -0.05,
    }
    root = TreeNode(name="battery", location="CH", score=4.21, fraction=1.0, level=0)
    tree = ContributionResult(
        database=FIXTURE_DATABASE,
        by="path",
        method=GWP,
        total=Score(value=4.21, unit="kg CO2-Eq", method_id=GWP.id),
        credit_loops=[],
        root=root,
        truncated=False,
    )
    folder = write_contribution(tmp_path / "tree", key(), tree, AT)
    assert yaml.safe_load((folder / "schema.yaml").read_text(encoding="utf-8"))["cut"] is None


def test_a_monte_carlo_block_writes_the_summary_and_the_samples(tmp_path: Path) -> None:
    result = ImpactResult(
        database=FIXTURE_DATABASE,
        product_system="Battery pack",
        methods=[GWP],
        demand=DEMAND,
        scores=[Score(value=4.21, unit="kg CO2-Eq", method_id=GWP.id)],
        credit_loops=[],
        uncertainty=MonteCarloResult(
            database=FIXTURE_DATABASE,
            n=6,
            stopped="target",
            gating_method=GWP.id,
            constant=[],
            indistinguishable_from_zero=[],
            scope="full",
            drawn=Drawn(
                parameters=DrawnCount(there=2, carried=2, drawn=2),
                foreground=DrawnCount(there=7, carried=2, drawn=1),
                background=DrawnCount(there=6, carried=3, drawn=1, held=4),
            ),
            credit_loops=[],
            dropped_draws=[],
            dropped_loops=[],
            dropped_background=[],
            categories=[
                MonteCarloCategory(
                    method_id=GWP.id,
                    summary=MonteCarloSummary(
                        n=6,
                        mean=4.2,
                        median=4.2,
                        median_ci95=(4.0, 4.4),
                        percentiles=(4.01, 4.39),
                        rel_se=0.02,
                    ),
                    samples=[4.0, 4.2, 4.4, 4.1, 4.3, 4.2],
                )
            ],
        ),
    )
    folder = write_impact(tmp_path, key(), result, AT)
    summary = list(csv.DictReader((folder / "uncertainty.csv").open(encoding="utf-8")))
    assert summary[0]["n"] == "6" and summary[0]["stopped"] == "target"
    assert summary[0]["parameters_drawn"] == "2" and summary[0]["foreground_there"] == "7"
    assert summary[0]["foreground_drawn"] == "1" and summary[0]["background_there"] == "6"
    assert summary[0]["background_drawn"] == "1" and summary[0]["background_held"] == "4"
    assert summary[0]["median"] == "4.2" and summary[0]["mean"] == "4.2"
    assert summary[0]["median_ci95_low"] == "4.0" and summary[0]["median_ci95_high"] == "4.4"
    assert summary[0]["rel_se"] == "0.02"
    assert summary[0]["p2_5"] == "4.01" and summary[0]["p97_5"] == "4.39"
    samples = list(csv.DictReader((folder / "samples.csv").open(encoding="utf-8")))
    assert [row["iteration"] for row in samples] == ["0", "1", "2", "3", "4", "5"]
    assert [row["value"] for row in samples] == ["4.0", "4.2", "4.4", "4.1", "4.3", "4.2"]


def test_a_contribution_over_flows_writes_its_own_columns(tmp_path: Path) -> None:
    result = ContributionResult(
        database=FIXTURE_DATABASE,
        by="flow",
        method=GWP,
        total=Score(value=4.21, unit="kg CO2-Eq", method_id=GWP.id),
        credit_loops=[],
        flows=[
            FlowHotspot(
                rank=1,
                flow=ElementaryFlowRef(database="bio", id="co2"),
                name="carbon dioxide",
                compartment="air",
                sub_compartment="urban air close to ground",
                amount=3.0,
                unit="kg",
                score=3.0,
                fraction=0.71,
            )
        ],
    )
    folder = write_contribution(tmp_path, key(), result, AT)
    rows = list(csv.DictReader((folder / "contributions.csv").open(encoding="utf-8")))
    assert rows[0]["compartment"] == "air" and rows[0]["amount"] == "3.0"
    assert rows[0]["sub_compartment"] == "urban air close to ground"
    assert yaml.safe_load((folder / "schema.yaml").read_text(encoding="utf-8"))["by"] == "flow"


def test_a_contribution_over_paths_flattens_the_tree_in_walk_order(tmp_path: Path) -> None:
    leaf = TreeNode(name="transport", location="RER", score=1.0, fraction=0.24, level=1)
    root = TreeNode(
        name="battery", location="CH", score=4.21, fraction=1.0, level=0, children=[leaf]
    )
    result = ContributionResult(
        database=FIXTURE_DATABASE,
        by="path",
        method=GWP,
        total=Score(value=4.21, unit="kg CO2-Eq", method_id=GWP.id),
        credit_loops=[],
        root=root,
        truncated=False,
    )
    folder = write_contribution(tmp_path, key(), result, AT)
    rows = list(csv.DictReader((folder / "contributions.csv").open(encoding="utf-8")))
    assert [row["level"] for row in rows] == ["0", "1"]
    assert [row["name"] for row in rows] == ["battery", "transport"]
    # a node with no reference leaves the cell blank
    assert rows[0]["ref"] == ""
    assert (
        yaml.safe_load((folder / "schema.yaml").read_text(encoding="utf-8"))["truncated"] is False
    )


def test_a_result_is_labelled_by_its_method_id_then_its_impact_method_then_nothing() -> None:
    assert method_label("m_0123456789", None) == "m_0123456789"
    assert method_label(None, "IPCC 2021") == "IPCC 2021"
    assert method_label("m_0123456789", "IPCC 2021") == "m_0123456789"
    assert method_label(None, None) == ""


def test_each_run_schema_names_the_loops_holding_a_credit(tmp_path: Path) -> None:
    loop = [["frame", "widget"]]
    linked = [LinkedLoop(product_system_id=uuid.uuid4(), at_hash="a" * 64, codes=["part", "rim"])]
    dumped = [inside.model_dump(mode="json") for inside in linked]
    total = Score(value=4.21, unit="kg CO2-Eq", method_id=GWP.id)
    impact = ImpactResult(
        database=FIXTURE_DATABASE,
        product_system="Widget",
        methods=[GWP],
        demand=DEMAND,
        scores=[total],
        credit_loops=loop,
        linked_credit_loops=linked,
        variants=[
            VariantScores(
                name="lean", scores=[total], deltas=[0.0], total_deltas=[], credit_loops=[]
            )
        ],
    )
    schema = yaml.safe_load(
        (write_impact(tmp_path, key(), impact, AT) / "schema.yaml").read_text(encoding="utf-8")
    )
    assert schema["credit_loops"] == loop and schema["linked_credit_loops"] == dumped
    assert schema["variant_credit_loops"] == {"lean": []}
    decomposed = ContributionResult(
        database=FIXTURE_DATABASE,
        by="process",
        method=GWP,
        total=total,
        processes=[],
        credit_loops=loop,
        linked_credit_loops=linked,
    )
    folder = write_contribution(tmp_path / "c", key(), decomposed, AT)
    schema = yaml.safe_load((folder / "schema.yaml").read_text(encoding="utf-8"))
    assert schema["credit_loops"] == loop and schema["linked_credit_loops"] == dumped
    rows = Page[InventoryRow](items=[], has_more=False)
    result = InventoryResult(
        database=FIXTURE_DATABASE,
        credit_loops=loop,
        floor=0.0,
        dropped=0,
        linked_credit_loops=linked,
    )
    folder = write_inventory(tmp_path / "i", key(), result, rows, AT)
    schema = yaml.safe_load((folder / "schema.yaml").read_text(encoding="utf-8"))
    assert schema["credit_loops"] == loop and schema["linked_credit_loops"] == dumped
    assert schema["database"] == FIXTURE_DATABASE.model_dump(mode="json")


def test_an_inventory_run_records_the_floor_and_the_rows_it_dropped(tmp_path: Path) -> None:
    result = InventoryResult(database=FIXTURE_DATABASE, credit_loops=[], floor=1e-9, dropped=3)
    rows = Page[InventoryRow](items=[], has_more=False)
    folder = write_inventory(tmp_path, key(), result, rows, AT)
    schema = yaml.safe_load((folder / "schema.yaml").read_text(encoding="utf-8"))
    assert schema["floor"] == 1e-9 and schema["dropped"] == 3


def test_each_run_schema_carries_no_treatments_running_backwards(
    tmp_path: Path,
) -> None:
    total = Score(value=4.21, unit="kg CO2-Eq", method_id=GWP.id)
    variant = VariantScores(
        name="lean",
        scores=[total],
        deltas=[0.0],
        total_deltas=[],
        credit_loops=[],
    )
    impact = ImpactResult(
        database=FIXTURE_DATABASE,
        product_system="Widget",
        methods=[GWP],
        demand=DEMAND,
        scores=[total],
        credit_loops=[],
        credit_inside=["plant · scrap metal, to landfill at -1.4 kg CO2-Eq per kilogram"],
        variants=[variant],
    )
    schema = yaml.safe_load(
        (write_impact(tmp_path, key(), impact, AT) / "schema.yaml").read_text(encoding="utf-8")
    )
    assert "treatments_run_backwards" not in schema
    assert "variant_treatments_run_backwards" not in schema
    assert schema["credit_inside"] == [
        "plant · scrap metal, to landfill at -1.4 kg CO2-Eq per kilogram"
    ]
    decomposed = ContributionResult(
        database=FIXTURE_DATABASE,
        by="process",
        method=GWP,
        total=total,
        processes=[],
        credit_loops=[],
        credit_inside=["plant · scrap metal, to landfill at -1.4 kg CO2-Eq per kilogram"],
    )
    folder = write_contribution(tmp_path / "c", key(), decomposed, AT)
    contribution_schema = yaml.safe_load((folder / "schema.yaml").read_text(encoding="utf-8"))
    assert "treatments_run_backwards" not in contribution_schema
    assert contribution_schema["credit_inside"] == [
        "plant · scrap metal, to landfill at -1.4 kg CO2-Eq per kilogram"
    ]
    rows = Page[InventoryRow](items=[], has_more=False)
    result = InventoryResult(
        database=FIXTURE_DATABASE,
        credit_loops=[],
        floor=0.0,
        dropped=0,
    )
    folder = write_inventory(tmp_path / "i", key(), result, rows, AT)
    inventory_schema = yaml.safe_load((folder / "schema.yaml").read_text(encoding="utf-8"))
    assert "treatments_run_backwards" not in inventory_schema
    assert "credit_inside" not in inventory_schema


def test_the_uncertainty_tables_count_the_dropped_draws_and_number_samples_by_draw(
    tmp_path: Path,
) -> None:
    # three draws, the second dropped
    result = ImpactResult(
        database=FIXTURE_DATABASE,
        product_system="Widget",
        methods=[GWP],
        demand=DEMAND,
        scores=[Score(value=4.21, unit="kg CO2-Eq", method_id=GWP.id)],
        credit_loops=[],
        uncertainty=MonteCarloResult(
            database=FIXTURE_DATABASE,
            n=2,
            stopped="ceiling",
            gating_method=GWP.id,
            constant=[],
            indistinguishable_from_zero=[],
            scope="full",
            drawn=Drawn(
                parameters=DrawnCount(there=0, carried=0, drawn=0),
                foreground=DrawnCount(there=7, carried=2, drawn=2),
                background=DrawnCount(there=6, carried=2, drawn=2, held=0),
            ),
            credit_loops=[],
            dropped_draws=[1],
            dropped_loops=[["widget"]],
            dropped_background=["pellet production [GLO]"],
            categories=[
                MonteCarloCategory(
                    method_id=GWP.id,
                    summary=MonteCarloSummary(
                        n=2,
                        mean=4.2,
                        median=4.2,
                        median_ci95=None,
                        percentiles=(4.01, 4.39),
                        rel_se=None,
                    ),
                    samples=[4.0, 4.4],
                )
            ],
        ),
    )
    folder = write_impact(tmp_path, key(), result, AT)
    summary = list(csv.DictReader((folder / "uncertainty.csv").open(encoding="utf-8")))
    assert summary[0]["n"] == "2" and summary[0]["dropped"] == "1"
    # below six samples the median has no interval and no relative error, and the cells are blank
    assert summary[0]["median_ci95_low"] == "" and summary[0]["median_ci95_high"] == ""
    assert summary[0]["rel_se"] == ""
    samples = list(csv.DictReader((folder / "samples.csv").open(encoding="utf-8")))
    assert [row["iteration"] for row in samples] == ["0", "2"]
    schema = yaml.safe_load((folder / "schema.yaml").read_text(encoding="utf-8"))
    assert schema["dropped_loops"] == [["widget"]]
    assert schema["dropped_background"] == ["pellet production [GLO]"]
