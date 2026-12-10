"""Putting back the styles an app update reset (Chrome does at every update)."""

from pathlib import Path

import pytest

from app.service import Status
from app.ui.main_window import MainWindow
from platform_win.startup import STARTUP_APPROVED_KEY, VALUE_NAME
from tests.fakes import SWITCHED_OFF
from tests.ui_harness import Harness, button


def _reset_and_reopen(
    harness: Harness, name: str = "Arcade", lnk: Path | None = None
) -> MainWindow:
    """Style ``name``, let an app update reset its shortcut, then start Iconbloom again."""
    harness.style(name)
    harness.update_resets(lnk or harness.lnk(name))
    return harness.reopen()


def test_fixing_is_off_until_ticked_then_does_both(harness: Harness) -> None:
    window = harness.window
    assert not window.fix_box.isChecked()  # nothing starts with Windows unasked
    starts = harness.desktop.keeper_starts
    window.fix_box.setChecked(True)
    assert harness.desktop.sign_in.is_on()  # from sign-in on
    assert harness.desktop.keeper_starts == starts + 1  # and from now, not the next sign-in

    window = _reset_and_reopen(harness)
    assert window.fix_box.isChecked()
    assert harness.status("Arcade") is Status.THEMED  # and when the window opens
    assert "Put back 1 icon an app update had reset." in window.statusBar().currentMessage()
    window.close()


def test_switched_off_leaves_reset_icons(harness: Harness) -> None:
    harness.window.fix_box.setChecked(True)
    harness.window.fix_box.setChecked(False)
    assert not harness.desktop.sign_in.is_on()

    window = _reset_and_reopen(harness)
    assert not window.fix_box.isChecked()
    assert harness.status("Arcade") is Status.NEEDS_REAPPLY
    window.close()


def test_switched_off_in_windows_settings_shows_off(harness: Harness) -> None:
    harness.window.fix_box.setChecked(True)
    harness.desktop.run_key.write(STARTUP_APPROVED_KEY, VALUE_NAME, SWITCHED_OFF)
    window = harness.reopen()
    assert not window.fix_box.isChecked()
    window.close()


def test_hidden_and_off_where_iconbloom_cannot_start_with_windows(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(harness.desktop, "sign_in", None)  # run from source
    window = _reset_and_reopen(harness)
    assert window.fix_box.isHidden()
    assert harness.status("Arcade") is Status.NEEDS_REAPPLY
    window.close()


def test_shared_shortcuts_are_offered_not_changed(harness: Harness) -> None:
    harness.window.fix_box.setChecked(True)
    window = _reset_and_reopen(harness, "Admin Tool", harness.desktop.common / "Admin Tool.lnk")
    # No permission prompt nobody asked for: just an offer.
    assert "every user on this PC shares" in window.notice.label.text()
    assert harness.status("Admin Tool") is Status.NEEDS_REAPPLY

    window.settings.shared_shortcuts = "include"  # answer the prompt the button brings up
    button(window.notice, "Put back").click()
    harness.settle(window)
    assert harness.status("Admin Tool") is Status.THEMED
    window.close()


def test_revert_all_unticks_it(harness: Harness, say_yes: None) -> None:
    window = harness.window
    window.fix_box.setChecked(True)
    window.revert_all()
    harness.settle()
    assert not harness.desktop.sign_in.is_on()
    assert not window.fix_box.isChecked()


def test_opening_iconbloom_starts_keeping_icons_when_it_is_on(harness: Harness) -> None:
    harness.desktop.sign_in.set(True)
    starts = harness.desktop.keeper_starts
    window = harness.reopen()
    assert harness.desktop.keeper_starts == starts + 1  # after an update stopped it, say
    window.close()
