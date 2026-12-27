from __future__ import annotations

import math
import re
import uuid
from pathlib import Path

import pytest
from pydantic import ValidationError

from ecosemantic.compute.edits import (
    Supplier,
    add_exchange,
    add_process,
    add_scenario,
    invalid,
    new_product_system,
    patch_exchange,
    patch_process,
    patch_product_system,
    rebase_database,
    rebase_links,
    rebase_scenario,
    remove_exchange,
    remove_process,
    remove_scenario,
    set_parameter_space,
    worded,
)
from ecosemantic.compute.overrides import apply_case, apply_scenario, apply_variant
from ecosemantic.compute.parameters import materialize
from ecosemantic.conformance.background import fixture_background
from ecosemantic.conformance.data import (
    CODES as FIXTURE_CODES,
)
from ecosemantic.conformance.data import (
    FIXTURE_BIO,
    FIXTURE_DATABASE,
    FIXTURE_DB,
    GWP,
)
from ecosemantic.conformance.data import (
    FLOW_IDS as FIXTURE_FLOW_IDS,
)
from ecosemantic.conformance.systems import (
    CO2,
    COTTON,
    DATABASE,
    EI,
    ORGANIC,
    frame_system,
    widget_linking,
)
from ecosemantic.engine.calculation import Calculation
from ecosemantic.errors import Conflict, Invalid, NotFound, StaleScenario
from ecosemantic.model.canonical import base_pin, content_hash
from ecosemantic.model.direction import signed
from ecosemantic.model.entities import (
    Case,
    Exchange,
    ExchangeOverride,
    Method,
    Parameter,
    ParameterOverride,
    ParameterPatch,
    Process,
    ProductSystem,
    Scenario,
    Uncertainty,
)
from ecosemantic.model.refs import (
    BackgroundRef,
    Database,
    DemandItem,
    ElementaryFlowRef,
    ForegroundRef,
    SystemRef,
)
from ecosemantic.model.validation import PRODUCTION_REMEDY, SIGN_REMEDY, WrongWord, validate


def test_new_product_system_is_empty_and_unhashed() -> None:
    system = new_product_system("bottle", DATABASE, "one bottle", "")
    assert system.name == "bottle" and system.database == DATABASE
    assert system.processes == [] and system.parameters == [] and system.hash is None


def test_patch_product_system_replaces_only_what_is_given(product_system: ProductSystem) -> None:
    out = patch_product_system(product_system, notes="checked")
    assert out.notes == "checked" and out.name == product_system.name
    assert product_system.notes == "Fixture."


def test_an_invalid_document_names_every_field_that_failed() -> None:
    with pytest.raises(ValidationError) as caught:
        Exchange.model_validate(
            {"id": str(uuid.uuid4()), "type": "product", "name": "x", "amount": "abc", "unit": 5}
        )
    assert str(invalid(caught.value)) == (
        "amount: Input should be a valid number, unable to parse string as a number; "
        "unit: Input should be a valid string"
    )


def test_a_product_system_takes_no_blank_name(product_system: ProductSystem) -> None:
    with pytest.raises(Invalid, match="the name of a product system is blank"):
        new_product_system(name=" ", database=DATABASE, description="", notes="")
    with pytest.raises(Invalid, match="the name of a product system is blank"):
        patch_product_system(product_system, name="")


def test_a_process_takes_no_blank_name_and_no_blank_reference_product(
    product_system: ProductSystem,
) -> None:
    with pytest.raises(Invalid, match="the name of process 'dye' is blank"):
        add_process(product_system, code="dye", name="", unit="kilogram", reference_product="dye")
    with pytest.raises(Invalid, match="the reference product of process 'dye' is blank"):
        add_process(
            product_system, code="dye", name="dyeing", unit="kilogram", reference_product="  "
        )
    with pytest.raises(Invalid, match="the name of process 'tshirt' is blank"):
        patch_process(product_system, "tshirt", name="")
    with pytest.raises(Invalid, match="the reference product of process 'tshirt' is blank"):
        patch_process(product_system, "tshirt", reference_product="\t")


def test_patch_product_system_needs_a_field(product_system: ProductSystem) -> None:
    with pytest.raises(Invalid):
        patch_product_system(product_system)


def test_patch_product_system_sets_the_reference_to_a_process(
    product_system: ProductSystem,
) -> None:
    patched = patch_product_system(product_system, reference_process="fabric")
    assert patched.reference_process == "fabric"
    # the reference sets the functional unit, so the hash moves with it
    assert content_hash(patched) != content_hash(product_system)
    with pytest.raises(Invalid, match="names no process"):
        patch_product_system(product_system, reference_process="ghost")


def test_add_process_creates_its_production_exchange(product_system: ProductSystem) -> None:
    out, process = add_process(
        product_system, code="dye", name="dyeing", unit="kilogram", reference_product="dyed fabric"
    )
    assert out.process("dye") is process and process.location == "GLO"
    assert [e.type for e in process.exchanges] == ["production"]
    assert process.exchanges[0].amount == 1.0 and process.exchanges[0].unit == "kilogram"
    assert process.exchanges[0].name == "dyed fabric"
    assert set(process.metadata) == {"life_cycle_stage", "hierarchy_level", "supply_chain_tier"}
    assert len(product_system.processes) == 4


def test_add_process_refuses_a_taken_code_and_a_bad_one(product_system: ProductSystem) -> None:
    with pytest.raises(Conflict):
        add_process(product_system, code="yarn", name="x", unit="kilogram", reference_product="x")
    with pytest.raises(Invalid):
        add_process(product_system, code="a b", name="x", unit="kilogram", reference_product="x")


def test_patch_process_merges_metadata_and_clears_a_comment(
    product_system: ProductSystem,
) -> None:
    out, process = patch_process(
        product_system, "tshirt", name="t-shirt", metadata={"hierarchy_level": 5}, clear=["comment"]
    )
    assert process.name == "t-shirt" and process.comment is None
    assert process.metadata["hierarchy_level"] == 5
    assert process.metadata["life_cycle_stage"] == "manufacturing"
    assert product_system.process("tshirt").name == "cotton t-shirt, assembled"


def test_patch_process_unit_follows_only_an_unconsumed_process(
    product_system: ProductSystem,
) -> None:
    out, tshirt = patch_process(product_system, "tshirt", unit="piece")
    assert tshirt.unit == "piece" and tshirt.exchanges[0].unit == "piece"
    with pytest.raises(Invalid, match="tshirt"):
        patch_process(product_system, "fabric", unit="tonne")


def test_patch_process_needs_a_field_and_a_known_code(product_system: ProductSystem) -> None:
    with pytest.raises(Invalid):
        patch_process(product_system, "tshirt")
    with pytest.raises(NotFound):
        patch_process(product_system, "nothing", name="x")


def test_remove_process_refuses_a_consumed_or_overridden_process(
    product_system: ProductSystem,
) -> None:
    with pytest.raises(Invalid, match="tshirt"):
        remove_process(product_system, "fabric")
    # the scenario overrides the t-shirt, which is not the reference here
    moved = patch_product_system(product_system, reference_process="fabric")
    with pytest.raises(Invalid, match="organic"):
        remove_process(moved, "tshirt")


def test_remove_process_refuses_the_reference_process(product_system: ProductSystem) -> None:
    with pytest.raises(Invalid, match="'tshirt' is the reference process"):
        remove_process(product_system, "tshirt")


def test_remove_process_refuses_a_scenario_swap_target(product_system: ProductSystem) -> None:
    system = product_system.model_copy(deep=True)
    # the fabric's organic input goes, so only the scenario holds the organic yarn
    system.process("fabric").exchanges.pop()
    system.scenarios.append(
        Scenario(
            name="organic_swap",
            overrides=[
                ExchangeOverride(
                    exchange_id=system.process("fabric").exchanges[1].id,
                    input=ForegroundRef(code="organic_yarn"),
                )
            ],
        )
    )
    with pytest.raises(Invalid, match="organic_swap"):
        remove_process(system, "organic_yarn")


def test_remove_process_removes_a_free_one(product_system: ProductSystem) -> None:
    system = product_system.model_copy(deep=True)
    system.process("fabric").exchanges.pop()
    out = remove_process(system, "organic_yarn")
    assert [a.code for a in out.processes] == ["tshirt", "fabric", "yarn"]
    assert len(product_system.processes) == 4


