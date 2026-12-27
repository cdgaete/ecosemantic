import dataclasses
from pathlib import Path

import pytest

from ecosemantic.backends.native.install import install
from ecosemantic.backends.native.inventory import NativeInventory, _word, _worded
from ecosemantic.backends.native.search import NativeSearch
from ecosemantic.backends.native.store import NativeStore
from ecosemantic.conformance.background import fixture_bundle, served_build
from ecosemantic.conformance.data import CODES, FIXTURE_BIO, FIXTURE_DB, FLOW_IDS, LOOP_DB
from ecosemantic.engine.background import Background
from ecosemantic.engine.calculation import Calculation
from ecosemantic.errors import NotFound
from ecosemantic.model.entities import Method
from ecosemantic.model.refs import BackgroundRef, DemandItem, ElementaryFlowRef
from ecosemantic.package.background import read_background
from ecosemantic.package.canonical import UNSTATED, UNSTATED_NAME
from tests.openlca_fixture import FLOW_IDS as OPENLCA_FLOWS
from tests.openlca_fixture import METHOD as OLCA_METHOD
from tests.openlca_fixture import (
    NORMALISATION,
    NORMALISATION_SET,
    WEIGHTS,
    WEIGHTS_SET,
    WEIGHTS_UNIT,
    WIDGET_CLIMATE,
    build_package,
)
from tests.openlca_fixture import PROCESSES as OPENLCA_PROCESSES

STEEL = BackgroundRef(database=FIXTURE_DB, id=CODES["steel"])


@pytest.fixture
def inventory(native_store: NativeStore) -> NativeInventory:
    return NativeInventory(native_store)


async def test_a_process_read_without_exchanges_has_none(inventory: NativeInventory) -> None:
    steel = await inventory.get_process(STEEL)
    assert steel.exchanges is None
    assert (steel.reference_product, steel.location) == ("steel", "GLO")
    assert steel.classifications == [
        "ISIC rev.4 ecoinvent: 2410:Manufacture of basic iron and steel",
        "EcoSpold01Categories: metals/production",
    ]


async def test_a_database_with_no_classification(inventory: NativeInventory) -> None:
    assert await inventory.list_classifications(LOOP_DB) == []


async def test_exchanges_come_in_the_dataset_order_with_their_side_and_reference(
    inventory: NativeInventory,
) -> None:
    steel = await inventory.get_process(STEEL, exchanges=True)
    assert steel.exchanges is not None
    assert [(e.side, e.reference, e.flow, e.supplier) for e in steel.exchanges] == [
        ("output", True, "steel", None),
        ("input", False, "electricity", "electricity production"),
        ("output", False, "Carbon dioxide, fossil", None),
        ("output", False, "Methane, fossil", None),
    ]


async def test_references_the_store_does_not_hold_are_not_found(
    inventory: NativeInventory,
) -> None:
    with pytest.raises(NotFound, match="no database 'nowhere'"):
        await inventory.get_process(BackgroundRef(database="nowhere", id=CODES["steel"]))
    with pytest.raises(NotFound, match="holds the elementary flows of 'fixture'"):
        await inventory.get_process(BackgroundRef(database=FIXTURE_BIO, id=CODES["steel"]))
    with pytest.raises(NotFound, match=f"no flow '{CODES['steel']}' in 'fixture-biosphere'"):
        await inventory.get_elementary_flow(
            ElementaryFlowRef(database=FIXTURE_BIO, id=CODES["steel"])
        )
    with pytest.raises(NotFound, match="uses the elementary flows 'fixture'"):
        await inventory.get_elementary_flow(ElementaryFlowRef(database=FIXTURE_DB, id="x"))


async def test_methods_filter_by_impact_method_and_resolve_by_specification(
    inventory: NativeInventory,
) -> None:
    water = await inventory.list_methods(FIXTURE_DB, impact_method="water")
    assert [m.spec for m in water] == ["fixture > water > water use > m3"]
    assert await inventory.list_methods(FIXTURE_DB, impact_method="nowhere") == []
    assert await inventory.resolve_method(FIXTURE_DB, water[0].spec) == water[0]


