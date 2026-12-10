# Changelog

All notable changes to Iconbloom are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.14.2] - 2026-12-09

### Fixed

- Iconbloom could fail to open right after an update with "Importing the numpy C-extensions
  failed", while antivirus was still scanning the new files. It now waits and tries again.

## [0.14.1] - 2026-12-09

### Changed

- The window is no longer pink in every theme. It's neutral, off-white or charcoal in dark
  mode, so previews show against a plain background, and takes the selected theme's color
  on its buttons, selections and tabs, a clear shade of it that stays easy to read.
- The README's pictures show the window taking each theme's color.

## [0.14.0] - 2026-12-09

### Changed

- **Reapply reset icons** and **More → Fix reset icons automatically** are now one checkbox,
  **Fix reset icons automatically**, at the bottom of the window. Ticked, Iconbloom puts
  back icons an app update reset moments after it happens and whenever it opens. It starts
  unticked unless you had already ticked the More menu item, so tick it to keep icons
  fixed when Iconbloom opens. The offer to fix icons automatically is gone with it.
- Iconbloom opens on the theme you were last looking at, instead of always Kawaii Pink.
- The notice after styling a taskbar icon now says **Refresh Windows icons…**, the same as
  the More menu item it runs, instead of a second name for it.
- Previews of black and white icons in recolor styles draw about three times faster.
- The README's pictures show the new **Fix reset icons automatically** checkbox.

### Removed

- **More → Delete unused icon files.** Leftover icon files are small, and uninstalling with
  your original icons put back removes them all.

### Fixed

- A shortcut whose app only has small icons, such as an Ubuntu (WSL) shortcut dragged out of
  the Apps folder, showed as a speck in the list and in every style. It now fills its tile
  like the others. One you already styled keeps the small picture until you revert it and
  style it again.
- Recolor styles left black and white icons, such as Notion's, exactly as they were, so
  they stood out bright white next to everything else. They now take the theme's shades
  too, keeping dark parts dark enough to read.

## [0.13.1] - 2026-12-05

### Added

- **More → Open the Apps folder** lists every app on your PC. Drag one onto your desktop to
  make a shortcut Iconbloom can style. When an app's icon can't be read, the window links
  there too.

### Fixed

- A styled shortcut dragged out of the Apps folder, such as Xbox, could stop showing any
  styles ("the shortcut names no icon and no target"). Iconbloom now finds its original icon.

## [0.13.0] - 2026-12-05

### Added

- **Christmas theme:** cranberry red with holly green, gold and snow white. Its first style
  makes every icon red.
- Five Christmas drawings, a snowflake, candy cane, ornament, holly and a little tree, offered
  as accessories in every theme.

### Changed

- The README's pictures show the Christmas theme.

## [0.12.0] - 2026-11-28

### Added

- **Accessories.** A new row above the styles puts a bow, heart, star, crown or any of the
  theme's other drawings on every style, in the corner you pick, or takes a style's own
  decoration off. Every theme now has all seventeen drawings, seven of them new: a crown,
  wave, shell, maple leaf, acorn, lightning bolt and ring.
- **Color.** The **Color** button draws every style in shades of one color, from a few
  presets or any color you pick. Each shade keeps how light it was, so a dark theme stays
  dark.
- **Four new themes**, nine in all:
  - **Ocean Breeze:** sea blues, teal and sand, with waves, shells and suns.
  - **Graphite:** quiet greys, ink outlines and slate tiles, for anyone who'd rather not
    have pastel, with only a few decorations.
  - **Bold Pop:** saturated red, yellow and blue with thick black outlines, plus bolts,
    crowns, stars and hearts.
  - **Autumn Harvest:** rust, mustard, olive and bark brown, with maple leaves, acorns and
    a warm white.
- The command line takes `--accessory`, `--corner` and `--color` on `apply`.

### Changed

- The icon list and the styles share the window without a divider to drag. The list is
  always a whole number of icons wide (two to four as the window grows) and can't be closed
  off; the styles fill the rest with as many previews per row as fit. The window now fits a
  small laptop screen, with the place tabs wrapping when there's no room.