def test_add_exchange_to_a_foreground_provider_takes_its_unit_and_name(
    product_system: ProductSystem,
) -> None:
    out, exchange = add_exchange(
        product_system, "tshirt", type="product", input=ForegroundRef(code="yarn"), amount=0.1
    )
    assert exchange.unit == "kilogram" and exchange.name == "cotton yarn"
    assert exchange in out.process("tshirt").exchanges
    with pytest.raises(Invalid, match="kilogram"):
        add_exchange(
            product_system,
            "tshirt",
            type="product",
            input=ForegroundRef(code="yarn"),
            amount=0.1,
            unit="tonne",
        )


def test_add_exchange_checks_the_input_against_the_type(product_system: ProductSystem) -> None:
    with pytest.raises(Invalid):
        add_exchange(product_system, "tshirt", type="production", amount=1.0)
    with pytest.raises(Invalid):
        add_exchange(product_system, "tshirt", type="product", amount=1.0)
    with pytest.raises(Invalid):
        add_exchange(product_system, "tshirt", type="elementary", input=COTTON, amount=1.0)
    with pytest.raises(NotFound):
        add_exchange(
            product_system,
            "tshirt",
            type="product",
            input=ForegroundRef(code="nothing"),
            amount=1.0,
        )


def test_add_exchange_to_a_background_needs_resolved_values_on_this_database(
    product_system: ProductSystem,
) -> None:
    with pytest.raises(Invalid, match="unit"):
        add_exchange(product_system, "yarn", type="product", input=COTTON, amount=1.0)
    other = BackgroundRef(database="ecoinvent-3.10-cutoff", id=COTTON.id)
    with pytest.raises(Invalid, match=EI):
        add_exchange(
            product_system,
            "yarn",
            type="product",
            input=other,
            amount=1.0,
            unit="kilogram",
            name="fibre",
        )
    out, exchange = add_exchange(
        product_system,
        "yarn",
        type="product",
        input=COTTON,
        amount=1.0,
        unit="kilogram",
        name="cotton fibre",
        supplier=Supplier(
            name="cotton fibre supply",
            unit="kilogram",
            treats_waste=False,
        ),
    )
    assert exchange.input == COTTON and exchange.name == "cotton fibre"
    with pytest.raises(Invalid):
        add_exchange(
            product_system,
            "yarn",
            type="elementary",
            input=ElementaryFlowRef(database="other-biosphere", id=CO2.id),
            amount=1.0,
            unit="kilogram",
            name="CO2",
        )


def test_add_exchange_with_a_formula_stores_its_value(product_system: ProductSystem) -> None:
    out, exchange = add_exchange(
        product_system,
        "tshirt",
        type="product",
        input=ForegroundRef(code="yarn"),
        formula="fabric_mass * 2",
    )
    assert exchange.formula == "fabric_mass * 2" and exchange.amount == pytest.approx(0.4)
    with pytest.raises(Invalid):
        add_exchange(
            product_system,
            "tshirt",
            type="product",
            input=ForegroundRef(code="yarn"),
            formula="no_such_parameter",
        )
    with pytest.raises(Invalid):
        add_exchange(
            product_system,
            "tshirt",
            type="product",
            input=ForegroundRef(code="yarn"),
            amount=1.0,
            formula="fabric_mass",
        )


def test_add_exchange_takes_an_amount_its_formula_evaluates_to(
    product_system: ProductSystem,
) -> None:
    # what get_product_system answers for an exchange, amount and formula, writes back
    out, exchange = add_exchange(
        product_system,
        "tshirt",
        type="product",
        input=ForegroundRef(code="yarn"),
        amount=0.4,
        formula="fabric_mass * 2",
    )
    assert exchange.formula == "fabric_mass * 2" and exchange.amount == pytest.approx(0.4)
    with pytest.raises(Invalid, match=r"amount 0\.5 is not what formula 'fabric_mass \* 2'"):
        add_exchange(
            product_system,
            "tshirt",
            type="product",
            input=ForegroundRef(code="yarn"),
            amount=0.5,
            formula="fabric_mass * 2",
        )
    with pytest.raises(Invalid, match="give an amount, a formula or both"):
        add_exchange(product_system, "tshirt", type="product", input=ForegroundRef(code="yarn"))


def test_a_second_production_is_refused_by_the_edit(product_system: ProductSystem) -> None:
    with pytest.raises(Invalid, match="already has a production exchange"):
        add_exchange(product_system, "tshirt", type="production", amount=3.0)


def test_add_exchange_allows_one_production_and_a_foreground_input(
    product_system: ProductSystem,
) -> None:
    with pytest.raises(Invalid, match="production"):
        add_exchange(product_system, "tshirt", type="production", amount=2.0)
    added, _ = add_process(
        product_system,
        code="organic_fabric",
        name="organic fabric",
        unit="kilogram",
        reference_product="organic fabric",
    )
    out, exchange = add_exchange(
        added,
        "organic_fabric",
        type="product",
        input=ForegroundRef(code="organic_yarn"),
        amount=1.1,
    )
    assert exchange.unit == "kilogram" and exchange.name == "organic cotton yarn"


def test_patch_exchange_respects_a_formula_until_it_is_cleared(
    product_system: ProductSystem,
) -> None:
    fabric_in = product_system.process("tshirt").exchanges[1]
    with pytest.raises(Invalid, match="formula"):
        patch_exchange(product_system, fabric_in.id, amount=0.3)
    out, exchange = patch_exchange(product_system, fabric_in.id, amount=0.3, clear=["formula"])
    assert exchange.formula is None and exchange.amount == 0.3
    out, exchange = patch_exchange(product_system, fabric_in.id, formula="fabric_mass * 3")
    assert exchange.amount == pytest.approx(0.6)


def test_patch_exchange_takes_an_amount_its_formula_evaluates_to(
    product_system: ProductSystem,
) -> None:
    fabric_in = product_system.process("tshirt").exchanges[1]
    out, exchange = patch_exchange(
        product_system, fabric_in.id, amount=fabric_in.amount, comment="as read"
    )
    assert exchange.formula == fabric_in.formula and exchange.amount == fabric_in.amount
    out, exchange = patch_exchange(
        product_system, fabric_in.id, amount=0.6, formula="fabric_mass * 3"
    )
    assert exchange.formula == "fabric_mass * 3" and exchange.amount == pytest.approx(0.6)
    with pytest.raises(Invalid, match="clear the formula to set an amount of its own"):
        patch_exchange(product_system, fabric_in.id, amount=0.7, formula="fabric_mass * 3")


def test_patch_exchange_units_follow_the_provider(product_system: ProductSystem) -> None:
    tshirt = product_system.process("tshirt")
    with pytest.raises(Invalid, match="process"):
        patch_exchange(product_system, tshirt.exchanges[0].id, unit="piece")
    with pytest.raises(Invalid, match="kilogram"):
        patch_exchange(product_system, tshirt.exchanges[1].id, unit="tonne")
    out, exchange = patch_exchange(
        product_system, tshirt.exchanges[3].id, comment=None, clear=["comment", "uncertainty"]
    )
    assert exchange.comment is None and exchange.uncertainty is None
    with pytest.raises(Invalid):
        patch_exchange(product_system, tshirt.exchanges[3].id)
    with pytest.raises(NotFound):
        patch_exchange(product_system, uuid.uuid4(), name="x")


def test_remove_exchange_refuses_an_overridden_one(product_system: ProductSystem) -> None:
    tshirt = product_system.process("tshirt")
    elec = tshirt.exchanges[2]
    with pytest.raises(Invalid) as caught:
        remove_exchange(product_system, elec.id)
    message = str(caught.value)
    assert f"sewing electricity (cotton t-shirt, assembled) {elec.id}" in message
    assert "'organic'" in message
    out = remove_exchange(product_system, tshirt.exchanges[4].id)
    assert len(out.process("tshirt").exchanges) == 4 and len(tshirt.exchanges) == 5


def test_remove_exchange_refuses_a_production_exchange(product_system: ProductSystem) -> None:
    production = product_system.process("tshirt").exchanges[0]
    assert production.type == "production"
    with pytest.raises(Invalid, match="keeps its production exchange"):
        remove_exchange(product_system, production.id)


def test_set_parameter_space_replaces_by_name_and_materialises(
    product_system: ProductSystem,
) -> None:
    out = set_parameter_space(
        product_system, parameters=[Parameter(name="fabric_mass", value=0.3, unit="kilogram")]
    )
    assert out.process("tshirt").exchanges[1].amount == pytest.approx(0.3)
    assert product_system.process("tshirt").exchanges[1].amount == 0.2
    assert [p.name for p in out.parameters] == [p.name for p in product_system.parameters]


