"""The packaged app's entry point: ``app.main``, run again if its DLLs aren't ready yet.

Setup starts Iconbloom the moment it has written the new files, and antivirus may still
be scanning them. Loading one then fails ("being used by another process"), which once
showed people a numpy error after every update. Retrying the import in the same process
isn't safe (numpy refuses to load its C module twice), so a fresh copy runs instead.
"""

import os
import subprocess
import sys
import time
import traceback
from collections.abc import Callable, Sequence

RETRY_VARIABLE = "ICONBLOOM_DLL_RETRY"
TRIES = 5
WAIT_SECONDS = 2.0

type Main = Callable[[], int]
type Start = Callable[..., int]


def _load_main() -> Main:
    from app.main import main

    return main


def dll_load_failed(error: BaseException) -> bool:
    """Whether Windows refused a DLL somewhere behind ``error``. Python's own wording,
    which is never translated, says so; numpy wraps it in an error of its own."""
    return "DLL load failed" in "".join(traceback.format_exception(error))


def _tries_so_far() -> int:
    try:
        return int(os.environ.get(RETRY_VARIABLE, "0"))
    except ValueError:
        return TRIES  # not ours to make sense of: give up rather than loop


def run(
    load: Callable[[], Main] = _load_main,
    start: Start = subprocess.call,
    wait: Callable[[float], object] = time.sleep,
    frozen: bool | None = None,
    argv: Sequence[str] | None = None,
) -> int:
    if frozen is None:
        frozen = bool(getattr(sys, "frozen", False))
    try:
        main = load()
    except ImportError as error:
        tries = _tries_so_far() + 1
        if not frozen or tries >= TRIES or not dll_load_failed(error):
            raise
        wait(WAIT_SECONDS)
        # The fresh copy's exit code is this one's: the uninstaller checks --revert-all's.
        arguments = sys.argv[1:] if argv is None else list(argv)
        return start([sys.executable, *arguments], env={**os.environ, RETRY_VARIABLE: str(tries)})
    # Copies the app starts later (the keeper, its notice) get their own tries.
    os.environ.pop(RETRY_VARIABLE, None)
    return main()


if __name__ == "__main__":
    sys.exit(run())
