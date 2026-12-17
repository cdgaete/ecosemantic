"""What a company's policy file and the person's own setting let an engine reach: the bridge, the
cloud and its organisations, and telemetry, each with the side that set it."""

from __future__ import annotations

import ctypes
import json
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from ecosemantic.errors import Invalid, NotSupported, field_error

CloudReach = Literal["none", "bring", "send-and-bring"]
Source = Literal["company", "person", "none"]
SIDES: tuple[Source, ...] = ("company", "person")
REACHES: dict[CloudReach, int] = {"none": 0, "bring": 1, "send-and-bring": 2}
UNRULED_REACH: CloudReach = "send-and-bring"
FILE = "policy.json"
WINDOWS_FOLDER = "EcoSemantic"
MACOS_FOLDER = "/Library/Application Support/EcoSemantic"
LINUX_FOLDER = "/etc/ecosemantic"


class Policy(BaseModel):
    """What one policy file sets; a field it leaves out is not ruled by that file."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    bridge: bool | None = None
    cloud: CloudReach | None = None
    organisations: tuple[str, ...] | None = None
    telemetry: bool | None = None


@dataclass(frozen=True)
class Rule[T]:
    """A field's value, the side that set it, and the file it was read from."""

    value: T
    source: Source
    path: Path | None


@dataclass(frozen=True)
class Ruling:
    """What an engine may reach, each field carrying the side that set it."""

    bridge: Rule[bool]
    cloud: Rule[CloudReach]
    organisations: Rule[tuple[str, ...] | None]
    telemetry: Rule[bool]

    def allows_bridge(self) -> None:
        """Refuse where the bridge is ruled out."""
        if not self.bridge.value:
            raise _refused(self.bridge, "bridge")

    def allows_bring(self) -> None:
        """Refuse where the ruling keeps the cloud out entirely."""
        if self.cloud.value == "none":
            raise _refused(self.cloud, "cloud")

    def allows_send(self, organisation: str) -> None:
        """Refuse where sending is ruled out, and where the organisation is not one the ruling
        names."""
        if self.cloud.value != "send-and-bring":
            raise _refused(self.cloud, "cloud")
        held = self.organisations.value
        if held is not None and organisation not in held:
            raise _refused(self.organisations, "organisations")

    def allows_telemetry(self) -> bool:
        """Whether telemetry may be on."""
        return self.telemetry.value

    def allows_telemetry_on(self) -> None:
        """Refuse where telemetry is ruled out."""
        if not self.telemetry.value:
            raise _refused(self.telemetry, "telemetry")


def _refused[T](rule: Rule[T], field: str) -> NotSupported:
    """The refusal a ruled-out field raises, naming the file, the field and the value it holds."""
    value = json.dumps(rule.value)
    if rule.source == "person":
        return NotSupported(f"your own setting in {rule.path} sets {field}: {value}")
    return NotSupported(f"{rule.path} sets {field}: {value}; ask your administrator")


class _Guid(ctypes.Structure):
    """A Windows GUID as the shell's functions take it."""

    _fields_ = [
        ("data1", ctypes.c_uint32),
        ("data2", ctypes.c_uint16),
        ("data3", ctypes.c_uint16),
        ("data4", ctypes.c_ubyte * 8),
    ]


PROGRAM_DATA = _Guid(
    0x62AB5D82, 0xFDC1, 0x4DC3, (ctypes.c_ubyte * 8)(0xA9, 0xDD, 0x07, 0x0D, 0x1D, 0x49, 0x5D, 0x97)
)
"""`FOLDERID_ProgramData`, the known folder Windows keeps machine-wide program data in."""


def program_data() -> Path:
    """The folder Windows keeps machine-wide program data in, as its shell names it: a process a
    client starts with a trimmed environment carries no `ProgramData` variable, and the shell's
    answer does not depend on one."""
    if sys.platform != "win32":
        raise NotSupported("only Windows names a ProgramData folder")
    shell32 = ctypes.WinDLL("shell32")
    ole32 = ctypes.WinDLL("ole32")
    found = ctypes.c_wchar_p()
    answered = shell32.SHGetKnownFolderPath(
        ctypes.byref(PROGRAM_DATA), 0, None, ctypes.byref(found)
    )
    try:
        if answered != 0 or found.value is None:
            raise Invalid(
                f"Windows names no ProgramData folder: SHGetKnownFolderPath answered "
                f"{answered & 0xFFFFFFFF:#010x}"
            )
        return Path(found.value)
    finally:
        ole32.CoTaskMemFree(found)


