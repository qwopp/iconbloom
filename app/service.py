"""Apply, revert and reapply themed icons: the one place shortcuts get changed.

It also holds the taskbar's service (app/taskbar.py), so Revert all, the CLI's
revert-all and the uninstaller put the taskbar back too.

The UI and the CLI both go through ``IconService``. Every change follows the
same order, so a crash at any step leaves a recoverable state:

1. write the generated .ico file
2. record the shortcut's original in the backup manifest (saved to disk)
3. point the shortcut at the new .ico
4. note the shortcut's new hash in the manifest, and the choice in choices.json

A Store app has no shortcut to change, so styling one creates a shortcut on the
desktop instead (see platform_win/store_apps.py), recorded as "wasn't there" so
revert removes it again.
"""

import functools
import logging
import threading
from collections.abc import Callable, Generator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Concatenate, Protocol

from PIL import Image

from app.changes import (
    DECLINED_REASON,
    REVERTIBLE,
    SHARED_REASON,
    ChangeReport,
    Progress,
    ShortcutStateError,
    Status,
)
from app.choices import Choice, ChoiceStore
from app.elevation import Action, ElevatedItem, ElevatedResult, Elevator, WindowsElevator
from app.styles import Styles
from app.taskbar import TaskbarService
from engine import ops
from engine.ico import build_ico
from engine.recipes import RENDER_VERSION
from engine.themes import THEMES_DIR
from platform_win.backup import UNKNOWN, BackupManifest, TaskbarBackup, state_hash
from platform_win.elevate import ElevationDeclinedError, is_inside
from platform_win.extract import ExtractedIcon, ExtractionError, extract_icon, read_icon_file
from platform_win.fileio import atomic_write, file_lock
from platform_win.item_io import windows_item_io
from platform_win.paths import AppPaths, default_app_paths, is_network_path
from platform_win.refresh import notify_icons_changed
from platform_win.shell_icons import WINDOWS_ICONS
from platform_win.shortcuts import (
    SHARED_SOURCES,
    STORE_APP_PREFIX,
    IconLocation,
    ItemIO,
    ItemKind,
    ScanRoot,
    Shortcut,
    ShortcutGroup,
    Source,
    WindowsIcon,
    default_roots,
    key_program,
    link_key,
    normalize_path,
    scan,
)
from platform_win.startup import SignInRun, windows_sign_in_run
from platform_win.store_apps import StoreApp, StoreApps, WindowsStoreApps
from platform_win.taskbar import windows_taskbar_io

log = logging.getLogger(__name__)

# What one item can fail with without stopping the rest of a batch: a locked or
# unreadable file, unreadable text, or an item in a state we won't touch.
ITEM_ERRORS = (OSError, ValueError, ShortcutStateError)


def _one_at_a_time[**P, R](
    method: Callable[Concatenate["IconService", P], R],
) -> Callable[Concatenate["IconService", P], R]:
    """Run a change while holding the service's lock, so two never interleave.

    Two at once would write the same backup file and could record a themed icon
    as the original. The lock is re-entrant: apply calls apply_many, and so on.
    The outermost call also takes the lock file every Iconbloom process shares
    (the window, the CLI, the sign-in run) and re-reads what another may have changed.
    """

    @functools.wraps(method)
    def locked(self: "IconService", *args: P.args, **kwargs: P.kwargs) -> R:
        with self.exclusive():
            return method(self, *args, **kwargs)

    return locked


# Re-exported so callers can import everything about a change from one place.
__all__ = [
    "DECLINED_REASON",
    "SHARED_REASON",
    "ChangeReport",
    "IconService",
    "Progress",
    "ShortcutStateError",
    "Status",
    "windows_service",
]


class Extractor(Protocol):
    def __call__(
        self, icon: IconLocation, target: str, shortcut: Path, *, use_shell: bool = True
    ) -> ExtractedIcon: ...


