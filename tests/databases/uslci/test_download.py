"""USLCI's download asks for each pinned file once at its address, with its name and hash, and
translates a client refusal into the core's error."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from lca_data_interface import Downloaded
from lca_data_interface.errors import (
    LcaDataInterfaceError,
    MissingField,
    ServiceError,
    UnexpectedFile,
)

from ecosemantic.databases.uslci.download import Downloads, download
from ecosemantic.databases.uslci.profile import Pin, Profile
from ecosemantic.errors import Conflict, Invalid, Unavailable

INVENTORY = "FLCAC-admin/uslci-content"
METHOD = "Federal_LCA_Commons/IPCC_GWP"
BRIDGED = "Federal_LCA_Commons/US_electricity_baseline"
INVENTORY_COMMIT = "fda1f9603643ed1a0ec5815ddc96a71a7e8b92a6"
METHOD_COMMIT = "f0f90ef2f056be6e1686df0858a57b66ecfa2a62"
BRIDGED_COMMIT = "ac82eb31179a3a59196b8b30bd06e39e593b0261"
INVENTORY_ADDRESS = (
    "https://raw.githubusercontent.com/FLCAC-admin/uslci-content/"
    f"{INVENTORY_COMMIT}/downloads/uslci_v1.2026-09.0_olca2_7_1.zolca"
)
METHOD_ADDRESS = (
    "https://github.com/cdgaete/ecosemantic/releases/download/data-uslci-1.2026-09.0/"
    "Federal_LCA_Commons-IPCC_GWP.zip"
)
BRIDGED_ADDRESS = (
    "https://github.com/cdgaete/ecosemantic/releases/download/data-uslci-1.2026-09.0/"
    "Federal_LCA_Commons-US_electricity_baseline.zip"
)
INVENTORY_CONTENT = b"uslci inventory"
METHOD_CONTENT = b"ipcc gwp"
BRIDGED_CONTENT = b"us electricity baseline"
CONTENTS = {
    INVENTORY_ADDRESS: INVENTORY_CONTENT,
    METHOD_ADDRESS: METHOD_CONTENT,
    BRIDGED_ADDRESS: BRIDGED_CONTENT,
}


def _digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def pinned_profile() -> Profile:
    return Profile(
        version="1.2026-09.0",
        inventory=Pin(
            repository=INVENTORY,
            release="1.2026-09.0",
            commit=INVENTORY_COMMIT,
            sha256=_digest(CONTENTS[INVENTORY_ADDRESS]),
            address=INVENTORY_ADDRESS,
        ),
        methods=(
            Pin(
                repository=METHOD,
                release="1.2026-09.2",
                commit=METHOD_COMMIT,
                sha256=_digest(CONTENTS[METHOD_ADDRESS]),
                address=METHOD_ADDRESS,
            ),
        ),
        unlinked="unlinked-1.2026-09.0.csv",
        left_out="left-out-1.2026-09.0.csv",
        revision=1,
    )


class StubFetch:
    """A fetch over a temporary directory: it writes the bytes a test names per address, records
    every call and raises the refusal a test asks for."""

    def __init__(self, root: Path, contents: dict[str, bytes]) -> None:
        self.root = root
        self.contents = contents
        self.calls: list[tuple[str, str, str]] = []
        self.failed: LcaDataInterfaceError | None = None

    def __call__(self, address: str, name: str, *, sha256: str) -> Downloaded:
        self.calls.append((address, name, sha256))
        if self.failed is not None:
            raise self.failed
        content = self.contents[address]
        path = self.root / name
        path.write_bytes(content)
        return Downloaded(path=path, size=len(content), sha256=_digest(content))


def test_a_download_asks_each_pinned_file_once_at_its_address_name_and_hash(
    tmp_path: Path,
) -> None:
    fetch = StubFetch(tmp_path, CONTENTS)
    bridged = Pin(
        repository=BRIDGED,
        release="1.2026-06.1",
        commit=BRIDGED_COMMIT,
        sha256=_digest(CONTENTS[BRIDGED_ADDRESS]),
        address=BRIDGED_ADDRESS,
    )
    profile = pinned_profile().model_copy(update={"bridged": (bridged,)})

    files = download(profile, fetch)

    assert files == Downloads(
        inventory=tmp_path / "uslci_v1.2026-09.0_olca2_7_1.zolca",
        methods=(tmp_path / "Federal_LCA_Commons-IPCC_GWP.zip",),
        bridged=(tmp_path / "Federal_LCA_Commons-US_electricity_baseline.zip",),
    )
    assert fetch.calls == [
        (INVENTORY_ADDRESS, "uslci_v1.2026-09.0_olca2_7_1.zolca", profile.inventory.sha256),
        (
            BRIDGED_ADDRESS,
            "Federal_LCA_Commons-US_electricity_baseline.zip",
            bridged.sha256,
        ),
        (METHOD_ADDRESS, "Federal_LCA_Commons-IPCC_GWP.zip", profile.methods[0].sha256),
    ]


def test_an_unexpected_file_is_a_conflict_naming_the_address_and_both_hashes(
    tmp_path: Path,
) -> None:
    fetch = StubFetch(tmp_path, CONTENTS)
    profile = pinned_profile()
    expected = profile.inventory.sha256
    received = "0" * 64
    fetch.failed = UnexpectedFile(INVENTORY_ADDRESS, expected, received)

    with pytest.raises(Conflict) as refused:
        download(profile, fetch)

    message = str(refused.value)
    assert INVENTORY_ADDRESS in message
    assert expected in message
    assert received in message
    assert fetch.calls == [(INVENTORY_ADDRESS, "uslci_v1.2026-09.0_olca2_7_1.zolca", expected)]


def test_a_service_error_with_a_404_is_unavailable_naming_the_address(tmp_path: Path) -> None:
    fetch = StubFetch(tmp_path, CONTENTS)
    fetch.failed = ServiceError(f"GET {INVENTORY_ADDRESS}", 404, "Not Found")

    with pytest.raises(Unavailable) as refused:
        download(pinned_profile(), fetch)

    assert INVENTORY_ADDRESS in str(refused.value)
    assert fetch.calls == [
        (
            INVENTORY_ADDRESS,
            "uslci_v1.2026-09.0_olca2_7_1.zolca",
            pinned_profile().inventory.sha256,
        )
    ]


def test_a_response_missing_a_field_is_invalid(tmp_path: Path) -> None:
    fetch = StubFetch(tmp_path, CONTENTS)
    fetch.failed = MissingField(f"GET {INVENTORY_ADDRESS}", "Content-Length")

    with pytest.raises(Invalid, match="Content-Length"):
        download(pinned_profile(), fetch)