def company_path(
    platform: str | None = None, windows_folder: Callable[[], Path] = program_data
) -> Path:
    """The file a company's administrator places, wherever the operating system it is asked on
    keeps it, read when called: on Windows under the folder its shell names for machine-wide
    program data."""
    system = sys.platform if platform is None else platform
    if system == "win32":
        return windows_folder() / WINDOWS_FOLDER / FILE
    if system == "darwin":
        return Path(MACOS_FOLDER) / FILE
    return Path(LINUX_FOLDER) / FILE


def read_policy(path: Path) -> Policy | None:
    """The policy a file at this path holds, none where no file is placed; a file that cannot be
    read, is not JSON, or fails validation raises Invalid naming the path and the fault."""
    if not path.is_file():
        return None
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        raise Invalid(f"{path} cannot be read: {error.strerror}") from error
    try:
        return Policy.model_validate_json(text)
    except ValidationError as error:
        raise Invalid(f"{path} cannot be read: {field_error(error)}") from error


def ruling(company: Path, person: Path) -> Ruling:
    """What a company's file and the person's setting rule: for each field the stricter of the two
    holds, and the side whose value stands is named."""
    sides = ((read_policy(company), company), (read_policy(person), person))
    return Ruling(
        bridge=_stricter(sides, lambda policy: policy.bridge, True, _held_by_both),
        cloud=_stricter(sides, lambda policy: policy.cloud, UNRULED_REACH, _smaller_reach),
        organisations=_strict_organisations(sides),
        telemetry=_stricter(sides, lambda policy: policy.telemetry, True, _held_by_both),
    )


def rules_for(data_dir: Path) -> Ruling:
    """What a company's file and the setting in this data directory rule, as one command reads
    them."""
    return ruling(company_path(), data_dir / FILE)


def _stricter[T](
    sides: tuple[tuple[Policy | None, Path], ...],
    held: Callable[[Policy], T | None],
    unruled: T,
    combine: Callable[[T, T], T],
) -> Rule[T]:
    """The stricter of the values the two sides set; a field neither side sets is unruled."""
    set_by = _set_by(sides, held)
    if not set_by:
        return Rule(unruled, "none", None)
    source, value, path = _winner(set_by, combine)
    return Rule(value, source, path)


def _strict_organisations(
    sides: tuple[tuple[Policy | None, Path], ...],
) -> Rule[tuple[str, ...] | None]:
    """The organisations both lists hold; a field neither side sets is unruled."""
    set_by = _set_by(sides, _organisations_of)
    if not set_by:
        return Rule(None, "none", None)
    source, value, path = _winner(set_by, _shared)
    return Rule(value, source, path)


def _organisations_of(policy: Policy) -> tuple[str, ...] | None:
    """The organisations a policy names, none where it names none."""
    return policy.organisations


def _set_by[T](
    sides: tuple[tuple[Policy | None, Path], ...],
    held: Callable[[Policy], T | None],
) -> list[tuple[Source, T, Path]]:
    """Each side that sets the field, as its source, its value and the file it was read from."""
    set_by: list[tuple[Source, T, Path]] = []
    for source, (policy, path) in zip(SIDES, sides, strict=True):
        value = None if policy is None else held(policy)
        if value is not None:
            set_by.append((source, value, path))
    return set_by


def _winner[T](
    set_by: list[tuple[Source, T, Path]], combine: Callable[[T, T], T]
) -> tuple[Source, T, Path]:
    """The stricter value and the side it stands for: the company's where the two agree or the
    company's is already the stricter, the person's where the person's alone is."""
    if len(set_by) == 1:
        return set_by[0]
    (first_source, first, first_path), (second_source, second, second_path) = set_by
    combined = combine(first, second)
    if combined == second and combined != first:
        return second_source, second, second_path
    return first_source, combined, first_path


def _held_by_both(one: bool, other: bool) -> bool:
    """The switch that is on only where both say it is."""
    return one and other


def _smaller_reach(one: CloudReach, other: CloudReach) -> CloudReach:
    """The reach of the two that allows the less."""
    return one if REACHES[one] <= REACHES[other] else other


def _shared(one: tuple[str, ...], other: tuple[str, ...]) -> tuple[str, ...]:
    """The organisations both lists hold, in the first list's order."""
    return tuple(organisation for organisation in one if organisation in other)
