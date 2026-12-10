"""The window's colors by name, built from the selected theme's main color.

The window itself stays neutral (off-white, or charcoal in dark mode) so previews are
judged against it fairly; the theme's color marks what is active: the main button,
selections, tabs and focus. style.qss refers to these names as ``@name``; the tile painter
reads them from ``current()``. Every color the UI draws lives here.
"""

import re
from dataclasses import dataclass, fields
from functools import cache

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWidgets import QApplication

from app.ui import UI_DIR
from engine import ops
from engine.color import BLACK, WHITE, readable
from engine.recipes import parse_hex, to_hex

STYLE_TEMPLATE = UI_DIR / "style.qss"
_TOKEN = re.compile(r"@(\w+)")
# WCAG AA: small text, and large text or the edges of controls.
TEXT_CONTRAST = 4.5
EDGE_CONTRAST = 3.0
# Iconbloom's own pink, kept for its name whatever the theme.
BRAND = parse_hex("#E8689A")
BRAND_ON_DARK = parse_hex("#FF8FBE")
# Kawaii Pink's main color (a test keeps them equal): the window before a theme loads.
DEFAULT_MAIN = parse_hex("#FF9EC4")


@dataclass(frozen=True)
class UiPalette:
    text: str
    muted: str
    title: str
    window: str
    card: str
    card_border: str
    border: str
    hover: str
    hover_border: str
    selected: str
    accent: str
    primary: str
    primary_hover: str
    on_primary: str
    preview: str
    preview_border: str
    preview_hover_border: str
    preview_selected: str
    danger_border: str
    danger_text: str
    danger_hover: str
    disabled: str
    disabled_border: str
    disabled_text: str
    notice: str
    notice_border: str
    icon_muted: str
    tile_selected: str
    skipped: str
    needs_reapply: str

    def color(self, name: str) -> QColor:
        return QColor(getattr(self, name))


# The colors no theme changes, per mode.
_NEUTRAL: dict[bool, dict[str, str]] = {
    False: {
        "window": "#F6F6F8",
        "card": "#FFFFFF",
        "card_border": "#E7E7EC",
        "border": "#DADAE0",
        "preview": "#FAFAFB",
        "preview_border": "#E9E9EE",
        "text": "#2B2B31",
        "muted": "#66666F",
        "icon_muted": "#8C8C96",
        "disabled": "#F1F1F4",
        "disabled_border": "#E6E6EB",
        "disabled_text": "#A6A6B0",
        "danger_border": "#EBC4C4",
        "danger_text": "#B3261E",
        "danger_hover": "#FDF1F0",
        "notice": "#FFF6E8",
        "notice_border": "#F2D7AE",
        "skipped": "#E9B44C",
        "needs_reapply": "#F08A2E",
    },
    True: {
        "window": "#1B1B1F",
        "card": "#26262C",
        "card_border": "#34343C",
        "border": "#44444D",
        "preview": "#2C2C33",
        "preview_border": "#3A3A43",
        "text": "#ECECF1",
        "muted": "#A6A6B1",
        "icon_muted": "#9A9AA5",
        "disabled": "#222227",
        "disabled_border": "#2F2F36",
        "disabled_text": "#64646E",
        "danger_border": "#7A3A3A",
        "danger_text": "#FF8A80",
        "danger_hover": "#3A2424",
        "notice": "#3A3024",
        "notice_border": "#6B5433",
        "skipped": "#F3C46B",
        "needs_reapply": "#FF9F4A",
    },
}


@dataclass(frozen=True)
class _Tints:
    """How much of the theme's color goes into each wash over the card, per mode."""

    hover: float
    selected: float
    tile_selected: float


_TINTS = {
    False: _Tints(hover=0.07, selected=0.16, tile_selected=0.22),
    True: _Tints(0.10, 0.24, 0.30),
}
# Hovered edges: about half the theme's color, in both modes.
_HOVER_EDGE = 0.55


def for_theme(main: ops.RGB, dark: bool) -> UiPalette:
    """The window's colors for a theme whose main color is ``main``, in either mode."""
    neutral = _NEUTRAL[dark]
    tints = _TINTS[dark]
    card, preview = parse_hex(neutral["card"]), parse_hex(neutral["preview"])
    window = parse_hex(neutral["window"])

    def wash(amount: float, under: ops.RGB = card) -> str:
        return to_hex(ops.mix(under, main, amount))

    primary = readable(main, WHITE, TEXT_CONTRAST)
    # Edges have to show on the window and on the cards it sits on.
    accent = readable(readable(main, window, EDGE_CONTRAST), card, EDGE_CONTRAST)
    title = readable(BRAND_ON_DARK if dark else BRAND, window, EDGE_CONTRAST)
    return UiPalette(
        **neutral,
        title=to_hex(title),
        accent=to_hex(accent),
        primary=to_hex(primary),
        primary_hover=to_hex(ops.mix(primary, BLACK, 0.15)),
        on_primary=to_hex(WHITE),
        hover=wash(tints.hover),
        hover_border=wash(_HOVER_EDGE),
        selected=wash(tints.selected),
        tile_selected=wash(tints.tile_selected),
        preview_hover_border=wash(_HOVER_EDGE, preview),
        preview_selected=wash(tints.selected, preview),
    )


DEFAULT_PALETTE = for_theme(DEFAULT_MAIN, dark=False)


class _Active:
    """The palette in use; the tile painter asks for it every paint."""

    palette: UiPalette = DEFAULT_PALETTE


def current() -> UiPalette:
    return _Active.palette


def windows_prefers_dark() -> bool:
    """True when Windows' app mode is dark (Settings > Personalization > Colors)."""
    return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark


def wants_dark(chosen: bool | None) -> bool:
    """The user's More > Dark mode choice, or Windows' mode until they make one."""
    return windows_prefers_dark() if chosen is None else chosen


def stylesheet(palette: UiPalette, template: str | None = None) -> str:
    """style.qss with every ``@name`` replaced by the palette's color."""
    text = _template() if template is None else template
    names = {f.name for f in fields(palette)}

    def color(match: re.Match[str]) -> str:
        name = match.group(1)
        if name not in names:
            raise KeyError(f"style.qss uses @{name}, which the palette doesn't define")
        return str(getattr(palette, name))

    return _TOKEN.sub(color, text)


@cache
def _template() -> str:
    return STYLE_TEMPLATE.read_text(encoding="utf-8")


def apply(app: QApplication, palette: UiPalette) -> None:
    """Restyle the whole app. Re-applying the colors already in use does nothing:
    a new stylesheet repolishes every widget."""
    if palette == _Active.palette and app.styleSheet():
        return
    _Active.palette = palette
    app.setStyleSheet(stylesheet(palette))
