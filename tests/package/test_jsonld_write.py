from __future__ import annotations

import hashlib
import json
import math
import re
import uuid
from pathlib import Path

import olca_schema as o
import pytest

from ecosemantic.conformance.dict_resolver import DictResolver
from ecosemantic.conformance.systems import (
    BACKGROUNDS,
    COTTON,
    DATABASE,
    ELEC_CH,
    FLOWS,
    WATER_CH,
    ex,
    fixture_product_system,
    label_system,
    tshirt_labelled,
    uid,
)
from ecosemantic.errors import Invalid, NotFound, NotSupported
from ecosemantic.model import units
from ecosemantic.model.canonical import content_hash
from ecosemantic.model.entities import Exchange, Parameter, Process, ProductSystem, Uncertainty
from ecosemantic.model.refs import (
    BackgroundRef,
    Database,
    ElementaryFlowRef,
    ForegroundRef,
    SystemRef,
    keygen,
    olca_process_id,
    olca_product_flow_id,
)
from ecosemantic.package.jsonld import (
    DESCRIPTOR,
    UnitTable,
    parameter_prefix,
    render_package,
    rewrite_formula,
    strip_prefix,
    write_jsonld,
)
from ecosemantic.package.sidecar import supplier_key
from ecosemantic.ports.records import Bounds, WrittenLognormal
from ecosemantic.ports.resolver import FlowInfo
from tests.database_fixture import backgrounds, casing_system, device_system, flows


def bounded(product_system: ProductSystem) -> ProductSystem:
    """The fixture document with bounds on an exchange's lognormal and on the lognormal of the one
    literal parameter no uncertain exchange reads."""
    out = product_system.model_copy(deep=True)
    out.process("tshirt").exchanges[2].uncertainty = Uncertainty(
        type="lognormal",
        params={"loc": math.log(0.3), "scale": 0.2, "minimum": 0.2, "maximum": 0.45},
    )
    out.parameter("waste_rate").uncertainty = Uncertainty(
        type="lognormal",
        params={"loc": math.log(0.1), "scale": 0.2, "minimum": 0.05, "maximum": 0.2},
    )
    return out


def test_formula_rewriting_is_reversible() -> None:
    names = {"fabric_mass", "waste_rate"}
    out = rewrite_formula("fabric_mass * (1 + waste_rate) + sqrt(fabric_mass)", names, "p__")
    assert out == "p__fabric_mass * (1 + p__waste_rate) + sqrt(p__fabric_mass)"
    assert strip_prefix(out, "p__") == "fabric_mass * (1 + waste_rate) + sqrt(fabric_mass)"


def test_writer_lays_out_the_package(
    product_system: ProductSystem, resolver: DictResolver, tmp_path: Path
) -> None:
    identities = write_jsonld(product_system, tmp_path, resolver)
    assert (tmp_path / DESCRIPTOR).is_file()
    assert len(list((tmp_path / "processes").glob("*.json"))) == 4
    assert len(list((tmp_path / "product_systems").glob("*.json"))) == 1
    assert len(list((tmp_path / "parameters").glob("*.json"))) == 5
    assert identities.parameter_prefix == parameter_prefix(product_system) == "cotton_tshirt__"
    assert len(identities.processes) == 4
    assert len(identities.exchanges) == 17
    assert set(identities.locations.values()) == {"CH", "GLO"}


def test_writer_derives_background_ids_and_prefixes_parameters(
    product_system: ProductSystem, resolver: DictResolver, tmp_path: Path
) -> None:
    identities = write_jsonld(product_system, tmp_path, resolver)
    elec_key = supplier_key(
        olca_process_id("ecoinvent", ELEC_CH.id), olca_product_flow_id("ecoinvent", ELEC_CH.id)
    )
    assert identities.suppliers[elec_key] == ELEC_CH
    assert COTTON in identities.suppliers.values()
    tshirt = json.loads(
        (tmp_path / "processes" / f"{product_system.processes[0].id}.json").read_text(
            encoding="utf-8"
        )
    )
    electricity = next(
        e for e in tshirt["exchanges"] if "elec_per_kg" in (e.get("amountFormula") or "")
    )
    assert electricity["amountFormula"] == "cotton_tshirt__elec_per_kg * cotton_tshirt__fabric_mass"
    key = supplier_key(electricity["defaultProvider"]["@id"], electricity["flow"]["@id"])
    assert identities.suppliers[key] == ELEC_CH
    assert tshirt["location"]["@id"] == keygen("CH")
    parameters = [
        json.loads(p.read_text(encoding="utf-8")) for p in (tmp_path / "parameters").glob("*.json")
    ]
    assert {p["name"] for p in parameters} == {
        "cotton_tshirt__fabric_mass",
        "cotton_tshirt__organic_share",
        "cotton_tshirt__waste_rate",
        "cotton_tshirt__elec_per_kg",
        "cotton_tshirt__fibre_mass",
    }
    derived = next(p for p in parameters if p["name"].endswith("fibre_mass"))
    assert derived["formula"] == "cotton_tshirt__fabric_mass * (1 + cotton_tshirt__waste_rate)"
    system = json.loads(
        next((tmp_path / "product_systems").glob("*.json")).read_text(encoding="utf-8")
    )
    assert [s["name"] for s in system["parameterSets"]] == ["small", "large"]
    assert system["parameterSets"][0]["parameters"][0]["name"] == "cotton_tshirt__fabric_mass"


