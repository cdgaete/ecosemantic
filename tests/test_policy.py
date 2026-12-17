from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

from ecosemantic.errors import Invalid, NotSupported
from ecosemantic.policy import FILE, Policy, Rule, company_path, read_policy, rules_for, ruling

COMPANY = "company.json"
PERSON = "person.json"


def placed(folder: Path, name: str, fields: dict) -> Path:
    """A policy file of this name under folder, holding these fields as JSON."""
    path = folder / name
    path.write_text(json.dumps(fields), encoding="utf-8")
    return path


def ruled(folder: Path, company: dict | None, person: dict | None) -> tuple:
    """The ruling over two files, an absent one left unplaced, and the two paths."""
    files = []
    for name, fields in ((COMPANY, company), (PERSON, person)):
        files.append(folder / name if fields is None else placed(folder, name, fields))
    return ruling(files[0], files[1]), files[0], files[1]


def test_a_file_is_read_as_the_fields_it_holds(tmp_path):
    path = placed(tmp_path, COMPANY, {"cloud": "bring", "organisations": ["acme"]})
    assert read_policy(path) == Policy(
        bridge=None, cloud="bring", organisations=("acme",), telemetry=None
    )


def test_a_policy_names_no_field_beyond_its_four():
    with pytest.raises(ValidationError):
        Policy.model_validate({"bridge": True, "clouds": "none"})


def test_no_file_placed_is_no_policy(tmp_path):
    assert read_policy(tmp_path / COMPANY) is None


@pytest.mark.parametrize(
    ("company", "person", "value", "source"),
    [
        (False, True, False, "company"),
        (True, False, False, "person"),
        (False, False, False, "company"),
        (True, True, True, "company"),
    ],
)
def test_the_bridge_is_the_stricter_of_the_two(tmp_path, company, person, value, source):
    held, company_file, person_file = ruled(tmp_path, {"bridge": company}, {"bridge": person})
    assert held.bridge.value is value
    assert held.bridge.source == source
    assert held.bridge.path == (company_file if source == "company" else person_file)


@pytest.mark.parametrize(
    ("company", "person", "value", "source"),
    [
        ("none", "send-and-bring", "none", "company"),
        ("bring", "send-and-bring", "bring", "company"),
        ("bring", "none", "none", "person"),
        ("send-and-bring", "bring", "bring", "person"),
        ("send-and-bring", "none", "none", "person"),
        ("none", "none", "none", "company"),
        ("send-and-bring", "send-and-bring", "send-and-bring", "company"),
    ],
)
def test_the_cloud_is_the_stricter_of_the_two(tmp_path, company, person, value, source):
    held, company_file, person_file = ruled(tmp_path, {"cloud": company}, {"cloud": person})
    assert held.cloud.value == value
    assert held.cloud.source == source
    assert held.cloud.path == (company_file if source == "company" else person_file)


def test_a_person_who_asks_for_more_than_the_company_allows_is_held_to_the_company(tmp_path):
    held, company_file, _ = ruled(tmp_path, {"cloud": "bring"}, {"cloud": "send-and-bring"})
    assert held.cloud == Rule("bring", "company", company_file)


@pytest.mark.parametrize(
    ("company", "person", "value", "source"),
    [
        (["acme"], ["acme", "beta"], ["acme"], "company"),
        (["acme", "beta"], ["acme"], ["acme"], "person"),
        (["acme"], ["acme"], ["acme"], "company"),
        (["acme"], None, ["acme"], "company"),
        (None, ["acme"], ["acme"], "person"),
    ],
)
def test_the_organisations_are_those_both_lists_hold(tmp_path, company, person, value, source):
    held, company_file, person_file = ruled(
        tmp_path,
        None if company is None else {"organisations": company},
        None if person is None else {"organisations": person},
    )
    assert held.organisations.value == tuple(value)
    assert held.organisations.source == source
    assert held.organisations.path == (company_file if source == "company" else person_file)


def test_a_list_neither_side_names_is_ruled_by_the_company(tmp_path):
    held, company_file, _ = ruled(
        tmp_path, {"organisations": ["acme", "beta"]}, {"organisations": ["beta", "gamma"]}
    )
    assert held.organisations == Rule(("beta",), "company", company_file)


