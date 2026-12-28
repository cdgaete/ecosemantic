"""The facts a USLCI release pins: the repositories and the hashes of their files, the lists its
build and validation hold it to, and what a validated run recorded."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field

from ecosemantic.databases import profiles

RELEASES = Path(__file__).parent / "releases"


class Pin(BaseModel):
    """One file a release pins: its repository, commit and release, the address that serves it and
    the SHA-256 it must hash to."""

    model_config = ConfigDict(frozen=True)

    repository: str
    commit: str
    sha256: str
    release: str | None = None
    address: str

    @property
    def name(self) -> str:
        """The last part of the address's path, the name the file is kept under."""
        return urlparse(self.address).path.rsplit("/", 1)[-1]


class Validated(BaseModel):
    """What a validated profile measured: its dataset and category counts, and the largest
    relative difference of its scores against the independent computation's."""

    model_config = ConfigDict(frozen=True)

    datasets: int
    categories: int
    largest_rel_diff_to_independent: float


class Profile(BaseModel):
    """One USLCI release's pinned facts: its inventory, the repositories its bridges link to and its
    methods, the file names of its lists including the exchange order, the revision EcoSemantic
    builds it at and the correction list it records, and the tolerance and counts a validated run
    recorded."""

    model_config = ConfigDict(frozen=True)

    version: str
    inventory: Pin
    methods: tuple[Pin, ...]
    bridged: tuple[Pin, ...] = ()
    unlinked: str
    left_out: str
    exchange_order: str | None = None
    revision: int = Field(ge=1)
    corrections: str | None = None
    tolerance: float | None = None
    validated: Validated | None = None


def versions() -> tuple[str, ...]:
    """The release labels the profiles directory carries, newest first."""
    return profiles.versions(RELEASES)


def chosen(version: str | None) -> str:
    """The release an install takes: the one it names, or the newest a profile pins."""
    return version or versions()[0]


def database_name(version: str) -> str:
    """The name a USLCI release installs under."""
    return f"uslci-{version}"


def recorded(name: str) -> Path | None:
    """The list file a profile names, or nothing when the release has not recorded it yet."""
    return profiles.recorded(RELEASES, name)


def read_profile(version: str) -> Profile:
    """The profile named for a release label; a label without one is not found."""
    return profiles.read_profile(Profile, RELEASES, version)
