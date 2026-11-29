"""Crash-safe file writes shared by everything that saves user state, and the lock
that keeps two Iconbloom processes from changing that state at once."""

import json
import os
import sys
import tempfile
import time
from collections.abc import Generator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any, cast, get_type_hints

# About 2 seconds in total before giving up and reporting the error.
_RETRY_DELAYS = (0.02, 0.05, 0.1, 0.2, 0.4, 0.6, 0.8)


def atomic_write(path: Path, data: bytes) -> None:
    """Replace ``path`` with ``data`` so a crash leaves either the old or the new file.

    The bytes are flushed to disk before the swap, so after a power cut the
    file is never empty or half-written.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    # A unique name, so two writers of the same file never share a temp file.
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=f"{path.name}.", suffix=".tmp")
    tmp = Path(name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        _replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def _replace(source: Path, target: Path) -> None:
    """Rename over ``target``, waiting out brief locks.

    Antivirus scanners and the search indexer often hold a just-written file
    open for a moment, and Windows refuses to replace an open file.
    """
    for delay in _RETRY_DELAYS:
        try:
            source.replace(target)
        except PermissionError:
            time.sleep(delay)
        else:
            return
    source.replace(target)


def json_object(value: object) -> dict[str, object] | None:
    """``value`` as a parsed JSON object, or None if it is something else.

    JSON object keys are always strings, so the cast is safe; values stay ``object``
    so every caller still checks what it reads.
    """
    return cast("dict[str, object]", value) if isinstance(value, dict) else None


def json_list(value: object) -> list[object] | None:
    """``value`` as a parsed JSON array, or None if it is something else."""
    return cast("list[object]", value) if isinstance(value, list) else None


def known_fields(cls: type, raw: Mapping[str, object]) -> dict[str, Any]:
    """The entries of ``raw`` that are fields of dataclass ``cls`` holding a value of the
    field's type. A hand-edited or damaged file can hold anything: an unknown key, or one
    from a newer version, is left out, and so is a value of the wrong type, so the
    dataclass falls back to its default for it."""
    hints = get_type_hints(cls)
    return {k: v for k, v in raw.items() if k in hints and _fits(v, hints[k])}


def _fits(value: object, kind: object) -> bool:
    if isinstance(value, bool) and kind is int:
        return False  # JSON true is not a number of anything
    return isinstance(value, kind)  # pyright: ignore[reportArgumentType]


def write_json(path: Path, payload: object) -> None:
    text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    atomic_write(path, text.encode("utf-8"))


@contextmanager
def file_lock(path: Path) -> Generator[None]:
    """Hold ``path`` exclusively across processes, waiting for whoever has it.

    The system releases it when its holder exits or crashes, so it can never get stuck.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        if sys.platform == "win32":
            import msvcrt

            while True:
                handle.seek(0)
                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
                    break
                except OSError:
                    pass  # LK_LOCK gives up after about 10 seconds; keep waiting
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)