def test_bounds_live_in_the_sidecar_and_openlca_reads_the_distribution_without_them(
    product_system: ProductSystem, resolver: DictResolver, tmp_path: Path
) -> None:
    system = bounded(product_system)
    identities = write_jsonld(system, tmp_path, resolver)
    tshirt = system.process("tshirt")
    key = f"{tshirt.id}:3"
    assert tshirt.exchanges[2].name == "sewing electricity"
    assert identities.exchange_bounds[key] == Bounds(minimum=0.2, maximum=0.45)
    assert identities.lognormals[key] == WrittenLognormal(loc=math.log(0.3), scale=0.2)
    assert identities.parameter_bounds["waste_rate"] == Bounds(minimum=0.05, maximum=0.2)
    data = json.loads((tmp_path / "processes" / f"{tshirt.id}.json").read_text(encoding="utf-8"))
    written = next(e for e in data["exchanges"] if e["internalId"] == 3)
    assert written["uncertainty"]["distributionType"] == "LOG_NORMAL_DISTRIBUTION"
    assert "minimum" not in written["uncertainty"]
    assert "maximum" not in written["uncertainty"]


def test_writer_rejects_unknown_units(
    product_system: ProductSystem, resolver: DictResolver, tmp_path: Path
) -> None:
    odd = product_system.model_copy(deep=True)
    odd.processes[0].exchanges[1].unit = "furlong"
    with pytest.raises(NotSupported):
        write_jsonld(odd, tmp_path / "a", resolver)


def test_writer_names_a_foreground_input_whose_provider_is_missing(
    product_system: ProductSystem, resolver: DictResolver, tmp_path: Path
) -> None:
    missing = product_system.model_copy(deep=True)
    missing.process("tshirt").exchanges[1].input = ForegroundRef(code="ghost")
    with pytest.raises(NotFound, match="ghost"):
        write_jsonld(missing, tmp_path / "a", resolver)


def test_writer_takes_the_reference_from_the_field_and_leaves_it_out_without_one(
    product_system: ProductSystem, resolver: DictResolver, tmp_path: Path
) -> None:
    # fabric is no root: the t-shirt uses it
    named = product_system.model_copy(update={"reference_process": "fabric"})
    write_jsonld(named, tmp_path / "a", resolver)
    system = json.loads(
        next((tmp_path / "a" / "product_systems").glob("*.json")).read_text(encoding="utf-8")
    )
    assert system["refProcess"]["name"] == named.process("fabric").name
    assert system["targetAmount"] == 1.0
    unset = product_system.model_copy(update={"reference_process": None})
    write_jsonld(unset, tmp_path / "b", resolver)
    system = json.loads(
        next((tmp_path / "b" / "product_systems").glob("*.json")).read_text(encoding="utf-8")
    )
    assert "refProcess" not in system and len(system["processes"]) == 4


def test_writer_makes_natural_resources_inputs_and_emissions_outputs(
    product_system: ProductSystem, resolver: DictResolver, tmp_path: Path
) -> None:
    write_jsonld(product_system, tmp_path, resolver)
    fabric = json.loads(
        (tmp_path / "processes" / f"{product_system.processes[1].id}.json").read_text(
            encoding="utf-8"
        )
    )
    river = next(e for e in fabric["exchanges"] if e["flow"]["name"] == "Water, river")
    assert river["isInput"] is True
    tshirt = json.loads(
        (tmp_path / "processes" / f"{product_system.processes[0].id}.json").read_text(
            encoding="utf-8"
        )
    )
    co2 = next(e for e in tshirt["exchanges"] if e["flow"]["name"] == "Carbon dioxide, fossil")
    assert co2["isInput"] is False


