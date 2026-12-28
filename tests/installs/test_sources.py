from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import cast

import lca_data_interface
import pytest
from ecoinvent_interface import EcoinventRelease

from ecosemantic.compute.accounts import missing
from ecosemantic.conformance.background import served_build
from ecosemantic.databases.bafu import profile as bafu_profile
from ecosemantic.databases.bafu import setup as bafu_setup
from ecosemantic.databases.ecoinvent.download import ReleaseClient
from ecosemantic.databases.ecoinvent.profile import Profile, pinned
from ecosemantic.databases.ecoinvent.release import SystemModel
from ecosemantic.databases.ecoinvent.setup import Prepared
from ecosemantic.databases.ecoinvent.validate import Validation
from ecosemantic.errors import Invalid, Unavailable
from ecosemantic.installs import sources
from ecosemantic.installs.sources import database_of, install_source
from ecosemantic.installs.supervisor import LocalInstaller
from ecosemantic.package.background import read_background
from ecosemantic.ports.types import (
    Account,
    InstallDraft,
    InstallProgress,
    InstallTerms,
    Reporter,
)
from tests.databases.bafu.test_download import CITATION as BAFU_CITATION
from tests.databases.bafu.test_download import INVENTORY_UUID as BAFU_INVENTORY_UUID
from tests.databases.bafu.test_setup import fixture_release
from tests.databases.bafu.test_setup import session_for as bafu_session
from tests.openlca_fixture import NAME, build_package
from tests.package.conftest import AGENT


def _quiet(_progress: InstallProgress) -> None:
    return None


def _openlca(tmp_path: Path) -> InstallDraft:
    return InstallDraft(
        source="openlca",
        actor=AGENT,
        version="1",
        system_model="unit process",
        package=str(build_package(tmp_path / "fixture.zip")),
        name=NAME,
        drop_unlinked=True,
    )


def test_database_of_answers_the_name_the_installer_answers(tmp_path: Path) -> None:
    drafts = [
        InstallDraft(
            source="openlca",
            actor=AGENT,
            version="1",
            system_model="unit process",
            package="fixture.zip",
            name=NAME,
        ),
        InstallDraft(source="uslci", actor=AGENT),
        InstallDraft(source="bafu", actor=AGENT),
        InstallDraft(source="ecoinvent", actor=AGENT, version="3.12", system_model="cutoff"),
    ]
    installer = LocalInstaller(tmp_path / "data")

    assert [database_of(draft) for draft in drafts] == [
        installer.database(draft) for draft in drafts
    ]


def test_install_source_installs_the_fixture_package_and_answers_its_summary(
    tmp_path: Path,
) -> None:
    data = tmp_path / "data"
    data.mkdir()

    summary = install_source(data, _openlca(tmp_path), None, _quiet)

    assert isinstance(summary, dict)
    assert summary["database"] == NAME
    assert summary["datasets"] == 6
    assert [row["flow"] for row in summary["cut_off"]] == ["imported part"]
    assert summary["cut_off"][0]["reason"] == "its provider is not in the package"
    assert (served_build(Path(str(summary["directory"]))) / "catalog.duckdb").is_file()


