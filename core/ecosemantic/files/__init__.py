"""The bounded retry for a file Windows refuses, and the whole write every writer lands a file
through.

Replacing a file another handle has open, and opening a file another process is replacing, are
both refused on Windows where Linux allows them. Each operation is retried `REPLACE_ATTEMPTS`
times, `REPLACE_WAIT_SECONDS` apart, and once the bound is spent the caller is answered with an
`Unavailable` naming the file and that another process holds it. `write_whole` stages the bytes
in a sibling beside the file and lands them through that retry, so a reader sees one whole
version or the other. `create_whole` links a staged, owner-only sibling into place where no file
is, so the file appears whole or not at all. `forget` drops the file of a lock whose guard is
gone, since POSIX leaves it behind at release.
"""

from __future__ import annotations

import contextlib
import os
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

from filelock import FileLock

from ecosemantic.errors import Unavailable

REPLACE_ATTEMPTS = 40
REPLACE_WAIT_SECONDS = 0.01

T = TypeVar("T")


def _retry(operation: Callable[[], T], *, unavailable: str, discard: Path | None) -> T:
    """Run `operation`, retrying a `PermissionError` up to `REPLACE_ATTEMPTS` times and answering
    `Unavailable` once the bound is spent, chained from the last attempt's `PermissionError` and
    removing `discard` first, since a file nothing can move is of no use."""
    for _ in range(REPLACE_ATTEMPTS - 1):
        try:
            return operation()
        except PermissionError:
            time.sleep(REPLACE_WAIT_SECONDS)
    try:
        return operation()
    except PermissionError as error:
        if discard is not None:
            with contextlib.suppress(OSError):
                discard.unlink(missing_ok=True)
        raise Unavailable(unavailable, hint="another process holds the file") from error


def replace(source: Path, destination: Path) -> None:
    """Replace `destination` with `source` whole, retrying while Windows refuses the replace
    because a reader holds the file; `Unavailable` after the bound, leaving no `source`."""
    _retry(
        lambda: os.replace(source, destination),
        unavailable=f"{destination} cannot be replaced; another process holds it",
        discard=source,
    )


def read_bytes(path: Path) -> bytes:
    """Read a file whole, retrying while Windows refuses the open because a writer replaces it;
    `Unavailable` after the bound."""
    return _retry(
        path.read_bytes,
        unavailable=f"{path} cannot be read; another process holds it",
        discard=None,
    )


def write_whole(path: Path, data: bytes) -> None:
    """Write `data` over `path` whole: the bytes staged in a sibling named for the file and a
    random token, then replaced over it, so a reader sees one of the two versions whole and
    never a part of either. The sibling is removed whatever fails."""
    sibling = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        sibling.write_bytes(data)
        replace(sibling, path)
    finally:
        with contextlib.suppress(OSError):
            sibling.unlink(missing_ok=True)


def create_whole(path: Path, data: bytes) -> bool:
    """Write `data` at `path` where nothing is yet, readable by its owner alone: the bytes staged
    in a sibling, then linked into place, which refuses an existing `path` on POSIX and Windows
    alike, so a reader finds no file or the whole of it. Whether the file was created, false where
    one was there; `Unavailable` for a write the system refuses. The sibling is removed whatever
    fails."""
    sibling = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        handle = os.open(sibling, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(handle, "wb") as opened:
            opened.write(data)
        os.link(sibling, path)
    except FileExistsError:
        return False
    except OSError as error:
        raise Unavailable(f"cannot write {path}: {error.strerror}") from error
    finally:
        with contextlib.suppress(OSError):
            sibling.unlink(missing_ok=True)
    return True


def forget(lock: FileLock) -> None:
    """Remove the file of a lock this process holds, once nothing is left for it to guard. POSIX
    leaves a lock's file in place at release, so it is unlinked here while the lock is held;
    Windows refuses to unlink a held file and removes it at release."""
    if os.name != "nt":
        Path(lock.lock_file).unlink(missing_ok=True)