def test_writer_places_an_indicator_flow_by_its_sub_compartment(tmp_path: Path) -> None:
    secondary = ElementaryFlowRef(database="bio", id="secondary")
    exported = ElementaryFlowRef(database="bio", id="exported")
    system = ProductSystem(
        id=uuid.uuid4(),
        name="indicators",
        database=Database(
            name="db", elementary_flows="bio", scheme="olca", version="1", system_model="unit"
        ),
        processes=[
            Process(
                id=uuid.uuid4(),
                code="mill",
                name="mill",
                unit="kilogram",
                location="GLO",
                reference_product="pulp",
                exchanges=[
                    Exchange(
                        id=uuid.uuid4(), type="production", name="pulp", amount=1.0, unit="kilogram"
                    ),
                    Exchange(
                        id=uuid.uuid4(),
                        type="elementary",
                        name="Secondary materials",
                        amount=0.2,
                        unit="kilogram",
                        input=secondary,
                    ),
                    Exchange(
                        id=uuid.uuid4(),
                        type="elementary",
                        name="Exported energy - heat",
                        amount=3.0,
                        unit="megajoule",
                        input=exported,
                    ),
                ],
            )
        ],
    )
    resolver = DictResolver(
        {},
        {
            "secondary": FlowInfo(
                name="Secondary materials",
                compartment="inventory indicator",
                sub_compartment="resource use",
                unit="kilogram",
                flow_type="inventory indicator",
            ),
            "exported": FlowInfo(
                name="Exported energy - heat",
                compartment="inventory indicator",
                sub_compartment="output flow",
                unit="megajoule",
                flow_type="inventory indicator",
            ),
        },
    )
    write_jsonld(system, tmp_path, resolver)
    mill = json.loads(
        (tmp_path / "processes" / f"{system.processes[0].id}.json").read_text(encoding="utf-8")
    )
    by_name = {e["flow"]["name"]: e["isInput"] for e in mill["exchanges"]}
    assert by_name["Secondary materials"] is True
    assert by_name["Exported energy - heat"] is False


def test_one_unit_group_lists_every_unit_of_its_quantity() -> None:
    table = UnitTable()
    kg, mass = table.refs("kilogram")
    g, same = table.refs("gram")
    assert mass.id == same.id and kg.id != g.id
    groups = [e for e in table.entities() if isinstance(e, o.UnitGroup)]
    assert len(groups) == 1
    units = {u.name: (u.conversion_factor, u.is_ref_unit) for u in groups[0].units or []}
    assert units == {"kg": (1.0, True), "g": (0.001, None)}


def test_a_unit_openlca_lacks_takes_ids_derived_from_its_names() -> None:
    table = UnitTable()
    unit, prop = table.refs("guest night")
    assert (unit.id, unit.name) == (keygen("unit", "guest night"), "guest night")
    assert prop.id == keygen("flow property", units.GUEST_NIGHTS)
    [group] = [e for e in table.entities() if isinstance(e, o.UnitGroup)]
    assert group.id == keygen("unit group", units.GUEST_NIGHTS)
    assert UnitTable().refs("guest night") == (unit, prop)


def test_a_unit_openlca_files_under_another_quantity_keeps_the_cores_group() -> None:
    # openLCA files Nm3 under volume; the core keeps normal volume apart from volume and
    # standard volume
    table = UnitTable()
    standard, standard_prop = table.refs("standard cubic meter")
    normal, normal_prop = table.refs("normal cubic meter")
    _, volume = table.refs("cubic meter")
    foot, feet = table.refs("cubic foot")
    assert (standard.id, standard.name) == (keygen("unit", "Sm3"), "Sm3")
    assert (normal.id, normal.name) == (keygen("unit", "Nm3"), "Nm3")
    assert standard_prop.id == keygen("flow property", units.STANDARD_VOLUME) != volume.id
    assert normal_prop.id == keygen("flow property", units.NORMAL_VOLUME)
    assert normal_prop.id not in {standard_prop.id, volume.id}
    listed = {
        g.name: [(u.name, u.is_ref_unit) for u in g.units or []]
        for g in table.entities()
        if isinstance(g, o.UnitGroup)
    }
    assert listed[units.STANDARD_VOLUME] == [("Sm3", True)]
    assert listed[units.NORMAL_VOLUME] == [("Nm3", True)]
    assert feet.id == volume.id and foot.id == keygen(
        "unit", units.by_name("cubic foot").symbols[0]
    )


