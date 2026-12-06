"""The right panel: the styled versions of the selected icon, and the buttons that act on them."""

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import override

from PIL import Image
from PySide6.QtCore import QPoint, QSize, Qt, Signal
from PySide6.QtGui import QImage, QResizeEvent
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.changes import REVERTIBLE
from app.choices import Choice
from app.service import IconService
from app.ui.accessory_bar import AccessoryBar
from app.ui.color_button import ColorButton
from app.ui.controls import count, make_button, without_arguments
from app.ui.jobs import JobRunner
from app.ui.widgets import PreviewCard, SizePopup, clear_layout, pixmap_at, to_qimage
from engine import analyze, ops
from engine.families import OWN_ROW
from engine.recipes import CORNERS
from engine.themes import Theme
from platform_win.shortcuts import ItemKind, Place, ShortcutGroup

log = logging.getLogger(__name__)

# The fewest previews in a row: few enough that the window fits a small laptop screen
# (1280 px at 125% is 1024 px wide); a wider panel shows more.
PREVIEW_COLUMNS = 3
ORIGINAL_PX = 64
SELECTION_ICON = 48
# The image button's (text, tooltip), depending on whether the user's own image is in use.
OWN_IMAGE = ("Use my own image…", "Style a picture of your own (PNG, ICO or BMP) instead")
APP_IMAGE = ("Use the app's icon", "Go back to styling the app's own icon")


@dataclass(frozen=True)
class Preview:
    label: str
    choice: Choice
    image: QImage
    # Shown last in a row of its own (the cut-out styles).
    own_row: bool = False


@dataclass(frozen=True)
class PreviewSet:
    group_key: str
    # The original after ops.prepare, reused by Shuffle, theme switches and Apply.
    icon: Image.Image
    original: QImage
    upscaled: bool
    previews: list[Preview]


@dataclass(frozen=True)
class StripIcon:
    key: str
    image: QImage


