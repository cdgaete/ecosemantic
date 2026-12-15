"""The comparison of two releases: the one an engine runs and the newer one the bridge names."""

from __future__ import annotations

from ecosemantic.relay.errors import RelayError

NUMBERS = 3


def newer(release: str, running: str) -> bool:
    """Whether `release` is a later MAJOR.MINOR.PATCH than `running`; a version of another shape is
    refused, so a release is never compared as text."""
    return _numbers(release) > _numbers(running)


def _numbers(version: str) -> tuple[int, ...]:
    """The numbers of a MAJOR.MINOR.PATCH version, refused when it is another shape."""
    parts = version.split(".")
    if len(parts) != NUMBERS or not all(part.isascii() and part.isdigit() for part in parts):
        raise RelayError(f"{version!r} is no MAJOR.MINOR.PATCH release")
    return tuple(int(part) for part in parts)