STAMP = re.compile(r'"lastChange": "[^"]*"')
TABLE_AMOUNT = 2.5


def _document_digest(documents: dict[str, str]) -> str:
    """The SHA-256 of a package's documents at fixed timestamps, paths in order."""
    digest = hashlib.sha256()
    for path, text in sorted(documents.items()):
        digest.update(path.encode("utf-8"))
        digest.update(b"\0")
        digest.update(STAMP.sub('"lastChange": ""', text).encode("utf-8"))
        digest.update(b"\0")
    return digest.hexdigest()


def _supplier_process(treats_waste: bool) -> Process:
    code = "treatment" if treats_waste else "maker"
    name = "scrap treatment" if treats_waste else "part maker"
    product = "scrap" if treats_waste else "product"
    return Process(
        id=uid("act", code),
        code=code,
        name=name,
        unit="kilogram",
        location="GLO",
        reference_product=product,
        treats_waste=treats_waste,
        exchanges=[ex(code, 0, "production", product, 1.0, "kilogram")],
    )


def _table_system(
    name: str,
    process: Process,
    extra: list[Process],
    parameters: list[Parameter],
) -> ProductSystem:
    return ProductSystem(
        id=uid("product_system", name),
        name=name,
        database=DATABASE,
        processes=[process, *extra],
        reference_process=process.code,
        parameters=parameters,
    )


def _lognormal(amount: float) -> Uncertainty:
    return Uncertainty(type="lognormal", params={"loc": math.log(amount), "scale": 0.2})


@pytest.mark.parametrize("by", ["amount", "formula"])
@pytest.mark.parametrize(
    ("row", "type_", "avoided"),
    [
        ("waste", "waste", False),
        ("waste-avoided", "waste", True),
        ("product", "product", False),
        ("product-avoided", "product", True),
    ],
)
@pytest.mark.parametrize("supplier_kind", ["background", "foreground", "linked"])
def test_writer_writes_each_row_of_the_table_without_turning_the_amount(
    supplier_kind: str,
    row: str,
    type_: str,
    avoided: bool,
    by: str,
    resolver: DictResolver,
    tmp_path: Path,
) -> None:
    waste = row.startswith("waste")
    supplier = _supplier_process(treats_waste=waste)
    linked: dict[uuid.UUID, ProductSystem] = {}
    extra: list[Process] = []
    if supplier_kind == "background":
        input_: BackgroundRef | ForegroundRef | SystemRef = WATER_CH
    elif supplier_kind == "foreground":
        input_ = ForegroundRef(code=supplier.code)
        extra = [supplier]
    else:
        base = _table_system("supplier system", supplier, [], [])
        linked_system = base.model_copy(update={"hash": content_hash(base)})
        linked = {linked_system.id: linked_system}
        input_ = SystemRef(product_system_id=linked_system.id, at_hash=linked_system.hash)
    formula = "rate * 1.25" if by == "formula" else None
    main = Process(
        id=uid("act", "main"),
        code="main",
        name="assembly",
        unit="unit",
        location="GLO",
        reference_product="assembly",
        exchanges=[
            ex("main", 0, "production", "assembly", 1.0, "unit"),
            ex(
                "main",
                1,
                type_,
                "flow",
                TABLE_AMOUNT,
                "kilogram",
                input_,
                formula=formula,
                uncertainty=_lognormal(TABLE_AMOUNT),
                avoided=avoided,
            ),
        ],
    )
    parameter = [Parameter(name="rate", value=2.0)] if formula else []
    system = _table_system("table", main, extra, parameter)
    write_jsonld(system, tmp_path, resolver, linked=linked)
    process_doc = json.loads(
        (tmp_path / "processes" / f"{main.id}.json").read_text(encoding="utf-8")
    )
    written = process_doc["exchanges"][1]
    assert written["isInput"] is (not waste)
    flow_type = o.FlowType.WASTE_FLOW.value if waste else o.FlowType.PRODUCT_FLOW.value
    assert written["flow"]["flowType"] == flow_type
    flow_doc = json.loads(
        (tmp_path / "flows" / f"{written['flow']['@id']}.json").read_text(encoding="utf-8")
    )
    assert flow_doc["flowType"] == flow_type
    assert written["amount"] == TABLE_AMOUNT
    assert written.get("amountFormula") == (
        f"{parameter_prefix(system)}rate * 1.25" if formula else None
    )
    assert written["uncertainty"]["distributionType"] == "LOG_NORMAL_DISTRIBUTION"
    assert written["uncertainty"]["geomMean"] == pytest.approx(TABLE_AMOUNT)
    assert written["uncertainty"]["geomSd"] == pytest.approx(math.exp(0.2))
    assert written.get("isAvoidedProduct") is (True if avoided else None)
    if supplier_kind == "background":
        expected_provider_id = olca_process_id(DATABASE.scheme, WATER_CH.id)
        provider = written["defaultProvider"]
        assert provider["@type"] == "Process"
        assert provider["@id"] == expected_provider_id
        assert written["flow"]["@id"] == olca_product_flow_id(DATABASE.scheme, WATER_CH.id)
    elif supplier_kind == "foreground":
        expected_provider_id = str(supplier.id)
        provider = written["defaultProvider"]
        assert provider["@type"] == "Process"
        assert provider["@id"] == expected_provider_id
        assert provider["name"] == supplier.name
        assert written["flow"]["@id"] == str(uuid.uuid5(supplier.id, "product"))
    else:
        expected_provider_id = str(linked_system.id)
        assert "defaultProvider" not in written
        assert written["flow"]["@id"] == str(uuid.uuid5(supplier.id, "product"))
    system_doc = json.loads(
        next((tmp_path / "product_systems").glob("*.json")).read_text(encoding="utf-8")
    )
    links = [
        link for link in system_doc.get("processLinks", []) if link["exchange"]["internalId"] == 2
    ]
    if supplier_kind == "background":
        assert links == []
    else:
        [link] = links
        assert link["provider"]["@id"] == expected_provider_id
        assert link["flow"]["@id"] == written["flow"]["@id"]
        assert link["process"]["@id"] == str(main.id)


