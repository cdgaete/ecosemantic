from __future__ import annotations

import uuid
from pathlib import Path

import pytest

from ecosemantic.backends.filesystem import records as records_module
from ecosemantic.backends.filesystem.records import VERSIONS_DIR
from ecosemantic.backends.filesystem.systems import FilesystemSystemRecords
from ecosemantic.backends.filesystem.templates import (
    TEMPLATE_FILE,
    TEMPLATES_DIR,
    FilesystemTemplates,
)
from ecosemantic.conformance.templates import (
    ALPHA,
    ALPHA_OTHER,
    TEMPLATE,
    TemplatesConformance,
    committed,
    entry_of,
    template_of,
)
from ecosemantic.errors import NotFound
from ecosemantic.ports.templates import StoredTemplate, TemplatePort


class TestFilesystemTemplates(TemplatesConformance):
    @pytest.fixture
    def templates(self, tmp_path: Path) -> FilesystemTemplates:
        return FilesystemTemplates(tmp_path)

    def test_satisfies_the_port(self, templates: FilesystemTemplates) -> None:
        assert isinstance(templates, TemplatePort)


async def test_two_stores_over_one_root_commit_in_turn_and_both_logs_stand_whole(
    tmp_path: Path,
) -> None:
    first_store = FilesystemTemplates(tmp_path)
    second_store = FilesystemTemplates(tmp_path)
    alpha_first = StoredTemplate(document=template_of(ALPHA, name="Alpha"), log=[entry_of(1)])
    await first_store.commit(alpha_first, base=None)
    alpha_second = StoredTemplate(
        document=template_of(ALPHA, name="Alpha revised"),
        log=[entry_of(1), entry_of(2)],
    )
    await second_store.commit(alpha_second, base=1)
    beta_first = StoredTemplate(document=template_of(ALPHA_OTHER, name="Beta"), log=[entry_of(1)])
    await second_store.commit(beta_first, base=None)
    beta_second = StoredTemplate(
        document=template_of(ALPHA_OTHER, name="Beta revised"),
        log=[entry_of(1), entry_of(2)],
    )
    await first_store.commit(beta_second, base=1)
    assert await first_store.get(ALPHA) == alpha_second
    assert await second_store.get(ALPHA_OTHER) == beta_second
    assert [entry.seq for entry in (await second_store.get(ALPHA)).log] == [1, 2]
    assert [entry.seq for entry in (await first_store.get(ALPHA_OTHER)).log] == [1, 2]


async def test_a_folder_of_templates_leaves_system_records_listing_what_it_did(
    tmp_path: Path,
) -> None:
    templates = FilesystemTemplates(tmp_path)
    record = committed(template_of())
    await templates.commit(record, base=None)
    systems = FilesystemSystemRecords(tmp_path)
    assert await systems.summaries() == []
    systems.sweep()
    assert await templates.get(TEMPLATE) == record


async def test_a_revision_file_is_on_disk_before_the_record_names_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    templates = FilesystemTemplates(tmp_path)
    record = committed(template_of())
    written: list[Path] = []
    write_whole = records_module.write_whole

    def recording(path: Path, content: bytes) -> None:
        written.append(path)
        write_whole(path, content)

    monkeypatch.setattr(records_module, "write_whole", recording)
    await templates.commit(record, base=None)
    version = tmp_path / TEMPLATES_DIR / str(TEMPLATE) / VERSIONS_DIR / "1.json"
    held = tmp_path / TEMPLATES_DIR / str(TEMPLATE) / TEMPLATE_FILE
    assert version in written and held in written
    assert written.index(version) < written.index(held)
    assert version.is_file() and held.is_file()


def test_the_template_store_names_its_folders_and_files() -> None:
    assert (TEMPLATES_DIR, TEMPLATE_FILE, VERSIONS_DIR) == (
        "templates",
        "template.json",
        "versions",
    )


async def test_a_commit_on_a_template_the_store_holds_not_makes_no_lock_file(
    tmp_path: Path,
) -> None:
    templates = FilesystemTemplates(tmp_path)
    record = committed(template_of())
    with pytest.raises(NotFound):
        await templates.commit(record, base=1)
    assert not (tmp_path / TEMPLATES_DIR / f"{TEMPLATE}.lock").exists()


async def test_a_sweep_removes_the_lock_of_a_template_the_store_holds_not(
    tmp_path: Path,
) -> None:
    templates = FilesystemTemplates(tmp_path)
    orphan = uuid.uuid4()
    folder = tmp_path / TEMPLATES_DIR
    folder.mkdir(parents=True)
    (folder / f"{orphan}.lock").write_text("", encoding="utf-8")
    templates.sweep()
    assert not (folder / f"{orphan}.lock").exists()
