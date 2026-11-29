"""The row of accessories above the previews: what decoration every style wears."""

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QAbstractButton,
    QButtonGroup,
    QHBoxLayout,
    QLabel,
    QToolButton,
    QWidget,
)

from app.choices import DEFAULT_PLACE, NO_ACCESSORY
from app.ui.widgets import FlowLayout, pixmap_at, to_qimage
from engine.recipes import FACE_PLACE, ID_PATTERN
from engine.themes import Theme

CHIP_ICON = 22
# The drawing that goes over the icon rather than in a corner.
FACE = "face"
CORNERS = {
    "top-left": ("↖", "Top left"),
    "top-right": ("↗", "Top right"),
    "bottom-left": ("↙", "Bottom left"),
    "bottom-right": ("↘", "Bottom right"),
}


class AccessoryBar(QWidget):
    """The style's own decoration, none, or one of the theme's drawings in a corner.

    ``accessory`` and ``place`` hold the pick in ``Choice`` terms; ``changed`` fires when
    the user picks something else.
    """

    changed = Signal()

    def __init__(self, theme: Theme, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.accessory: str | None = None
        self._corner = DEFAULT_PLACE
        self._layout = FlowLayout(self, spacing=4)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._drawings = QButtonGroup(self)
        self._drawings.setExclusive(True)
        self._drawings.buttonClicked.connect(self._on_drawing)
        self._corners = QButtonGroup(self)
        self._corners.setExclusive(True)
        self._corners.buttonClicked.connect(self._on_corner)
        self.chips: dict[str | None, QToolButton] = {}
        self.corner_buttons: dict[str, QToolButton] = {}
        self.set_theme(theme)

    @property
    def place(self) -> str:
        return FACE_PLACE if self.accessory == FACE else self._corner

    def set_theme(self, theme: Theme) -> None:
        """Offer this theme's drawings, keeping the pick if the theme has it too."""
        if self.accessory not in (None, NO_ACCESSORY, *theme.assets):
            self.accessory = None
        while self._layout.count():
            widget = self._layout.takeAt(0).widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self.chips.clear()
        self.corner_buttons.clear()
        title = QLabel("Accessory")
        title.setObjectName("detail")
        self._layout.addWidget(title)
        self._add_chip(None, "Style's own", "Each style's own decoration, if it has one")
        self._add_chip(NO_ACCESSORY, "None", "No decoration on any style")
        for name in theme.assets:
            if ID_PATTERN.fullmatch(name):  # the name goes into icon file names
                chip = self._add_chip(name, "", name.capitalize())
                chip.setIcon(QIcon(pixmap_at(to_qimage(theme.assets[name]), CHIP_ICON, 1.0)))
                chip.setIconSize(QSize(CHIP_ICON, CHIP_ICON))
        # The corners wrap as one group, so they never split across rows.
        self._corner_group = QWidget()
        row = QHBoxLayout(self._corner_group)
        row.setContentsMargins(8, 0, 0, 0)
        row.setSpacing(2)
        where = QLabel("Corner")
        where.setObjectName("detail")
        row.addWidget(where)
        for place, (arrow, tip) in CORNERS.items():
            button = self._button(arrow, tip, row)
            self._corners.addButton(button)
            self.corner_buttons[place] = button
        self._layout.addWidget(self._corner_group)
        self._show_pick()

    def reset(self) -> None:
        """A different icon was picked: back to each style's own decoration."""
        self.accessory = None
        self._corner = DEFAULT_PLACE
        self._show_pick()

    def pick(self, accessory: str | None, corner: str | None = None) -> None:
        """Pick as the user would by clicking."""
        self.accessory = accessory
        if corner is not None:
            self._corner = corner
        self._show_pick()
        self.changed.emit()

    def _add_chip(self, key: str | None, text: str, tip: str) -> QToolButton:
        chip = self._button(text, tip)
        chip.setProperty("accessory", key)
        self._drawings.addButton(chip)
        self.chips[key] = chip
        return chip

    def _button(self, text: str, tip: str, row: QHBoxLayout | None = None) -> QToolButton:
        button = QToolButton()
        button.setObjectName("chip")
        button.setText(text)
        button.setToolTip(tip)
        button.setCheckable(True)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        if row is None:
            self._layout.addWidget(button)
        else:
            row.addWidget(button)
        return button

    def _show_pick(self) -> None:
        self.chips[self.accessory].setChecked(True)
        self.corner_buttons[self._corner].setChecked(True)
        # Corners only mean something for a drawing that sits in one.
        self._corner_group.setVisible(self.accessory not in (None, NO_ACCESSORY, FACE))

    def _on_drawing(self, button: QAbstractButton) -> None:
        accessory = button.property("accessory")
        self.pick(accessory if isinstance(accessory, str) else None)

    def _on_corner(self, button: QAbstractButton) -> None:
        corner = next(place for place, b in self.corner_buttons.items() if b is button)
        self.pick(self.accessory, corner)