def test_an_install_reports_the_cas_values_it_set_aside(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    draft = InstallDraft(
        source="openlca",
        actor=AGENT,
        version="1",
        system_model="unit process",
        package=str(
            build_package(
                tmp_path / "cas.zip",
                cas={"co2": "000124-38-9", "ch4": "n.a.", "water": "7732190"},
            )
        ),
        name=NAME,
        drop_unlinked=True,
    )

    summary = install_source(data, draft, None, _quiet)

    assert summary["cas_set_aside"] == 2


def test_an_unknown_compartment_refuses_a_persons_package(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    draft = InstallDraft(
        source="openlca",
        actor=AGENT,
        version="1",
        system_model="unit process",
        package=str(
            build_package(
                tmp_path / "social.zip",
                extra_flows={
                    "land": ("Land use, social", "Elementary flows/Social issues/unspecified"),
                    "noise": ("Noise, social", "Elementary flows/Social issues/unspecified"),
                },
            )
        ),
        name=NAME,
        drop_unlinked=True,
    )

    with pytest.raises(Invalid) as raised:
        install_source(data, draft, None, _quiet)

    assert "compartment 'Social issues/unspecified' (2 rows)" in str(raised.value)
    assert not (data / "databases").exists()


def test_install_source_reports_installing_last(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    steps: list[InstallProgress] = []

    install_source(data, _openlca(tmp_path), None, steps.append)

    assert [progress.step for progress in steps][-1] == "installing"


def test_a_source_needing_an_account_is_refused_naming_the_terminal_and_the_variables(
    tmp_path: Path,
) -> None:
    draft = InstallDraft(source="ecoinvent", actor=AGENT, version="3.12", system_model="cutoff")

    with pytest.raises(Unavailable) as raised:
        install_source(tmp_path / "data", draft, None, _quiet)

    assert str(raised.value) == "ecoinvent needs an account"
    assert raised.value.hint == missing("ecoinvent")
    assert "EI_USERNAME and EI_PASSWORD" in (raised.value.hint or "")
    assert "in a terminal" in (raised.value.hint or "")
    assert "Databases editor" not in (raised.value.hint or "")
    assert not (tmp_path / "data").exists()


def test_bafu_without_accept_terms_answers_its_terms_and_installs_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    server, _profile, recorded = fixture_release(tmp_path)
    monkeypatch.setattr(bafu_profile, "RELEASES", recorded)
    monkeypatch.setattr(bafu_setup, "NexusSession", bafu_session(server))
    data = tmp_path / "data"
    draft = InstallDraft(source="bafu", actor=AGENT)

    answer = install_source(data, draft, Account(username="u", password="p"), _quiet)

    assert answer == InstallTerms(
        licence=str(tmp_path / "downloads" / f"{BAFU_INVENTORY_UUID}-licence.txt"),
        citation=BAFU_CITATION,
    )
    assert not data.exists()
    assert list((tmp_path / "downloads").glob("*.zip")) == []


def test_ecoinvent_installs_the_release_a_profile_pins_with_the_account_s_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    package = build_package(tmp_path / "fixture.zip")
    imported = dataclasses.replace(
        read_background(package, NAME, foreground=frozenset()), unlinked=[]
    )
    prepared = Prepared(
        bundle=package,
        imported=imported,
        name="ecoinvent-3.12-cutoff",
        validation=Validation(
            counts={},
            largest_rel_diff={},
            mismatches=[],
            unreferenced=[],
            seconds={},
            saved_bytes=0,
        ),
    )
    asked: dict[str, object] = {}

    def prepare(
        version: str,
        system_model: SystemModel,
        client: ReleaseClient,
        profile: Profile,
        work: Path,
        report: Reporter,
    ) -> Prepared:
        logged_in = cast(EcoinventRelease, client)
        asked.update(
            version=version,
            system_model=system_model,
            profile=profile,
            account=(logged_in.username, logged_in.password),
        )
        return prepared

    monkeypatch.setattr(sources, "prepare_ecoinvent", prepare)
    data = tmp_path / "data"
    data.mkdir()
    draft = InstallDraft(source="ecoinvent", actor=AGENT, version="3.12", system_model="cutoff")

    summary = install_source(data, draft, Account(username="someone", password="secret"), _quiet)

    assert asked == {
        "version": "3.12",
        "system_model": "cutoff",
        "profile": pinned("3.12", "cutoff"),
        "account": ("someone", "secret"),
    }
    assert isinstance(summary, dict) and summary["database"] == NAME
    assert (served_build(Path(str(summary["directory"]))) / "catalog.duckdb").is_file()


def test_an_install_downloads_into_the_data_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import os

    import lca_data_interface

    monkeypatch.delenv("LCA_DATA_INTERFACE_CACHE", raising=False)
    seen: list[Path] = []

    def record(data_dir: Path, draft: InstallDraft, report: object) -> dict[str, object]:
        seen.append(lca_data_interface.cache_dir())
        return {}

    monkeypatch.setattr(sources, "_uslci", record)
    install_source(tmp_path, InstallDraft(source="uslci", actor=AGENT), None, _quiet)
    assert seen == [tmp_path / "downloads"]
    assert "LCA_DATA_INTERFACE_CACHE" not in os.environ


def test_an_install_keeps_a_download_cache_the_person_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import lca_data_interface

    named = tmp_path / "elsewhere"
    monkeypatch.setenv("LCA_DATA_INTERFACE_CACHE", str(named))
    seen: list[Path] = []

    def record(data_dir: Path, draft: InstallDraft, report: object) -> dict[str, object]:
        seen.append(lca_data_interface.cache_dir())
        return {}

    monkeypatch.setattr(sources, "_uslci", record)
    install_source(tmp_path, InstallDraft(source="uslci", actor=AGENT), None, _quiet)
    assert seen == [named]


def test_uslci_install_passes_the_download_file_the_module_holds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[object] = []

    def fetch(address: str, name: str, *, sha256: str) -> object:
        return None

    class Stop(Exception):
        pass

    def prepare(profile: object, passed: object, work: Path, report: Reporter) -> object:
        seen.append(passed)
        raise Stop

    monkeypatch.setattr(lca_data_interface, "download_file", fetch)
    monkeypatch.setattr(sources, "prepare_uslci", prepare)
    with pytest.raises(Stop):
        install_source(tmp_path / "data", InstallDraft(source="uslci", actor=AGENT), None, _quiet)

    assert seen == [fetch]
