"""The Iconbloom window: assembles the panels and turns button presses into changes."""

import logging
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import override

from PIL import Image
from PySide6.QtCore import QEvent, QObject, QSignalBlocker, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QCloseEvent, QGuiApplication, QIcon, QResizeEvent
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app import __version__
from app.changes import REVERTIBLE, SHARED_REASON, ChangeReport, shared_reset_message
from app.service import IconService
from app.settings import Settings
from app.ui import UI_DIR, palette
from app.ui.change_runner import ChangeRunner
from app.ui.controls import count, guarded, make_button, make_toggle, without_arguments
from app.ui.jobs import JobRunner
from app.ui.notice import NoticeBar
from app.ui.shortcut_list import ShortcutList
from app.ui.style_picker import PREVIEW_COLUMNS, StylePicker
from app.ui.taskbar_page import TaskbarPage
from app.ui.update_flow import UpdateFlow
from app.updates import Updater
from engine.recipes import RENDER_VERSION
from engine.themes import DEFAULT_THEME, Theme, ThemeError
from platform_win.shortcuts import Place, ShortcutGroup

log = logging.getLogger(__name__)

APP_ICON = UI_DIR / "iconbloom.png"
# Wait this long after the selection moves before rendering, so holding an
# arrow key doesn't queue a full render for every icon it passes.
SELECT_DELAY_MS = 80
STATUS_MESSAGE_MS = 5000
# Icons shown in the taskbar picture: the user's pins, or other apps when there are none.
TASKBAR_ICONS = 6


