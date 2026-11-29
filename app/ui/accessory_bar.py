"""The row of accessories above the previews: what decoration every style wears."""

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QLabel, QToolButton, QWidget

from app.ui.widgets import FlowLayout, pixmap_at, to_qimage
from engine.recipes import CORNERS, NO_ACCESSORY, Accessory
from engine.themes import Theme

CHIP_ICON = 22
ARROWS = {  # one per engine corner
    "top-left": ("↖", "Top left"),
    "top-right": ("↗", "Top right"),
    "bottom-left": ("↙", "Bottom left"),
    "bottom-right": ("↘", "Bottom right"),
}
# Items before the theme's drawings: the title, "Style's own" and "None".
_FIXED_ITEMS = 3


def chip(text: str, tip: str) -> QToolButton:
    button = QToolButton()
    button.setObjectName("chip")
    button.setText(text)
    button.setToolTip(tip)
    button.setCheckable(True)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    return button


class AccessoryBar(QWidget):
    """The style's own decoration, none, or one of the theme's drawings in a corner.

    ``accessory`` and ``corner`` hold the pick in ``Choice`` terms; ``changed`` fires
    when the user picks something else.
    """

    changed = Signal()

    def __init__(self, theme: Theme, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.accessory: str | None = None
        self.corner = CORNERS[0]
        self._layout = FlowLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._drawings = QButtonGroup(self)  # one checked at a time
        corners = QButtonGroup(self)
        self.chips: dict[str | None, QToolButton] = {}

        title = QLabel("Accessory")
        title.setObjectName("detail")
        self._layout.addWidget(title)
        self._add_chip(None, chip("Style's own", "Each style's own decoration, if it has one"))
        self._add_chip(NO_ACCESSORY, chip("None", "No decoration on any style"))

        # The corners wrap as one group, so they never split across rows.
        self.corner_group = QWidget()
        row = QHBoxLayout(self.corner_group)
        row.setContentsMargins(8, 0, 0, 0)
        row.setSpacing(2)
        where = QLabel("Corner")
        where.setObjectName("detail")
        row.addWidget(where)
        self.corner_buttons: dict[str, QToolButton] = {}
        for corner, (arrow, tip) in ARROWS.items():  # in reading order
            button = chip(arrow, tip)
            button.clicked.connect(lambda _=False, c=corner: self.pick(self.accessory, c))
            corners.addButton(button)
            row.addWidget(button)
            self.corner_buttons[corner] = button
        self._layout.addWidget(self.corner_group)
        self.set_theme(theme)

    def set_theme(self, theme: Theme) -> None:
        """Offer this theme's drawings, keeping the pick if the theme has it too."""
        for name in [n for n in self.chips if n not in (None, NO_ACCESSORY)]:
            button = self.chips.pop(name)
            self._drawings.removeButton(button)
            self._layout.removeWidget(button)
            button.deleteLater()
        for index, name in enumerate(theme.assets, start=_FIXED_ITEMS):
            button = chip("", name.capitalize())
            button.setIcon(QIcon(pixmap_at(to_qimage(theme.assets[name]), CHIP_ICON, 1.0)))
            button.setIconSize(QSize(CHIP_ICON, CHIP_ICON))
            self._add_chip(name, button, index)
        if self.accessory not in self.chips:
            self.accessory = None
        self._show_pick()

    def pick(self, accessory: str | None, corner: str | None = None, *, emit: bool = True) -> None:
        """Pick as the user would by clicking; without ``emit``, quietly (for a new icon)."""
        self.accessory = accessory
        self.corner = corner or self.corner
        self._show_pick()
        if emit:
            self.changed.emit()

    def _add_chip(self, key: str | None, button: QToolButton, index: int | None = None) -> None:
        button.clicked.connect(lambda _=False: self.pick(key))
        self._drawings.addButton(button)
        self._layout.insert_widget(self._layout.count() if index is None else index, button)
        self.chips[key] = button

    def _show_pick(self) -> None:
        self.chips[self.accessory].setChecked(True)
        self.corner_buttons[self.corner].setChecked(True)
        # Corners only mean something for a drawing that sits in one.
        worn = self.accessory not in (None, NO_ACCESSORY)
        self.corner_group.setVisible(worn and Accessory(str(self.accessory)).in_corner)