def test_set_parameter_space_patches_a_value_and_keeps_what_the_patch_omits(
    product_system: ProductSystem,
) -> None:
    out = set_parameter_space(
        product_system, parameters=[ParameterPatch(name="fabric_mass", value=0.3)]
    )
    patched = out.parameter("fabric_mass")
    assert (patched.value, patched.unit, patched.description) == (
        0.3,
        "kilogram",
        "fabric per shirt",
    )
    assert product_system.parameter("fabric_mass").value == 0.2


def test_set_parameter_space_clears_the_text_a_patch_states_empty(
    product_system: ProductSystem,
) -> None:
    out = set_parameter_space(
        product_system, parameters=[ParameterPatch(name="fabric_mass", unit="", description="")]
    )
    patched = out.parameter("fabric_mass")
    assert (patched.unit, patched.description) == ("", "")
    assert patched.value == 0.2


def _waste_rate_with_a_distribution(product_system: ProductSystem) -> ProductSystem:
    """The fixture's waste_rate carrying a lognormal centred on its value."""
    return set_parameter_space(
        product_system,
        parameters=[
            ParameterPatch(
                name="waste_rate",
                uncertainty=Uncertainty(
                    type="lognormal", params={"loc": math.log(0.1), "scale": 0.2}
                ),
            )
        ],
    )


def test_set_parameter_space_carries_the_distribution_onto_a_patched_value(
    product_system: ProductSystem,
) -> None:
    out = set_parameter_space(
        _waste_rate_with_a_distribution(product_system),
        parameters=[ParameterPatch(name="waste_rate", value=0.2)],
    )
    patched = out.parameter("waste_rate")
    assert patched.value == 0.2
    assert patched.description == "cutting waste fraction"
    assert patched.uncertainty is not None
    assert patched.uncertainty.centre() == pytest.approx(0.2)
    assert patched.uncertainty.params["scale"] == 0.2


def test_set_parameter_space_clears_the_distribution_a_patch_states_null(
    product_system: ProductSystem,
) -> None:
    out = set_parameter_space(
        _waste_rate_with_a_distribution(product_system),
        parameters=[ParameterPatch(name="waste_rate", uncertainty=None)],
    )
    patched = out.parameter("waste_rate")
    assert patched.uncertainty is None and patched.value == 0.1


def test_set_parameter_space_refuses_a_patched_value_no_distribution_centred_on_zero_follows(
    product_system: ProductSystem,
) -> None:
    given = set_parameter_space(
        product_system,
        parameters=[
            ParameterPatch(
                name="organic_share",
                uncertainty=Uncertainty(type="normal", params={"loc": 0.0, "scale": 0.1}),
            )
        ],
    )
    with pytest.raises(Invalid, match="parameter 'organic_share' carries a normal centred on 0"):
        set_parameter_space(given, parameters=[ParameterPatch(name="organic_share", value=1.0)])


def test_set_parameter_space_switches_a_literal_to_a_formula(
    product_system: ProductSystem,
) -> None:
    out = set_parameter_space(
        _waste_rate_with_a_distribution(product_system),
        parameters=[ParameterPatch(name="waste_rate", formula="fabric_mass * 0.05")],
    )
    patched = out.parameter("waste_rate")
    assert (patched.value, patched.formula) == (None, "fabric_mass * 0.05")
    assert patched.uncertainty is None
    assert patched.description == "cutting waste fraction"


def test_set_parameter_space_switches_a_formula_to_a_literal(
    product_system: ProductSystem,
) -> None:
    out = set_parameter_space(
        product_system, parameters=[ParameterPatch(name="fibre_mass", value=0.25)]
    )
    patched = out.parameter("fibre_mass")
    assert (patched.value, patched.formula) == (0.25, None)
    assert patched.unit == "kilogram"


def test_a_patch_that_states_a_formula_takes_no_distribution(
    product_system: ProductSystem,
) -> None:
    with pytest.raises(Invalid, match="a formula parameter takes no distribution"):
        set_parameter_space(
            product_system,
            parameters=[
                ParameterPatch(
                    name="waste_rate",
                    formula="fabric_mass * 0.05",
                    uncertainty=Uncertainty(type="normal", params={"loc": 0.1, "scale": 0.1}),
                )
            ],
        )


def test_a_patch_states_at_most_one_of_value_or_formula() -> None:
    with pytest.raises(ValidationError, match="provide at most one of value or formula"):
        ParameterPatch(name="fabric_mass", value=0.3, formula="waste_rate * 2")


def test_a_patch_that_names_no_parameter_states_a_value_or_a_formula(
    product_system: ProductSystem,
) -> None:
    with pytest.raises(Invalid, match="provide exactly one of value or formula"):
        set_parameter_space(product_system, parameters=[ParameterPatch(name="spare")])
    added = set_parameter_space(
        product_system,
        parameters=[
            ParameterPatch(name="spare", value=1.0, unit="kilogram", description="spare mass")
        ],
    )
    spare = added.parameter("spare")
    assert (spare.value, spare.unit, spare.description) == (1.0, "kilogram", "spare mass")


def test_set_parameter_space_refuses_deleting_a_used_parameter(
    product_system: ProductSystem,
) -> None:
    with pytest.raises(Invalid, match="fibre_mass"):
        set_parameter_space(product_system, delete_parameters=["waste_rate"])
    with pytest.raises(Invalid, match="tshirt"):
        set_parameter_space(product_system, delete_parameters=["elec_per_kg"])
    with pytest.raises(Invalid, match="small"):
        set_parameter_space(
            product_system, delete_parameters=["fabric_mass"], delete_cases=["large"]
        )
    with pytest.raises(NotFound):
        set_parameter_space(product_system, delete_parameters=["nothing"])


def test_set_parameter_space_drops_a_parameter_with_its_last_user_in_one_call(
    product_system: ProductSystem,
) -> None:
    out = set_parameter_space(
        product_system,
        cases=[Case(name="small", values={"fabric_mass": 0.15})],
        delete_parameters=["waste_rate", "fibre_mass"],
        delete_cases=["large"],
    )
    assert [p.name for p in out.parameters] == ["fabric_mass", "elec_per_kg", "organic_share"]
    assert [c.name for c in out.cases] == ["small"]


def test_set_parameter_space_adds_then_removes_a_free_parameter(
    product_system: ProductSystem,
) -> None:
    added = set_parameter_space(product_system, parameters=[Parameter(name="spare", value=1.0)])
    assert "spare" in {p.name for p in added.parameters}
    removed = set_parameter_space(added, delete_parameters=["spare"])
    assert "spare" not in {p.name for p in removed.parameters}


def test_set_parameter_space_cases_name_literal_parameters_only(
    product_system: ProductSystem,
) -> None:
    with pytest.raises(Invalid, match="fibre_mass"):
        set_parameter_space(product_system, cases=[Case(name="x", values={"fibre_mass": 1.0})])
    with pytest.raises(Invalid, match="nothing"):
        set_parameter_space(product_system, cases=[Case(name="x", values={"nothing": 1.0})])
    out = set_parameter_space(
        product_system,
        cases=[Case(name="small", values={"fabric_mass": 0.12})],
        delete_cases=["large"],
    )
    assert {c.name: c.values for c in out.cases} == {"small": {"fabric_mass": 0.12}}
    with pytest.raises(NotFound):
        set_parameter_space(product_system, delete_cases=["nothing"])
    with pytest.raises(Invalid):
        set_parameter_space(product_system)


def test_add_scenario_pins_the_base_and_dry_runs(product_system: ProductSystem) -> None:
    elec = product_system.process("tshirt").exchanges[2]
    out, scenario = add_scenario(
        product_system,
        name="half_elec",
        description="",
        overrides=[ExchangeOverride(exchange_id=elec.id, multiplier=0.5)],
    )
    assert scenario.base_hash == base_pin(product_system)
    assert [s.name for s in out.scenarios] == ["organic", "half_elec"]
    with pytest.raises(Conflict):
        add_scenario(product_system, name="organic", description="", overrides=scenario.overrides)
    with pytest.raises(Invalid):
        add_scenario(product_system, name="empty", description="", overrides=[])
    with pytest.raises(NotFound):
        add_scenario(
            product_system,
            name="lost",
            description="",
            overrides=[ExchangeOverride(exchange_id=uuid.uuid4(), amount=1.0)],
        )
    with pytest.raises(Invalid, match="derived"):
        add_scenario(
            product_system,
            name="derived",
            description="",
            overrides=[ParameterOverride(name="fibre_mass", value=1.0)],
        )


