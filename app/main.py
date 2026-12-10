"""Start Iconbloom.

uv run python -m app.main               # the picker window
uv run python -m app.main --revert-all  # undo everything, no window (used by the uninstaller)
uv run python -m app.main --fix-icons   # put back icons app updates reset, no window (at sign-in);
                                        # with the option on, keeps doing it until sign-out
"""

import argparse
import logging
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from app.changes import SKIPPED_EXIT, ChangeReport
from app.elevation import ELEVATED_FLAG, handle_request, requester_paths
from app.keeper import keep_icons
from app.logs import log_uncaught, setup_logging
from app.service import IconService, windows_service
from app.settings import Settings
from platform_win import watch
from platform_win.backup import BackupCorruptError
from platform_win.elevate import shared_folders
from platform_win.item_io import windows_item_io
from platform_win.paths import AppPaths, default_app_paths, is_redirected
from platform_win.shortcuts import ShortcutGroup
from platform_win.startup import FIX_ICONS_FLAG, start_detached

# Qt is loaded only for the window (see pyproject's ruff ignores).
if TYPE_CHECKING:
    from PySide6.QtWidgets import QApplication

    from app.ui.shared_notice import SharedResetNotice

log = logging.getLogger("iconbloom")

# The corner notice for reset shortcuts every user shares, started by the sign-in copy.
OFFER_SHARED_FLAG = "--offer-shared"


def load_style(app: "QApplication") -> None:
    """Fonts and the default stylesheet, which dialogs before the window use too.
    The window restyles itself in its theme and the user's mode."""
    from PySide6.QtGui import QFontDatabase

    from app.ui import UI_DIR, palette

    for font in (UI_DIR / "fonts").glob("*.ttf"):
        QFontDatabase.addApplicationFont(str(font))
    palette.apply(app, palette.DEFAULT_PALETTE)


def run_window(paths: AppPaths) -> int:
    from PySide6.QtWidgets import QApplication, QMessageBox

    from app.ui.main_window import MainWindow
    from platform_win.refresh import hard_refresh
    from platform_win.store_apps import open_apps_folder
    from platform_win.wallpaper import current_wallpaper

    app = QApplication(sys.argv)
    app.setApplicationName("Iconbloom")
    load_style(app)
    try:
        service = windows_service(paths)
    except BackupCorruptError as exc:
        log.error("refusing to start: %s", exc)
        QMessageBox.critical(
            None,
            "Iconbloom can't read its backup",
            f"{exc}\n\nTo keep your original icons safe, Iconbloom won't change anything "
            "until this file is fixed or restored.",
        )
        return 2
    window = MainWindow(
        service,
        hard_refresh=hard_refresh,
        wallpaper=current_wallpaper,
        apps_folder=open_apps_folder,
    )
    window.show()
    log.info("window shown")
    return app.exec()


def _headless(name: str, run: Callable[[], int]) -> int:
    """A run with no window. A damaged backup refuses it before anything changes."""
    try:
        return run()
    except BackupCorruptError as exc:
        log.error("%s refused: %s", name, exc)
        return 2


def _log_skips(name: str, report: ChangeReport) -> None:
    for path, reason in report.skipped:
        log.warning("%s skipped %s: %s", name, path, reason)


def revert_everything(paths: AppPaths) -> int:
    report = windows_service(paths).revert_all()
    _log_skips("revert-all", report)
    log.info(
        "revert-all restored %d shortcuts and taskbar settings %s",
        len(report.changed),
        report.taskbar,
    )
    # The uninstaller deletes the backups only on 0, so anything left themed must not be 0.
    return SKIPPED_EXIT if report.skipped else 0


