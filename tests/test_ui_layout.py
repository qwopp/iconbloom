"""The icon list and the style picker share the window without a divider to drag."""

import pytest
from PySide6.QtWidgets import QApplication, QScrollArea, QSplitter

from app.ui.main_window import Panels
from app.ui.shortcut_list import ShortcutList
from app.ui.style_picker import PREVIEW_COLUMNS
from app.ui.widgets import PreviewCard
from platform_win.shortcuts import Place
from tests.ui_harness import Harness

WIDTHS = (700, 1000, 1180, 1400, 1900)


def _resize(harness: Harness, width: int) -> None:
    harness.window.resize(width, 760)
    QApplication.processEvents()


@pytest.mark.parametrize("width", WIDTHS)
def test_the_list_is_whole_tile_columns_and_the_picker_fits_a_row(
    harness: Harness, width: int
) -> None:
    _resize(harness, width)
    window = harness.window
    columns = window.panels.columns
    assert window.shortcuts.least_columns() <= columns <= Panels.MAX_COLUMNS
    # Never narrower than its tabs and legend need, so nothing in it is cut off.
    assert window.shortcuts.width() >= window.shortcuts.minimumSizeHint().width()
    grid = window.shortcuts.grid
    tile = grid.gridSize().width()
    spare = grid.viewport().width() - columns * tile
    assert 0 <= spare < tile  # room for these columns, and not for half of another

    scroll = window.picker.findChild(QScrollArea, "previewScroll")
    assert scroll is not None
    # Gone once the layout settles (it can show for a moment while the list widens).
    harness.qtbot.waitUntil(lambda: not scroll.horizontalScrollBar().isVisible(), timeout=1000)
    cards = window.picker.findChildren(PreviewCard)
    first_row = [c for c in cards if c.y() == cards[0].y()]
    assert len(first_row) == window.picker.columns >= PREVIEW_COLUMNS
    # A wider panel fills rows instead of leaving room for another preview unused.
    assert window.picker.cards_width(window.picker.columns + 1) > window.picker.width()


def test_a_wider_window_shows_more_columns_up_to_four(harness: Harness) -> None:
    seen: list[int] = []
    for width in WIDTHS:
        _resize(harness, width)
        seen.append(harness.window.panels.columns)
    assert seen == sorted(seen)
    assert seen[0] == harness.window.shortcuts.least_columns() == ShortcutList.MIN_COLUMNS
    assert seen[-1] == Panels.MAX_COLUMNS


def test_the_window_fits_a_small_laptop_screen(harness: Harness) -> None:
    # 1280 x 720 at 125% scaling leaves 1024 px.
    assert harness.window.minimumSizeHint().width() <= 1024


def test_neither_side_can_be_shut(harness: Harness) -> None:
    window = harness.window
    assert not window.findChildren(QSplitter)
    _resize(harness, 1900)
    _resize(harness, 200)  # far narrower than the window allows
    least = window.shortcuts.least_columns()
    assert window.shortcuts.width() == window.shortcuts.width_for(least)
    assert window.picker.width() >= window.picker.cards_width()


def test_long_tabs_wrap_instead_of_widening_the_list(harness: Harness) -> None:
    window = harness.window
    _resize(harness, 1000)
    before = window.shortcuts.width()
    # What a scan that found many more shortcuts does to the tabs' counts.
    window.shortcuts.place_buttons[None].setText("All (12345)")
    window.shortcuts.place_buttons[Place.START_MENU].setText("Start menu (12345)")
    QApplication.processEvents()
    assert window.shortcuts.width() == before
    tabs = list(window.shortcuts.place_buttons.values())
    assert len({tab.y() for tab in tabs}) > 1  # wrapped onto another row
    inside = window.shortcuts.contentsRect()
    assert all(inside.contains(tab.geometry()) for tab in tabs)