def test_a_scenario_swap_records_the_suppliers_name_and_applying_it_names_the_exchange(
    product_system: ProductSystem,
) -> None:
    yarn = product_system.process("fabric").exchanges[1]
    out, scenario = add_scenario(
        product_system,
        name="organic_yarn",
        description="",
        overrides=[ExchangeOverride(exchange_id=yarn.id, input=ForegroundRef(code="organic_yarn"))],
    )
    [override] = scenario.overrides
    assert isinstance(override, ExchangeOverride)
    assert override.name == "organic cotton yarn"
    applied = apply_scenario(out, scenario)
    swapped = applied.process("fabric").exchanges[1]
    assert (swapped.name, swapped.input) == (
        "organic cotton yarn",
        ForegroundRef(code="organic_yarn"),
    )
    named = ExchangeOverride(
        exchange_id=yarn.id, input=ForegroundRef(code="organic_yarn"), name="recycled yarn"
    )
    _, given = add_scenario(product_system, name="recycled", description="", overrides=[named])
    assert given.overrides[0].name == "recycled yarn"
    with pytest.raises(Invalid, match="name"):
        add_scenario(
            product_system,
            name="unnamed",
            description="",
            overrides=[ExchangeOverride(exchange_id=yarn.id, input=COTTON)],
        )


def test_a_swap_to_a_supplier_in_another_unit_is_refused(product_system: ProductSystem) -> None:
    yarn = product_system.process("fabric").exchanges[1]
    assert yarn.unit == "kilogram"
    with pytest.raises(Invalid, match="'cotton t-shirt, assembled' is in 'unit', not 'kilogram'"):
        add_scenario(
            product_system,
            name="wrong_unit",
            description="",
            overrides=[ExchangeOverride(exchange_id=yarn.id, input=ForegroundRef(code="tshirt"))],
        )


def test_a_name_without_an_input_swap_is_refused(product_system: ProductSystem) -> None:
    elec = product_system.process("tshirt").exchanges[2]
    with pytest.raises(ValidationError, match="only when it swaps its input"):
        ExchangeOverride(exchange_id=elec.id, multiplier=0.5, name="sewing electricity")
    with pytest.raises(ValidationError, match="only when it swaps its input"):
        ExchangeOverride(exchange_id=elec.id, amount=1.0, name="sewing electricity")


def test_a_case_takes_no_scenario_name_and_a_scenario_no_case_name(
    product_system: ProductSystem,
) -> None:
    with pytest.raises(Conflict, match=r"\['organic'\] name scenarios"):
        set_parameter_space(
            product_system, cases=[Case(name="organic", values={"fabric_mass": 0.2})]
        )
    elec = product_system.process("tshirt").exchanges[2]
    with pytest.raises(Conflict, match="case 'small' exists"):
        add_scenario(
            product_system,
            name="small",
            description="",
            overrides=[ExchangeOverride(exchange_id=elec.id, multiplier=0.5)],
        )


def test_remove_and_rebase_a_scenario(product_system: ProductSystem) -> None:
    out = remove_scenario(product_system, "organic")
    assert out.scenarios == [] and len(product_system.scenarios) == 1
    with pytest.raises(NotFound):
        remove_scenario(product_system, "nothing")
    changed = set_parameter_space(
        product_system, parameters=[Parameter(name="fabric_mass", value=0.3, unit="kilogram")]
    )
    rebased, scenario = rebase_scenario(changed, "organic")
    assert scenario.base_hash == base_pin(changed)
    assert product_system.scenarios[0].base_hash == base_pin(product_system)
    with pytest.raises(Invalid, match="scenario 'organic' is at the base of cotton_tshirt already"):
        rebase_scenario(rebased, "organic")


def test_a_link_takes_the_unit_and_product_of_the_linked_reference_process() -> None:
    frame = frame_system()
    frame = frame.model_copy(update={"hash": content_hash(frame)})
    host = widget_linking(frame)
    link = SystemRef(product_system_id=frame.id, at_hash=frame.hash)
    out, exchange = add_exchange(
        host, "widget", type="product", input=link, amount=1.0, linked=frame
    )
    assert (exchange.unit, exchange.name, exchange.input) == ("kilogram", "frame", link)
    elsewhere = frame.model_copy(
        update={"database": frame.database.model_copy(update={"name": "other"})}
    )
    for linked, reason in (
        (None, "as it stood at the pin"),
        (elsewhere, "is on 'other'"),
        (
            frame.model_copy(update={"reference_process": None}),
            "which has no reference process; set one with update_product_system",
        ),
    ):
        with pytest.raises(Invalid, match=reason):
            add_exchange(host, "widget", type="product", input=link, amount=1.0, linked=linked)
    with pytest.raises(Invalid, match="cannot link itself"):
        add_exchange(
            host,
            "widget",
            type="product",
            input=SystemRef(product_system_id=host.id, at_hash="a" * 64),
            amount=1.0,
            linked=host,
        )


def test_rebase_links_moves_each_pin_behind_its_systems_current_hash() -> None:
    frame = frame_system()
    host = widget_linking(frame)
    moved, refs = rebase_links(host, {frame.id: "b" * 64})
    assert refs == [SystemRef(product_system_id=frame.id, at_hash="b" * 64)]
    assert moved.process("widget").exchanges[3].input == refs[0]
    assert content_hash(moved) != content_hash(host)
    with pytest.raises(Invalid, match="current"):
        rebase_links(host, {frame.id: content_hash(frame)})


def test_rebase_links_to_one_system_leaves_the_others_and_names_each_pin_once() -> None:
    frame = frame_system()
    host = widget_linking(frame)
    widget = host.process("widget")
    other = SystemRef(product_system_id=uuid.uuid4(), at_hash="c" * 64)
    widget.exchanges += [
        widget.exchanges[3].model_copy(update={"id": uuid.uuid4()}),
        widget.exchanges[3].model_copy(update={"id": uuid.uuid4(), "input": other}),
    ]
    current = {frame.id: "b" * 64, other.product_system_id: "d" * 64}
    moved, refs = rebase_links(host, current, linked=frame.id)
    assert refs == [SystemRef(product_system_id=frame.id, at_hash="b" * 64)]
    exchanges = moved.process("widget").exchanges
    assert [exchanges[3].input, exchanges[5].input, exchanges[6].input] == [refs[0], refs[0], other]


def test_rebase_links_to_a_system_it_does_not_link_says_so() -> None:
    host = widget_linking(frame_system())
    stranger = uuid.uuid4()
    with pytest.raises(Invalid, match=f"widget_linking has no link to product system {stranger}"):
        rebase_links(host, {}, linked=stranger)


def test_rebase_database_takes_the_installed_build(product_system: ProductSystem) -> None:
    installed = product_system.database.model_copy(update={"fingerprint": "a" * 64})
    moved = rebase_database(product_system, installed)
    assert moved.database == installed and moved.processes == product_system.processes
    assert content_hash(moved) != content_hash(product_system)
    with pytest.raises(Invalid, match=f"is on build aaaaaaaaaaaa of {EI!r} already"):
        rebase_database(moved, installed)


def test_rebase_database_onto_another_database_renames_every_reference(
    product_system: ProductSystem,
) -> None:
    other = Database(
        name="other",
        elementary_flows="other-biosphere",
        scheme="olca",
        version="2",
        system_model="cutoff",
        fingerprint="b" * 64,
    )
    moved = rebase_database(product_system, other)
    assert moved.database == other

    def refs(system: ProductSystem) -> list[tuple[str, str, str]]:
        found = [e.input for p in system.processes for e in p.exchanges if e.input is not None]
        found += [
            o.input
            for s in system.scenarios
            for o in s.overrides
            if isinstance(o, ExchangeOverride) and o.input is not None
        ]
        return [(r.kind, getattr(r, "database", ""), getattr(r, "id", "")) for r in found]

    before, after = refs(product_system), refs(moved)
    assert [(k, i) for k, _, i in after] == [(k, i) for k, _, i in before]
    assert {d for k, d, _ in after if k == "background"} == {"other"}
    assert {d for k, d, _ in after if k == "elementary_flow"} == {"other-biosphere"}
    # the scenario's swap to a background dataset names the new database too
    assert ("background", "other", ORGANIC.id) in after