- Changing the accessory or the color, or shuffling, keeps your highlighted style and the
  current previews on screen until the new ones are drawn.

### Fixed

- File Explorer is listed once instead of once each for its taskbar pin and its Start menu
  shortcut, and a style given to either copy before keeps applying to both.
- An icon that would blend into its tile, such as a black app icon on Midnight Neon's dark
  tiles, gets a thin rim so it stays visible. Icons that already stand out are unchanged.
- A setting of the wrong type in `settings.json` (after a hand edit, say) now falls back to
  its default, and saved choices are read the same careful way.
- Closing the window stops any work it had queued.

### For theme authors and contributors

- A theme's white has a palette name, `paper`, used by sticker outlines, highlights and
  white-on-a-tile icons, so a theme can make it an off-white. Automatic (`auto`) colors
  now only match an icon to a saturated shade.
- The third palette color is called `accent2` (it was `peach`, though few themes made it
  peach). Themes that say `peach` still work.
- `tile` takes `rim` to turn the contrast rim off, and every asset name must be an id
  (`a-z`, `0-9`, `_`) other than `none`.
- The test suite runs in parallel (about three times faster), UI tests wait for the change
  they check instead of timing, and CI keeps coverage at 90% or more. Golden images pin
  themes other than the default on three sample icons instead of five, keeping the
  repository about a third smaller as themes are added.

## [0.11.1] - 2026-11-22

### Changed

- Fixing reset icons automatically does less work: opening Iconbloom no longer starts a
  second copy just to have it exit, and putting icons back no longer wakes it for another look.

## [0.11.0] - 2026-11-22

### Changed

- **More → Fix reset icons automatically** (was "Fix reset icons at sign-in") now keeps
  going after sign-in: it puts icons back moments after an app update resets them, without
  Iconbloom being open. It also notices when Windows' Startup apps page has switched it
  off, and ticking it turns it back on. After Iconbloom puts reset icons back, it offers to
  do this for you.

### Added

- When an update resets a shortcut every user shares (Chrome or Google Play Games installed
  for everyone), the sign-in copy shows a small notice naming the app. **Put back** brings up
  Windows' permission prompt; nothing changes without your click.

### Fixed

- Apps whose updates move their program, like Roblox (a new folder for every version), keep
  their style: putting back reset icons now finds them, with your own image too.
- A shortcut every user shares (Chrome installed for everyone) that an update reset is now
  noticed even while its taskbar pin still looks right, so Iconbloom offers to put it back.

## [0.10.0] - 2026-11-17

### Added

- When Iconbloom opens, it puts your styles back on icons an app update reset (Chrome resets
  its icon at every update). Untick **Reapply reset icons** to stop it. Shortcuts every user
  shares are only offered, so no permission prompt appears unasked.
- **More → Fix reset icons at sign-in** (off unless you tick it) does the same quietly each
  time you sign in to Windows, without opening Iconbloom. Revert all and uninstalling turn
  it off.

## [0.9.0] - 2026-11-10

### Added

- After an update that changes how icons are drawn, Iconbloom offers to **Redraw my icons**
  so icons you styled earlier get the new look, such as keeping their full size.
- **Use my own image** also takes JPEG, WebP and GIF files, and phone photos come out the
  right way up.
- A theme only needs a `main` color: any of the seven standard palette colors it leaves out
  are mixed from it, so every library style and the Taskbar page work with it.

### Changed

- The README shows real app icons, before and in every theme.

### Fixed

- Icons that fill their whole square, like most game icons, are no longer shrunk: every
  style is now at least as big as the original. Glow styles are no longer smaller than the
  rest, and an image too faint to show at icon size gets a clear message.
- A mistake in a custom theme no longer stops Iconbloom from opening or crashes the Taskbar
  page: the window falls back to a theme that works and says which one failed. Theme files
  saved with a byte-order mark load, other encodings get a clear message, and wrong color
  counts are reported when the theme loads instead of when it draws.
- Updates clean up after themselves: old installers and half-finished downloads are deleted,
  **Cancel** really stops a download, and clicking **Update now** twice downloads once.