class StylePicker(QWidget):
    # The highlighted style changed.
    chosen_changed = Signal()
    # A style was double-clicked: apply it straight away.
    activated = Signal()
    # The "Apps folder" link, shown when an app's icon can't be read.
    apps_folder_wanted = Signal()

    def __init__(
        self, service: IconService, jobs: JobRunner, theme: Theme, parent: QWidget | None = None
    ):
        super().__init__(parent)
        self.setObjectName("card")
        self._service = service
        self._jobs = jobs
        self._theme = theme
        self._target: ShortcutGroup | None = None
        self._seed = 0
        self._token = 0
        self._strip_token = 0
        self._previews: PreviewSet | None = None
        # The user's own image, when the styles draw from it instead of the app's icon.
        self._image: str | None = None
        self._cards: list[PreviewCard] = []
        self._chosen: PreviewCard | None = None
        self._busy = False
        self._selected: list[ShortcutGroup] = []
        # Previews per row: as many as the panel's width fits, never fewer than three.
        self.columns = PREVIEW_COLUMNS
        self.popup = SizePopup(self)

        layout = QVBoxLayout(self)
        self._layout = layout
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(10)
        layout.addLayout(self._build_header())
        self.accessories = AccessoryBar(theme)
        self.accessories.changed.connect(self._on_look_changed)
        layout.addWidget(self.accessories)
        layout.addWidget(self._build_cards(), 1)
        layout.addWidget(self._build_selection_strip())
        layout.addLayout(self._build_actions())

    def _build_header(self) -> QHBoxLayout:
        header = QHBoxLayout()
        self.original_label = QLabel()
        self.original_label.setFixedSize(ORIGINAL_PX, ORIGINAL_PX)
        header.addWidget(self.original_label)
        names = QVBoxLayout()
        self.name_label = QLabel("Pick an icon")
        self.name_label.setObjectName("heading")
        self.detail_label = QLabel("Looking for your icons…")
        self.detail_label.setObjectName("detail")
        self.detail_label.setWordWrap(True)
        names.addWidget(self.name_label)
        names.addWidget(self.detail_label)
        # A link of its own, so app names in the detail line are never read as markup.
        self.apps_folder_link = QLabel(
            'Delete this shortcut and drag the app out of the <a href="apps">Apps folder</a> '
            "to make a fresh one."
        )
        self.apps_folder_link.setObjectName("detail")
        self.apps_folder_link.setWordWrap(True)
        self.apps_folder_link.setTextFormat(Qt.TextFormat.RichText)
        self.apps_folder_link.linkActivated.connect(without_arguments(self.apps_folder_wanted.emit))
        self.apps_folder_link.hide()
        names.addWidget(self.apps_folder_link)
        header.addLayout(names, 1)
        self.shuffle_button = make_button(
            "Shuffle", "secondary", "Try different shades, positions and decorations", self.shuffle
        )
        text, tip = OWN_IMAGE
        self.own_image_button = make_button(text, "secondary", tip)
        self.color_button = ColorButton(self._theme)
        self.color_button.changed.connect(self._on_look_changed)
        header.addWidget(self.color_button)
        header.addWidget(self.shuffle_button)
        header.addWidget(self.own_image_button)
        return header

    def _build_cards(self) -> QScrollArea:
        host = QWidget()
        self._cards_layout = QGridLayout(host)
        self._cards_layout.setSpacing(12)
        self._cards_layout.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        scroll = QScrollArea()
        scroll.setObjectName("previewScroll")
        scroll.setWidgetResizable(True)
        scroll.setWidget(host)
        self._cards_scroll = scroll
        return scroll

    def _build_selection_strip(self) -> QFrame:
        """With several icons selected, the chosen style drawn on each of them."""
        self.selection_strip = QFrame()
        self.selection_strip.setObjectName("selectionStrip")
        column = QVBoxLayout(self.selection_strip)
        column.setContentsMargins(12, 8, 12, 8)
        self.selection_label = QLabel()
        self.selection_label.setObjectName("detail")
        column.addWidget(self.selection_label)
        self.selection_icons = QHBoxLayout()
        self.selection_icons.setSpacing(8)
        self.selection_icons.setAlignment(Qt.AlignmentFlag.AlignLeft)
        host = QWidget()
        host.setLayout(self.selection_icons)
        scroll = QScrollArea()
        scroll.setObjectName("previewScroll")
        scroll.setWidget(host)
        scroll.setWidgetResizable(True)
        scroll.setFixedHeight(SELECTION_ICON + 22)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        column.addWidget(scroll)
        self.selection_strip.hide()
        return self.selection_strip

    def _build_actions(self) -> QHBoxLayout:
        actions = QHBoxLayout()
        self.revert_button = make_button(
            "Revert", "secondary", "Put the original icon back for the selected icons"
        )
        self.all_button = make_button(
            "Apply style to all",
            "secondary",
            "Use the selected style on every icon you haven't styled or skipped yet",
        )
        self.skip_button = make_button(
            "Skip", "secondary", "Leave this one as it is and go to the next"
        )
        self.apply_button = make_button(
            "Apply", "primary", "Use the selected style (or double-click a style)"
        )
        actions.addWidget(self.revert_button)
        actions.addWidget(self.all_button)
        actions.addStretch(1)
        actions.addWidget(self.skip_button)
        actions.addWidget(self.apply_button)
        return actions

    # ---- state the window asks about ----------------------------------------

    @property
    def cards(self) -> list[PreviewCard]:
        return list(self._cards)

    @property
    def chosen(self) -> PreviewCard | None:
        return self._chosen

    @property
    def custom_image(self) -> str | None:
        """The user's own image the styles are drawn from, if one is in use."""
        return self._image

    def prepared_icon(self, target: ShortcutGroup) -> Image.Image | None:
        """The prepared original of ``target``, if its previews are showing."""
        previews = self._previews
        return previews.icon if previews and previews.group_key == target.key else None

    # ---- showing a group ----------------------------------------------------

    @override
    def minimumSizeHint(self) -> QSize:
        # Never narrower than a row of the fewest previews. Measured when asked: the
        # stylesheet sets the scrollbar's width.
        hint = super().minimumSizeHint()
        return QSize(max(hint.width(), self.cards_width()), hint.height())

    def cards_width(self, columns: int = PREVIEW_COLUMNS) -> int:
        """How wide the panel must be to show ``columns`` previews side by side; by
        default the narrowest it can be."""
        grid = self._cards_layout
        inner = grid.contentsMargins()
        outer = self._layout.contentsMargins()
        scroll = self._cards_scroll
        return (
            columns * PreviewCard.WIDTH
            + (columns - 1) * grid.horizontalSpacing()
            + inner.left()
            + inner.right()
            + 2 * scroll.frameWidth()
            + scroll.verticalScrollBar().sizeHint().width()
            + outer.left()
            + outer.right()
            + 2  # the panel's own border
        )

    def set_theme(self, theme: Theme) -> None:
        self._theme = theme
        self.accessories.set_theme(theme)
        self.color_button.set_theme(theme)
        if self._target is not None:
            self.show_group(self._target)

    def reset(self) -> None:
        """A different icon was picked: back to the default look."""
        self._seed = 0
        self.accessories.pick(None, CORNERS[0], emit=False)
        self.color_button.pick(None, emit=False)
        self._clear_cards()

    def show_message(self, text: str) -> None:
        self.detail_label.setText(text)
        self.apps_folder_link.hide()

    def show_group(self, target: ShortcutGroup) -> None:
        self._target = target
        # Each app keeps its own image until the user goes back to the app's icon.
        self._image = self._service.own_image(target)
        self._show_image_button()
        self.name_label.setText(target.name)
        self._set_detail(target, upscaled=False)
        self._clear_cards()
        self._render_previews(target)

    def update_group(self, target: ShortcutGroup) -> None:
        """The shown icon changed status (applied, say): refresh the details, keep the
        previews and the picked style."""
        if self._target is None or self._target.key != target.key:
            self.show_group(target)
            return
        self._target = target
        upscaled = self._previews.upscaled if self._previews is not None else False
        self._set_detail(target, upscaled=upscaled)

    def _on_look_changed(self) -> None:
        """The accessory or the color changed: redraw every style with it."""
        self._redraw()

    def shuffle(self) -> None:
        self._seed += 1
        self._redraw()

    def _redraw(self) -> None:
        # The current cards stay up (and the picked style stays picked) until the new
        # ones are drawn, rather than the grid going blank for a moment.
        if self._target is not None:
            self._render_previews(self._target)

    def use_custom_image(self, target: ShortcutGroup, image: str | None) -> None:
        """Draw every style of ``target`` from the user's own image (None: the app's icon
        again), and keep doing so until they switch back."""
        self._service.set_own_image(target, image)
        self.show_group(target)

    def _show_image_button(self) -> None:
        text, tip = APP_IMAGE if self._image is not None else OWN_IMAGE
        self.own_image_button.setText(text)
        self.own_image_button.setToolTip(tip)

    def _set_detail(self, target: ShortcutGroup, *, upscaled: bool) -> None:
        # Say where the style lands, so a missing taskbar pin is no surprise.
        where = ", ".join(place for place in Place if place in target.places)
        kind = target.primary.kind
        prefix = "" if kind is ItemKind.SHORTCUT else f"{kind} · "
        notes = [f"{prefix}{where} · {self._service.status(target)}"]
        if target.shared_shortcuts:
            notes.append("Shared by every user on this PC: Windows will ask for permission.")
        if upscaled:
            notes.append("This app only ships a small icon, so styles may look a little soft.")
        self.detail_label.setText("  ".join(notes))

    def _render_previews(self, target: ShortcutGroup) -> None:
        theme, seed, service, image = self._theme, self._seed, self._service, self._image
        accessory, corner = self.accessories.accessory, self.accessories.corner
        color = self.color_button.color
        # Shuffle and theme switches keep the same original; skip re-extracting it.
        cached = (
            self._previews if self._previews and self._previews.group_key == target.key else None
        )

        def work(_report: Callable[[object], None]) -> PreviewSet:
            if cached is not None:
                icon, upscaled = cached.icon, cached.upscaled
            else:
                extracted = service.original_icon(target)
                icon, upscaled = ops.prepare(extracted.image)
                upscaled = upscaled or extracted.upscaled
            source = icon if image is None else service.styles.custom_source(image)
            previews = (
                []
                if image is None
                else [
                    Preview("Your image", Choice.custom(image), to_qimage(ops.fit_output(source)))
                ]
            )
            for recipe in analyze.order_recipes(theme.recipes, source):
                choice = Choice(
                    theme.id,
                    recipe.id,
                    seed,
                    custom_image=image,
                    accessory=accessory,
                    corner=corner,
                    color=color,
                )
                picture = service.styles.picture(choice, source)
                own_row = recipe.family in OWN_ROW
                previews.append(Preview(recipe.label, choice, to_qimage(picture), own_row=own_row))
            shown = to_qimage(ops.fit_output(icon))  # the same size as the styles
            return PreviewSet(target.key, icon, shown, upscaled, previews)

        self._token += 1
        token = self._token
        self.apps_folder_link.hide()
        self._jobs.start(
            work,
            on_done=lambda result: self._on_previews(token, result),
            on_failed=lambda message: self._on_preview_failed(token, message),
        )

    def _on_previews(self, token: int, result: object) -> None:
        target = self._target
        if token != self._token or not isinstance(result, PreviewSet):
            return
        if target is None or target.key != result.group_key:
            return
        self._previews = result
        ratio = self.devicePixelRatioF()
        self.original_label.setPixmap(pixmap_at(result.original, ORIGINAL_PX, ratio))
        self._set_detail(target, upscaled=result.upscaled)
        self._show_cards()

    def _on_preview_failed(self, token: int, message: str) -> None:
        if token == self._token:
            self.detail_label.setText(f"Couldn't read this app's icon: {message}")
            # Only a .lnk shortcut can be made again from the Apps folder.
            target = self._target
            shortcut = target is not None and target.primary.kind is ItemKind.SHORTCUT
            self.apps_folder_link.setVisible(shortcut)

    # ---- cards --------------------------------------------------------------

    @override
    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        # A wider panel shows more previews per row rather than empty space.
        columns = PREVIEW_COLUMNS
        while self.cards_width(columns + 1) <= event.size().width():
            columns += 1
        if columns != self.columns:
            self.columns = columns
            self._place_cards()

    def _show_cards(self) -> None:
        # Redrawn with another accessory, color or shuffle, the same style stays picked.
        picked = self._chosen.choice.recipe if self._chosen is not None else None
        self._clear_cards()
        if self._previews is None:
            return
        for preview in self._previews.previews:
            card = PreviewCard(preview.choice, preview.label, preview.image)
            card.clicked.connect(self.choose)
            card.activated.connect(self._choose_and_activate)
            card.hovered.connect(self._on_card_hover)
            self._cards.append(card)
        self._place_cards()
        same = (c for c in self._cards if c.choice.recipe == picked)
        self.choose(next(same, self._cards[0]))

    def _place_cards(self) -> None:
        if self._previews is None:
            return
        columns = self.columns
        slot = 0
        own_row = False
        for preview, card in zip(self._previews.previews, self._cards, strict=False):
            if preview.own_row and not own_row and slot % columns:
                slot += columns - slot % columns  # start a fresh row
            own_row = preview.own_row
            self._cards_layout.removeWidget(card)
            self._cards_layout.addWidget(card, *divmod(slot, columns))
            slot += 1

    def _clear_cards(self) -> None:
        self.popup.hide()
        for card in self._cards:
            # Out of the layout and hidden now; deleteLater() alone would leave the old
            # cards painted until the event loop gets round to deleting them.
            self._cards_layout.removeWidget(card)
            card.hide()
            card.deleteLater()
        self._cards.clear()
        self._chosen = None
        self.chosen_changed.emit()

    def choose(self, card: object) -> None:
        if not isinstance(card, PreviewCard):
            return
        for other in self._cards:
            other.set_selected(other is card)
        self._chosen = card
        self.chosen_changed.emit()

    def _choose_and_activate(self, card: object) -> None:
        self.choose(card)
        self.activated.emit()

    def _on_card_hover(self, card: object, entered: bool) -> None:
        if not entered or not isinstance(card, PreviewCard) or self._previews is None:
            self.popup.hide()
            return
        at = card.mapToGlobal(QPoint(card.width() + 6, 0))
        self.popup.show_for(self._previews.original, card.image, at)

    # ---- buttons and the multi-select strip ---------------------------------

    def set_busy(self, busy: bool) -> None:
        """While a change runs, the buttons that start another one are off."""
        self._busy = busy
        self.update_actions(self._selected)

    def update_actions(self, selected: Sequence[ShortcutGroup]) -> None:
        self._selected = list(selected)
        chosen = self._chosen
        has_target = self._target is not None
        idle = not self._busy
        self.apply_button.setEnabled(idle and bool(selected) and chosen is not None)
        self.apply_button.setText(f"Apply to {len(selected)}" if len(selected) > 1 else "Apply")
        self.all_button.setEnabled(idle and chosen is not None and not chosen.choice.uses_own_image)
        self.skip_button.setEnabled(idle and bool(selected))
        styled = any(self._service.status(g) in REVERTIBLE for g in selected)
        self.revert_button.setEnabled(idle and styled)
        self.shuffle_button.setEnabled(has_target)
        self.own_image_button.setEnabled(idle and has_target)
        self._update_strip(selected)

    def _update_strip(self, selected: Sequence[ShortcutGroup]) -> None:
        card = self._chosen
        if len(selected) < 2 or card is None:
            self._strip_token += 1  # stop drawing into a strip nobody sees
            self.selection_strip.hide()
            return
        self.selection_label.setText(f"“{card.label}” on {count(selected, 'selected icon')}:")
        clear_layout(self.selection_icons)
        slots: dict[str, QLabel] = {}
        for target in selected:
            label = QLabel()
            label.setFixedSize(SELECTION_ICON, SELECTION_ICON)
            label.setToolTip(target.name)
            self.selection_icons.addWidget(label)
            slots[target.key] = label
        self.selection_strip.show()

        choice = card.choice
        service = self._service
        self._strip_token += 1
        token = self._strip_token

        def work(report: Callable[[object], None]) -> None:
            own: Image.Image | None = None  # an own image looks the same on every icon
            for target in selected:
                if token != self._strip_token:
                    return  # the selection or style changed; stop drawing this one
                try:
                    if choice.uses_own_image:
                        if own is None:
                            own, _ = service.styles.render(choice)
                        image = own
                    else:
                        icon, _ = ops.prepare(service.original_icon(target).image)
                        image = service.styles.picture(choice, icon)
                except Exception:  # one unreadable icon leaves an empty slot, nothing more
                    log.exception("could not preview %s", target.name)
                    continue
                report(StripIcon(target.key, to_qimage(image)))

        def on_icon(payload: object) -> None:
            if token == self._strip_token and isinstance(payload, StripIcon):
                label = slots.get(payload.key)
                if label is not None:
                    ratio = self.devicePixelRatioF()
                    label.setPixmap(pixmap_at(payload.image, SELECTION_ICON, ratio))

        self._jobs.start(work, on_progress=on_icon)
