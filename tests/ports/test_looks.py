from __future__ import annotations

import pytest
from pydantic import ValidationError

from ecosemantic.ports.looks import LookSettings, settled

OWN: dict[str, object] = {
    "text_size": "large",
    "margins": "wide",
    "spacing": "wide",
    "paper": "letter",
    "primary": "#222222",
    "accent": "#444444",
    "contents": True,
    "section_page": True,
    "appendix": "second",
}
UNDER: dict[str, object] = {
    "text_size": "small",
    "margins": "narrow",
    "spacing": "narrow",
    "paper": "a4",
    "primary": "#111111",
    "accent": "#333333",
    "contents": False,
    "section_page": False,
    "appendix": "first",
}


def test_settled_keeps_each_own_field_and_takes_the_rest_from_under() -> None:
    own = LookSettings(text_size="large", primary="#222222")
    under = LookSettings(paper="letter", margins="wide")
    assert settled(own, under) == LookSettings(
        text_size="large",
        margins="wide",
        paper="letter",
        primary="#222222",
    )


def test_settled_keeps_a_false_stated_over_a_true() -> None:
    assert settled(LookSettings(contents=False), LookSettings(contents=True)).contents is False


def test_settled_answers_every_field_of_look_settings_from_own_or_under() -> None:
    assert set(OWN) == set(UNDER) == set(LookSettings.model_fields)
    for name in LookSettings.model_fields:
        own = LookSettings(**{name: OWN[name]})
        under = LookSettings(**{name: UNDER[name]})
        assert getattr(settled(own, under), name) == OWN[name]
        assert getattr(settled(LookSettings(), under), name) == UNDER[name]
        assert all(
            getattr(settled(own, LookSettings()), field) is None
            for field in LookSettings.model_fields
            if field != name
        )


@pytest.mark.parametrize(
    "kwargs",
    [
        {"primary": "#FFF"},
        {"primary": "red"},
        {"text_size": "huge"},
        {"appendix": "A b"},
        {"unknown": "value"},
    ],
)
def test_a_setting_no_name_fits_is_refused(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        LookSettings(**kwargs)
