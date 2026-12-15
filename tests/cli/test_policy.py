"""The policy command: each field of the ruling, its value, the side that set it and the file, and
a file that cannot be read refusing the command by name."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ecosemantic.cli import main
from ecosemantic.policy import FILE

COMPANY = "company-policy.json"


def placed(folder: Path, name: str, fields: dict) -> Path:
    """A policy file of this name under folder, holding these fields as JSON."""
    path = folder / name
    path.write_text(json.dumps(fields), encoding="utf-8")
    return path


def a_company(monkeypatch: pytest.MonkeyPatch, path: Path) -> Path:
    """Read this machine as one whose administrator placed the company's file at this path."""
    monkeypatch.setattr("ecosemantic.policy.company_path", lambda: path)
    return path


def test_the_command_prints_each_field_its_value_the_side_that_set_it_and_the_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    company = a_company(monkeypatch, placed(tmp_path, COMPANY, {"bridge": False, "cloud": "bring"}))
    data = tmp_path / "data"
    data.mkdir()
    person = placed(data, FILE, {"organisations": ["acme"]})
    assert main(["policy", "--data-dir", str(data)]) == 0
    out = capsys.readouterr().out
    assert out.splitlines() == [
        f"  bridge        off — set by company in {company}",
        f"  cloud         bring — set by company in {company}",
        f"  organisations acme — set by person in {person}",
        "  telemetry     on — not ruled",
        f"Your own {FILE} in {data} can only be stricter.",
    ]


def test_the_command_names_the_company_s_file_with_no_setting_of_the_person_s(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    company = a_company(monkeypatch, placed(tmp_path, COMPANY, {"telemetry": False}))
    data = tmp_path / "data"
    assert main(["policy", "--data-dir", str(data)]) == 0
    out = capsys.readouterr().out
    assert f"  telemetry     off — set by company in {company}" in out.splitlines()
    assert "  bridge        on — not ruled" in out.splitlines()


def test_the_command_answers_each_field_as_the_ruling_holds_it_under_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    company = a_company(monkeypatch, placed(tmp_path, COMPANY, {"bridge": False, "cloud": "bring"}))
    data = tmp_path / "data"
    data.mkdir()
    person = placed(data, FILE, {"organisations": ["acme"]})
    assert main(["policy", "--data-dir", str(data), "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {
        "data_dir": str(data),
        "bridge": {"value": False, "set_by": "company", "file": str(company)},
        "cloud": {"value": "bring", "set_by": "company", "file": str(company)},
        "organisations": {"value": ["acme"], "set_by": "person", "file": str(person)},
        "telemetry": {"value": True, "set_by": "none", "file": None},
    }


def test_a_company_file_that_cannot_be_read_exits_1_naming_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    company = a_company(monkeypatch, tmp_path / COMPANY)
    company.write_text('{"bridge": "sometimes"}', encoding="utf-8")
    assert main(["policy", "--data-dir", str(tmp_path / "data")]) == 1
    err = capsys.readouterr().err
    assert str(company) in err and "cannot be read" in err


def test_a_setting_of_the_person_s_that_cannot_be_read_exits_1_naming_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    a_company(monkeypatch, tmp_path / "absent-company.json")
    data = tmp_path / "data"
    data.mkdir()
    person = data / FILE
    person.write_text('{"cloud": "sometimes"}', encoding="utf-8")
    assert main(["policy", "--data-dir", str(data)]) == 1
    err = capsys.readouterr().err
    assert str(person) in err and "cannot be read" in err
