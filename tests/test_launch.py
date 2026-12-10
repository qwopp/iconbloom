import sys
from collections.abc import Callable

import pytest

from app import launch, main

LOCKED = "DLL load failed while importing _multiarray_umath: The process cannot access the file"


def numpy_error() -> ImportError:
    """The shape numpy gives it: its own message, with Python's DLL error as the cause."""
    error = ImportError("Importing the numpy C-extensions failed.")
    error.__cause__ = ImportError(LOCKED)
    return error


def failing(error: ImportError) -> Callable[[], launch.Main]:
    def load() -> launch.Main:
        raise error

    return load


class Starts:
    def __init__(self, code: int = 0) -> None:
        self.code = code
        self.calls: list[tuple[list[str], dict[str, str]]] = []

    def __call__(self, command: list[str], env: dict[str, str]) -> int:
        self.calls.append((command, env))
        return self.code


@pytest.fixture(autouse=True)
def no_retry_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(launch.RETRY_VARIABLE, raising=False)


def test_a_dll_that_wont_load_runs_a_fresh_copy_after_a_wait() -> None:
    start, waits = Starts(code=3), list[float]()
    code = launch.run(
        failing(numpy_error()), start, waits.append, frozen=True, argv=["--fix-icons"]
    )
    assert code == 3  # the fresh copy's
    assert waits == [launch.WAIT_SECONDS]
    [(command, env)] = start.calls
    assert command == [sys.executable, "--fix-icons"]
    assert env[launch.RETRY_VARIABLE] == "1"


def test_each_copy_counts_its_try(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(launch.RETRY_VARIABLE, "2")
    start = Starts()
    launch.run(failing(numpy_error()), start, lambda _s: None, frozen=True, argv=[])
    assert start.calls[0][1][launch.RETRY_VARIABLE] == "3"


@pytest.mark.parametrize("tries", [str(launch.TRIES - 1), "not a number"])
def test_it_gives_up_with_the_original_error(monkeypatch: pytest.MonkeyPatch, tries: str) -> None:
    monkeypatch.setenv(launch.RETRY_VARIABLE, tries)
    error, start = numpy_error(), Starts()
    with pytest.raises(ImportError) as raised:
        launch.run(failing(error), start, lambda _s: None, frozen=True, argv=[])
    assert raised.value is error
    assert start.calls == []


def test_other_import_errors_are_never_retried() -> None:
    start = Starts()
    with pytest.raises(ImportError):
        launch.run(failing(ImportError("No module named 'x'")), start, frozen=True, argv=[])
    assert start.calls == []


def test_nothing_is_retried_outside_the_packaged_app() -> None:
    start = Starts()
    with pytest.raises(ImportError):
        launch.run(failing(numpy_error()), start, frozen=False, argv=[])
    assert start.calls == []


def test_once_loaded_it_runs_main_and_forgets_the_count(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(launch.RETRY_VARIABLE, "2")
    start = Starts()
    assert launch.run(lambda: lambda: 7, start, frozen=True, argv=[]) == 7
    assert start.calls == []
    assert launch.RETRY_VARIABLE not in launch.os.environ


def test_dll_load_failed_looks_behind_numpys_own_error() -> None:
    assert launch.dll_load_failed(numpy_error())
    assert not launch.dll_load_failed(ImportError("Importing the numpy C-extensions failed."))


def test_the_default_loader_finds_the_real_main() -> None:
    assert launch._load_main() is main.main  # pyright: ignore[reportPrivateUsage]
