"""The style picker: previews, shuffle, hover comparison, the detail line and notices."""

from pathlib import Path

import pytest

from app.service import ChangeReport
from platform_win.extract import ExtractedIcon, ExtractionError
from platform_win.shortcuts import ShortcutGroup
from tests.ui_harness import Harness


def test_shuffle_rerolls_previews(harness: Harness) -> None:
    first = [card.image.copy() for card in harness.window.picker.cards]
    harness.window.picker.shuffle()
    harness.wait_for_previews()
    second = [card.image for card in harness.window.picker.cards]
    assert any(a != b for a, b in zip(first, second, strict=True))


def test_hover_shows_real_size_popup(harness: Harness) -> None:
    card = harness.window.picker.cards[0]
    card.hovered.emit(card, True)
    assert harness.window.picker.popup.isVisible()
    card.hovered.emit(card, False)
    assert not harness.window.picker.popup.isVisible()


def test_detail_says_where_a_style_lands(harness: Harness) -> None:
    assert harness.window.picker.detail_label.text().startswith("Desktop \u00b7 original")


def test_an_unreadable_icon_points_to_the_apps_folder(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    window, picker = harness.window, harness.window.picker
    readable = harness.service.original_icon

    def original_icon(target: ShortcutGroup) -> ExtractedIcon:
        if target.name == "Music":
            raise ExtractionError("the shortcut names no icon and no target")
        return readable(target)

    monkeypatch.setattr(harness.service, "original_icon", original_icon)
    assert not picker.apps_folder_link.isVisibleTo(window)
    harness.select_without_waiting("Music")
    harness.qtbot.waitUntil(lambda: picker.detail_label.text().startswith("Couldn't read"))
    assert picker.apps_folder_link.isVisibleTo(window)
    picker.apps_folder_link.linkActivated.emit("apps")
    assert harness.apps_folder_opens == 1

    harness.select("Arcade")
    assert not picker.apps_folder_link.isVisibleTo(window)


def test_taskbar_change_offers_a_refresh(harness: Harness) -> None:
    report = ChangeReport(dry_run=False, changed=[Path("C:/Users/x/User Pinned/TaskBar/A.lnk")])
    harness.window.changes.show_taskbar_notice(report)
    assert harness.window.notice.isVisibleTo(harness.window)
