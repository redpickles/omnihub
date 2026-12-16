# AI Project State

Last updated: 2026-12-16 · **v0.7.9.5** · single-window Tk desktop app · project root `D:\_Apps\Utils\omnihub`.
Deep detail (schemas, icon engine, dialogs, backup format, Tk gotchas, venv recipe): `docs/architecture.md`; headless-testing recipe and per-run coverage: `docs/testing.md`.

## Project Overview

One Tk window, five tabs, all persisting to JSON in a configurable data folder across restarts:

- **Folder Launcher** — frequently used folders by category, opened in Explorer; the context menu also copies a path or manages entries.
- **App Launcher** — app-file shortcuts (`.exe`/`.bat`/`.cmd`/`.lnk`/`.html`) as an Android-home icon grid: `.exe` files show their embedded icon, other files a same-name `.ico` twin or a shared `favicon.ico`; double-click launches, drag reorders.
- **Tools** — stacked utility panels: **KB → Bytes**, **Mini Simple Spreadsheet**, **Slash Reverser** (the last two side by side in one row).
- **Settings** — choose the data folder; **Export data…** / **Import data…** move everything (data files + app icons) through one dated `.zip`.
- **About** — app name + version and the last updated date, both rendered from `VERSION` / `LAST_UPDATED`.

## Stack & Architecture

- **Python 3.13.15 + Tcl/Tk 8.6.15. Stdlib only** — `tkinter`, `json`, `os`, `struct`, `zlib`, `zipfile`. No pip packages, ever. **Windows-only** (`os.startfile`).

| File | Purpose |
|---|---|
| `app.py` (~2450 lines) | The whole app: single-instance guard, persistence, settings, icon engine, five tabs, dialogs |
| `backup.py` (~245 lines) | Export/import archive format: manifest, icon collection, restore. **Never imports `app.py`** — the caller injects everything |
| `omnihub.bat` | Launcher: activates/creates `venv/`, installs `requirements.txt`, `pause` only on failure |
| `settings.json` | `{"data_folder": ...}`, **next to `app.py`**, git-**ignored**; absent/corrupt → default `data/` |
| `apps.json` / `folders.json` | Tab data, in the data folder |

Detail in `docs/architecture.md`:

1. **Persistence** — `load_settings()`/`save_settings()` ↔ `settings.json`; `set_data_folder()` repoints the data-file globals and creates missing ones (**never overwrites, never makes the folder**); `same_path()` compares normalized paths.
2. **Icon engine** — hand-parsed `.ico` → `PhotoImage` (alpha flattened onto a caller-supplied background); `.exe` icons come from a stdlib PE resource walk (`load_exe_icon_image`) through the same decoders. `resolve_icon_path` is the **only** place the twin-then-`favicon.ico` rule lives (grid + backups); embedded exe icons need no backup.
3. **`MainApp`** — `ttk.Notebook`, five tabs, fixed `geometry("800x520")` (Tools needs the width); `_reload_tabs()` re-runs `reload()` on data-folder change.
4. **Folder Launcher** — `ttk.Treeview` categories → entries; every action routes through `_locate(item_id)`; `_populate_menu` rebuilds the right-click menu per row.
5. **App Launcher** — scrollable `tk.Canvas` icon grid; click selects, drag reorders, double-click launches; `PhotoImage`s cached in `self._images` (cleared on `reload()`).
6. **Tools** — panels stacked in `self.panels`; `self._tool_row` places the spreadsheet (left) and the reverser (right); copy buttons share `_make_copy_button` / `_copy_value` / `_draw_copy_icon` / `_bind_tooltip`.
7. **Settings** — **Browse…** → `set_data_folder()` → `on_change()`; **Export data…** / **Import data…** hand the whole archive to `backup.py`.
8. **About** — `AboutTab`, two centered labels: `f"{APP_NAME} v{VERSION}"` (bold) + `f"updated {LAST_UPDATED}"`.

**Startup:** a named mutex (`Local\OmniHub.SingleInstance`) is claimed before Tk init — a duplicate launch raises the running window (Win32 EnumWindows: visible, unowned, non-console, titled `OmniHub`) and exits 0. Then root stays `withdraw()`n until the data folder resolves; a missing configured folder prompts for an **existing** one (cancel → default) and is never recreated.

**Data flow:** load settings → set data folder → load JSON → build UI → refresh. Every mutation = mutate → save → rebuild (no undo, no event bus).

## Status & Constraints

- **Current status:** feature-complete; see **Latest Session Delta** for what's uncommitted.
- **Known gaps:** folder paths aren't validated at load time — a deleted folder surfaces only when opened. Long paths clip visually in the reverser's output box; copying still yields the full value.

## Decisions & Gotchas

- **Destructive actions confirm** via `messagebox.askyesno(APP_NAME, ...)`.
- **Dialog pattern:** `tk.Toplevel` + `_safe_grab()` + focus, cancel returns `None`; mutation helpers return a success flag and the caller persists/refreshes.
- **Tk/Python gotchas** (`event_generate` reaches only **mapped** widgets, `Menu.index("end")` is the last index, …): `docs/architecture.md`.
- `APP_NAME`/`VERSION`/`LAST_UPDATED` (app.py:32-34) are the single source of truth; bump `LAST_UPDATED` with `VERSION`, and `README.md`'s H1 with it.
- **venv is a local artifact** (git-ignored): recreation recipe in `docs/architecture.md`; never copy from another project.

## Latest Session Delta

Uncommitted since HEAD (the `_locate` desync fix and the sort feature are committed there).

- **Single instance** — `main()` claims `Local\OmniHub.SingleInstance` first; a duplicate launch activates the running window (restore-if-minimized, AttachThreadInput + SetForegroundWindow) and exits 0 without opening a window. Consoles titled `OmniHub` (from `omnihub.bat`) are excluded from the window search. Verified headlessly (claim/duplicate/activation-spy/finder) and end-to-end (duplicate exits ~1s code 0, first instance stays alive). Version 0.7.9.4 → 0.7.9.5.

## Immediate Next Actions

1. Optionally validate folder entries at load time in `load_store()` (flag/drop missing paths) — `app.py`.
2. Add Tools panels: stack under `self.panels`, or extend `self._tool_row` if it fits.
