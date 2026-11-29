"""The Color button in the picker's header: every style in shades of one color."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QColorDialog, QMenu, QToolButton, QWidget

from engine.recipes import normal_hex, to_hex
from engine.themes import Theme

SWATCH = 14
# A spread of hues, plus a grey: enough to start from; "Any color…" does the rest.
PRESETS = {
    "#E05555": "Red",
    "#F08C3A": "Orange",
    "#E8C547": "Yellow",
    "#4CAF6A": "Green",
    "#2BB3A8": "Teal",
    "#4F8FE0": "Blue",
    "#8E6BD8": "Purple",
    "#E86AA6": "Pink",
    "#7A7A85": "Grey",
}


def swatch(color: str) -> QIcon:
    pixmap = QPixmap(SWATCH, SWATCH)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QColor(0, 0, 0, 60))
    painter.setBrush(QColor(color))
    painter.drawEllipse(0, 0, SWATCH - 1, SWATCH - 1)
    painter.end()
    return QIcon(pixmap)


class ColorButton(QToolButton):
    """Picks the color every style is drawn in: None is the theme's own colors.

    ``color`` holds the pick as "#RRGGBB"; ``changed`` fires when the user picks.
    """

    changed = Signal()

    def __init__(self, theme: Theme, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.color: str | None = None
        self._theme_main = to_hex(theme.palette["main"])
        self.setObjectName("colorButton")
        self.setText("Color")
        self.setToolTip("Draw every style in shades of one color")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self)
        self.theme_action = menu.addAction("Theme's colors")
        self.theme_action.triggered.connect(lambda: self.pick(None))
        menu.addSeparator()
        self.preset_actions: dict[str, QAction] = {}
        for color, name in PRESETS.items():
            action = menu.addAction(swatch(color), name)
            action.triggered.connect(lambda _=False, c=color: self.pick(c))
            self.preset_actions[color] = action
        menu.addSeparator()
        any_color = menu.addAction("Any color…")
        any_color.triggered.connect(self.choose_any)
        self.setMenu(menu)
        self._show()

    def set_theme(self, theme: Theme) -> None:
        self._theme_main = to_hex(theme.palette["main"])
        self._show()

    def pick(self, color: str | None, *, emit: bool = True) -> None:
        """Pick as the user would; without ``emit``, quietly (for a new icon)."""
        color = None if color is None else normal_hex(color)
        unchanged = color == self.color
        self.color = color
        self._show()
        if emit and not unchanged:  # picking the current color redraws nothing
            self.changed.emit()

    def choose_any(self) -> None:
        start = QColor(self.color or self._theme_main)
        chosen = QColorDialog.getColor(start, self.window(), "Draw the styles in…")
        if chosen.isValid():
            self.pick(chosen.name())

    def _show(self) -> None:
        self.setIcon(swatch(self.color or self._theme_main))
        self.setText("Color" if self.color is None else PRESETS.get(self.color, self.color))