- A list refresh that started before a change (for example when switching back to the
  window) no longer shows the old icons once the change is done. **Revert** also works on
  apps marked "needs reapply".
- Shared Start-menu and desktop shortcuts can be styled on standard (non-admin) accounts.
  When an administrator typed their password, the permission helper used the
  administrator's own Iconbloom folder and refused every change.
- Styled shortcuts that you rename, move or pin can be reverted and restyled. Iconbloom
  takes on such copies and gives them back the original icon, and **Delete unused icon
  files** never deletes an icon a copy still shows.
- Only one change runs at a time. While one is running the buttons that start another are
  turned off and the window says it's working, so a quick double-click can no longer start
  two changes that overwrite each other's backups. **Refresh Windows icons** and **Delete
  unused icon files** no longer freeze the window.
- One locked, read-only or damaged shortcut no longer stops a whole batch or **Revert all**:
  it is listed as skipped and everything else still changes. Styles applied before a
  problem are remembered for **Reapply my icons**, and one unreadable `.url` file no longer
  empties the list.
- Uninstalling keeps your backups when any icon couldn't be put back (for example when the
  permission prompt was declined), instead of deleting them and leaving blank icons. The
  command line also exits with code 3 when it skipped something.
- The permission helper only trusts backup file names and local icon paths, and refuses a
  data folder that links somewhere else, so a tampered backup file can't make it delete or
  point at anything outside Iconbloom's own files.

## [0.8.1] - 2026-11-09

### Changed

- Every style now comes out the same size, about as big as a normal Windows icon. Plain
  recolors and cut-outs used to be smaller than the original, and smaller than the tiles
  beside them.

## [0.8.0] - 2026-11-09

### Added

- **Store apps** such as the new Outlook, Game Bar and Calculator are in the list now.
  Styling one puts a themed copy on your desktop and shows how to pin it in place of the
  old taskbar icon, since Windows only lets you pin things yourself. Its open window joins
  that pin. **Revert** removes the desktop copy, and a pin you made keeps working with the
  app's own icon, even after uninstalling. Once it's pinned, the desktop copy can be deleted.

### Fixed

- **Revert** also forgets styled shortcuts you've deleted since, so their old icons can be
  cleaned up.

## [0.7.0] - 2026-11-09

### Added

- A **Taskbar** page (switch at the top of the window) gives the taskbar itself your theme's
  look, with a live preview: a soft or deep theme color or Windows' own, frosted glass,
  centered or left, smaller buttons, the search box, Task view and hiding automatically.
  Everything changes instantly through Windows' own settings, with no Explorer restart.
  Colors are darkened just enough for the white clock to stay readable.
  The preview uses your own taskbar icons, and your wallpaper when Windows has a picture of it.
- **Revert** on the page, **Revert all** and uninstalling put the taskbar back the way it was.
  Anything you changed yourself in Windows' Settings since stays as you set it.
- From the command line (when running from source): `iconbloom-cli taskbar apply --look deep
  --frosted --left`, `iconbloom-cli taskbar revert`, and `python -m engine.taskbar` to
  preview a theme's looks.

## [0.6.1] - 2026-11-09

### Fixed

- **Use my own image** is remembered for each app, so its styles keep coming from your
  image after clicking another icon or restarting, until you choose **Use the app's icon**.

## [0.6.0] - 2026-11-09

### Added

- Four more cut-out styles: colors swapped (a white logo with pink lines turns pink with white
  lines), two-tone, tint and sticker.

## [0.5.2] - 2026-11-09

### Fixed

- **Refresh icons** no longer puts the old icon back on taskbar pins. Windows saves each
  pin's picture in an icon cache on disk, and after Explorer restarted the taskbar used that
  old picture. The refresh now deletes the cache while Explorer is closed, so every icon is
  drawn fresh.

## [0.5.1] - 2026-11-09

### Changed

- Switching back to Iconbloom picks up shortcuts added, removed or changed since it opened,
  without restarting it.

## [0.5.0] - 2026-11-09

### Added