@pytest.mark.parametrize("by", ["amount", "formula"])
def test_a_process_that_treats_waste_writes_its_reference_as_a_waste_flow_on_the_input_side(
    by: str, resolver: DictResolver, tmp_path: Path
) -> None:
    formula = "rate * 1.25" if by == "formula" else None
    treatment = Process(
        id=uid("act", "sink"),
        code="sink",
        name="scrap treatment",
        unit="kilogram",
        location="GLO",
        reference_product="scrap",
        treats_waste=True,
        exchanges=[
            ex(
                "sink",
                0,
                "production",
                "scrap",
                TABLE_AMOUNT,
                "kilogram",
                formula=formula,
                uncertainty=_lognormal(TABLE_AMOUNT),
            )
        ],
    )
    parameter = [Parameter(name="rate", value=2.0)] if formula else []
    system = _table_system("treatment", treatment, [], parameter)
    write_jsonld(system, tmp_path, resolver)
    process_doc = json.loads(
        (tmp_path / "processes" / f"{treatment.id}.json").read_text(encoding="utf-8")
    )
    [written] = process_doc["exchanges"]
    assert written["isInput"] is True
    assert written["isQuantitativeReference"] is True
    assert written["flow"]["flowType"] == o.FlowType.WASTE_FLOW.value
    flow_doc = json.loads(
        (tmp_path / "flows" / f"{written['flow']['@id']}.json").read_text(encoding="utf-8")
    )
    assert flow_doc["flowType"] == o.FlowType.WASTE_FLOW.value
    assert written["amount"] == TABLE_AMOUNT
    assert written.get("amountFormula") == (
        f"{parameter_prefix(system)}rate * 1.25" if formula else None
    )
    assert written["uncertainty"]["geomMean"] == pytest.approx(TABLE_AMOUNT)
    system_doc = json.loads(
        next((tmp_path / "product_systems").glob("*.json")).read_text(encoding="utf-8")
    )
    assert system_doc["refProcess"]["@id"] == str(treatment.id)
    assert system_doc["refExchange"]["internalId"] == 1