class IconService:
    def __init__(
        self,
        paths: AppPaths,
        io: ItemIO,
        roots: Sequence[ScanRoot],
        *,
        windows_icons: Sequence[WindowsIcon] = (),
        extractor: Extractor = extract_icon,
        notify: Callable[[Sequence[Path]], None] = lambda _paths: None,
        themes_dir: Path = THEMES_DIR,
        elevator: Elevator | None = None,
        taskbar: TaskbarService | None = None,
        store_apps: StoreApps | None = None,
        sign_in: SignInRun | None = None,
        process_lock: bool = True,
    ) -> None:
        """``process_lock`` is False only for the elevated helper, which works for a
        process that already holds the lock while it waits for the helper."""
        self.paths = paths.ensure()
        # Running at sign-in to put back reset icons; None where it isn't offered.
        self.sign_in = sign_in
        self._lock = threading.RLock()
        self._process_lock = process_lock
        self._depth = 0
        self.taskbar = taskbar
        self._io = io
        self._roots = roots
        self._windows_icons = windows_icons
        self._store_apps = store_apps
        # Where a Store app's themed shortcut goes: the user's own desktop.
        self._desktop = next((r.path for r in roots if r.source is Source.DESKTOP), None)
        # A listed Store app's path -> the shortcut made for it since this service started.
        self._made: dict[str, Path] = {}
        self._extract = extractor
        self._notify = notify
        self._elevator = elevator
        self._shared_folders = [r.path for r in roots if r.source in SHARED_SOURCES]
        # The rest, once each: the folders this user can change without a permission prompt.
        self.own_folders = list(
            dict.fromkeys(r.path for r in roots if r.source not in SHARED_SOURCES)
        )
        self.styles = Styles(self.paths, themes_dir)
        self._icons_prefix = normalize_path(str(self.paths.icons)).rstrip("\\") + "\\"
        # Raises BackupCorruptError on a damaged manifest, before anything can change.
        self.manifest = BackupManifest(paths.manifest, paths.originals)
        self.choices = ChoiceStore(paths.choices)

    @contextmanager
    def exclusive(self) -> Generator[None]:
        """Hold the change lock: no other change, in this process or another, runs
        meanwhile. Re-entrant; the outermost hold re-reads what another process changed."""
        with self._lock:
            if self._depth or not self._process_lock:
                yield
                return
            with file_lock(self.paths.lock):
                self.manifest.reload()
                self.choices.reload()
                self._depth += 1
                try:
                    yield
                finally:
                    self._depth -= 1

    def scan(self, *, store_apps: bool = True) -> list[ShortcutGroup]:
        """Everything Iconbloom can style. ``store_apps=False`` skips listing Store apps
        that have no shortcut yet, a slow walk of Windows' app list."""
        listed = self._store_shortcuts() if store_apps else []
        return scan(self._roots, self._io, self._windows_icons, listed)

    def _store_shortcuts(self) -> list[Shortcut]:
        if self._store_apps is None or self._desktop is None:
            return []
        explorer = self._store_apps.explorer
        return [app.shortcut(explorer) for app in self._store_apps.list()]

    def reload(self, target: ShortcutGroup) -> ShortcutGroup:
        """Re-read a group's shortcuts after they changed."""
        fresh: list[Shortcut] = []
        for s in target.shortcuts:
            made = self._made.get(normalize_path(str(s.path)))
            if made is not None and self._io.exists(made):
                s = Shortcut(made, Source.DESKTOP, s.info)  # the Store app's new shortcut
            if self._io.exists(s.path):
                fresh.append(Shortcut(s.path, s.source, self._io.read(s.path), s.label))
        return ShortcutGroup(target.key, tuple(fresh) or target.shortcuts)

    def is_ours(self, icon: IconLocation) -> bool:
        return bool(icon.path) and normalize_path(icon.path).startswith(self._icons_prefix)

    def status(self, target: ShortcutGroup) -> Status:
        chosen = self._chosen(target) is not None
        if any(self.is_ours(s.info.icon) for s in target.shortcuts):
            # Some of the group lost the style (an update recreated one shortcut, say).
            # A shared one counts once it was styled, or a still-styled taskbar pin
            # would hide that Chrome's update reset its desktop shortcut for all users.
            if chosen and (
                not all(self.is_ours(s.info.icon) for s in target.own_shortcuts)
                or any(self._lost_style(s) for s in target.shared_shortcuts)
            ):
                return Status.NEEDS_REAPPLY
            return Status.THEMED
        if self.choices.is_skipped(target.key):
            return Status.SKIPPED
        if chosen:
            return Status.NEEDS_REAPPLY
        return Status.ORIGINAL

    def shared_resets(self, groups: Sequence[ShortcutGroup]) -> list[ShortcutGroup]:
        """Styled apps whose shared shortcut an update reset: only a permission prompt
        can put those back."""
        return [
            g
            for g in groups
            if self.status(g) is Status.NEEDS_REAPPLY
            and any(self._lost_style(s) for s in g.shared_shortcuts)
        ]

    def _lost_style(self, shortcut: Shortcut) -> bool:
        """Styled by us once (it has a backup entry) but no longer showing our icon."""
        return self.manifest.get(shortcut.path) is not None and not self.is_ours(shortcut.info.icon)

    def own_image(self, target: ShortcutGroup) -> str | None:
        """The user's own image for this app, if they picked one and it's still there."""
        key = self._choice_key(target)
        name = self.choices.image(key)
        if name is not None and not (self.paths.custom_images / name).is_file():
            log.warning("own image %s for %s is gone; using the app's icon", name, target.name)
            self.choices.set_image(key, None)
            return None
        return name

    def set_own_image(self, target: ShortcutGroup, image_name: str | None) -> None:
        """Style this app from ``image_name`` from now on (None: the app's icon again)."""
        self._follow_earlier_key(target)
        self.choices.set_image(target.key, image_name)

    def _chosen(self, target: ShortcutGroup) -> Choice | None:
        return self.choices.get(self._choice_key(target))

    def _choice_key(self, target: ShortcutGroup) -> str:
        """Where this app's choice is kept: its own key, or the one it had before an
        update moved its program or its shortcuts were joined into one app."""
        return self._earlier_key(target) or target.key

    def _earlier_key(self, target: ShortcutGroup) -> str | None:
        """The key this app was styled under before its key changed, if it was."""
        if self.choices.get(target.key) is not None or self.choices.is_skipped(target.key):
            return None  # styled (or skipped) under the key it has now
        return self._moved_from(target) or self._keyed_by_file(target)

    def _keyed_by_file(self, target: ShortcutGroup) -> str | None:
        """The key one of this app's shortcuts was styled under when it was known by its
        own file: versions before shell-item keys listed each File Explorer link alone."""
        for shortcut in target.shortcuts:
            key = link_key(shortcut)
            if key != target.key and self.choices.get(key) is not None:
                return key
        return None

    def _moved_from(self, target: ShortcutGroup) -> str | None:
        """The key this app was styled under before an update moved its program.

        Roblox puts every version in a new folder and points its shortcuts there, so
        its key changes at each update. A shortcut file we styled that now starts a
        program of the same name is still the same app.
        """
        program = key_program(target.key)
        if program is None:
            return None
        for shortcut in target.own_shortcuts:
            entry = self.manifest.get(shortcut.path)
            if entry is None or not entry.applied_icon:
                continue
            old = self.choices.key_for_slug(_slug_of_icon(entry.applied_icon))
            if old is not None and old != target.key and key_program(old) == program:
                return old
        return None

    def _follow_earlier_key(self, target: ShortcutGroup) -> None:
        """Keep the choice of an app whose key changed under its new key from now on."""
        old = self._earlier_key(target)
        if old is not None:
            log.info("%s's style moves to its new key %s", target.name, target.key)
            self.choices.rename(old, target.key)

    def is_untouched(self, target: ShortcutGroup) -> bool:
        """Hasn't been themed or skipped yet."""
        return self.status(target) is Status.ORIGINAL

    def original_icon(self, target: ShortcutGroup) -> ExtractedIcon:
        """The item's own icon, even when it currently shows a styled one.

        While styled, Windows would hand back our icon, so the original comes
        from the picture saved at apply time, or failing that from the
        recorded icon location.
        """
        primary = target.primary
        icon = primary.info.icon
        app_id = primary.info.store_app_id
        if app_id is not None and not self.is_ours(icon):
            return self._store_app_icon(app_id)
        if not self.is_ours(icon):
            return self._extract(icon, primary.info.target, primary.path)
        # Also under the slug it was styled with: its key may have changed since.
        for slug in (target.slug, _slug_of_icon(icon.path)):
            saved = self.styles.saved_original(slug)
            if saved is not None:
                return ExtractedIcon(saved, upscaled=False, source="saved original")
        if app_id is not None:
            return self._store_app_icon(app_id)
        entry = self.manifest.get(primary.path)
        icon = entry.original_icon if entry is not None else IconLocation()
        if not icon.path and not primary.info.target and primary.info.shell_target:
            return self._shell_item_icon(primary.info.shell_item)
        return self._extract(icon, primary.info.target, primary.path, use_shell=False)

    def _store_app_icon(self, app_id: str) -> ExtractedIcon:
        return self._shell_item_icon(STORE_APP_PREFIX + app_id)

    def _shell_item_icon(self, name: str) -> ExtractedIcon:
        """What Explorer draws for a shell item (a Store app, File Explorer...). It draws
        the item itself, never our shortcut, so this is always the original."""
        return self._extract(IconLocation(), "", Path(name))

    def current_icon(self, target: ShortcutGroup) -> Image.Image:
        """What the shortcut shows right now: our .ico when themed, else the original."""
        icon = target.primary.info.icon
        if self.is_ours(icon):
            try:
                image = read_icon_file(Path(icon.path))
            except (OSError, ValueError):
                image = None
            if image is not None:
                return image
            log.warning("themed icon %s is unreadable; showing the original", icon.path)
        return self.original_icon(target).image

    def apply(
        self,
        target: ShortcutGroup,
        choice: Choice,
        *,
        include_shared: bool = False,
        prepared: Image.Image | None = None,
        dry_run: bool = False,
    ) -> ChangeReport:
        """Theme a group's shortcuts with ``choice``.

        Shortcuts in folders every user shares are only changed when
        ``include_shared`` is set, through one Windows permission prompt.
        ``prepared`` is the original icon after ``ops.prepare``, when the
        caller already has it; otherwise it is extracted here.
        """
        return self.apply_many(
            [target],
            lambda _g: choice,
            include_shared=include_shared,
            prepared={target.key: prepared} if prepared is not None else None,
            dry_run=dry_run,
            catch=False,
        )

    @_one_at_a_time
    def apply_many(
        self,
        targets: Sequence[ShortcutGroup],
        choice_for: Callable[[ShortcutGroup], Choice | None],
        *,
        include_shared: bool = False,
        dry_run: bool = False,
        progress: Progress | None = None,
        prepared: Mapping[str, Image.Image] | None = None,
        catch: bool = True,
    ) -> ChangeReport:
        """Theme many groups, with at most one permission prompt and one Explorer refresh.

        With ``catch``, a failure on one group is recorded in ``skipped`` and
        the batch goes on.
        """
        report = ChangeReport(dry_run)
        shared: list[ElevatedItem] = []
        chosen: dict[Path, tuple[ShortcutGroup, Choice]] = {}
        try:
            for i, target in enumerate(targets):
                if progress is not None and not progress(i, target):
                    break
                if not dry_run:
                    self._follow_earlier_key(target)
                choice = choice_for(target)
                if choice is None:
                    continue
                if not target.own_shortcuts and not include_shared:
                    report.skipped += [(s.path, SHARED_REASON) for s in target.shortcuts]
                    continue
                try:
                    icon_file = self._themed_icon(
                        target, choice, (prepared or {}).get(target.key), dry_run=dry_run
                    )
                except Exception as exc:
                    if not catch:
                        raise
                    log.exception("could not theme %s", target.name)
                    report.skipped.append((target.primary.path, str(exc)))
                    continue
                report.written.append(icon_file)
                queue = shared if include_shared else None
                touched = self._point_at(target, icon_file, report, queue, dry_run=dry_run)
                chosen.update(dict.fromkeys(touched, (target, choice)))
            if shared:
                report.extend(self._elevated("apply", shared, dry_run=dry_run))
        finally:
            # Whatever was changed before a failure is still remembered for Reapply.
            if not dry_run:
                self._remember_choices(report, chosen)
        return report

    def _point_at(
        self,
        target: ShortcutGroup,
        icon_file: Path,
        report: ChangeReport,
        shared: list[ElevatedItem] | None,
        *,
        dry_run: bool,
    ) -> list[Path]:
        """Point a group's own items at ``icon_file`` now, and queue its shared ones.

        ``shared`` is None when shared items should be left alone. Returns every
        item that was changed or queued.
        """
        touched: list[Path] = []
        self._adopt_copies([target], dry_run=dry_run)
        for shortcut in target.own_shortcuts:
            path = shortcut.path
            try:
                if shortcut.kind is ItemKind.STORE_APP:
                    path = self._make_store_link(shortcut, icon_file, dry_run=dry_run)
                    report.created.append(path)
                else:
                    self._apply_one(path, icon_file, dry_run=dry_run)
            except ITEM_ERRORS as exc:
                if not isinstance(exc, ShortcutStateError):
                    log.warning("could not change %s: %s", path, exc)
                report.skipped.append((path, str(exc)))
                continue
            report.changed.append(path)
            touched.append(path)
        for shortcut in target.shared_shortcuts:
            if shared is None:
                report.skipped.append((shortcut.path, SHARED_REASON))
            else:
                shared.append(ElevatedItem(shortcut.path, icon_file))
                touched.append(shortcut.path)
        return touched

    def _remember_choices(
        self, report: ChangeReport, chosen: Mapping[Path, tuple[ShortcutGroup, Choice]]
    ) -> None:
        for path in report.changed:
            if path in chosen:
                target, choice = chosen[path]
                self.choices.set(target.key, choice)
        if report.changed:
            self._notify(report.changed)
            log.info("applied styles to %d shortcuts", len(report.changed))

    def drawn_before(self, groups: Sequence[ShortcutGroup]) -> list[ShortcutGroup]:
        """Styled apps whose icon an older version of Iconbloom drew."""
        return [
            g
            for g in groups
            if self.status(g) in REVERTIBLE
            and self.choices.drawn_with(self._choice_key(g)) < RENDER_VERSION
        ]

    @_one_at_a_time
    def redraw(
        self,
        groups: Sequence[ShortcutGroup],
        *,
        include_shared: bool = False,
        progress: Progress | None = None,
    ) -> ChangeReport:
        """Draw these apps' chosen styles again with this version's look."""
        return self.apply_many(
            self.drawn_before(groups),
            self._chosen,
            include_shared=include_shared,
            progress=progress,
        )

    @_one_at_a_time
    def reapply(
        self,
        groups: Sequence[ShortcutGroup],
        *,
        include_shared: bool = False,
        dry_run: bool = False,
        progress: Progress | None = None,
        recreate_deleted: bool = True,
    ) -> ChangeReport:
        """Re-theme every shortcut that lost its chosen icon, e.g. after an app update."""
        lost = self.needs_reapply(groups, recreate_deleted=recreate_deleted)
        return self.apply_many(
            lost,
            self._chosen,
            include_shared=include_shared,
            dry_run=dry_run,
            progress=progress,
        )

    def needs_reapply(
        self, groups: Sequence[ShortcutGroup], *, recreate_deleted: bool = True
    ) -> list[ShortcutGroup]:
        """Styled apps that lost their style, usually to an app update (Chrome rewrites
        its shortcuts at every one). ``recreate_deleted=False`` leaves out Store apps
        whose shortcut is gone: putting those back would undo the person's deleting it."""
        return [
            g
            for g in groups
            if self.status(g) is Status.NEEDS_REAPPLY
            and (recreate_deleted or all(s.kind is not ItemKind.STORE_APP for s in g.shortcuts))
        ]

    @_one_at_a_time
    def revert(self, target: ShortcutGroup, *, dry_run: bool = False) -> ChangeReport:
        # Read before the backup entries go; an earlier key's choice goes too.
        moved_from = self._earlier_key(target)
        copies = self._adopt_copies([target], dry_run=dry_run)
        report = self._revert_paths([s.path for s in target.shortcuts], dry_run=dry_run)
        if dry_run:
            report.changed += copies
        else:
            self.choices.clear(target.key)
            if moved_from is not None:
                self.choices.clear(moved_from)
            self._forget_deleted(target)
        return report

    def _forget_deleted(self, target: ShortcutGroup) -> None:
        """Drop backup entries for this app's shortcuts that were deleted since styling
        (a Store app's desktop copy once it's pinned, say): nothing is left to put back."""
        prefix = f"{target.slug}_"
        for entry in list(self.manifest):
            path = Path(entry.shortcut)
            applied = entry.applied_icon
            if applied and Path(applied).name.startswith(prefix) and not self._io.exists(path):
                self.manifest.forget(path)

    @_one_at_a_time
    def revert_all(self, *, dry_run: bool = False) -> ChangeReport:
        """Every icon, and the taskbar's settings, back to the originals."""
        copies = self._adopt_copies(self.scan(), dry_run=dry_run)
        report = self._revert_paths([Path(e.shortcut) for e in self.manifest], dry_run=dry_run)
        if dry_run:
            report.changed += copies
        if not dry_run:
            self.choices.clear_all()
        if self.taskbar is not None:
            try:
                report.taskbar += self.taskbar.revert(dry_run=dry_run)
            except OSError as exc:
                log.warning("could not restore the taskbar settings: %s", exc)
                report.skipped.append((self.paths.taskbar, f"taskbar settings: {exc}"))
        if self.sign_in is not None and not dry_run:
            # Nothing is styled any more, so there's nothing to keep putting back.
            try:
                self.sign_in.set(False)
            except OSError as exc:
                log.warning("could not stop running at sign-in: %s", exc)
        return report

    def _revert_paths(self, paths: Sequence[Path], *, dry_run: bool) -> ChangeReport:
        report = ChangeReport(dry_run)
        shared: list[ElevatedItem] = []
        for path in paths:
            if self.manifest.get(path) is None:
                continue
            if self.is_shared(path) and self._io.exists(path):
                shared.append(ElevatedItem(path))
                continue
            try:
                if self._revert_one(path, dry_run=dry_run):
                    report.changed.append(path)
            except ITEM_ERRORS as exc:
                log.warning("could not revert %s: %s", path, exc)
                report.skipped.append((path, str(exc)))
        if shared:
            report.extend(self._elevated("revert", shared, dry_run=dry_run))
        if not dry_run and report.changed:
            self._notify(report.changed)
            log.info("reverted %d shortcuts", len(report.changed))
        return report

    def is_shared(self, path: Path) -> bool:
        """In a folder every user shares, so changing it needs administrator permission."""
        return is_inside(path, self._shared_folders)

    def _elevated(
        self, action: Action, items: Sequence[ElevatedItem], *, dry_run: bool
    ) -> ChangeReport:
        report = ChangeReport(dry_run)
        if dry_run:
            report.changed += [i.shortcut for i in items]
            return report
        if self._elevator is None:
            report.skipped += [(i.shortcut, SHARED_REASON) for i in items]
            return report
        try:
            result = self._elevator(action, items)
        except ElevationDeclinedError:
            report.skipped += [(i.shortcut, DECLINED_REASON) for i in items]
            return report
        except OSError as exc:
            log.warning("the permission helper failed: %s", exc)
            report.skipped += [(i.shortcut, f"the permission helper failed: {exc}") for i in items]
            return report
        finally:
            # The elevated copy wrote to backup.json; pick up its entries.
            self.manifest.reload()
        report.changed += result.changed
        report.skipped += result.skipped
        return report

    @_one_at_a_time
    def apply_files(self, items: Sequence[tuple[Path, Path]]) -> ElevatedResult:
        """Inside the elevated copy: point already-checked shortcuts at icon files."""
        result = ElevatedResult()
        for shortcut, icon_file in items:
            try:
                self._apply_one(shortcut, icon_file, dry_run=False)
            except ITEM_ERRORS as exc:
                result.skipped.append((shortcut, str(exc)))
            else:
                result.changed.append(shortcut)
        return result

    @_one_at_a_time
    def restore_icon_fields(self, shortcuts: Sequence[Path]) -> ElevatedResult:
        """Inside the elevated copy: put back the recorded icon, never whole files."""
        result = ElevatedResult()
        for shortcut in shortcuts:
            entry = self.manifest.get(shortcut)
            if entry is None:
                continue
            if is_network_path(entry.original_icon_path):
                # Network icon paths would make every user's PC reach out to that server.
                result.skipped.append((shortcut, "original icon is on a network path"))
                continue
            try:
                self._revert_one(shortcut, dry_run=False, whole_file=False)
            except ITEM_ERRORS as exc:
                result.skipped.append((shortcut, str(exc)))
            else:
                result.changed.append(shortcut)
        return result

    @_one_at_a_time
    def skip(self, target: ShortcutGroup) -> None:
        self.choices.skip(target.key)

    @_one_at_a_time
    def cleanup(self, *, dry_run: bool = False) -> ChangeReport:
        """Delete generated .ico files that no shortcut points at any more."""
        report = ChangeReport(dry_run)
        groups = self.scan()
        self._adopt_copies(groups, dry_run=dry_run)
        in_use = {
            normalize_path(e.applied_icon) for e in self.manifest if e.applied_icon is not None
        }
        # Anything still showing an icon keeps it, backup entry or not.
        in_use |= {
            normalize_path(s.info.icon.path)
            for g in groups
            for s in g.shortcuts
            if self.is_ours(s.info.icon)
        }
        for path in self.styles.unused_icons(in_use):
            report.removed.append(path)
            if not dry_run:
                path.unlink(missing_ok=True)
        return report

    def _apply_one(self, path: Path, icon_file: Path, *, dry_run: bool) -> None:
        current = self._io.read(path)
        entry = self.manifest.get(path)
        ours = self.is_ours(current.icon)
        if entry is None and ours and not dry_run:
            # A dry run hasn't taken on copies yet (see _adopt_copies); a real run has.
            raise ShortcutStateError(
                "already uses an Iconbloom icon but has no backup entry; revert it by hand first"
            )
        if dry_run:
            return
        state = self._io.snapshot(path)
        if entry is None:
            self.manifest.record_original(path, current.icon, state)
        elif not ours and state_hash(state) not in (entry.original_sha256, entry.applied_sha256):
            # Rewritten by something else (an app update): that is the new original.
            self.manifest.rerecord_original(path, current.icon, state)
        self._io.set_icon(path, IconLocation(str(icon_file), 0))
        self.manifest.mark_applied(path, icon_file, self._io.snapshot(path))

    def _make_store_link(self, app: Shortcut, icon_file: Path, *, dry_run: bool) -> Path:
        """A desktop shortcut that starts a Store app with our icon, for the person to pin."""
        app_id = app.info.store_app_id
        if self._store_apps is None or self._desktop is None or app_id is None:
            raise ShortcutStateError("Store apps can't be styled here")
        path = _free_link_path(self._desktop, app.name)
        if dry_run:
            return path
        self.manifest.record_original(path, IconLocation(), None)
        self._store_apps.create_link(
            path, StoreApp(app_id, app.name), IconLocation(str(icon_file), 0)
        )
        self.manifest.mark_applied(path, icon_file, self._io.snapshot(path))
        self._made[normalize_path(str(app.path))] = path
        return path

    def _adopt_copies(self, groups: Sequence[ShortcutGroup], *, dry_run: bool) -> list[Path]:
        """Take on copies of styled items that have no backup entry. Returns those found.

        Renaming or moving a styled shortcut, or pinning it (Windows copies it into
        the taskbar folder), leaves an item showing our icon that revert and cleanup
        would otherwise never see. Each gets the original icon of the item it was
        copied from. A Store app's pin gets the app's own icon at once, because
        clearing its icon would make Explorer draw a folder.
        """
        found: list[Path] = []
        for target in groups:
            own = {s.path for s in target.own_shortcuts}
            for s in target.shortcuts:
                if not self.is_ours(s.info.icon) or self.manifest.get(s.path) is not None:
                    continue
                store_pin = s.path in own and (
                    s.kind is ItemKind.SHORTCUT and s.info.store_app_id is not None
                )
                if not dry_run:
                    try:
                        if store_pin:
                            icon = self._pin_icon(target)
                            self._io.set_icon(s.path, icon)
                            self.manifest.record_original(s.path, icon, self._io.snapshot(s.path))
                        else:
                            original = self._copied_from(s.info.icon)
                            self.manifest.record_adopted(s.path, original, s.info.icon.path)
                    except (*ITEM_ERRORS, ExtractionError) as exc:
                        log.warning("could not take on the copy %s: %s", s.path, exc)
                        continue
                found.append(s.path)
        return found

    def _copied_from(self, icon: IconLocation) -> IconLocation:
        """The original icon of the styled item whose icon file a copy shows.

        Without one (its backup is gone), an empty location: Windows then shows the
        program's own icon.
        """
        slug = _slug_of_icon(icon.path)
        for entry in self.manifest:
            applied = entry.applied_icon
            if (
                applied
                and Path(applied).name.startswith(f"{slug}_")
                and entry.original_sha256 != UNKNOWN
            ):
                return entry.original_icon
        return IconLocation()

    def _pin_icon(self, target: ShortcutGroup) -> IconLocation:
        """The Store app's own icon as an .ico file that outlives Iconbloom's data folder."""
        path = self.paths.pin_icons / f"{target.slug}.ico"
        if not path.is_file():
            prepared, _ = ops.prepare(self.original_icon(target).image)
            path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write(path, build_ico(prepared))
        return IconLocation(str(path), 0)

    def _themed_icon(
        self, target: ShortcutGroup, choice: Choice, prepared: Image.Image | None, *, dry_run: bool
    ) -> Path:
        """Render ``choice`` for a group and write its .ico (and any variants); returns the file."""
        if dry_run:
            return self.styles.icon_path(target.slug, choice)
        if not choice.uses_own_image and prepared is None:
            prepared, _ = ops.prepare(self.original_icon(target).image)
        if self.status(target) is not Status.THEMED:
            self._save_original(target, prepared)
        primary = target.primary.path
        variants: dict[str, Image.Image | None] = {}
        for name, location in self._io.variants(primary).items():
            variants[name] = None
            if not choice.uses_own_image:
                extracted = self._extract(location, "", primary, use_shell=False)
                variants[name], _ = ops.prepare(extracted.image)
        return self.styles.write_icon(target.slug, choice, prepared, variants)

    def _save_original(self, target: ShortcutGroup, prepared: Image.Image | None) -> None:
        if prepared is None:
            try:
                prepared, _ = ops.prepare(self.original_icon(target).image)
            except (ExtractionError, OSError, ValueError):
                log.warning("could not save the original icon of %s", target.name)
                return
        self.styles.save_original(target.slug, prepared)

    def _revert_one(self, path: Path, *, dry_run: bool, whole_file: bool = True) -> bool:
        entry = self.manifest.get(path)
        if entry is None:
            return False
        if dry_run:
            return True
        if self._io.exists(path):
            current = state_hash(self._io.snapshot(path))
            original = self.manifest.original_state(entry)
            if whole_file and current == entry.applied_sha256 and original is not None:
                # Nothing else touched the item since we did: restore it exactly.
                self._io.restore(path, original.data)
            elif current != entry.original_sha256 and self.is_ours(self._io.read(path).icon):
                # Changed since, but still showing our icon: restore just the icon.
                self._io.set_icon(path, entry.original_icon)
        self.manifest.forget(path)
        return True