- **Use my own image…** now shows every style of the theme on your picture, not just the
  picture as it is. **Use the app's icon** goes back.
- A **Cut out** row of four styles that removes a plain background (like a colored square
  behind a logo) and keeps the logo, as it is, recolored, in one color or on a new theme
  tile. It shows up for icons and images that have such a background.

### Changed

- After **Apply**, Iconbloom stays on the icon you just styled, with that style still
  picked, instead of jumping to the next one. **Skip** still moves on.

## [0.4.1] - 2026-11-09

### Fixed

- Updating Iconbloom put its shortcut back on the desktop every time, even after you moved
  or deleted it, and reset a restyled Start menu shortcut. Updates now leave Iconbloom's own
  shortcuts as you left them, starting with this update.
- A styled folder could keep showing the plain yellow folder, even after **Refresh Windows
  icons**: Explorer kept an old thumbnail of it. Iconbloom now sets folder icons through
  Windows' own Change Icon call too, which replaces that thumbnail.

## [0.4.0] - 2026-11-09

### Added

- Four new themes: **Mint Matcha**, **Lavender Dream**, **Peach Sunset** and
  **Midnight Neon**.
- 20 styles per theme (up from 12), including polka-dot, gingham and striped tiles and new
  hand-drawn stars, flowers, clouds, moons, leaves and suns.
- **More → Dark mode**. Until you choose, Iconbloom follows Windows' app mode.
- Shortcuts inside folders on your desktop (up to three folders deep). A copy of an app
  that's already on your desktop joins its tile and is styled with it.

### Changed

- Styles appear in a curated order: the biggest color changes first, and never two of the
  same kind side by side. Colorful icons still get their tints last.

### Fixed

- One corrupt or locked shortcut could stop the whole scan; it is now skipped like any
  unreadable file.
- The scan never opens OneDrive online-only files, which would download them.

## [0.3.2] - 2026-11-09

### Fixed

- A background task that finished very quickly could lose its result (an update notice or
  a shortcut scan, for example), because its result arrived before anything was listening.

### Changed

- Update checks are on by default, with no first-run question. Iconbloom asks GitHub for
  the latest version when it opens, and still installs nothing unless you click
  **Update now**. Anyone who already said no keeps it off; untick **Check for updates** to
  turn it off.

## [0.3.0] - 2026-11-09

### Added

- Game and web shortcuts (`.url` files, which Steam and Epic use for desktop shortcuts).
- Folders on the desktop, through the same hidden `desktop.ini` Windows uses.
- The Recycle Bin (with styled empty and full versions), This PC, Network and your user
  folder, through the same per-user setting as Windows' Desktop icon settings.
- A picture of each item's original icon is saved when it's first styled, so previews and
  Reapply still work for items whose original Windows can no longer show (Store apps,
  folders, the Recycle Bin).
- The detail line says where a style applies (Desktop, Taskbar, Start menu).

### Changed