@pytest.mark.parametrize("supplier_kind", ["foreground", "linked"])
def test_a_waste_sent_to_a_product_maker_is_refused_naming_it(
    supplier_kind: str, resolver: DictResolver, tmp_path: Path
) -> None:
    maker = _supplier_process(treats_waste=False)
    linked: dict[uuid.UUID, ProductSystem] = {}
    extra: list[Process] = []
    if supplier_kind == "foreground":
        input_: ForegroundRef | SystemRef = ForegroundRef(code=maker.code)
        extra = [maker]
        supplier_name = maker.name
    else:
        base = _table_system("maker system", maker, [], [])
        linked_system = base.model_copy(update={"hash": content_hash(base)})
        linked = {linked_system.id: linked_system}
        input_ = SystemRef(product_system_id=linked_system.id, at_hash=linked_system.hash)
        supplier_name = linked_system.name
    main = Process(
        id=uid("act", "main"),
        code="main",
        name="assembly",
        unit="unit",
        location="GLO",
        reference_product="assembly",
        exchanges=[
            ex("main", 0, "production", "assembly", 1.0, "unit"),
            ex("main", 1, "waste", "scrap sent", 1.0, "kilogram", input_),
        ],
    )
    system = _table_system("refusal", main, extra, [])
    out = tmp_path / "out"
    with pytest.raises(Invalid) as error:
        write_jsonld(system, out, resolver, linked=linked)
    message = str(error.value)
    assert "scrap sent" in message
    assert "assembly" in message
    assert supplier_name in message
    assert not out.exists()


@pytest.mark.parametrize("order", ["product-first", "waste-first"])
def test_a_background_flow_is_a_waste_flow_where_any_exchange_sends_it_waste(
    order: str, resolver: DictResolver, tmp_path: Path
) -> None:
    product_exchange = ex("main", 1, "product", "water taken", 2.0, "kilogram", WATER_CH)
    waste_exchange = ex("main", 2, "waste", "water sent", 1.0, "kilogram", WATER_CH)
    pair = (
        [product_exchange, waste_exchange]
        if order == "product-first"
        else [waste_exchange, product_exchange]
    )
    main = Process(
        id=uid("act", "main"),
        code="main",
        name="assembly",
        unit="unit",
        location="GLO",
        reference_product="assembly",
        exchanges=[ex("main", 0, "production", "assembly", 1.0, "unit"), *pair],
    )
    system = _table_system("both-kinds", main, [], [])
    write_jsonld(system, tmp_path, resolver)
    process_doc = json.loads(
        (tmp_path / "processes" / f"{main.id}.json").read_text(encoding="utf-8")
    )
    supplied = [e for e in process_doc["exchanges"] if not e.get("isQuantitativeReference")]
    assert {e["flow"]["@id"] for e in supplied} == {
        olca_product_flow_id(DATABASE.scheme, WATER_CH.id)
    }
    assert {e["flow"]["flowType"] for e in supplied} == {o.FlowType.WASTE_FLOW.value}
    flow_doc = json.loads(
        (
            tmp_path / "flows" / f"{olca_product_flow_id(DATABASE.scheme, WATER_CH.id)}.json"
        ).read_text(encoding="utf-8")
    )
    assert flow_doc["flowType"] == o.FlowType.WASTE_FLOW.value


def test_a_system_that_holds_no_word_renders_to_the_bytes_stated() -> None:
    case_resolver = DictResolver(BACKGROUNDS, FLOWS)
    base_resolver = DictResolver(backgrounds(), flows())
    label = label_system()
    label = label.model_copy(update={"hash": content_hash(label)})
    casing = casing_system()
    linked_casing = casing.model_copy(update={"hash": content_hash(casing)})
    rendered = {
        "tshirt": render_package(fixture_product_system(), case_resolver).documents,
        "labelled": render_package(
            tshirt_labelled(fixture_product_system(), label),
            case_resolver,
            {label.id: label},
        ).documents,
        "casing": render_package(casing, base_resolver).documents,
        "device": render_package(
            device_system(casing), base_resolver, {casing.id: linked_casing}
        ).documents,
    }
    assert {name: _document_digest(documents) for name, documents in rendered.items()} == {
        "tshirt": "403edfcc1769e30b2521062cf0117f0f13827d09ed09fd3431bf0bfaf70e68db",
        "labelled": "5f475aeb72ea66de41df520a2a4bb9f792ad318cac1e33d2ab1b7b8f787bc743",
        "casing": "c334cce731fead41cf8820a27ad87121cf1131f55938d7e5dd50fd2496cb7571",
        "device": "bc6d7280d2999e7f1e85a1870e5243868cd1278d4f5cbe483e90b8c4bdf17fcc",
    }
