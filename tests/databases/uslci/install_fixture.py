"""The fixture's release served at its pinned addresses, with the profile that pins it and the two
lists it records, for the source's preparation and the command that runs it."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from lca_data_interface import Downloaded
from lca_data_interface.errors import LcaDataInterfaceError

from ecosemantic.databases.lists import (
    LeftOutRow,
    UnlinkedRow,
    write_left_out,
    write_unlinked,
)
from ecosemantic.databases.uslci.profile import Pin, Profile
from tests.databases.uslci_fixture import (
    EXPECTED,
    FLOW_NAMES,
    INVENTORY_NAME,
    METHOD_NAME,
    PROCESS_IDS,
    UNLINKED_CATEGORY,
    _flow_id,
    write_inventory,
    write_method,
)

VERSION = "1.2026-09.0"
INVENTORY_REPOSITORY = "FLCAC-admin/uslci-content"
INVENTORY_RELEASE = "1.2026-09.0"
INVENTORY_COMMIT = "a" * 40
INVENTORY_ADDRESS = f"https://example.test/downloads/{INVENTORY_NAME}"
METHOD_REPOSITORY = "Federal_LCA_Commons/IPCC_GWP"
METHOD_RELEASE = "1.2026-09.2"
METHOD_COMMIT = "b" * 40
METHOD_ADDRESS = f"https://example.test/downloads/{METHOD_NAME}"


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@dataclass
class StubFetch:
    """A fetch serving the files a test wrote by their address, recording every call."""

    files: dict[str, Path]
    calls: list[tuple[str, str, str]] = field(default_factory=list)
    failed: LcaDataInterfaceError | None = None
    answered: str | None = None

    def __call__(self, address: str, name: str, *, sha256: str) -> Downloaded:
        self.calls.append((address, name, sha256))
        if self.failed is not None:
            raise self.failed
        path = self.files[address]
        return Downloaded(
            path=path,
            size=path.stat().st_size,
            sha256=self.answered or _digest(path),
        )


def unlinked_rows() -> tuple[UnlinkedRow, ...]:
    """The unlinked inputs the build leaves, from the fixture's own names, in the order the list is
    read in."""
    rows = tuple(
        UnlinkedRow(
            process_id=PROCESS_IDS[row["process"]],
            process_name=row["process"],
            flow_id=_flow_id(row["flow"]),
            flow_name=FLOW_NAMES[row["flow"]],
            flow_category=UNLINKED_CATEGORY,
            provider_id=None,
        )
        for row in EXPECTED["unlinked"]
    )
    return tuple(sorted(rows, key=lambda row: row.key))


def left_out_rows() -> tuple[LeftOutRow, ...]:
    """The exchanges the build leaves out, keyed by their own ids."""
    return tuple(
        LeftOutRow(
            process_id=PROCESS_IDS[row["process"]],
            process_name=row["process"],
            exchange_id=row["exchange"],
            flow_id=_flow_id(row["flow"]),
            flow_name=FLOW_NAMES[row["flow"]],
            what=row["what"],
            reason=row["reason"],
        )
        for row in EXPECTED["left_out"]
    )


def fixture_release(
    tmp_path: Path, *, drop_unlinked: bool = False, drop_left_out: bool = False
) -> tuple[StubFetch, Profile, Path]:
    """The fixture's two packages served by a stub fetch, a profile pinning the addresses and
    hashes it serves, and a profiles directory recording that profile and the fixture's two lists,
    one row shorter when asked."""
    inventory = write_inventory(tmp_path / INVENTORY_NAME)
    method = write_method(tmp_path / METHOD_NAME)
    served = StubFetch({INVENTORY_ADDRESS: inventory, METHOD_ADDRESS: method})
    profile = Profile(
        version=VERSION,
        inventory=Pin(
            repository=INVENTORY_REPOSITORY,
            release=INVENTORY_RELEASE,
            commit=INVENTORY_COMMIT,
            sha256=_digest(inventory),
            address=INVENTORY_ADDRESS,
        ),
        methods=(
            Pin(
                repository=METHOD_REPOSITORY,
                release=METHOD_RELEASE,
                commit=METHOD_COMMIT,
                sha256=_digest(method),
                address=METHOD_ADDRESS,
            ),
        ),
        unlinked=f"unlinked-{VERSION}.csv",
        left_out=f"left-out-{VERSION}.csv",
        revision=1,
    )
    released = tmp_path / "releases"
    released.mkdir()
    (released / f"{VERSION}.yaml").write_text(
        yaml.safe_dump(profile.model_dump(mode="json"), sort_keys=False), encoding="utf-8"
    )
    unlinked, left_out = unlinked_rows(), left_out_rows()
    write_unlinked(released / profile.unlinked, unlinked[1:] if drop_unlinked else unlinked)
    write_left_out(released / profile.left_out, left_out[1:] if drop_left_out else left_out)
    return served, profile, released