- Shortcuts that run the same program and have the same name are one app, even when their
  arguments differ (Discord's desktop and Start menu shortcuts, for example). Different
  Chrome profiles, web apps and games launched through one program stay separate.
- An app whose shortcuts are only partly styled (an update recreated one of them) is marked
  "needs reapply".

### Fixed

- **Use my own image…** failed with "'bool' object has no attribute 'read'". Every button
  and menu item now ignores the extra value Qt sends when clicked, and the test clicks the
  real button.
- Paths with non-English characters are written to `.url` and `desktop.ini` files in a form
  Windows reads correctly.

## [0.2.0] - 2026-11-09

### Added

- Search box and Desktop / Taskbar / Start menu tabs above the shortcut list.
- Shortcuts shared by every user (the all-users Start menu and public desktop) can now be
  styled and reverted: Windows asks for administrator permission once per action, and you
  can choose to change only your own shortcuts instead.
- Select several shortcuts with Ctrl or Shift to preview a style on all of them and apply
  it together.
- A banner offering to refresh Windows' icons after a taskbar pin changes.
- Hover text on every button.
- One-click updates: after asking once whether to check for new versions, Iconbloom
  offers **Update now**, which downloads the installer, verifies its SHA-256 checksum and
  upgrades in place.

### Changed

- Desktop shortcuts are listed first, then taskbar pins, then the Start menu, with
  Windows' own tools last.
- Explorer is told exactly which shortcuts changed, and taskbar changes also refresh the
  icon cache, so icons update more reliably.
- Less common actions (Reapply my icons, Refresh Windows icons, Delete unused icon files)
  moved into a More menu.
- Hovering a style compares it with the original at one desktop size instead of two.

## [0.1.0] - 2026-11-09

First release.

### Added

- Picker window: your shortcuts on the left; twelve styled versions of the selected one
  on the right, with the best fits for that icon first; hover to compare at 32 and
  48 px; Apply, Skip and Revert.
- Kawaii Pink theme with 12 styles: pastel tint, soft tint, pastel recolor (on its own
  and on a cream tile), pink and cream bubble tiles, sticker, sticker with blush face,
  tile with bow, mono rose, pink-to-lavender tile, and tint with sparkle.
- Shuffle, Use my own image, Apply style to all, and Reapply my icons after app
  updates.
- Backups of every shortcut before its first change, Revert all, and an uninstaller
  that offers to restore every original icon.
- Multi-size `.ico` output (16 to 256 px) with simplified small sizes.
- `iconbloom-cli` (`python -m app.cli`) with `scan`, `apply`, `revert`, `revert-all`,
  `cleanup` and `reapply`; every changing command accepts `--dry-run`.
- Contact sheet renderer for previewing themes: `python -m engine.sheet`.
- Opt-in update check, off by default.
- Per-user installer and portable zip, with SHA-256 checksums.

[Unreleased]: https://github.com/qwopp/iconbloom/compare/v0.14.2...HEAD
[0.14.2]: https://github.com/qwopp/iconbloom/compare/v0.14.1...v0.14.2
[0.14.1]: https://github.com/qwopp/iconbloom/compare/v0.14.0...v0.14.1
[0.14.0]: https://github.com/qwopp/iconbloom/compare/v0.13.1...v0.14.0
[0.13.1]: https://github.com/qwopp/iconbloom/compare/v0.13.0...v0.13.1
[0.13.0]: https://github.com/qwopp/iconbloom/compare/v0.12.0...v0.13.0
[0.12.0]: https://github.com/qwopp/iconbloom/compare/v0.11.1...v0.12.0
[0.11.1]: https://github.com/qwopp/iconbloom/compare/v0.11.0...v0.11.1
[0.11.0]: https://github.com/qwopp/iconbloom/compare/v0.10.0...v0.11.0
[0.10.0]: https://github.com/qwopp/iconbloom/compare/v0.9.0...v0.10.0
[0.9.0]: https://github.com/qwopp/iconbloom/compare/v0.8.1...v0.9.0
[0.8.1]: https://github.com/qwopp/iconbloom/compare/v0.8.0...v0.8.1
[0.8.0]: https://github.com/qwopp/iconbloom/compare/v0.7.0...v0.8.0
[0.7.0]: https://github.com/qwopp/iconbloom/compare/v0.6.1...v0.7.0
[0.6.1]: https://github.com/qwopp/iconbloom/compare/v0.6.0...v0.6.1
[0.6.0]: https://github.com/qwopp/iconbloom/compare/v0.5.2...v0.6.0
[0.5.2]: https://github.com/qwopp/iconbloom/compare/v0.5.1...v0.5.2
[0.5.1]: https://github.com/qwopp/iconbloom/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/qwopp/iconbloom/compare/v0.4.1...v0.5.0
[0.4.1]: https://github.com/qwopp/iconbloom/compare/v0.4.0...v0.4.1
[0.4.0]: https://github.com/qwopp/iconbloom/compare/v0.3.2...v0.4.0
[0.3.2]: https://github.com/qwopp/iconbloom/compare/v0.3.0...v0.3.2
[0.3.0]: https://github.com/qwopp/iconbloom/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/qwopp/iconbloom/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/qwopp/iconbloom/releases/tag/v0.1.0
