"""What a report, or the template it takes, states about how its look draws."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator

from ecosemantic.model.entities import named
from ecosemantic.ports.brand import Colour

TextSize = Literal["small", "normal", "large"]
Spacing = Literal["narrow", "normal", "wide"]
Paper = Literal["a4", "letter"]


class LookSettings(BaseModel):
    """What a report, or the template it takes, states about how its look draws. A field left
    None states nothing, and what stands under it draws."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    text_size: TextSize | None = None
    margins: Spacing | None = None
    spacing: Spacing | None = None
    paper: Paper | None = None
    primary: Colour | None = None
    accent: Colour | None = None
    contents: bool | None = None
    section_page: bool | None = None
    appendix: str | None = None

    @field_validator("appendix")
    @classmethod
    def _appendix_is_a_group_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return named(value, "a group id")


def settled(own: LookSettings, under: LookSettings) -> LookSettings:
    """Each field own states, and the one of under where it states none."""
    fields = {
        name: getattr(own, name) if getattr(own, name) is not None else getattr(under, name)
        for name in LookSettings.model_fields
    }
    return LookSettings(**fields)