async def test_each_database_answers_from_its_own_catalog(inventory: NativeInventory) -> None:
    assert await inventory.list_units(LOOP_DB) == ["kilogram", "kilowatt hour", "megajoule"]
    co2 = await inventory.get_elementary_flow(
        ElementaryFlowRef(database="looped-biosphere", id=FLOW_IDS["co2"])
    )
    assert (co2.compartment, co2.sub_compartment, co2.flow_type) == ("air", None, "emission")


async def test_classifications_comments_and_links_travel_from_the_import(tmp_path: Path) -> None:
    bundle = fixture_bundle(tmp_path)
    imported = read_background(bundle, FIXTURE_DB, foreground=frozenset())
    key = ("fixture", CODES["steel"])
    steel = imported.datasets[key] | {
        "classifications": [("ISIC rev.4 ecoinvent", "2410:Manufacture of basic iron"), "steel"],
        "comment": "hot rolled",
        "url": "https://example.org/steel",
    }
    described = dataclasses.replace(imported, datasets=imported.datasets | {key: steel})
    install(tmp_path / "data", described, bundle, version="1", system_model="unit process")
    store = NativeStore(tmp_path / "data")
    read = await NativeInventory(store).get_process(STEEL)
    store.close()
    assert read.classifications == [
        "ISIC rev.4 ecoinvent: 2410:Manufacture of basic iron",
        "steel",
    ]
    assert (read.comment, read.url) == ("hot rolled", "https://example.org/steel")


OLCA = "fixture-olca"
STEEL_CODE = f"{OPENLCA_PROCESSES['steel']}_{OPENLCA_FLOWS['steel']}"
WIDGET_CODE = f"{OPENLCA_PROCESSES['widget']}_{OPENLCA_FLOWS['widget']}"
TREATMENT_CODE = f"{OPENLCA_PROCESSES['treatment']}_{OPENLCA_FLOWS['scrap']}"


def installed(directory: Path, bundle: Path) -> NativeStore:
    """The bundle installed, its unlinked input cut off as the setup commands hand it over."""
    imported = read_background(bundle, OLCA, foreground=frozenset())
    install(
        directory / "data",
        dataclasses.replace(imported, unlinked=[]),
        bundle,
        version="1",
        system_model="unit process",
        dropped=imported.unlinked,
    )
    return NativeStore(directory / "data")


def olca_installed(directory: Path, **flags: bool) -> tuple[Path, NativeStore]:
    """The openLCA fixture's package, built with these flags, installed in a directory."""
    bundle = build_package(directory / "package.zip", **flags)
    return bundle, installed(directory, bundle)


async def test_a_process_without_a_location_is_at_the_reserved_code(tmp_path: Path) -> None:
    bundle, store = olca_installed(tmp_path, no_location=True)
    imported = read_background(bundle, OLCA, foreground=frozenset())
    assert imported.datasets[(OLCA, STEEL_CODE)]["location"] == UNSTATED
    rows = (
        store.catalog(OLCA)
        .execute("SELECT location FROM processes WHERE native_id = ?", [STEEL_CODE])
        .fetchall()
    )
    read = await NativeInventory(store).get_process(BackgroundRef(database=OLCA, id=STEEL_CODE))
    store.close()
    assert rows == [(UNSTATED,)]
    assert read.location == UNSTATED


async def test_list_locations_names_the_codes_there_are(tmp_path: Path) -> None:
    _, store = olca_installed(tmp_path)
    locations = await NativeInventory(store).list_locations(OLCA)
    store.close()
    assert [(found.code, found.name) for found in locations] == [("GLO", "Global")]