def test_a_parameter_whose_distribution_is_centred_elsewhere_is_refused_naming_the_centre(
    product_system: ProductSystem,
) -> None:
    with pytest.raises(Invalid) as caught:
        set_parameter_space(
            product_system,
            parameters=[
                Parameter(
                    name="waste_rate",
                    value=0.1,
                    uncertainty=Uncertainty(
                        type="lognormal", params={"loc": math.log(0.3), "scale": 0.2}
                    ),
                )
            ],
        )
    message = str(caught.value)
    assert "parameter 'waste_rate' is 0.1 and its lognormal is centred on" in message
    assert f"centre it on 0.1 (loc {math.log(0.1)!r})" in message
    kept = set_parameter_space(
        product_system,
        parameters=[
            Parameter(
                name="waste_rate",
                value=0.1,
                uncertainty=Uncertainty(
                    type="lognormal", params={"loc": math.log(0.1), "scale": 0.2}
                ),
            )
        ],
    )
    assert kept.parameter("waste_rate").uncertainty is not None


def test_an_exchange_whose_distribution_is_centred_elsewhere_is_refused_naming_the_centre(
    product_system: ProductSystem,
) -> None:
    with pytest.raises(Invalid) as caught:
        add_exchange(
            product_system,
            "yarn",
            type="product",
            input=BackgroundRef(database=DATABASE.name, id="polyester"),
            amount=1.0,
            unit="kilogram",
            name="polyester fibre",
            supplier=Supplier(
                name="polyester supply",
                unit="kilogram",
                treats_waste=False,
            ),
            uncertainty=Uncertainty(type="normal", params={"loc": 2.0, "scale": 0.5}),
        )
    message = str(caught.value)
    assert "exchange polyester fibre (cotton yarn) " in message
    assert "is 1.0 and its normal is centred on 2.0; centre it on 1.0" in message


def test_a_new_amount_moves_the_exchanges_distribution_with_it(
    product_system: ProductSystem,
) -> None:
    sewing = product_system.process("tshirt").exchanges[2]
    out, exchange = patch_exchange(product_system, sewing.id, amount=0.6, clear=["formula"])
    assert exchange.amount == 0.6 and exchange.uncertainty is not None
    assert exchange.uncertainty.params == {
        "loc": pytest.approx(math.log(0.6)),
        "scale": 0.2,
    }
    _, unchanged = patch_exchange(out, sewing.id, comment="checked")
    assert unchanged.uncertainty.params["loc"] == pytest.approx(math.log(0.6))


def test_a_distribution_on_an_exchange_reading_an_uncertain_parameter_is_refused(
    product_system: ProductSystem,
) -> None:
    uncertain = set_parameter_space(
        product_system,
        parameters=[
            Parameter(
                name="organic_share",
                value=1.0,
                uncertainty=Uncertainty(type="normal", params={"loc": 1.0, "scale": 0.1}),
            )
        ],
    )
    organic = next(
        e for e in uncertain.process("fabric").exchanges if e.name == "organic cotton yarn"
    )
    with pytest.raises(Invalid) as caught:
        patch_exchange(
            uncertain,
            organic.id,
            uncertainty=Uncertainty(type="normal", params={"loc": 1.1, "scale": 0.1}),
        )
    message = str(caught.value)
    assert f"exchange organic cotton yarn (cotton fabric) {organic.id}" in message
    assert "reads the uncertain parameters ['organic_share']" in message
    assert "an amount takes one spread: remove one of them" in message

    fabric_input = product_system.process("tshirt").exchanges[1]
    through, _ = patch_exchange(product_system, fabric_input.id, formula="fibre_mass")
    spread = set_parameter_space(
        through,
        parameters=[
            Parameter(
                name="waste_rate",
                value=0.1,
                uncertainty=Uncertainty(type="normal", params={"loc": 0.1, "scale": 0.01}),
            )
        ],
    )
    with pytest.raises(Invalid) as caught:
        patch_exchange(
            spread,
            fabric_input.id,
            uncertainty=Uncertainty(type="normal", params={"loc": 0.22, "scale": 0.01}),
        )
    assert "reads the uncertain parameters ['waste_rate']" in str(caught.value)


def test_a_distribution_on_a_parameter_an_uncertain_exchange_reads_is_refused(
    product_system: ProductSystem,
) -> None:
    sewing = product_system.process("tshirt").exchanges[2]
    with pytest.raises(Invalid) as caught:
        set_parameter_space(
            product_system,
            parameters=[
                Parameter(
                    name="elec_per_kg",
                    value=1.5,
                    uncertainty=Uncertainty(type="normal", params={"loc": 1.5, "scale": 0.1}),
                )
            ],
        )
    message = str(caught.value)
    assert f"exchange sewing electricity (cotton t-shirt, assembled) {sewing.id}" in message
    assert "reads the uncertain parameters ['elec_per_kg']" in message


def test_a_case_a_parameters_distribution_cannot_follow_is_refused(
    product_system: ProductSystem,
) -> None:
    centred_on_zero = Uncertainty(type="normal", params={"loc": 0.0, "scale": 0.5})
    spread = set_parameter_space(
        product_system,
        parameters=[Parameter(name="organic_share", value=0.0, uncertainty=centred_on_zero)],
    )
    with pytest.raises(Invalid) as caught:
        set_parameter_space(spread, cases=[Case(name="half", values={"organic_share": 0.5})])
    message = str(caught.value)
    assert "'organic_share'" in message and "case 'half'" in message

    cased = set_parameter_space(
        product_system, cases=[Case(name="half", values={"organic_share": 0.5})]
    )
    with pytest.raises(Invalid) as caught:
        set_parameter_space(
            cased,
            parameters=[Parameter(name="organic_share", value=0.0, uncertainty=centred_on_zero)],
        )
    message = str(caught.value)
    assert "'organic_share'" in message and "case 'half'" in message


TREATS_WASTE = (
    "'Combustion of magazines' treats waste: send waste to it with type waste, and a positive "
    "amount"
)
MAKES_A_PRODUCT = (
    "'aluminium scrap, new' makes a product: take it with type product, avoided where the "
    "process's output replaces it. A material that leaves for recycling in a cut-off database "
    "carries no burden and needs no exchange"
)


def _with_treatment(product_system: ProductSystem) -> tuple[ProductSystem, uuid.UUID]:
    out, _ = add_process(
        product_system,
        code="sink",
        name="scrap treatment",
        unit="kilogram",
        reference_product="scrap",
        treats_waste=True,
    )
    out, waste = add_exchange(
        out, "fabric", type="waste", input=ForegroundRef(code="sink"), amount=0.1
    )
    return out, waste.id


def test_add_process_takes_whether_it_treats_waste(product_system: ProductSystem) -> None:
    out, process = add_process(
        product_system,
        code="sink",
        name="scrap treatment",
        unit="kilogram",
        reference_product="scrap",
        treats_waste=True,
    )
    assert process.treats_waste and out.process("sink").treats_waste


def test_an_exchange_type_must_agree_with_its_background_supplier(
    product_system: ProductSystem,
) -> None:
    with pytest.raises(Invalid) as caught:
        add_exchange(
            product_system,
            "yarn",
            type="product",
            input=COTTON,
            amount=1.0,
            unit="kilogram",
            name="Combustion of magazines",
            supplier=Supplier(
                name="Combustion of magazines",
                unit="kilogram",
                treats_waste=True,
            ),
        )
    assert str(caught.value) == TREATS_WASTE
    with pytest.raises(Invalid) as caught:
        add_exchange(
            product_system,
            "yarn",
            type="waste",
            input=COTTON,
            amount=1.0,
            unit="kilogram",
            name="aluminium scrap, new",
            supplier=Supplier(
                name="aluminium scrap, new",
                unit="kilogram",
                treats_waste=False,
            ),
        )
    assert str(caught.value) == MAKES_A_PRODUCT
    with pytest.raises(Invalid, match="supplier"):
        add_exchange(
            product_system,
            "yarn",
            type="product",
            input=COTTON,
            amount=1.0,
            unit="kilogram",
            name="cotton fibre",
        )