class MainWindow(QMainWindow):
    def __init__(
        self,
        service: IconService,
        *,
        hard_refresh: Callable[[], None],
        updater: Updater | None = None,
        wallpaper: Callable[[], Image.Image | None] = lambda: None,
        apps_folder: Callable[[], None] = lambda: None,
    ) -> None:
        super().__init__()
        self.service = service
        self.settings = Settings.load(service.paths.settings)
        self.jobs = JobRunner(self)
        self._hard_refresh = hard_refresh
        self._wallpaper = wallpaper
        self._apps_folder = apps_folder
        self._theme_names = service.styles.theme_names()
        theme, broken = self._first_working_theme()
        self._theme_id = theme.id
        self._redraw_offered = False

        self.setWindowTitle("Iconbloom")
        self.setWindowIcon(QIcon(str(APP_ICON)))
        self.resize(1180, 760)
        self.notice = NoticeBar()
        self.shortcuts = ShortcutList(service, self.jobs)
        self.picker = StylePicker(service, self.jobs, theme)
        self.changes = ChangeRunner(
            self,
            self.jobs,
            self.notice,
            self.statusBar(),
            self.settings,
            service.paths,
            refresh_icons=self.refresh_icons,
            reload=self.shortcuts.reload,
            on_busy=self._on_busy,
        )
        self.updates = UpdateFlow(
            self,
            self.jobs,
            self.notice,
            updater or Updater(),
            service.paths.root / "updates",
            close_app=self.close,
        )
        self._build(theme.id)
        if broken:
            self.notice.show_message(
                f"The theme “{broken[0]}” couldn't be loaded, so another one is showing. "
                "Its file has a mistake; the log says which."
            )
        self._connect()
        self.set_dark_mode(self._wants_dark_mode(), save=False)

        self._select_timer = QTimer(self)
        self._select_timer.setSingleShot(True)
        self._select_timer.setInterval(SELECT_DELAY_MS)
        self._select_timer.timeout.connect(self._show_current)
        QTimer.singleShot(0, self.shortcuts.reload)
        if self.settings.check_for_updates:
            QTimer.singleShot(0, self.updates.check)

    # ---- layout -------------------------------------------------------------

    def _build(self, theme_id: str) -> None:
        root = QWidget()
        root.setObjectName("root")
        outer = QVBoxLayout(root)
        outer.setContentsMargins(18, 14, 18, 18)
        outer.setSpacing(12)
        outer.addLayout(self._build_top_bar(theme_id))
        outer.addWidget(self.notice)
        self.panels = Panels(self.shortcuts, self.picker)
        # The Taskbar page is made the first time it's opened, so starting stays quick.
        self.pages = QStackedWidget()
        self.pages.addWidget(self.panels)
        self.taskbar_page: TaskbarPage | None = None
        outer.addWidget(self.pages, 1)
        self.setCentralWidget(root)
        self._build_status_bar()

    def _build_top_bar(self, theme_id: str) -> QHBoxLayout:
        bar = QHBoxLayout()
        title = QLabel("Iconbloom")
        title.setObjectName("title")
        bar.addWidget(title)
        bar.addSpacing(16)
        bar.addWidget(QLabel("Theme"))
        self.theme_box = QComboBox()
        for known_id, name in self._theme_names:
            self.theme_box.addItem(name, known_id)
        self.theme_box.setCurrentIndex(max(0, self.theme_box.findData(theme_id)))
        self.theme_box.setToolTip("The look every style is drawn in")
        bar.addWidget(self.theme_box)
        bar.addSpacing(16)
        bar.addLayout(self._build_page_switch())
        bar.addStretch(1)
        bar.addWidget(self._build_more_menu())
        self.revert_all_button = make_button(
            "Revert all",
            "danger",
            "Put every icon and taskbar setting Iconbloom changed back to the original",
            self.revert_all,
        )
        bar.addWidget(self.revert_all_button)
        return bar

    def _build_page_switch(self) -> QHBoxLayout:
        """Icons | Taskbar: which of the two pages fills the window."""
        row = QHBoxLayout()
        row.setSpacing(4)
        group = QButtonGroup(self)
        self.page_buttons: list[QPushButton] = []
        for text, tip in (
            ("Icons", "Style your desktop, taskbar and Start menu icons"),
            ("Taskbar", "Give the taskbar itself your theme's look"),
        ):
            button = make_toggle(QPushButton, text, "tab", tip)
            group.addButton(button)
            row.addWidget(button)
            self.page_buttons.append(button)
            button.setVisible(self.service.taskbar is not None)
        self.page_buttons[0].setChecked(True)
        self.page_buttons[0].clicked.connect(without_arguments(self.show_icons))
        self.page_buttons[1].clicked.connect(without_arguments(self.show_taskbar))
        return row

    def _build_more_menu(self) -> QToolButton:
        self.more_menu = QMenu(self)
        self.more_menu.setToolTipsVisible(True)
        # The actions that change icons, turned off while another change runs.
        self.change_actions: list[QAction] = []
        for text, slot, tip in (
            (
                "Reapply my icons",
                self.reapply_all,
                "Put your chosen styles back on icons that an app update reset",
            ),
            (
                "Refresh Windows icons…",
                self.refresh_icons,
                "Clear Windows' icon cache and restart Explorer, for icons that look stale",
            ),
            (
                "Delete unused icon files",
                self.clean_up,
                "Remove icons Iconbloom made earlier that nothing uses any more",
            ),
        ):
            action = self.more_menu.addAction(text)
            action.setToolTip(tip)
            action.triggered.connect(without_arguments(slot))
            self.change_actions.append(action)
        self.apps_folder_action = self.more_menu.addAction("Open the Apps folder")
        self.apps_folder_action.setToolTip(
            "Every app on this PC. Drag one onto your desktop to make a shortcut to style"
        )
        self.apps_folder_action.triggered.connect(without_arguments(self.open_apps_folder))
        self.more_menu.addSeparator()
        self.sign_in_action = self.more_menu.addAction("Fix reset icons automatically")
        self.sign_in_action.setCheckable(True)
        self.sign_in_action.setToolTip(
            "Starts with Windows and quietly puts back icons an app update reset, moments "
            "after it happens, without opening Iconbloom"
        )
        self.sign_in_action.setVisible(self.service.sign_in is not None)
        self._show_sign_in()
        self.sign_in_action.toggled.connect(self._on_sign_in_toggled)
        self._start_keeper()
        self.dark_mode_action = self.more_menu.addAction("Dark mode")
        self.dark_mode_action.setCheckable(True)
        self.dark_mode_action.setToolTip("Switch Iconbloom's window between light and dark")
        self.dark_mode_action.toggled.connect(self.set_dark_mode)
        more = QToolButton()
        more.setObjectName("more")
        more.setText("More")
        more.setToolTip("Less common actions")
        more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        more.setCursor(Qt.CursorShape.PointingHandCursor)
        more.setMenu(self.more_menu)
        return more

    def _build_status_bar(self) -> None:
        bar = self.statusBar()
        self.reapply_box = QCheckBox("Reapply reset icons")
        self.reapply_box.setToolTip(
            "When Iconbloom starts, put your styles back on icons an app update reset. "
            "Chrome, for one, resets its icon every time it updates."
        )
        self.reapply_box.setChecked(self.settings.reapply_at_start)
        self.reapply_box.toggled.connect(self._on_reapply_toggled)
        bar.addPermanentWidget(self.reapply_box)
        self.update_box = QCheckBox("Check for updates")
        self.update_box.setToolTip(
            "Ask GitHub for a newer version when Iconbloom starts. It's the only time "
            "Iconbloom uses the internet, and nothing is installed unless you click Update now."
        )
        self.update_box.setChecked(self.settings.check_for_updates)
        self.update_box.toggled.connect(self._on_update_toggled)
        bar.addPermanentWidget(self.update_box)
        bar.addPermanentWidget(QLabel(f"v{__version__}"))

    def _connect(self) -> None:
        self.theme_box.currentIndexChanged.connect(self._on_theme_changed)
        self.shortcuts.current_changed.connect(self._on_current_changed)
        self.shortcuts.selection_changed.connect(self._update_actions)
        # Once per launch, before the redraw offer can take the notice bar.
        self.shortcuts.scanned.connect(
            self._reapply_at_start, Qt.ConnectionType.SingleShotConnection
        )
        self.shortcuts.scanned.connect(self._on_scanned)
        self.picker.chosen_changed.connect(self._update_actions)
        self.picker.activated.connect(self.apply_chosen)
        self.picker.apps_folder_wanted.connect(self.open_apps_folder)
        picker = self.picker
        picker.own_image_button.clicked.connect(without_arguments(self.use_own_image))
        picker.revert_button.clicked.connect(without_arguments(self.revert_selected))
        picker.all_button.clicked.connect(without_arguments(self.apply_style_to_all))
        picker.skip_button.clicked.connect(without_arguments(self.skip_selected))
        picker.apply_button.clicked.connect(without_arguments(self.apply_chosen))
        app = QGuiApplication.instance()
        if isinstance(app, QGuiApplication):
            app.applicationStateChanged.connect(self._on_app_state_changed)

    def _on_app_state_changed(self, state: Qt.ApplicationState) -> None:
        # Coming back to the window after installing or deleting something: show it.
        # A change in progress reloads the list itself when it finishes.
        if state is Qt.ApplicationState.ApplicationActive and not self.changes.running:
            self.shortcuts.rescan()

    # ---- following the selection --------------------------------------------

    def _on_current_changed(self) -> None:
        self.picker.reset()
        if self.shortcuts.current_group() is not None:
            self._select_timer.start()

    def _show_current(self) -> None:
        target = self.shortcuts.current_group()
        if target is not None:
            self.picker.show_group(target)

    def _on_scanned(self, found: int) -> None:
        if not found:
            self.picker.show_message("No icons found on your desktop or Start menu.")
        self._offer_redraw()

    def _reapply_at_start(self) -> None:
        """Put back styles that app updates reset since last time. Unasked, so it never
        brings up a permission prompt or a dialog, and never makes a new shortcut."""
        if not self.settings.reapply_at_start:
            return
        lost = self.service.needs_reapply(self.shortcuts.groups, recreate_deleted=False)
        if not lost:
            return

        def done(report: ChangeReport) -> None:
            for target in lost:
                self.shortcuts.refresh_group(target)
            self._after_start_pass(report, lost)

        self.changes.run(
            "Putting your icons back…",
            lost,
            lambda progress: self.service.reapply(lost, recreate_deleted=False, progress=progress),
            done,
            quiet=True,
        )

    def _after_start_pass(self, report: ChangeReport, lost: Sequence[ShortcutGroup]) -> None:
        shared = {p for p, why in report.skipped if why == SHARED_REASON}
        stuck = [p for p, why in report.skipped if why != SHARED_REASON]
        said: list[str] = []
        if report.changed:
            said.append(f"Put back {count(report.changed, 'icon')} an app update had reset.")
        if stuck:
            said.append(
                f"Couldn't change {count(stuck, 'icon')}: More > Reapply my icons says why."
            )
        if said:
            self._say(" ".join(said))
        if shared and not self.notice.isVisible():
            names = [g.name for g in lost if any(s.path in shared for s in g.shortcuts)]
            self.notice.show_message(
                shared_reset_message(names),
                [("Put back", self.reapply_all, "Reapply your styles to the reset icons")],
            )
        elif report.changed:
            self._offer_fixing_automatically()

    def _offer_fixing_automatically(self) -> None:
        """After an update reset icons: Iconbloom could have put them back by itself."""
        sign_in = self.service.sign_in
        if (
            sign_in is None
            or self.settings.auto_fix_declined
            or self.notice.isVisible()
            or guarded(self, sign_in.is_on) is not False
        ):
            return

        def decline() -> None:
            self.settings.auto_fix_declined = True
            self._save_settings()

        self.notice.show_message(
            "Iconbloom can put icons back by itself from now on, moments after an app "
            "update resets them, without being open.",
            [
                (
                    "Fix automatically",
                    lambda: self.sign_in_action.setChecked(True),
                    "Same as More > Fix reset icons automatically",
                ),
                ("Not now", decline, "Don't offer this again"),
            ],
        )

    def _offer_redraw(self) -> None:
        """Once per version: icons styled by an older Iconbloom can be drawn again."""
        if self._redraw_offered or self.settings.redraw_declined >= RENDER_VERSION:
            return
        old = self.service.drawn_before(self.shortcuts.groups)
        if not old or self.notice.isVisible():
            return
        self._redraw_offered = True
        self.notice.show_message(
            f"Iconbloom draws icons better now: {count(old, 'of your styled icon')} "
            "can be redrawn to match, for example to keep their full size.",
            [
                ("Redraw my icons", self.redraw_old, "Draw your chosen styles again"),
                ("Not now", self._decline_redraw, "Don't ask again until the next change"),
            ],
        )

    def _decline_redraw(self) -> None:
        self.settings.redraw_declined = RENDER_VERSION
        self._save_settings()

    def redraw_old(self) -> None:
        if not self._idle():
            return
        old = self.service.drawn_before(self.shortcuts.groups)
        if not old:
            return
        include_shared = self.changes.ask_about_shared(old)
        if include_shared is None:
            return
        self.changes.run(
            "Redrawing your icons…",
            old,
            lambda progress: self.service.redraw(
                old, include_shared=include_shared, progress=progress
            ),
            lambda report: self._say(f"Redrew {count(report.changed, 'icon')}"),
            reload=True,
        )

    def _update_actions(self) -> None:
        self.picker.update_actions(self.shortcuts.selected_groups())

    def _first_working_theme(self) -> tuple[Theme, list[str]]:
        """The default theme, or the first that loads; and the names of any that didn't."""
        ids = [theme_id for theme_id, _ in self._theme_names]
        names = dict(self._theme_names)
        if DEFAULT_THEME in ids:
            ids.remove(DEFAULT_THEME)
            ids.insert(0, DEFAULT_THEME)
        broken: list[str] = []
        for theme_id in ids:
            try:
                return self.service.styles.theme(theme_id), broken
            except (ThemeError, OSError) as exc:
                log.error("theme %s can't be loaded: %s", theme_id, exc)
                broken.append(names[theme_id])
        raise ThemeError("no theme could be loaded")

    def _on_theme_changed(self) -> None:
        theme_id = self.theme_box.currentData()
        if not isinstance(theme_id, str) or theme_id == self._theme_id:
            return

        def switch() -> bool:
            theme = self.service.styles.theme(theme_id)
            self.picker.set_theme(theme)
            if self.taskbar_page is not None:
                self.taskbar_page.set_theme(theme)
            return True

        if guarded(self, switch):
            self._theme_id = theme_id
        else:
            # Stay on the theme that works, and show it as the one picked.
            with QSignalBlocker(self.theme_box):
                self.theme_box.setCurrentIndex(self.theme_box.findData(self._theme_id))

    # ---- pages --------------------------------------------------------------

    def show_icons(self) -> None:
        self.page_buttons[0].setChecked(True)
        self.pages.setCurrentIndex(0)

    def show_taskbar(self) -> None:
        taskbar = self.service.taskbar
        if taskbar is None:
            return
        if self.taskbar_page is None:
            theme = guarded(self, lambda: self.service.styles.theme(self._theme_id))
            if theme is None:
                return
            page = guarded(
                self,
                lambda: TaskbarPage(
                    taskbar, self.jobs, theme, self._taskbar_icons, self._wallpaper
                ),
            )
            if page is None:
                return
            self.taskbar_page = page
            self.taskbar_page.said.connect(self._say)
            self.pages.addWidget(self.taskbar_page)
        self.page_buttons[1].setChecked(True)
        self.taskbar_page.refresh()
        self.pages.setCurrentWidget(self.taskbar_page)

    def _taskbar_icons(self) -> list[Image.Image]:
        """The icons the taskbar shows now, themed ones included. Runs off the UI thread."""
        groups = self.shortcuts.groups
        pinned = [g for g in groups if Place.TASKBAR in g.places] or groups
        icons: list[Image.Image] = []
        for group in pinned[:TASKBAR_ICONS]:
            try:
                icons.append(self.service.current_icon(group))
            except (OSError, ValueError) as exc:
                log.debug("no icon for %s in the taskbar picture: %s", group.name, exc)
        return icons

    # ---- actions ------------------------------------------------------------

    def _idle(self) -> bool:
        """False, with a word to the user, while another change is still running."""
        if self.changes.running:
            self._say("One moment: the last change is still finishing")
            return False
        return True

    def _on_busy(self, busy: bool) -> None:
        if busy:
            self.shortcuts.invalidate()
        else:
            self.shortcuts.resume()
        self.picker.set_busy(busy)
        self.revert_all_button.setEnabled(not busy)
        for action in self.change_actions:
            action.setEnabled(not busy)
        if busy:
            QApplication.setOverrideCursor(Qt.CursorShape.BusyCursor)
            self.statusBar().showMessage("Working…")
        else:
            QApplication.restoreOverrideCursor()
            self.statusBar().clearMessage()

    def apply_chosen(self) -> None:
        if not self._idle():
            return
        card = self.picker.chosen
        targets = self.shortcuts.selected_groups()
        if card is None or not targets:
            return
        include_shared = self.changes.ask_about_shared(targets)
        if include_shared is None:
            return
        prepared = {
            t.key: icon for t in targets if (icon := self.picker.prepared_icon(t)) is not None
        }
        choice = card.choice

        def done(report: ChangeReport) -> None:
            if len(targets) == 1:
                # Stay on the icon just styled, with its style still picked.
                self.picker.update_group(self.shortcuts.refresh_group(targets[0]))
                self._update_actions()
            else:
                self.shortcuts.reload()
            if report.changed:
                self._say(f"Applied “{card.label}” to {count(report.changed, 'icon')}")

        self.changes.run(
            "Applying your style…",
            targets,
            lambda progress: self.service.apply_many(
                targets,
                lambda _g: choice,
                include_shared=include_shared,
                prepared=prepared,
                progress=progress,
            ),
            done,
        )

    def skip_selected(self) -> None:
        if not self._idle():
            return
        targets = self.shortcuts.selected_groups()
        for target in targets:
            self.service.skip(target)
            self.shortcuts.refresh_group(target)
        if targets:
            self.shortcuts.select_next_untouched()

    def revert_selected(self) -> None:
        if not self._idle():
            return
        targets = [
            g for g in self.shortcuts.selected_groups() if self.service.status(g) in REVERTIBLE
        ]
        if not targets:
            return

        def done(_report: ChangeReport) -> None:
            for target in targets:
                self.shortcuts.refresh_group(target)
            current = self.shortcuts.current_group()
            if current is not None:
                self.picker.show_group(current)
            names = targets[0].name if len(targets) == 1 else count(targets, "icon")
            self._say(f"{names}: back to the original icon")

        self.changes.run(
            "Putting the original back…",
            targets,
            lambda _progress: _merged(self.service.revert(t) for t in targets),
            done,
        )

    def revert_all(self) -> None:
        if not self._idle():
            return
        answer = QMessageBox.question(
            self,
            "Revert everything?",
            "Put every icon and taskbar setting Iconbloom changed back to the original?",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.changes.run(
            "Putting every original back…",
            [],
            lambda _progress: self.service.revert_all(),
            self._after_revert_all,
            reload=True,
        )

    def use_own_image(self, path: Path | None = None) -> None:
        """Style a picture of the user's own; while one is in use, the same button goes
        back to the app's icon."""
        if not self._idle():
            return
        target = self.shortcuts.current_group()
        if target is None:
            return
        if path is None and self.service.own_image(target) is not None:
            self.picker.use_custom_image(target, None)
            return
        if path is None:
            chosen, _ = QFileDialog.getOpenFileName(
                self,
                "Use my own image",
                str(Path.home()),
                "Images (*.png *.jpg *.jpeg *.webp *.gif *.ico *.bmp)",
            )
            if not chosen:
                return
            path = Path(chosen)
        source = path
        choice = guarded(self, lambda: self.service.styles.store_custom_image(source))
        if choice is not None and choice.custom_image is not None:
            self.picker.use_custom_image(target, choice.custom_image)

    def apply_style_to_all(self) -> None:
        if not self._idle():
            return
        card = self.picker.chosen
        if card is None or card.choice.uses_own_image:
            return
        choice = card.choice
        targets = [g for g in self.shortcuts.groups if self.service.is_untouched(g)]
        answer = QMessageBox.question(
            self,
            "Apply this style to all?",
            f"Use “{card.label}” on {count(targets, 'untouched icon')}?",
        )
        if answer != QMessageBox.StandardButton.Yes or not targets:
            return
        include_shared = self.changes.ask_about_shared(targets)
        if include_shared is None:
            return
        self.changes.run(
            "Styling your icons…",
            targets,
            lambda progress: self.service.apply_many(
                targets, lambda _g: choice, include_shared=include_shared, progress=progress
            ),
            lambda report: self._say(f"Applied “{card.label}” to {count(report.changed, 'icon')}"),
            reload=True,
        )

    def _after_revert_all(self, report: ChangeReport) -> None:
        self._say(_reverted(report))
        self._show_sign_in()  # Revert all stops it too
        if self.taskbar_page is not None:
            self.taskbar_page.refresh()

    def reapply_all(self) -> None:
        if not self._idle():
            return
        lost = self.service.needs_reapply(self.shortcuts.groups)
        if not lost:
            self._say("Nothing needed reapplying")
            return
        include_shared = self.changes.ask_about_shared(lost)
        if include_shared is None:
            return
        self.changes.run(
            "Reapplying your icons…",
            lost,
            lambda progress: self.service.reapply(
                lost, include_shared=include_shared, progress=progress
            ),
            lambda report: self._say(f"Reapplied {count(report.changed, 'icon')}"),
            reload=True,
        )

    def open_apps_folder(self) -> None:
        guarded(self, self._apps_folder)

    def refresh_icons(self) -> None:
        if not self._idle():
            return
        answer = QMessageBox.question(
            self,
            "Refresh icons?",
            "If some icons still look old, Windows can clear its icon cache and redraw "
            "them all. This restarts Explorer, so the taskbar disappears for a few "
            "seconds.\n\nContinue?",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        def refresh(_progress: object) -> ChangeReport:
            # Restarting Explorer takes a few seconds; off the window's thread.
            self._hard_refresh()
            return ChangeReport(dry_run=False)

        self.changes.run(
            "Refreshing Windows icons…", [], refresh, lambda _r: self._say("Icons refreshed")
        )

    def clean_up(self) -> None:
        if not self._idle():
            return
        self.changes.run(
            "Deleting unused icon files…",
            [],
            lambda _progress: self.service.cleanup(),
            lambda report: self._say(f"Removed {count(report.removed, 'unused icon file')}"),
        )

    def _on_sign_in_toggled(self, on: bool) -> None:
        sign_in = self.service.sign_in
        if sign_in is not None:
            guarded(self, lambda: sign_in.set(on))
            self._show_sign_in()

    def _start_keeper(self) -> None:
        """With the option on, make sure it's running now, not only from the next sign-in:
        after an update, say, which stopped it to replace its files."""
        sign_in = self.service.sign_in
        if sign_in is not None:
            try:
                sign_in.run_now()
            except OSError:
                log.exception("could not start fixing reset icons")

    def _show_sign_in(self) -> None:
        """Tick the item to match Windows' startup list, which the person can also edit."""
        sign_in = self.service.sign_in
        if sign_in is None:
            return
        with QSignalBlocker(self.sign_in_action):
            self.sign_in_action.setChecked(bool(guarded(self, sign_in.is_on)))

    def _save_settings(self) -> None:
        guarded(self, lambda: self.settings.save(self.service.paths.settings))

    def _on_reapply_toggled(self, enabled: bool) -> None:
        self.settings.reapply_at_start = enabled
        self._save_settings()

    def _on_update_toggled(self, enabled: bool) -> None:
        self.settings.check_for_updates = enabled
        self.settings.update_check_chosen = True
        self._save_settings()
        if enabled:
            self.updates.check()

    def _wants_dark_mode(self) -> bool:
        return palette.wants_dark(self.settings.dark_mode)

    def set_dark_mode(self, dark: bool, save: bool = True) -> None:
        """Restyle the whole window; ``save`` remembers it as the user's choice."""
        app = QApplication.instance()
        if isinstance(app, QApplication):
            palette.apply(app, palette.DARK if dark else palette.LIGHT)
        self.shortcuts.grid.viewport().update()
        with QSignalBlocker(self.dark_mode_action):
            self.dark_mode_action.setChecked(dark)
        if save:
            self.settings.dark_mode = dark
            self._save_settings()

    def _say(self, message: str) -> None:
        self.statusBar().showMessage(message, STATUS_MESSAGE_MS)

    @override
    def closeEvent(self, event: QCloseEvent) -> None:
        self._select_timer.stop()
        self.jobs.shutdown()
        super().closeEvent(event)


def _reverted(report: ChangeReport) -> str:
    message = f"Reverted {count(report.changed, 'icon')}"
    return message + " and the taskbar" if report.taskbar else message


def _merged(reports: Iterable[ChangeReport]) -> ChangeReport:
    merged = ChangeReport(dry_run=False)
    for report in reports:
        merged.extend(report)
    return merged


class Panels(QWidget):
    """The icon list beside the style picker.

    The list is always a whole number of tile columns wide, from two to four as the
    window grows, and the picker gets the rest. There's no divider to drag, so neither
    side can be squeezed shut.
    """

    GAP = 12
    MAX_COLUMNS = 4
    # As the window grows each side takes a turn, so neither leaves the other cramped:
    # the list to three columns, the styles to four per row, the list to four. Anything
    # wider goes to the styles.
    TURNS = ((3, PREVIEW_COLUMNS), (3, PREVIEW_COLUMNS + 1), (MAX_COLUMNS, PREVIEW_COLUMNS + 1))

    def __init__(
        self, shortcuts: ShortcutList, picker: StylePicker, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._shortcuts = shortcuts
        self._picker = picker
        self.columns = 0
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(self.GAP)
        layout.addWidget(shortcuts)
        layout.addWidget(picker, 1)
        shortcuts.installEventFilter(self)
        self._fit()

    @override
    def minimumSizeHint(self) -> QSize:
        # From the fewest columns, not the current ones (the list's fixed width), so a
        # window that showed four columns can still be made narrower.
        hint = super().minimumSizeHint()
        least = self._shortcuts.width_for(self._shortcuts.least_columns())
        return QSize(least + self.GAP + self._picker.minimumSizeHint().width(), hint.height())

    @override
    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._fit()

    @override
    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        # The tabs' counts change after a scan, which can change the fewest columns the
        # list needs; the list hears about it, not this widget.
        if watched is self._shortcuts and event.type() == QEvent.Type.LayoutRequest:
            self._fit()
        return False

    def _fit(self) -> None:
        columns = self._shortcuts.least_columns()
        for tiles, previews in self.TURNS:
            width = self._shortcuts.width_for(tiles) + self.GAP + self._picker.cards_width(previews)
            if width <= self.width():
                columns = max(columns, tiles)
        if columns != self.columns:
            self.columns = columns
            self._shortcuts.setFixedWidth(self._shortcuts.width_for(columns))