def fix_reset_icons(paths: AppPaths) -> int:
    """At sign-in: put back the user's own icons an app update reset. With the option
    on, keep doing it whenever a shortcut folder changes, until sign-out or a stop.
    Never a window, a dialog or a permission prompt, and never a new shortcut."""
    keeper = watch.first_copy()  # held until this returns
    if keeper is None:
        log.info("fix-icons: another copy is already keeping icons")
        return 0
    service = windows_service(paths)

    def fix() -> list[ShortcutGroup]:
        groups = service.scan(store_apps=False)
        report = service.reapply(groups, recreate_deleted=False)
        _log_skips("fix-icons", report)
        if report.changed:
            log.info("fix-icons put back %d icons", len(report.changed))
        return groups

    offered: set[str] = set()

    def fix_and_offer() -> None:
        # Shared ones need a permission prompt, so they're only offered: once each per
        # sign-in, and never if the user said to skip shared shortcuts.
        resets = {g.key for g in service.shared_resets(fix())} - offered
        if resets and Settings.load(paths.settings).shared_shortcuts != "skip":
            offered.update(resets)
            start_detached(OFFER_SHARED_FLAG)

    sign_in = service.sign_in
    if sign_in is None or not sign_in.is_on():
        fix()  # asked for once, from the command line
        return 0
    folders = service.own_folders
    log.info("fix-icons: keeping icons, watching %d folders", len(folders))
    keep_icons(fix_and_offer, watch.WindowsFolderWatch(folders), sign_in.is_on)
    return 0


def offer_shared(paths: AppPaths) -> int:
    """The corner notice: which shared shortcuts updates reset, and Put back, which
    brings up the permission prompt. Nothing changes unless the person clicks it."""
    from PySide6.QtWidgets import QApplication

    from app.ui import palette

    offering = watch.first_copy(watch.ONE_OFFER)  # held until this returns
    if offering is None:
        return 0  # that notice is still open
    service = windows_service(paths)
    existing = QApplication.instance()
    app = existing if isinstance(existing, QApplication) else QApplication(sys.argv)
    load_style(app)
    notice = shared_reset_notice(service)
    if notice is None:
        return 0  # put back in the meantime, from the window say
    # In the window's colors: its theme and mode.
    settings = Settings.load(paths.settings)
    theme, _ = service.styles.first_working(settings.theme)
    dark = palette.wants_dark(settings.dark_mode)
    palette.apply(app, palette.for_theme(theme.palette["main"], dark))
    notice.show_in_corner()
    return app.exec()


def shared_reset_notice(service: IconService) -> "SharedResetNotice | None":
    from app.ui.shared_notice import SharedResetNotice

    resets = service.shared_resets(service.scan(store_apps=False))
    if not resets:
        return None

    def put_back() -> None:
        report = service.reapply(resets, include_shared=True, recreate_deleted=False)
        log.info("offer-shared put back %d icons", len(report.changed))
        _log_skips("offer-shared", report)

    return SharedResetNotice([g.name for g in resets], put_back)


def run_elevated_request(paths: AppPaths, request: Path) -> int:
    """The elevated copy: carry out one request from the normal app, then exit."""
    redirected = [f for f in (paths.root, paths.originals, paths.icons) if is_redirected(f)]
    if redirected:
        # An admin process must not follow a link the user made into another folder.
        log.error("elevated request refused: %s is a link", redirected[0])
        return 2
    try:
        service = IconService(paths, windows_item_io(), roots=[], process_lock=False)
        return handle_request(request, service, shared_folders())
    except BackupCorruptError as exc:
        log.error("elevated request refused: %s", exc)
        return 2


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="Iconbloom")
    parser.add_argument(
        "--revert-all", action="store_true", help="restore every original icon and exit"
    )
    parser.add_argument(
        FIX_ICONS_FLAG, action="store_true", help="put back icons app updates reset and exit"
    )
    parser.add_argument(ELEVATED_FLAG, type=Path, metavar="REQUEST", help=argparse.SUPPRESS)
    parser.add_argument(OFFER_SHARED_FLAG, action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.elevated is not None:
        return run_elevated(args.elevated)
    paths = default_app_paths().ensure()
    setup_logging(paths.logs)
    sys.excepthook = log_uncaught
    if args.revert_all:
        return _headless("revert-all", lambda: revert_everything(paths))
    if args.fix_icons:
        return _headless("fix-icons", lambda: fix_reset_icons(paths))
    if args.offer_shared:
        return _headless("offer-shared", lambda: offer_shared(paths))
    return run_window(paths)


def run_elevated(request: Path) -> int:
    """The elevated copy works in the requesting user's folder, not its own account's."""
    paths = requester_paths(request)
    if paths is None:
        setup_logging(default_app_paths().ensure().logs)
        log.error("elevated request refused: %s is not a request file", request)
        return 2
    setup_logging(paths.ensure().logs)
    sys.excepthook = log_uncaught
    return run_elevated_request(paths, request)


if __name__ == "__main__":
    sys.exit(main())
