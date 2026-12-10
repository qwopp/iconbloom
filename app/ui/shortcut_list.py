"""The left panel: every icon Iconbloom found, with search, place tabs and status dots."""

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import cast, override

from PySide6.QtCore import QEvent, QItemSelection, QModelIndex, Qt, Signal
from PySide6.QtGui import QImage, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (
    QButtonGroup,
    QLabel,
    QLineEdit,
    QListView,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.changes import Status
from app.service import IconService
from app.ui.controls import make_toggle
from app.ui.jobs import JobRunner
from app.ui.widgets import (
    KEY_ROLE,
    SHARED_ROLE,
    STATUS_ROLE,
    FlowLayout,
    TileDelegate,
    pixmap_at,
    status_colors,
    to_qimage,
)
from platform_win.shortcuts import ItemKind, Place, ShortcutGroup

log = logging.getLogger(__name__)

STATUS_LABELS = {Status.ORIGINAL: "untouched"}
THUMBNAIL_PX = 128


@dataclass(frozen=True)
class Thumbnail:
    key: str
    image: QImage
    # Which request for this key it answers; an older one is dropped.
    token: int


class ShortcutList(QWidget):
    """Shows the scanned groups; the window reacts to its signals."""

    # Never narrower than this many tiles, however little the tabs need.
    MIN_COLUMNS = 2

    # The highlighted tile changed (it drives the style picker).
    current_changed = Signal()
    # The set of selected tiles changed (multi-select with Ctrl/Shift).
    selection_changed = Signal()
    # A scan finished, with this many groups.
    scanned = Signal(int)

    def __init__(self, service: IconService, jobs: JobRunner, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("card")
        self._service = service
        self._jobs = jobs
        self._scans_running = 0
        # Bumped by every scan started and by invalidate(); only the newest scan's
        # result is shown, so one that began before a change can't undo it on screen.
        self._generation = 0
        self._dropped_scan = False
        self._thumb_tokens: dict[str, int] = {}
        self._groups: dict[str, ShortcutGroup] = {}
        self._items: dict[str, QStandardItem] = {}

        layout = QVBoxLayout(self)
        self._layout = layout
        layout.setContentsMargins(12, 12, 12, 12)
        heading = QLabel("Your icons")
        heading.setObjectName("heading")
        layout.addWidget(heading)
        self.search = QLineEdit()
        self.search.setObjectName("search")
        self.search.setPlaceholderText("Search apps, folders and more")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.apply_filter)
        layout.addWidget(self.search)
        layout.addLayout(self._build_place_tabs())

        self.model = QStandardItemModel(self)
        self.grid = QListView()
        self.grid.setObjectName("grid")
        self.grid.setViewMode(QListView.ViewMode.IconMode)
        self.grid.setResizeMode(QListView.ResizeMode.Adjust)
        self.grid.setMovement(QListView.Movement.Static)
        self.grid.setUniformItemSizes(True)
        self.grid.setGridSize(TileDelegate.SIZE)
        self.grid.setSpacing(4)
        self.grid.setMouseTracking(True)
        self.grid.setItemDelegate(TileDelegate(self.grid))
        self.grid.setModel(self.model)
        self.grid.setSelectionMode(QListView.SelectionMode.ExtendedSelection)
        self.grid.selectionModel().currentChanged.connect(self._on_current_changed)
        self.grid.selectionModel().selectionChanged.connect(self._on_selection_changed)
        layout.addWidget(self.grid, 1)

        self.empty_label = QLabel("No icons match.")
        self.empty_label.setObjectName("detail")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.hide()
        layout.addWidget(self.empty_label)
        self.legend = QLabel()
        self.legend.setObjectName("legend")
        self.legend.setWordWrap(True)  # so it never decides how wide the panel is
        layout.addWidget(self.legend)
        self._show_legend()

    @override
    def changeEvent(self, event: QEvent) -> None:
        # The legend's dots are colored in its text, which a restyle doesn't reach.
        if event.type() == QEvent.Type.StyleChange:
            self._show_legend()
        super().changeEvent(event)

    def _show_legend(self) -> None:
        self.legend.setText(
            "   ".join(
                f'<span style="color:{color.name()}">●</span> {STATUS_LABELS.get(status, status)}'
                for status, color in status_colors().items()
            )
        )

    def width_for(self, columns: int) -> int:
        """The panel's width with room for exactly ``columns`` tiles side by side."""
        grid = self.grid
        margins = self._layout.contentsMargins()
        return (
            columns * grid.gridSize().width()
            + 2 * grid.spacing()
            + 2 * grid.frameWidth()
            + grid.verticalScrollBar().sizeHint().width()
            + margins.left()
            + margins.right()
            + 2  # the panel's own border
        )

    def least_columns(self) -> int:
        """The fewest tile columns whose width still fits everything above and below the
        tiles. The tabs and the legend wrap, so this is two unless a single tab is wider."""
        needed = self.minimumSizeHint().width()
        columns = self.MIN_COLUMNS
        while self.width_for(columns) < needed:
            columns += 1
        return columns

    def _build_place_tabs(self) -> FlowLayout:
        # The tabs wrap onto a second row in a narrow list rather than widening it: their
        # counts, and Windows' wider font, would otherwise decide the list's width.
        row = FlowLayout()
        tabs = QButtonGroup(self)
        tabs.setExclusive(True)
        self.place_buttons: dict[Place | None, QPushButton] = {}
        for place in (None, *Place):
            button = make_toggle(QPushButton, str(place) if place else "All", "tab")
            button.setChecked(place is None)
            tabs.addButton(button)
            self.place_buttons[place] = button
            button.clicked.connect(self.apply_filter)
            row.addWidget(button)
        return row

    # ---- contents -----------------------------------------------------------

    @property
    def groups(self) -> list[ShortcutGroup]:
        return list(self._groups.values())

    def reload(self) -> None:
        """Rescan in the background and refresh the grid."""
        self._start_scan(self._on_scanned)

    def rescan(self) -> None:
        """Pick up shortcuts added, removed or changed outside the app.

        The grid is only rebuilt when the scan found a difference: rebuilding it for
        nothing would drop a multi-selection and the scroll position every time the
        user switches back to the window.
        """
        if self._scans_running:
            return
        self._start_scan(self._on_rescanned)

    def invalidate(self) -> None:
        """A change is starting: results of scans already running are out of date."""
        self._generation += 1
        self._dropped_scan = self._dropped_scan or self._scans_running > 0

    def resume(self) -> None:
        """The change finished: rescan if invalidate() threw a scan away."""
        if self._dropped_scan:
            self._dropped_scan = False
            self.reload()

    def _start_scan(self, on_done: Callable[[object], None]) -> None:
        self._scans_running += 1
        self._generation += 1
        generation = self._generation

        def finished(result: object) -> None:
            self._scans_running -= 1
            if generation == self._generation:
                on_done(result)

        def failed(_message: str) -> None:
            self._scans_running -= 1

        self._jobs.start(lambda _report: self._service.scan(), on_done=finished, on_failed=failed)

    def _on_rescanned(self, result: object) -> None:
        if result != self.groups:
            self._on_scanned(result)

    def _on_scanned(self, result: object) -> None:
        if not isinstance(result, list):
            return
        groups = [g for g in cast("list[object]", result) if isinstance(g, ShortcutGroup)]
        log.info("found %d shortcut groups", len(groups))
        current = self.current_group()
        old_groups = self._groups
        # Read thumbnails before clear(), which deletes the old items.
        old_pixmaps = {
            key: item.data(Qt.ItemDataRole.DecorationRole) for key, item in self._items.items()
        }
        self._groups = {g.key: g for g in groups}
        self._items = {}
        self.model.clear()
        stale: list[ShortcutGroup] = []
        for target in groups:
            item = QStandardItem(target.name)
            item.setEditable(False)
            item.setData(target.key, KEY_ROLE)
            self._items[target.key] = item
            self._describe(target)
            # Keep the thumbnail when the item still shows the same icon.
            previous = old_groups.get(target.key)
            pixmap = old_pixmaps.get(target.key)
            if pixmap is not None and previous is not None and _same_icon(previous, target):
                item.setData(pixmap, Qt.ItemDataRole.DecorationRole)
            else:
                stale.append(target)
            self.model.appendRow(item)
        self._load_thumbnails(stale)
        self.apply_filter()
        if current is not None and current.key in self._items:
            self.grid.setCurrentIndex(self._items[current.key].index())
        elif groups:
            self.select_next_untouched(start=0)
        self.scanned.emit(len(groups))

    def refresh_group(self, target: ShortcutGroup) -> ShortcutGroup:
        """Re-read one group after a change and update its tile."""
        updated = self._service.reload(target)
        self._groups[updated.key] = updated
        if updated.key in self._items:
            self._describe(updated)
        self._load_thumbnails([updated])
        return updated

    def group(self, key: str) -> ShortcutGroup:
        return self._groups[key]

    def _describe(self, target: ShortcutGroup) -> None:
        item = self._items[target.key]
        item.setData(str(self._service.status(target)), STATUS_ROLE)
        item.setData(not target.own_shortcuts, SHARED_ROLE)
        item.setToolTip(_tooltip(target))

    def _load_thumbnails(self, groups: Sequence[ShortcutGroup]) -> None:
        if not groups:
            return
        tokens: dict[str, int] = {}
        for target in groups:
            tokens[target.key] = self._thumb_tokens.get(target.key, 0) + 1
            self._thumb_tokens[target.key] = tokens[target.key]

        def work(report: Callable[[object], None]) -> None:
            for target in groups:
                try:
                    image = self._service.current_icon(target)
                except Exception:  # one bad icon must not stop the rest of the grid
                    log.exception("could not load icon for %s", target.name)
                    continue
                image.thumbnail((THUMBNAIL_PX, THUMBNAIL_PX))
                report(Thumbnail(target.key, to_qimage(image), tokens[target.key]))

        self._jobs.start(work, on_progress=self._on_thumbnail)

    def _on_thumbnail(self, payload: object) -> None:
        if not isinstance(payload, Thumbnail):
            return
        if payload.token != self._thumb_tokens.get(payload.key):
            return  # a newer thumbnail for this tile is on its way
        item = self._items.get(payload.key)
        if item is not None:
            pixmap = pixmap_at(payload.image, TileDelegate.ICON, self.devicePixelRatioF())
            item.setData(pixmap, Qt.ItemDataRole.DecorationRole)

    # ---- filtering ----------------------------------------------------------

    def apply_filter(self) -> None:
        query = self.search.text().strip().casefold()
        place = next((p for p, b in self.place_buttons.items() if b.isChecked()), None)
        counts: dict[Place | None, int] = dict.fromkeys(self.place_buttons, 0)
        visible = 0
        for row in range(self.model.rowCount()):
            target = self._groups[self.model.item(row).data(KEY_ROLE)]
            matches = query in target.name.casefold()
            if matches:
                counts[None] += 1
                for found in target.places:
                    counts[found] += 1
            shown = matches and (place is None or place in target.places)
            self.grid.setRowHidden(row, not shown)
            visible += shown
        for key, button in self.place_buttons.items():
            button.setText(f"{key or 'All'} ({counts[key]})")
        self.empty_label.setVisible(visible == 0 and self.model.rowCount() > 0)
        current = self.grid.currentIndex()
        hidden = current.isValid() and self.grid.isRowHidden(current.row())
        if hidden and not self.select_next_untouched(start=0):
            self._select_first_visible()

    def _select_first_visible(self) -> None:
        for row in range(self.model.rowCount()):
            if not self.grid.isRowHidden(row):
                self.grid.setCurrentIndex(self.model.index(row, 0))
                return

    # ---- selection ----------------------------------------------------------

    def current_group(self) -> ShortcutGroup | None:
        index = self.grid.currentIndex()
        if not index.isValid():
            return None
        return self._groups.get(str(index.data(KEY_ROLE)))

    def selected_groups(self) -> list[ShortcutGroup]:
        """Every selected tile, in grid order; just the current one if none are."""
        rows = sorted(i.row() for i in self.grid.selectionModel().selectedIndexes())
        chosen = [self._groups[self.model.item(r).data(KEY_ROLE)] for r in rows]
        current = self.current_group()
        if not chosen and current is not None:
            chosen = [current]
        return chosen

    def select(self, key: str) -> None:
        if key in self._items:
            self.grid.setCurrentIndex(self._items[key].index())

    def select_next_untouched(self, start: int | None = None) -> bool:
        """Move to the next visible tile that isn't styled or skipped yet."""
        rows = self.model.rowCount()
        begin = self.grid.currentIndex().row() + 1 if start is None else start
        for offset in range(rows):
            row = (begin + offset) % rows
            item = self.model.item(row)
            if self.grid.isRowHidden(row):  # every row holds an item
                continue
            if self._service.is_untouched(self._groups[item.data(KEY_ROLE)]):
                self.grid.setCurrentIndex(item.index())
                return True
        return False

    def _on_current_changed(self, _current: QModelIndex, _previous: QModelIndex) -> None:
        self.current_changed.emit()

    def _on_selection_changed(self, _selected: QItemSelection, _deselected: QItemSelection) -> None:
        self.selection_changed.emit()


def _same_icon(before: ShortcutGroup, after: ShortcutGroup) -> bool:
    return before.primary.info.icon == after.primary.info.icon


def _tooltip(target: ShortcutGroup) -> str:
    primary = target.primary
    if primary.info.store_app_id is not None:
        opens = "Store app"
    elif primary.kind is ItemKind.SHORTCUT:
        opens = primary.info.target or "(Store or advertised app)"
    else:
        opens = primary.info.target or str(primary.kind)
    lines = [target.name, opens]
    lines += [
        f"{s.source}: {s.path}"
        for s in target.shortcuts
        if s.kind not in (ItemKind.WINDOWS_ICON, ItemKind.STORE_APP)  # no real path to show
    ]
    if target.shared_shortcuts:
        lines.append("Shared by every user: Windows asks for permission to change it.")
    return "\n".join(lines)
