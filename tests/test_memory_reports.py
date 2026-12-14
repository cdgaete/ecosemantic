from __future__ import annotations

import pytest

from ecosemantic.conformance.reports import ReportRecordsConformance, ReportsConformance
from ecosemantic.package.reports import StoredReports
from ecosemantic.ports.reports import ReportPort, ReportRecords
from tests.memory_reports import MemoryReportRecords


class TestMemoryReportRecords(ReportRecordsConformance):
    @pytest.fixture
    def report_records(self) -> MemoryReportRecords:
        return MemoryReportRecords()

    def test_satisfies_the_port(self, report_records: MemoryReportRecords) -> None:
        assert isinstance(report_records, ReportRecords)


class TestMemoryReports(ReportsConformance):
    @pytest.fixture
    def reports(self) -> StoredReports:
        return StoredReports(MemoryReportRecords())

    def test_satisfies_the_port(self, reports: StoredReports) -> None:
        assert isinstance(reports, ReportPort)