@pytest.mark.parametrize(
    ("company", "person", "value", "source"),
    [
        (False, True, False, "company"),
        (True, False, False, "person"),
        (False, False, False, "company"),
        (True, True, True, "company"),
    ],
)
def test_telemetry_is_the_stricter_of_the_two(tmp_path, company, person, value, source):
    held, company_file, person_file = ruled(tmp_path, {"telemetry": company}, {"telemetry": person})
    assert held.telemetry.value is value
    assert held.telemetry.source == source
    assert held.telemetry.path == (company_file if source == "company" else person_file)


def test_a_field_neither_side_sets_is_unruled(tmp_path):
    held, _, _ = ruled(tmp_path, {}, {})
    assert held.bridge == Rule(True, "none", None)
    assert held.cloud == Rule("send-and-bring", "none", None)
    assert held.organisations == Rule(None, "none", None)
    assert held.telemetry == Rule(True, "none", None)


def test_no_file_placed_leaves_the_person_alone(tmp_path):
    held, _, person_file = ruled(
        tmp_path,
        None,
        {"bridge": False, "cloud": "bring", "organisations": ["acme"], "telemetry": False},
    )
    assert held.bridge == Rule(False, "person", person_file)
    assert held.cloud == Rule("bring", "person", person_file)
    assert held.organisations == Rule(("acme",), "person", person_file)
    assert held.telemetry == Rule(False, "person", person_file)


def test_no_person_file_leaves_the_company_alone(tmp_path):
    held, company_file, _ = ruled(
        tmp_path,
        {"bridge": False, "cloud": "bring", "organisations": ["acme"], "telemetry": False},
        None,
    )
    assert held.bridge == Rule(False, "company", company_file)
    assert held.cloud == Rule("bring", "company", company_file)
    assert held.organisations == Rule(("acme",), "company", company_file)
    assert held.telemetry == Rule(False, "company", company_file)


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("not-json", "the bridge is off"),
        ("unknown-field", json.dumps({"bridge": True, "clouds": "none"})),
        ("wrong-type", json.dumps({"telemetry": "maybe"})),
        ("wrong-reach", json.dumps({"cloud": "sometimes"})),
    ],
)
def test_a_file_that_cannot_be_read_is_invalid_naming_its_path(tmp_path, name, text):
    path = tmp_path / f"{name}.json"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(Invalid) as refused:
        read_policy(path)
    assert str(path) in str(refused.value)


@pytest.mark.skipif(
    sys.platform == "win32" or os.geteuid() == 0,
    reason="root reads anywhere; chmod does not make a Windows file unreadable",
)
def test_a_file_the_system_refuses_to_read_is_invalid_naming_its_path(tmp_path):
    path = placed(tmp_path, COMPANY, {"bridge": False})
    path.chmod(0o000)
    try:
        with pytest.raises(Invalid) as refused:
            read_policy(path)
        assert str(path) in str(refused.value)
    finally:
        path.chmod(0o600)


def test_a_company_file_that_cannot_be_read_stops_the_ruling(tmp_path):
    path = placed(tmp_path, COMPANY, {"bridge": "maybe"})
    with pytest.raises(Invalid) as refused:
        ruling(path, tmp_path / PERSON)
    assert str(path) in str(refused.value)


def test_a_person_file_that_cannot_be_read_stops_the_ruling(tmp_path):
    path = placed(tmp_path, PERSON, {"bridge": "maybe"})
    with pytest.raises(Invalid) as refused:
        ruling(tmp_path / COMPANY, path)
    assert str(path) in str(refused.value)


def test_the_company_refuses_the_bridge_naming_its_file_and_field(tmp_path):
    held, company_file, _ = ruled(tmp_path, {"bridge": False}, None)
    with pytest.raises(NotSupported) as refused:
        held.allows_bridge()
    assert str(refused.value) == f"{company_file} sets bridge: false; ask your administrator"


def test_the_person_refuses_the_bridge_naming_their_file_and_field(tmp_path):
    held, _, person_file = ruled(tmp_path, {"bridge": True}, {"bridge": False})
    with pytest.raises(NotSupported) as refused:
        held.allows_bridge()
    assert str(refused.value) == f"your own setting in {person_file} sets bridge: false"


def test_the_company_refuses_a_bring_naming_its_file_and_field(tmp_path):
    held, company_file, _ = ruled(tmp_path, {"cloud": "none"}, None)
    with pytest.raises(NotSupported) as refused:
        held.allows_bring()
    assert str(refused.value) == f'{company_file} sets cloud: "none"; ask your administrator'


