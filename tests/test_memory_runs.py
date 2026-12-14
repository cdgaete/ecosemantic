from __future__ import annotations

import pytest

from ecosemantic.conformance.launchers import RunLauncherConformance
from ecosemantic.conformance.runs import RunConformance
from ecosemantic.ports.run import RunPort
from tests.memory_runs import MemoryLauncher, MemoryRuns


class TestMemoryRuns(RunConformance):
    @pytest.fixture
    def runs(self) -> MemoryRuns:
        return MemoryRuns()

    def test_satisfies_the_port(self, runs: MemoryRuns) -> None:
        assert isinstance(runs, RunPort)


class TestMemoryLauncher(RunLauncherConformance):
    @pytest.fixture
    def launcher(self) -> MemoryLauncher:
        return MemoryLauncher()
