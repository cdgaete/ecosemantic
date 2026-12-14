from __future__ import annotations

from pathlib import Path

import pytest

from ecosemantic.backends.filesystem.reports import (
    REPORTS_DIR,
    VERSIONS_DIR,
    FilesystemReportRecords,
)
from ecosemantic.backends.filesystem.systems import FilesystemSystemRecords
from ecosemantic.conformance.reports import (
    REPORT,
    ReportRecordsConformance,
    ReportsConformance,
    record_of,
    report_of,
)
from ecosemantic.errors import NotFound
from ecosemantic.package.reports import StoredReports
from ecosemantic.ports.reports import ReportPort, ReportRecords, no_report_version


class TestFilesystemReportRecords(ReportRecordsConformance):
    @pytest.fixture
    def report_records(self, tmp_path: Path) -> FilesystemReportRecords:
        return FilesystemReportRecords(tmp_path)

    def test_satisfies_the_port(self, report_records: FilesystemReportRecords) -> None:
        assert isinstance(report_records, ReportRecords)


class TestFilesystemReports(ReportsConformance):
    @pytest.fixture
    def reports(self, tmp_path: Path) -> StoredReports:
        return StoredReports(FilesystemReportRecords(tmp_path))

    def test_satisfies_the_port(self, reports: StoredReports) -> None:
        assert isinstance(reports, ReportPort)


async def test_a_commit_on_a_report_the_store_holds_not_makes_no_lock_file(
    tmp_path: Path,
) -> None:
    records = FilesystemReportRecords(tmp_path)
    record = record_of()
    with pytest.raises(NotFound):
        await records.commit(record, base=1)
    assert not (tmp_path / REPORTS_DIR / f"{record.document.id}.lock").exists()


async def test_a_report_beside_the_systems_is_no_product_system_and_survives_a_sweep(
    tmp_path: Path,
) -> None:
    records = FilesystemReportRecords(tmp_path)
    record = record_of()
    await records.commit(record, base=None)
    systems = FilesystemSystemRecords(tmp_path)
    assert await systems.summaries() == []
    systems.sweep()
    assert await records.get(record.document.id) == record


async def test_a_version_file_past_the_record_is_a_miss(tmp_path: Path) -> None:
    records = FilesystemReportRecords(tmp_path)
    await records.commit(record_of(), base=None)
    versions = tmp_path / REPORTS_DIR / str(REPORT) / VERSIONS_DIR
    versions.mkdir(parents=True, exist_ok=True)
    (versions / "2.json").write_text(report_of().model_dump_json(), encoding="utf-8")
    with pytest.raises(NotFound) as raised:
        await records.version(REPORT, 2)
    assert str(raised.value) == str(no_report_version(REPORT, 2))