async def test_list_locations_names_the_reserved_code_when_a_process_names_none(
    tmp_path: Path,
) -> None:
    _, store = olca_installed(tmp_path, no_location=True)
    locations = await NativeInventory(store).list_locations(OLCA)
    store.close()
    assert [(found.code, found.name) for found in locations] == [(UNSTATED, UNSTATED_NAME)]


async def test_a_category_is_carried_as_a_classification(tmp_path: Path) -> None:
    _, store = olca_installed(tmp_path)
    rows = (
        store.catalog(OLCA)
        .execute("SELECT classifications FROM processes WHERE native_id = ?", [WIDGET_CODE])
        .fetchall()
    )
    read = await NativeInventory(store).get_process(BackgroundRef(database=OLCA, id=WIDGET_CODE))
    store.close()
    assert rows == [(["Category: Manufacturing/assembly"],)]
    assert read.classifications == ["Category: Manufacturing/assembly"]


async def test_a_search_hit_names_the_category_its_publisher_files_it_under(
    tmp_path: Path,
) -> None:
    _, store = olca_installed(tmp_path)
    page = await NativeSearch(store).processes(OLCA, "widget")
    store.close()
    assert {hit.ref.id: hit.category for hit in page.items}[WIDGET_CODE] == "Manufacturing/assembly"


async def test_an_exchange_names_its_flow_and_its_supplier_apart(tmp_path: Path) -> None:
    _, store = olca_installed(tmp_path)
    read = await NativeInventory(store).get_process(
        BackgroundRef(database=OLCA, id=WIDGET_CODE), exchanges=True
    )
    store.close()
    assert read.exchanges is not None
    rows = {e.flow: e for e in read.exchanges}
    steel = rows["steel, low-alloyed"]
    assert (steel.supplier, steel.side, steel.reference) == ("steel production", "input", False)
    assert steel.supplier_location == "GLO"
    assert (steel.amount, steel.unit) == (0.5, "kilogram")
    assert rows["Carbon dioxide, fossil"].supplier is None
    assert rows["Carbon dioxide, fossil"].supplier_location is None


async def test_the_reference_output_is_listed_with_its_own_amount(tmp_path: Path) -> None:
    amount = 0.0012755102040816326
    bundle = build_package(tmp_path / "package.zip", widget_reference=amount)
    store = installed(tmp_path, bundle)
    read = await NativeInventory(store).get_process(
        BackgroundRef(database=OLCA, id=WIDGET_CODE), exchanges=True
    )
    store.close()
    assert read.exchanges is not None
    reference = read.exchanges[0]
    assert (reference.flow, reference.side, reference.reference) == ("widget", "output", True)
    assert reference.amount == pytest.approx(amount)
    assert reference.supplier is None and reference.cut_off is None
    assert reference.input is not None and reference.input.id == WIDGET_CODE


async def test_a_treated_waste_is_the_reference_row_of_its_dataset(tmp_path: Path) -> None:
    _, store = olca_installed(tmp_path)
    read = await NativeInventory(store).get_process(
        BackgroundRef(database=OLCA, id=TREATMENT_CODE), exchanges=True
    )
    store.close()
    assert read.treats_waste is True
    assert read.exchanges is not None
    reference = read.exchanges[0]
    assert (
        reference.type,
        reference.flow,
        reference.side,
        reference.reference,
    ) == ("production", "steel scrap", "input", True)
    assert reference.amount == pytest.approx(1.0)


async def test_a_treatment_reads_the_same_words_from_an_input_or_a_negative_output(
    tmp_path: Path, inventory: NativeInventory
) -> None:
    _, store = olca_installed(tmp_path)
    olca = await NativeInventory(store).get_process(
        BackgroundRef(database=OLCA, id=TREATMENT_CODE), exchanges=True
    )
    store.close()
    fixture = await inventory.get_process(
        BackgroundRef(database=FIXTURE_DB, id=CODES["landfill"]), exchanges=True
    )
    assert olca.treats_waste is True and fixture.treats_waste is True
    assert olca.exchanges is not None and fixture.exchanges is not None
    assert [
        (read.exchanges[0].type, read.exchanges[0].side, read.exchanges[0].amount)
        for read in (olca, fixture)
    ] == [("production", "input", 1.0), ("production", "input", 1.0)]