def test_a_new_exchange_is_refused_without_an_id_and_a_production_with_its_remedy(
    product_system: ProductSystem,
) -> None:
    with pytest.raises(Invalid) as caught:
        add_exchange(
            product_system,
            "fabric",
            type="product",
            input=ForegroundRef(code="yarn"),
            amount=-1.0,
        )
    message = str(caught.value)
    assert "cotton yarn (cotton fabric)" in message
    assert not re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", message)
    production = product_system.process("tshirt").exchanges[0]
    with pytest.raises(Invalid) as caught:
        patch_exchange(product_system, production.id, amount=-1.0)
    assert product_system.exchange_named(production.id) in str(caught.value)
    assert (
        "a production amount is positive: a process that takes in a waste says treats_waste"
        in str(caught.value)
    )


def test_a_swap_to_a_foreground_treatment_of_the_same_unit_is_refused_at_add_scenario(
    product_system: ProductSystem,
) -> None:
    out, _ = _with_treatment(product_system)
    yarn = out.process("fabric").exchanges[1]
    with pytest.raises(Invalid, match="'scrap treatment' treats waste"):
        add_scenario(
            out,
            name="to_treatment",
            description="",
            overrides=[ExchangeOverride(exchange_id=yarn.id, input=ForegroundRef(code="sink"))],
        )


def test_an_exchange_type_must_agree_with_its_foreground_supplier(
    product_system: ProductSystem,
) -> None:
    treating = product_system.model_copy(deep=True)
    treating.process("organic_yarn").treats_waste = True
    with pytest.raises(Invalid, match="'organic cotton yarn' treats waste"):
        add_exchange(
            treating,
            "fabric",
            type="product",
            input=ForegroundRef(code="organic_yarn"),
            amount=1.0,
        )
    with pytest.raises(Invalid, match="'cotton yarn' makes a product"):
        add_exchange(
            product_system,
            "fabric",
            type="waste",
            input=ForegroundRef(code="yarn"),
            amount=1.0,
        )


def test_an_exchange_type_must_agree_with_a_linked_system() -> None:
    frame = frame_system()
    frame = frame.model_copy(update={"hash": content_hash(frame)})
    host = widget_linking(frame)
    link = SystemRef(product_system_id=frame.id, at_hash=frame.hash)
    with pytest.raises(Invalid, match="'frame' makes a product"):
        add_exchange(host, "widget", type="waste", input=link, amount=1.0, linked=frame)
    treating = frame.model_copy(deep=True)
    treating.process("frame").treats_waste = True
    treating = treating.model_copy(update={"hash": content_hash(treating)})
    link = SystemRef(product_system_id=treating.id, at_hash=treating.hash)
    with pytest.raises(Invalid, match="'frame' treats waste"):
        add_exchange(host, "widget", type="product", input=link, amount=1.0, linked=treating)


def test_a_scenario_swap_type_must_agree_with_its_foreground_supplier(
    product_system: ProductSystem,
) -> None:
    out, waste_id = _with_treatment(product_system)
    out, _ = add_process(
        out,
        code="burn",
        name="Combustion of magazines",
        unit="kilogram",
        reference_product="magazines",
        treats_waste=True,
    )
    yarn = out.process("fabric").exchanges[1]
    with pytest.raises(Invalid, match="'Combustion of magazines' treats waste"):
        add_scenario(
            out,
            name="burn_yarn",
            description="",
            overrides=[ExchangeOverride(exchange_id=yarn.id, input=ForegroundRef(code="burn"))],
        )
    with pytest.raises(Invalid, match="'cotton yarn' makes a product"):
        add_scenario(
            out,
            name="waste_to_yarn",
            description="",
            overrides=[ExchangeOverride(exchange_id=waste_id, input=ForegroundRef(code="yarn"))],
        )


def test_a_scenario_swap_type_must_agree_with_its_background_supplier(
    product_system: ProductSystem,
) -> None:
    out, waste_id = _with_treatment(product_system)
    yarn = out.process("fabric").exchanges[1]
    with pytest.raises(Invalid, match="'Combustion of magazines' treats waste"):
        add_scenario(
            out,
            name="burn_yarn",
            description="",
            overrides=[
                ExchangeOverride(exchange_id=yarn.id, input=COTTON, name="Combustion of magazines")
            ],
            suppliers={
                COTTON: Supplier(
                    name="Combustion of magazines",
                    unit="kilogram",
                    treats_waste=True,
                )
            },
        )
    with pytest.raises(Invalid, match="'aluminium scrap, new' makes a product"):
        add_scenario(
            out,
            name="waste_to_product",
            description="",
            overrides=[
                ExchangeOverride(exchange_id=waste_id, input=COTTON, name="aluminium scrap, new")
            ],
            suppliers={
                COTTON: Supplier(
                    name="aluminium scrap, new",
                    unit="kilogram",
                    treats_waste=False,
                )
            },
        )


def test_a_negative_amount_is_refused_on_each_type_naming_the_exchange(
    product_system: ProductSystem,
) -> None:
    out, waste_id = _with_treatment(product_system)
    tshirt = out.process("tshirt")
    for exchange_id, remedy in (
        (
            tshirt.exchanges[0].id,
            "a production amount is positive: a process that takes in a waste says treats_waste",
        ),
        (
            tshirt.exchanges[1].id,
            "an amount is positive: type waste sends waste, and avoided credits what the "
            "process's output replaces",
        ),
        (
            waste_id,
            "an amount is positive: type waste sends waste, and avoided credits what the "
            "process's output replaces",
        ),
    ):
        with pytest.raises(Invalid) as caught:
            patch_exchange(out, exchange_id, amount=-5.0, clear=["formula"])
        assert out.exchange_named(exchange_id) in str(caught.value)
        assert str(caught.value).endswith(remedy)


def test_a_negative_formula_is_refused_at_the_base_values(product_system: ProductSystem) -> None:
    fabric_in = product_system.process("tshirt").exchanges[1]
    with pytest.raises(Invalid) as caught:
        patch_exchange(product_system, fabric_in.id, formula="0 - fabric_mass * 10")
    assert product_system.exchange_named(fabric_in.id) in str(caught.value)
    with pytest.raises(Invalid) as caught:
        add_exchange(
            product_system,
            "tshirt",
            type="product",
            input=ForegroundRef(code="yarn"),
            formula="0 - fabric_mass * 10",
        )
    assert "cotton yarn (cotton t-shirt, assembled)" in str(caught.value)


def test_setting_parameters_refuses_turning_a_base_amount_negative(
    product_system: ProductSystem,
) -> None:
    fabric_in = product_system.process("tshirt").exchanges[1]
    with pytest.raises(Invalid) as caught:
        set_parameter_space(
            product_system, parameters=[ParameterPatch(name="fabric_mass", value=-0.5)]
        )
    assert product_system.exchange_named(fabric_in.id) in str(caught.value)
    with pytest.raises(Invalid) as caught:
        add_process(
            product_system,
            code="dye",
            name="dyeing",
            unit="kilogram",
            reference_product="dye",
            production_amount=-5.0,
        )
    assert "cotton t-shirt (dyeing)" in str(caught.value) or "dye (dyeing)" in str(caught.value)


def test_a_net_flow_turns_negative_in_a_case_only(product_system: ProductSystem) -> None:
    system = set_parameter_space(
        product_system,
        parameters=[Parameter(name="collected", value=0.9), Parameter(name="content", value=0.4)],
    )
    production = system.process("tshirt").exchanges[0]
    out, exchange = patch_exchange(system, production.id, formula="collected - content")
    assert exchange.amount == pytest.approx(0.5)
    with pytest.raises(Invalid):
        set_parameter_space(out, parameters=[ParameterPatch(name="content", value=0.9)])
    with pytest.raises(Invalid) as caught:
        set_parameter_space(out, parameters=[ParameterPatch(name="content", value=0.95)])
    assert out.exchange_named(production.id) in str(caught.value)
    cased = set_parameter_space(out, cases=[Case(name="more content", values={"content": 0.95})])
    turned = apply_case(cased, cased.case("more content"))
    assert turned.process("tshirt").exchanges[0].amount == pytest.approx(-0.05)