def test_the_person_refuses_a_bring_naming_their_file_and_field(tmp_path):
    held, _, person_file = ruled(tmp_path, {"cloud": "bring"}, {"cloud": "none"})
    with pytest.raises(NotSupported) as refused:
        held.allows_bring()
    assert str(refused.value) == f'your own setting in {person_file} sets cloud: "none"'


def test_the_company_refuses_a_send_naming_its_file_and_field(tmp_path):
    held, company_file, _ = ruled(tmp_path, {"cloud": "bring"}, None)
    with pytest.raises(NotSupported) as refused:
        held.allows_send("acme")
    assert str(refused.value) == f'{company_file} sets cloud: "bring"; ask your administrator'


def test_the_person_refuses_a_send_naming_their_file_and_field(tmp_path):
    held, _, person_file = ruled(tmp_path, {"cloud": "send-and-bring"}, {"cloud": "bring"})
    with pytest.raises(NotSupported) as refused:
        held.allows_send("acme")
    assert str(refused.value) == f'your own setting in {person_file} sets cloud: "bring"'


def test_the_company_refuses_a_send_to_another_organisation_naming_its_file(tmp_path):
    held, company_file, _ = ruled(
        tmp_path, {"cloud": "send-and-bring", "organisations": ["acme"]}, None
    )
    with pytest.raises(NotSupported) as refused:
        held.allows_send("beta")
    assert (
        str(refused.value) == f'{company_file} sets organisations: ["acme"]; ask your administrator'
    )


def test_the_person_refuses_a_send_to_another_organisation_naming_their_file(tmp_path):
    held, _, person_file = ruled(
        tmp_path,
        {"cloud": "send-and-bring", "organisations": ["acme", "beta"]},
        {"organisations": ["acme"]},
    )
    with pytest.raises(NotSupported) as refused:
        held.allows_send("beta")
    assert str(refused.value) == f'your own setting in {person_file} sets organisations: ["acme"]'


def test_a_ruling_nothing_rules_allows_everything(tmp_path):
    held, _, _ = ruled(tmp_path, {}, {})
    held.allows_bridge()
    held.allows_bring()
    held.allows_send("acme")
    assert held.allows_telemetry() is True


def test_a_ruling_that_sends_and_brings_leaves_a_list_to_its_organisations(tmp_path):
    held, _, _ = ruled(tmp_path, {"cloud": "send-and-bring", "organisations": ["acme"]}, None)
    held.allows_bring()
    held.allows_send("acme")


def test_telemetry_answers_the_bool_the_ruling_carries(tmp_path):
    held, _, _ = ruled(tmp_path, {"telemetry": False}, None)
    assert held.allows_telemetry() is False


def test_the_company_file_sits_where_windows_keeps_it():
    folder = Path("C:/ProgramData")
    assert company_path("win32", lambda: folder) == folder / "EcoSemantic" / "policy.json"


def test_the_company_file_sits_where_macos_keeps_it():
    assert company_path("darwin") == Path("/Library/Application Support/EcoSemantic/policy.json")


def test_the_company_file_sits_where_linux_keeps_it():
    assert company_path("linux") == Path("/etc/ecosemantic/policy.json")


@pytest.mark.skipif(sys.platform != "win32", reason="the shell's ProgramData folder is Windows'")
def test_windows_names_its_program_data_folder_with_no_variable_set(monkeypatch):
    # a client started with the MCP SDK's default environment carries no ProgramData
    monkeypatch.delenv("ProgramData", raising=False)
    monkeypatch.delenv("PROGRAMDATA", raising=False)
    placed = company_path()
    assert placed.name == "policy.json"
    assert placed.parent.name == "EcoSemantic"
    assert placed.parent.parent.is_dir()


def test_a_command_reads_the_companys_file_and_the_one_in_its_data_directory(tmp_path, monkeypatch):
    company = placed(tmp_path, COMPANY, {"telemetry": False})
    data = tmp_path / "data"
    data.mkdir()
    placed(data, FILE, {"telemetry": True})
    monkeypatch.setattr("ecosemantic.policy.company_path", lambda: company)
    held = rules_for(data)
    assert held.telemetry.value is False
    assert held.telemetry.source == "company"
    assert held.telemetry.path == company
    assert held.bridge.value is True and held.bridge.path is None


def test_the_company_file_follows_the_platform_when_it_is_asked(monkeypatch):
    # a test that sets another platform sees that platform's file, as a process on it would
    monkeypatch.setattr(sys, "platform", "darwin")
    assert company_path() == Path("/Library/Application Support/EcoSemantic/policy.json")