async def test_a_process_sending_waste_reads_it_positive(tmp_path: Path) -> None:
    _, store = olca_installed(tmp_path)
    read = await NativeInventory(store).get_process(
        BackgroundRef(database=OLCA, id=WIDGET_CODE), exchanges=True
    )
    store.close()
    assert read.treats_waste is False
    assert read.exchanges is not None
    scrap = next(e for e in read.exchanges if e.flow == "steel scrap")
    assert (scrap.type, scrap.side, scrap.amount) == ("waste", "output", pytest.approx(0.1))


async def test_a_search_page_over_openlca_names_both_kinds(tmp_path: Path) -> None:
    _, store = olca_installed(tmp_path)
    page = await NativeSearch(store).processes(OLCA, "production", limit=20)
    store.close()
    found = {hit.ref.id: hit.treats_waste for hit in page.items}
    assert found[TREATMENT_CODE] is True
    assert found[WIDGET_CODE] is False


def test_a_catalog_row_word_comes_from_its_reference_cut_off_and_supplier() -> None:
    assert _word("product", "output", True, None, True) == "production"
    assert _word("elementary", "input", False, None, False) == "elementary"
    assert _word("product", "output", False, "no provider", False) == "waste"
    assert _word("product", "input", False, "no provider", False) == "product"
    assert _word("product", "input", False, None, True) == "waste"
    assert _word("product", "input", False, None, False) == "product"


def test_a_waste_the_catalog_holds_at_zero_answers_positive_zero() -> None:
    row = (
        "product",
        "output",
        False,
        "landfill",
        "scrap metal",
        "scrap metal, to landfill",
        "GLO",
        0.0,
        "kilogram",
        None,
    )
    exchange = _worded(
        "fixture",
        "fixture-biosphere",
        row,
        treating=frozenset({"landfill"}),
        treats_waste=False,
    )
    assert (exchange.type, exchange.side) == ("waste", "output")
    assert exchange.amount == 0.0 and str(exchange.amount) == "0.0"


async def test_a_family_answers_its_weighting_sets_as_the_bundle_states_them(
    tmp_path: Path,
) -> None:
    _, store = olca_installed(tmp_path, weighting_sets=True)
    inventory = NativeInventory(store)
    sets = await inventory.weighting_sets(OLCA, OLCA_METHOD)
    ids = {(m.impact_category, m.indicator): m.id for m in await inventory.list_methods(OLCA)}
    store.close()
    assert [(s.impact_method, s.name, s.unit) for s in sets] == [
        (OLCA_METHOD, WEIGHTS_SET, WEIGHTS_UNIT),
        (OLCA_METHOD, NORMALISATION_SET, None),
        (OLCA_METHOD, None, None),
    ]
    weighted, normalised, unnamed = sets
    assert [(f.method_id, f.normalisation, f.weighting) for f in weighted.factors] == [
        (ids[(category, category)], None, WEIGHTS[category]) for category in WEIGHTS
    ]
    assert [(f.method_id, f.normalisation, f.weighting) for f in normalised.factors] == [
        (ids[(category, category)], NORMALISATION[category], None) for category in NORMALISATION
    ]
    assert unnamed.factors == []


async def test_a_factor_states_the_publishers_value_beside_the_applied_one(
    tmp_path: Path,
) -> None:
    bundle = build_package(tmp_path / "package.zip", directions={"water": "OUTPUT"})
    store = installed(tmp_path, bundle)
    inventory = NativeInventory(store)
    water = next(
        method
        for method in await inventory.list_methods(OLCA)
        if method.impact_category == "water use"
    )
    factors = await inventory.factors(OLCA, water.id)
    store.close()
    row = next(factor for factor in factors.items if factor.name == "Water, river")
    assert (row.factor, row.published) == (-1.0, 1.0)