def test_patching_treats_waste_refuses_consumed_and_swapped_processes(
    product_system: ProductSystem,
) -> None:
    with pytest.raises(Invalid, match="tshirt"):
        patch_process(product_system, "fabric", treats_waste=True)
    free, _ = add_process(
        product_system,
        code="sink",
        name="scrap treatment",
        unit="kilogram",
        reference_product="scrap",
    )
    yarn = free.process("fabric").exchanges[1]
    swapped, _ = add_scenario(
        free,
        name="to_sink",
        description="",
        overrides=[ExchangeOverride(exchange_id=yarn.id, input=ForegroundRef(code="sink"))],
    )
    with pytest.raises(Invalid, match="to_sink"):
        patch_process(swapped, "sink", treats_waste=True)
    patched, process = patch_process(free, "sink", treats_waste=True)
    assert process.treats_waste and not free.process("sink").treats_waste
    assert patched.process("sink").treats_waste


def test_patching_treats_waste_refuses_a_negative_production_written_with_a_sign(
    product_system: ProductSystem,
) -> None:
    free, _ = add_process(
        product_system,
        code="sink",
        name="sink",
        unit="kilogram",
        reference_product="sink",
    )
    production = free.process("sink").exchanges[0]
    production.amount = -1.0
    with pytest.raises(Invalid) as caught:
        patch_process(free, "sink", treats_waste=True)
    message = str(caught.value)
    assert free.exchange_named(production.id) in message
    assert "a production amount is positive" in message and "treats_waste" in message


def test_a_supplier_given_for_a_process_of_the_system_is_refused(
    product_system: ProductSystem,
) -> None:
    with pytest.raises(Invalid, match="background"):
        add_exchange(
            product_system,
            "fabric",
            type="product",
            input=ForegroundRef(code="yarn"),
            amount=1.0,
            supplier=Supplier(name="yarn", unit="kilogram", treats_waste=False),
        )


def test_a_comment_passes_on_a_signed_system_while_an_amount_write_fails(
    product_system: ProductSystem,
) -> None:
    signed = product_system.model_copy(deep=True)
    signed_in = signed.process("fabric").exchanges[2]
    signed_in.amount = -5.0
    other = signed.process("tshirt").exchanges[3]
    out, exchange = patch_exchange(signed, other.id, comment="checked")
    assert exchange.comment == "checked" and out.process("tshirt").exchanges[3].comment == "checked"
    with pytest.raises(Invalid) as caught:
        patch_exchange(signed, other.id, amount=0.001)
    assert signed.exchange_named(signed_in.id) in str(caught.value)
    with pytest.raises(Invalid) as caught:
        add_exchange(
            signed,
            "fabric",
            type="product",
            input=ForegroundRef(code="yarn"),
            amount=1.0,
        )
    assert signed.exchange_named(signed_in.id) in str(caught.value)


FIXTURE_GWP = Method.of(GWP, "kg CO2-Eq", direction=None, caveat=None)
LANDFILL = BackgroundRef(database=FIXTURE_DB, id=FIXTURE_CODES["landfill"])
STEEL = BackgroundRef(database=FIXTURE_DB, id=FIXTURE_CODES["steel"])


def _uid(*parts: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_DNS, "|".join(parts))


def _score(system: ProductSystem, tmp_path: Path) -> float:
    tmp_path.mkdir(parents=True, exist_ok=True)
    calculation = Calculation(fixture_background(tmp_path))
    materialised = materialize(system)
    solution = calculation.solve(
        calculation.foreground(materialised, {}),
        [DemandItem(ref=ForegroundRef(code="main"), amount=1.0)],
    )
    return float(calculation.scores(solution, [FIXTURE_GWP]).values()[0])


def _product_of_a_treatment(
    source: str,
    *,
    amount: float,
    formula: str | None = None,
    uncertainty: Uncertainty | None = None,
    avoided: bool = False,
) -> tuple[ProductSystem, frozenset[BackgroundRef]]:
    co2 = ElementaryFlowRef(database=FIXTURE_BIO, id=FIXTURE_FLOW_IDS["co2"])
    if source == "background":
        target: BackgroundRef | ForegroundRef = LANDFILL
        processes = []
        treating = frozenset({LANDFILL})
    else:
        sink = Process(
            id=_uid("process", "sink"),
            code="sink",
            name="scrap treatment",
            unit="kilogram",
            location="GLO",
            reference_product="scrap",
            treats_waste=True,
            exchanges=[
                Exchange(
                    id=_uid("exchange", "sink", "production"),
                    type="production",
                    name="scrap",
                    amount=1.0,
                    unit="kilogram",
                ),
                Exchange(
                    id=_uid("exchange", "sink", "co2"),
                    type="elementary",
                    name="Carbon dioxide, fossil",
                    amount=1.0,
                    unit="kilogram",
                    input=co2,
                ),
            ],
        )
        target = ForegroundRef(code="sink")
        processes = [sink]
        treating = frozenset()
    main = Process(
        id=_uid("process", source, "main"),
        code="main",
        name="widget",
        unit="unit",
        location="GLO",
        reference_product="widget",
        exchanges=[
            Exchange(
                id=_uid("exchange", source, "main", "production"),
                type="production",
                name="widget",
                amount=1.0,
                unit="unit",
            ),
            Exchange(
                id=_uid("exchange", source, "main", "input"),
                type="product",
                name="scrap sent",
                amount=amount,
                unit="kilogram",
                input=target,
                formula=formula,
                uncertainty=uncertainty,
                avoided=avoided,
            ),
        ],
    )
    system = ProductSystem(
        id=_uid("system", source),
        name=f"{source} treatment input",
        database=FIXTURE_DATABASE,
        processes=[main, *processes],
        parameters=[Parameter(name="rate", value=2.0, unit="")],
        reference_process="main",
    )
    return system, treating


def _negative_spread() -> Uncertainty:
    return Uncertainty(
        type="lognormal", params={"loc": math.log(4.0), "scale": 0.2, "negative": True}
    )


@pytest.mark.parametrize("source", ["background", "foreground"])
def test_worded_turns_a_treatments_negative_product_by_amount_and_spread(
    source: str, tmp_path
) -> None:
    spread = _negative_spread()
    system, treating = _product_of_a_treatment(source, amount=-4.0, uncertainty=spread)
    before = _score(system, tmp_path / "before")
    out = worded(system, treating)
    exchange = out.process("main").exchanges[1]
    assert (exchange.type, exchange.amount, exchange.avoided) == ("waste", 4.0, False)
    assert exchange.uncertainty == spread.scaled(-1.0)
    assert exchange.uncertainty is not None and exchange.uncertainty.centre() == pytest.approx(4.0)
    assert _score(out, tmp_path / "after") == pytest.approx(before)
    assert before != 0.0


@pytest.mark.parametrize("source", ["background", "foreground"])
def test_worded_turns_a_treatments_negative_product_by_formula_and_spread(
    source: str, tmp_path
) -> None:
    spread = _negative_spread()
    system, treating = _product_of_a_treatment(
        source, amount=-4.0, formula="-(2 * rate)", uncertainty=spread
    )
    before = _score(system, tmp_path / "before")
    out = worded(system, treating)
    exchange = out.process("main").exchanges[1]
    assert (exchange.type, exchange.amount) == ("waste", 4.0)
    assert exchange.formula == "2 * rate"
    assert exchange.uncertainty == spread.scaled(-1.0)
    assert _score(out, tmp_path / "after") == pytest.approx(before)


def test_worded_puts_a_minus_around_a_formula_that_is_not_wholly_wrapped() -> None:
    system, treating = _product_of_a_treatment("background", amount=-4.0, formula="-2 * rate")
    out = worded(system, treating)
    assert out.process("main").exchanges[1].formula == "-(-2 * rate)"


@pytest.mark.parametrize("source", ["background", "foreground"])
def test_worded_keeps_an_avoided_mark_as_the_matrix_sign_it_had(source: str) -> None:
    system, treating = _product_of_a_treatment(source, amount=-4.0, avoided=True)
    before = system.process("main").exchanges[1]
    out = worded(system, treating)
    after = out.process("main").exchanges[1]
    assert (after.type, after.amount, after.avoided) == ("waste", 4.0, True)
    assert signed(system.process("main"), before) == signed(out.process("main"), after)


def test_a_negative_production_makes_its_process_treat_waste_positive() -> None:
    spread = _negative_spread()
    sink = Process(
        id=_uid("process", "negative-production"),
        code="sink",
        name="scrap treatment",
        unit="kilogram",
        location="GLO",
        reference_product="scrap",
        exchanges=[
            Exchange(
                id=_uid("exchange", "negative-production", "production"),
                type="production",
                name="scrap",
                amount=-2.0,
                unit="kilogram",
                formula="-(1 * rate)",
                uncertainty=spread,
            )
        ],
    )
    system = ProductSystem(
        id=_uid("system", "negative-production"),
        name="signed production",
        database=FIXTURE_DATABASE,
        processes=[sink],
        parameters=[Parameter(name="rate", value=2.0, unit="")],
        reference_process="sink",
    )
    out = worded(system, frozenset())
    process = out.process("sink")
    production = process.exchanges[0]
    assert process.treats_waste is True
    assert (production.amount, production.formula) == (2.0, "1 * rate")
    assert production.uncertainty == spread.scaled(-1.0)


