"""Putting back the styles an app update reset (Chrome does at every update)."""

import pytest

from app.service import Status
from platform_win.startup import STARTUP_APPROVED_KEY, VALUE_NAME
from platform_win.taskbar import REG_BINARY
from tests.ui_harness import Harness, button


def test_fixing_is_off_until_ticked_then_does_both(harness: Harness) -> None:
    window = harness.window
    assert not window.fix_box.isChecked()  # nothing starts with Windows unasked
    starts = harness.desktop.keeper_starts
    window.fix_box.setChecked(True)
    assert harness.desktop.sign_in.is_on()  # from sign-in on
    assert harness.desktop.keeper_starts == starts + 1  # and from now, not the next sign-in

    harness.style("Arcade")
    harness.update_resets(harness.lnk("Arcade"))
    window = harness.reopen()
    assert window.fix_box.isChecked()
    assert harness.status("Arcade") is Status.THEMED  # and when the window opens
    assert "Put back 1 icon an app update had reset." in window.statusBar().currentMessage()
    window.close()


def test_switched_off_leaves_reset_icons(harness: Harness) -> None:
    harness.window.fix_box.setChecked(True)
    harness.window.fix_box.setChecked(False)
    assert not harness.desktop.sign_in.is_on()
    harness.style("Arcade")
    harness.update_resets(harness.lnk("Arcade"))

    window = harness.reopen()
    assert not window.fix_box.isChecked()
    assert harness.status("Arcade") is Status.NEEDS_REAPPLY
    window.close()


def test_switched_off_in_windows_settings_shows_off(harness: Harness) -> None:
    harness.window.fix_box.setChecked(True)
    # What Settings > Apps > Startup writes when the person switches it off there.
    harness.desktop.run_key.write(
        STARTUP_APPROVED_KEY, VALUE_NAME, (REG_BINARY, bytes([3]) + bytes(11))
    )
    window = harness.reopen()
    assert not window.fix_box.isChecked()
    window.close()


def test_from_source_it_is_the_start_pass_alone_and_on(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(harness.desktop, "sign_in", None)  # not the installed app
    harness.style("Arcade")
    harness.update_resets(harness.lnk("Arcade"))
    window = harness.reopen()
    assert window.fix_box.isChecked()
    assert harness.status("Arcade") is Status.THEMED

    window.fix_box.setChecked(False)
    harness.update_resets(harness.lnk("Arcade"))
    window = harness.reopen()
    assert not window.fix_box.isChecked()
    assert harness.status("Arcade") is Status.NEEDS_REAPPLY
    window.close()


def test_shared_shortcuts_are_offered_not_changed(harness: Harness) -> None:
    harness.window.fix_box.setChecked(True)
    harness.style("Admin Tool")
    harness.update_resets(harness.desktop.common / "Admin Tool.lnk")

    window = harness.reopen()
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