async def test_treatments_names_the_processes_whose_production_is_negative(tmp_path: Path) -> None:
    _, store = olca_installed(tmp_path)
    inventory = NativeInventory(store)
    treatment = BackgroundRef(database=OLCA, id=TREATMENT_CODE)
    widget = BackgroundRef(database=OLCA, id=WIDGET_CODE)
    steel = BackgroundRef(database=OLCA, id=STEEL_CODE)
    found = await inventory.treatments([widget, treatment, steel, treatment])
    with pytest.raises(NotFound, match="'nowhere'"):
        await inventory.treatments([BackgroundRef(database="nowhere", id=WIDGET_CODE)])
    store.close()
    assert found == [treatment, treatment]


async def test_a_cut_off_reaches_the_port_without_an_input(tmp_path: Path) -> None:
    _, store = olca_installed(tmp_path)
    read = await NativeInventory(store).get_process(
        BackgroundRef(database=OLCA, id=WIDGET_CODE), exchanges=True
    )
    store.close()
    assert read.exchanges is not None
    assert [(e.flow, e.side, e.cut_off) for e in read.exchanges] == [
        ("widget", "output", None),
        ("steel, low-alloyed", "input", None),
        ("fuel oil", "input", None),
        ("imported part", "input", "its provider is not in the package"),
        ("steel scrap", "output", None),
        ("Carbon dioxide, fossil", "output", None),
        ("Water, river", "input", None),
    ]
    cut_off = next(e for e in read.exchanges if e.cut_off is not None)
    assert (cut_off.type, cut_off.side) == ("product", "input")
    assert (cut_off.amount, cut_off.unit) == (1.0, "kilogram")
    assert cut_off.input is None and cut_off.supplier is None and cut_off.reference is False
    assert cut_off.supplier_location is None


async def test_a_cut_off_waste_keeps_the_amount_as_published(tmp_path: Path) -> None:
    _, store = olca_installed(tmp_path, cut_off_waste=True)
    read = await NativeInventory(store).get_process(
        BackgroundRef(database=OLCA, id=WIDGET_CODE), exchanges=True
    )
    store.close()
    assert read.exchanges is not None
    cut_off = next(e for e in read.exchanges if e.cut_off is not None and e.flow == "steel scrap")
    assert (cut_off.type, cut_off.side) == ("waste", "output")
    assert (cut_off.amount, cut_off.unit) == (0.4, "kilogram")
    assert cut_off.input is None and cut_off.supplier is None and cut_off.reference is False


def score(directory: Path, key: tuple[str, ...]) -> float:
    """One widget's climate change score on the installed background."""
    calculation = Calculation(Background.load(directory / "background"))
    demand = [DemandItem(ref=BackgroundRef(database=OLCA, id=WIDGET_CODE), amount=1.0)]
    solution = calculation.solve(None, demand)
    return float(
        calculation.scores(
            solution,
            [Method.of(key, "kg CO2-Eq", direction=None, caveat=None)],
        ).values()[0]
    )


def test_a_cut_off_is_never_scored(tmp_path: Path) -> None:
    bundle = build_package(tmp_path / "package.zip")
    imported = read_background(bundle, OLCA, foreground=frozenset())
    key = next(m.key for m in imported.methods if m.key[2] == "climate change")
    today = served_build(
        install(
            tmp_path / "today",
            dataclasses.replace(imported, unlinked=[]),
            bundle,
            version="1",
            system_model="unit process",
        ).directory
    )
    dropped = served_build(
        install(
            tmp_path / "dropped",
            dataclasses.replace(imported, unlinked=[]),
            bundle,
            version="1",
            system_model="unit process",
            dropped=imported.unlinked,
        ).directory
    )
    assert (
        Background.load(dropped / "background").fingerprint()
        == Background.load(today / "background").fingerprint()
    )
    assert score(dropped, key) == pytest.approx(score(today, key)) == pytest.approx(WIDGET_CLIMATE)