def test_worded_refuses_any_other_negative_product_by_exchange_name() -> None:
    system, _ = _product_of_a_treatment("background", amount=-3.0)
    system.process("main").exchanges[1].input = STEEL
    with pytest.raises(Invalid, match="scrap sent"):
        worded(system, frozenset())


def test_worded_returns_a_system_that_needs_nothing_equal(product_system: ProductSystem) -> None:
    out = worded(product_system, frozenset())
    assert out == product_system
    assert content_hash(out) == content_hash(product_system)


def _worded_system_with_stories() -> tuple[ProductSystem, frozenset[BackgroundRef]]:
    system, treating = _product_of_a_treatment("background", amount=-8.0, formula="-mass")
    system.parameters = [Parameter(name="mass", value=8.0, unit="")]
    first = system.process("main").exchanges[1]
    second = Exchange(
        id=_uid("exchange", "second"),
        type="product",
        name="second scrap",
        amount=-2.0,
        unit="kilogram",
        input=LANDFILL,
    )
    system.process("main").exchanges.append(second)
    base = base_pin(system)
    system.scenarios = [
        Scenario(
            name="lighter",
            overrides=[ParameterOverride(kind="parameter", name="mass", value=4.0)],
            base_hash=base,
        ),
        Scenario(
            name="less",
            overrides=[ExchangeOverride(kind="exchange", exchange_id=first.id, multiplier=0.5)],
            base_hash=base,
        ),
        Scenario(
            name="stale",
            overrides=[ExchangeOverride(kind="exchange", exchange_id=second.id, multiplier=0.5)],
            base_hash="0" * 64,
        ),
    ]
    return system, treating


def test_worded_repins_current_scenarios_and_leaves_a_stale_one_stale(tmp_path: Path) -> None:
    system, treating = _worded_system_with_stories()
    before = {
        name: _score(apply_variant(system, name), tmp_path / f"before-{name}")
        for name in ("lighter", "less")
    }
    out = worded(system, treating)
    assert out.scenario("lighter").base_hash == base_pin(out)
    assert out.scenario("less").base_hash == base_pin(out)
    assert out.scenario("stale").base_hash == "0" * 64
    for name in ("lighter", "less"):
        resolved = apply_variant(out, name)
        assert _score(resolved, tmp_path / f"after-{name}") == pytest.approx(before[name])
    with pytest.raises(StaleScenario):
        apply_variant(out, "stale")


def test_worded_refuses_a_scenario_amount_on_a_turned_exchange_by_the_sign_sentence() -> None:
    system, treating = _worded_system_with_stories()
    first = system.process("main").exchanges[1]
    system.scenarios.append(
        Scenario(
            name="fixed",
            overrides=[ExchangeOverride(kind="exchange", exchange_id=first.id, amount=3.0)],
            base_hash=base_pin(system),
        )
    )
    with pytest.raises(Invalid) as caught:
        worded(system, treating)
    message = str(caught.value)
    assert "fixed" in message and system.exchange_named(first.id) in message
    assert SIGN_REMEDY in message


def test_worded_allows_a_zero_amount_scenario_on_a_turned_exchange(tmp_path: Path) -> None:
    system, treating = _worded_system_with_stories()
    first = system.process("main").exchanges[1]
    system.scenarios.append(
        Scenario(
            name="zeroed",
            overrides=[ExchangeOverride(kind="exchange", exchange_id=first.id, amount=0.0)],
            base_hash=base_pin(system),
        )
    )
    before = _score(apply_variant(system, "zeroed"), tmp_path / "before-zeroed")
    out = worded(system, treating)
    assert _score(apply_variant(out, "zeroed"), tmp_path / "after-zeroed") == pytest.approx(before)


def test_worded_takes_the_operand_text_of_a_whole_unary_minus() -> None:
    system, treating = _product_of_a_treatment("background", amount=-2.0, formula="-rate")
    out = worded(system, treating)
    assert out.process("main").exchanges[1].formula == "rate"


def test_worded_judges_the_evaluated_amount_of_a_stored_formula() -> None:
    system, _ = _product_of_a_treatment("background", amount=0.0, formula="-rate")
    system.process("main").exchanges[1].input = STEEL
    with pytest.raises(Invalid, match="scrap sent"):
        worded(system, frozenset())


def test_worded_leaves_a_negative_production_of_a_treatment_for_the_refusal() -> None:
    sink = Process(
        id=_uid("process", "signed-treatment"),
        code="sink",
        name="scrap treatment",
        unit="kilogram",
        location="GLO",
        reference_product="scrap",
        treats_waste=True,
        exchanges=[
            Exchange(
                id=_uid("exchange", "signed-treatment", "production"),
                type="production",
                name="scrap",
                amount=-2.0,
                unit="kilogram",
            )
        ],
    )
    system = ProductSystem(
        id=_uid("system", "signed-treatment"),
        name="signed treatment",
        database=FIXTURE_DATABASE,
        processes=[sink],
        reference_process="sink",
    )
    with pytest.raises(Invalid) as caught:
        worded(system, frozenset())
    assert PRODUCTION_REMEDY in str(caught.value)


def _share_system() -> tuple[ProductSystem, frozenset[BackgroundRef]]:
    system, treating = _product_of_a_treatment("background", amount=0.0, formula="-(mass * share)")
    system.parameters = [
        Parameter(name="mass", value=4.0, unit=""),
        Parameter(name="share", value=0.0, unit=""),
    ]
    system.cases = [Case(name="part", values={"share": 0.4})]
    system.scenarios = [
        Scenario(
            name="more",
            overrides=[ParameterOverride(kind="parameter", name="share", value=0.4)],
            base_hash=base_pin(system),
        )
    ]
    return system, treating


def test_worded_turns_a_zero_share_formula_and_scores_as_signed(tmp_path: Path) -> None:
    system, treating = _share_system()
    out = worded(system, treating)
    exchange = out.process("main").exchanges[1]
    assert (exchange.type, exchange.amount, exchange.formula) == ("waste", 0.0, "mass * share")
    assert math.copysign(1.0, exchange.amount) > 0
    assert validate(out, treatments=treating).is_valid
    for variant in (None, "part", "more"):
        signed = system if variant is None else apply_variant(system, variant)
        worded_out = out if variant is None else apply_variant(out, variant)
        assert _score(worded_out, tmp_path / f"worded-{variant}") == pytest.approx(
            _score(signed, tmp_path / f"signed-{variant}")
        )


@pytest.mark.parametrize("amount", [0.0, -0.0])
def test_worded_turns_a_literal_zero_product_of_a_treatment_to_waste(amount: float) -> None:
    system, treating = _product_of_a_treatment("background", amount=amount)
    out = worded(system, treating)
    exchange = out.process("main").exchanges[1]
    assert (exchange.type, exchange.amount) == ("waste", 0.0)
    assert math.copysign(1.0, exchange.amount) > 0
    assert validate(out, treatments=treating).is_valid


def test_worded_leaves_a_positive_zero_product_by_formula_for_validation() -> None:
    system, treating = _product_of_a_treatment("background", amount=0.0, formula="mass * share")
    system.parameters = [
        Parameter(name="mass", value=4.0, unit=""),
        Parameter(name="share", value=0.0, unit=""),
    ]
    out = worded(system, treating)
    exchange = out.process("main").exchanges[1]
    assert (exchange.type, exchange.amount, exchange.formula) == (
        "product",
        0.0,
        "mass * share",
    )
    report = validate(out, treatments=treating)
    assert not report.is_valid
    disagree = next(issue for issue in report.errors if issue.code == "words_disagree")
    assert "scrap sent" in disagree.message and "at 0" in disagree.message


def test_wrong_word_names_a_zero_without_a_minus() -> None:
    wrong = WrongWord(
        owner=None,
        process="main",
        exchange="scrap sent",
        amount=-0.0,
        remedy="send waste to it with type waste",
    )
    assert wrong.named == "main · scrap sent at 0"
