"""The USLCI profile pins the release and the method the spec measured, and lists the versions
its releases directory carries."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from ecosemantic.databases.revision import read_corrections
from ecosemantic.databases.uslci import profile as uslci_profile
from ecosemantic.databases.uslci.profile import RELEASES, Pin, read_profile, versions
from ecosemantic.errors import NotFound


def test_the_shipped_profile_pins_the_release_the_spec_measured() -> None:
    profile = read_profile("1.2026-09.0")
    assert profile.inventory == Pin(
        repository="FLCAC-admin/uslci-content",
        release="1.2026-09.0",
        commit="fda1f9603643ed1a0ec5815ddc96a71a7e8b92a6",
        sha256="0ea3d4eddda21d82759d2e43939ea2414e80be07e8b7b45fa888ad73db82f0bb",
        address=(
            "https://raw.githubusercontent.com/FLCAC-admin/uslci-content/"
            "fda1f9603643ed1a0ec5815ddc96a71a7e8b92a6/downloads/"
            "uslci_v1.2026-09.0_olca2_7_1.zolca"
        ),
    )
    assert profile.methods == (
        Pin(
            repository="Federal_LCA_Commons/IPCC_GWP",
            release="1.2026-09.2",
            commit="f0f90ef2f056be6e1686df0858a57b66ecfa2a62",
            sha256="951aaf4bf318a34d54e1b3bf553eac7242f46ca14e96d0ef16b821a4c571b785",
            address=(
                "https://github.com/cdgaete/ecosemantic/releases/download/"
                "data-uslci-1.2026-09.0/Federal_LCA_Commons-IPCC_GWP.zip"
            ),
        ),
    )
    assert profile.bridged == (
        Pin(
            repository="Federal_LCA_Commons/US_electricity_baseline",
            release="1.2026-06.1",
            commit="ac82eb31179a3a59196b8b30bd06e39e593b0261",
            sha256="ad72866d7eb7b007238b5ad0db69731f3f8af8fa4dc101f69408dbf74486fbe8",
            address=(
                "https://github.com/cdgaete/ecosemantic/releases/download/"
                "data-uslci-1.2026-09.0/Federal_LCA_Commons-US_electricity_baseline.zip"
            ),
        ),
    )
    assert (profile.unlinked, profile.left_out) == (
        "unlinked-1.2026-09.0.csv",
        "left-out-1.2026-09.0.csv",
    )
    assert profile.tolerance == 1e-8
    assert profile.validated is not None
    assert (profile.validated.datasets, profile.validated.categories) == (2548, 10)


def test_a_pin_names_the_file_its_address_serves() -> None:
    pin = Pin(
        repository="FLCAC-admin/uslci-content",
        release="1.2026-09.0",
        commit="fda1f9603643ed1a0ec5815ddc96a71a7e8b92a6",
        sha256="0ea3d4eddda21d82759d2e43939ea2414e80be07e8b7b45fa888ad73db82f0bb",
        address=(
            "https://raw.githubusercontent.com/FLCAC-admin/uslci-content/"
            "fda1f9603643ed1a0ec5815ddc96a71a7e8b92a6/downloads/"
            "uslci_v1.2026-09.0_olca2_7_1.zolca"
        ),
    )
    assert pin.name == "uslci_v1.2026-09.0_olca2_7_1.zolca"


def test_a_version_without_a_profile_names_the_versions_carried() -> None:
    with pytest.raises(NotFound) as missing:
        read_profile("0.0")
    assert "0.0" in str(missing.value)
    assert "1.2026-09.0" in str(missing.value)


def test_versions_are_newest_first(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    shipped = (RELEASES / "1.2026-09.0.yaml").read_text(encoding="utf-8")
    (tmp_path / "1.2026-09.0.yaml").write_text(shipped, encoding="utf-8")
    later = yaml.safe_load(shipped)
    later["version"] = "1.2027-01.0"
    (tmp_path / "1.2027-01.0.yaml").write_text(yaml.safe_dump(later), encoding="utf-8")
    # the releases directory also holds the two lists, which are not versions
    (tmp_path / "unlinked-1.2026-09.0.csv").write_text("", encoding="utf-8")
    monkeypatch.setattr(uslci_profile, "RELEASES", tmp_path)
    assert versions() == ("1.2027-01.0", "1.2026-09.0")


AVERAGE_BOARD = "c245a252-0860-41d2-9789-802bab7984ab"
RECYCLED_BOARD = "12ba204b-7438-49df-abbb-b8cbe817927e"


def test_both_containerboards_say_which_of_their_emissions_is_biogenic() -> None:
    profile = read_profile("1.2026-09.0")
    assert profile.corrections is not None
    noted = {
        correction.id: correction
        for correction in read_corrections(RELEASES / profile.corrections)
        if correction.entity == "Process"
    }

    assert set(noted) == {AVERAGE_BOARD, RECYCLED_BOARD}
    for correction in noted.values():
        assert correction.field == "description"
        # the publisher's text stands whole before the note, its own line ends included
        assert "\r\n" in correction.published
        note = correction.corrected.removeprefix(correction.published)
        assert note != correction.corrected
        assert note.startswith("\r\n\r\nEcoSemantic's note, not the publisher's: ")
        assert "NCASI (2017), Table 19" in note
    assert "The larger is the biogenic one" in noted[AVERAGE_BOARD].corrected
    assert "The smaller is the biogenic one" in noted[RECYCLED_BOARD].corrected


def test_a_release_whose_notes_grew_is_a_revision_of_its_own() -> None:
    assert read_profile("1.2026-09.0").revision == 2