def windows_service(paths: AppPaths | None = None) -> IconService:
    """The real thing: the user's shortcut folders, IShellLink and Explorer refresh."""
    paths = paths or default_app_paths()
    return IconService(
        paths,
        windows_item_io(),
        default_roots(),
        windows_icons=WINDOWS_ICONS,
        notify=notify_icons_changed,
        elevator=WindowsElevator(paths),
        store_apps=WindowsStoreApps(),
        taskbar=TaskbarService(windows_taskbar_io(), TaskbarBackup(paths.taskbar)),
        sign_in=windows_sign_in_run(),
    )


# Characters Windows doesn't allow in file names.
_NOT_IN_FILE_NAMES = str.maketrans("", "", '<>:"/\\|?*' + "".join(map(chr, range(32))))


def _slug_of_icon(icon_file: str) -> str:
    """The slug of the app an icon file of ours was made for (``<slug>_<style>.ico``)."""
    return Path(icon_file).name.partition("_")[0]


def _free_link_path(folder: Path, name: str) -> Path:
    """``folder/<name>.lnk``, or a variant of it when something else already has that name."""
    clean = name.translate(_NOT_IN_FILE_NAMES).strip().rstrip(".") or "Store app"
    path = folder / f"{clean}.lnk"
    n = 1
    while path.exists():
        n += 1
        suffix = "(Iconbloom)" if n == 2 else f"(Iconbloom {n - 1})"
        path = folder / f"{clean} {suffix}.lnk"
    return path
