from __future__ import annotations

import pytest

from ecosemantic.conformance.templates import TemplatesConformance
from ecosemantic.ports.templates import TemplatePort
from tests.memory_templates import MemoryTemplates


class TestMemoryTemplates(TemplatesConformance):
    @pytest.fixture
    def templates(self) -> MemoryTemplates:
        return MemoryTemplates()

    def test_satisfies_the_port(self, templates: MemoryTemplates) -> None:
        assert isinstance(templates, TemplatePort)
