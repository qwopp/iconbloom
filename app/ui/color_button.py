"""The Color button in the picker's header: every style in shades of one color."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QColorDialog, QMenu, QToolButton, QWidget

from engine.themes import Theme

SWATCH = 14
# A spread of hues, plus a grey: enough to start from; "Any color…" does the rest.
PRESETS = {
    "Red": "#E05555",
    "Orange": "#F08C3A",
    "Yellow": "#E8C547",
    "Green": "#4CAF6A",
    "Teal": "#2BB3A8",
    "Blue": "#4F8FE0",
    "Purple": "#8E6BD8",
    "Pink": "#E86AA6",
    "Grey": "#7A7A85",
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
        self._theme = theme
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
        for name, color in PRESETS.items():
            action = menu.addAction(swatch(color), name)
            action.triggered.connect(lambda _=False, c=color: self.pick(c))
            self.preset_actions[color] = action
        menu.addSeparator()
        any_color = menu.addAction("Any color…")
        any_color.triggered.connect(self.choose_any)
        self.setMenu(menu)
        self._show()

    def set_theme(self, theme: Theme) -> None:
        self._theme = theme
        self._show()

    def reset(self) -> None:
        """A different icon was picked: back to the theme's own colors."""
        self.color = None
        self._show()

    def pick(self, color: str | None) -> None:
        self.color = color.upper() if color is not None else None
        self._show()
        self.changed.emit()

    def choose_any(self) -> None:
        start = QColor(self.color or self._main())
        chosen = QColorDialog.getColor(start, self.window(), "Draw the styles in…")
        if chosen.isValid():
            self.pick(chosen.name())

    def _main(self) -> str:
        r, g, b = self._theme.palette["main"]
        return f"#{r:02X}{g:02X}{b:02X}"

    def _show(self) -> None:
        self.setIcon(swatch(self.color or self._main()))
        names = {color: name for name, color in PRESETS.items()}
        self.setText("Color" if self.color is None else names.get(self.color, self.color))
