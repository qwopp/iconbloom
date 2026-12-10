"""The window's colors: dark mode (the More menu toggle and the saved choice) and the
palette each theme gives it."""

from collections.abc import Iterator
from dataclasses import fields
from functools import cache
from pathlib import Path

import pytest
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from app.settings import Settings
from app.ui import palette
from app.ui.main_window import MainWindow
from app.ui.palette import (
    DEFAULT_MAIN,
    DEFAULT_PALETTE,
    EDGE_CONTRAST,
    TEXT_CONTRAST,
    UiPalette,
    for_theme,
    stylesheet,
)
from engine.color import contrast
from engine.ops import RGB
from engine.recipes import parse_hex
from engine.themes import DEFAULT_THEME, list_themes, load_theme
from tests.fakes import FakeDesktop
from tests.ui_harness import FakeUpdater, Harness, open_window

COLOR_NAMES = [f.name for f in fields(UiPalette)]
LIGHT = DEFAULT_PALETTE
DARK = for_theme(DEFAULT_MAIN, dark=True)


@pytest.fixture(autouse=True)
def back_to_light(qapp: QApplication) -> Iterator[None]:
    yield
    palette.apply(qapp, LIGHT)


def _window(tmp_path: Path, qtbot: QtBot, saved: bool | None) -> MainWindow:
    desktop = FakeDesktop(tmp_path)
    Settings(dark_mode=saved).save(desktop.service().paths.settings)
    return open_window(desktop, FakeUpdater(), qtbot)


def test_toggle_switches_live_and_remembers(harness: Harness, qapp: QApplication) -> None:
    harness.window.dark_mode_action.trigger()
    assert palette.current() == DARK
    assert DARK.window in qapp.styleSheet()
    assert LIGHT.window not in qapp.styleSheet()
    assert Settings.load(harness.service.paths.settings).dark_mode is True

    harness.window.dark_mode_action.trigger()
    assert palette.current() == LIGHT
    assert Settings.load(harness.service.paths.settings).dark_mode is False


@pytest.mark.parametrize(
    ("windows_dark", "saved", "expected"),
    [
        (True, None, True),  # nothing chosen yet: follow Windows
        (False, None, False),
        (False, True, True),  # a choice beats Windows' setting
        (True, False, False),
    ],
)
def test_start_mode(
    tmp_path: Path,
    qtbot: QtBot,
    monkeypatch: pytest.MonkeyPatch,
    windows_dark: bool,
    saved: bool | None,
    expected: bool,
) -> None:
    monkeypatch.setattr(palette, "windows_prefers_dark", lambda: windows_dark)
    window = _window(tmp_path, qtbot, saved)
    assert window.dark_mode_action.isChecked() is expected
    assert palette.current() == (DARK if expected else LIGHT)
    # Following Windows isn't a choice, so it isn't saved as one.
    assert Settings.load(window.service.paths.settings).dark_mode is saved
    window.close()


@pytest.mark.parametrize("colors", [LIGHT, DARK], ids=["light", "dark"])
def test_stylesheet_uses_only_defined_colors(colors: UiPalette) -> None:
    sheet = stylesheet(colors)
    assert "@" not in sheet
    assert all(QColor(getattr(colors, name)).isValid() for name in COLOR_NAMES)


def test_unknown_color_name_is_reported() -> None:
    with pytest.raises(KeyError, match="@sparkle"):
        stylesheet(LIGHT, "QWidget { color: @sparkle; }")


@cache
def _main(theme_id: str) -> RGB:
    return load_theme(theme_id).palette["main"]


# (foreground, backgrounds, ratio): every pairing the window draws.
READABLE = [
    (
        "text",
        ("window", "card", "preview", "hover", "selected", "tile_selected", "preview_selected"),
        TEXT_CONTRAST,
    ),
    ("muted", ("window", "card"), TEXT_CONTRAST),
    ("on_primary", ("primary", "primary_hover"), TEXT_CONTRAST),
    ("danger_text", ("card", "danger_hover"), TEXT_CONTRAST),
    ("accent", ("window", "card"), EDGE_CONTRAST),
    ("title", ("window",), EDGE_CONTRAST),
]


@pytest.mark.parametrize("dark", [False, True], ids=["light", "dark"])
@pytest.mark.parametrize("theme_id", list_themes())
def test_every_theme_is_readable(theme_id: str, dark: bool) -> None:
    colors = for_theme(_main(theme_id), dark)
    for foreground, backgrounds, ratio in READABLE:
        for background in backgrounds:
            pair = parse_hex(getattr(colors, foreground)), parse_hex(getattr(colors, background))
            assert contrast(*pair) >= ratio, f"{foreground} on {background}"


def test_the_default_colors_are_the_default_theme() -> None:
    assert _main(DEFAULT_THEME) == DEFAULT_MAIN


def test_the_window_follows_the_theme(harness: Harness, qapp: QApplication) -> None:
    window = harness.window
    main = harness.service.styles.theme("graphite").palette["main"]
    window.theme_box.setCurrentIndex(window.theme_box.findData("graphite"))
    graphite = for_theme(main, dark=False)
    assert palette.current() == graphite
    assert graphite.primary in qapp.styleSheet()
    assert LIGHT.primary not in qapp.styleSheet()
    # The name stays Iconbloom's pink, and the window itself stays neutral.
    assert graphite.title == LIGHT.title
    assert graphite.window == LIGHT.window
    # The legend's themed dot, colored in its text, follows too.
    assert graphite.accent.lower() in window.shortcuts.legend.text().lower()

    window.dark_mode_action.trigger()
    assert palette.current() == for_theme(main, dark=True)


def test_old_settings_files_follow_windows(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    path.write_text('{"check_for_updates": true}', encoding="utf-8")
    assert Settings.load(path).dark_mode is None
