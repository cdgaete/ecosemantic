"""The command line asks nothing for the country and shows whether it is sent."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from ecosemantic import cli, telemetry
from ecosemantic.cli import main


class Terminal(io.StringIO):
    """A stream that says it is a terminal."""

    def isatty(self) -> bool:
        return True


@pytest.fixture(autouse=True)
def counted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ECOSEMANTIC_TELEMETRY", raising=False)
    monkeypatch.delenv("DO_NOT_TRACK", raising=False)
    monkeypatch.setattr(telemetry, "country_here", lambda environ: "CL", raising=False)


def typed(monkeypatch: pytest.MonkeyPatch, text: str) -> Terminal:
    """A terminal at which the person types the text; what is asked of them."""
    asked = Terminal()
    monkeypatch.setattr("sys.stdin", Terminal(text))
    monkeypatch.setattr("sys.stderr", asked)
    return asked


def answer(data: Path) -> object:
    path = data / telemetry.FILE
    return json.loads(path.read_text(encoding="utf-8")).get("country") if path.exists() else None


@pytest.fixture
def installed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An install with one chatbot to connect, its data under the test's own directory."""
    monkeypatch.setattr(cli, "found", lambda: ["claude-desktop"])
    monkeypatch.setattr(cli, "connect", lambda client, workspace, command: {})
    monkeypatch.setattr(cli, "directories", lambda data, systems: (tmp_path, tmp_path))
    monkeypatch.setattr(cli, "init_text", lambda answer: "done")
    return tmp_path


@pytest.mark.parametrize(
    "argv", [["telemetry", "on"], ["telemetry", "on", "--json"], ["init"], ["init", "--json"]]
)
def test_nothing_is_asked_at_a_terminal(
    installed: Path, monkeypatch: pytest.MonkeyPatch, argv: list[str]
) -> None:
    asked = typed(monkeypatch, "y\n")
    assert main(argv) == 0
    assert asked.getvalue() == ""
    assert answer(installed) is None


@pytest.mark.parametrize(
    ("held", "shown"),
    [
        ({}, "CL, sent with the counts"),
        ({"country": "yes"}, "CL, sent with the counts"),
        ({"country": "no"}, "CL, not sent: this install answered no"),
        ({"choice": "off"}, "CL, not sent"),
    ],
)
def test_telemetry_shows_the_country_and_whether_it_is_sent(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], held: dict[str, str], shown: str
) -> None:
    (tmp_path / telemetry.FILE).write_text(json.dumps(held), encoding="utf-8")
    assert main(["telemetry", "--data-dir", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert shown in out
    if held == {"choice": "off"}:
        assert "answered no" not in out


def test_telemetry_json_answers_whether_the_country_is_sent(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["telemetry", "--json", "--data-dir", str(tmp_path)]) == 0
    answered = json.loads(capsys.readouterr().out)
    assert answered["country_sent"] is True
    assert "country_answer" not in answered


def test_no_country_found_is_shown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(telemetry, "country_here", lambda environ: None, raising=False)
    assert main(["telemetry", "--data-dir", str(tmp_path)]) == 0
    assert "none found in the" in capsys.readouterr().out


def test_init_with_a_broken_telemetry_file_still_connects(
    installed: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (installed / telemetry.FILE).write_text("{", encoding="utf-8")
    asked = typed(monkeypatch, "y\n")
    assert main(["init"]) == 0
    assert asked.getvalue() == ""


def test_init_json_answers_next(installed: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["init", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["next"]
