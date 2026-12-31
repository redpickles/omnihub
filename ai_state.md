# AI Project State

Last updated: 2026-12-31 · **v0.8.0.2** · single-window Tk desktop app · project root `D:\Han\Apps\Utils\omnihub`.
Deep detail (schemas, icon engine, dialogs, backup format, Tk gotchas, venv recipe): `docs/architecture.md`; headless-testing recipe and per-run coverage: `docs/testing.md`.

## Project Overview

One Tk window, six tabs, all persisting to JSON in a configurable data folder across restarts:

- **Folder Launcher** — frequently used folders by category, opened in Explorer; the context menu also copies a path or manages entries.
- **App Launcher** — app-file shortcuts (`.exe`/`.bat`/`.cmd`/`.lnk`/`.html`) as an Android-home icon grid: `.exe` files show their embedded icon, other files a same-name `.ico` twin or a shared `favicon.ico`; double-click launches, drag reorders.
- **Tools** — stacked utility panels: **KB → Bytes**, **Mini Simple Spreadsheet**, **Slash Reverser** (the last two side by side in one row).
- **To-do** — directly after Tools; add items with input/Add or Enter. Checkboxes move items between scrollable **Pending** and **Done** panels. Hovering a Done row reveals a small **×** icon immediately after its text; confirmed clicks permanently delete it. Changes persist automatically.
- **Settings** — choose the data folder; **Export data…** / **Import data…** move everything (data files + app icons) through one dated `.zip`.
- **About** — app name + version and the last updated date, both rendered from `VERSION` / `LAST_UPDATED`.

## Stack & Architecture

- **Python 3.12.7 + Tcl/Tk 8.6.13. Stdlib only** — `tkinter`, `json`, `os`, `struct`, `zlib`, `zipfile`. No pip packages, ever. **Windows-only** (`os.startfile`).

| File | Purpose |
|---|---|
| `app.py` (~2720 lines) | The whole app: single-instance guard, persistence, settings, icon engine, six tabs, dialogs |
| `backup.py` (~245 lines) | Export/import archive format: manifest, icon collection, restore. **Never imports `app.py`** — the caller injects everything |
| `omnihub.bat` | Launcher: activates/creates `venv/`, installs `requirements.txt`, `pause` only on failure |
| `settings.json` | `{"data_folder": ...}`, **next to `app.py`**, git-**ignored**; absent/corrupt → default `data/` |
| `apps.json` / `folders.json` / `todos.json` | Tab data, in the data folder |

Detail in `docs/architecture.md`:

1. **Persistence** — `load_settings()`/`save_settings()` ↔ `settings.json`; `set_data_folder()` repoints the data-file globals and creates missing ones (**never overwrites, never makes the folder**); `same_path()` compares normalized paths.
2. **Icon engine** — hand-parsed `.ico` → `PhotoImage` (PNG or 24/32-bit DIB entries; alpha/AND-mask flattened onto a caller-supplied background); `.exe` icons come from a stdlib PE resource walk (`load_exe_icon_image`) through the same decoders. `resolve_icon_path` is the **only** place the twin-then-`favicon.ico` rule lives (grid + backups); embedded exe icons need no backup.
3. **`MainApp`** — `ttk.Notebook`, six tabs with **To-do** directly after **Tools**, fixed `geometry("800x520")` (Tools needs the width); `_reload_tabs()` re-runs `reload()` on data-folder change or import.
4. **Folder Launcher** — `ttk.Treeview` categories → entries; every action routes through `_locate(item_id)`; `_populate_menu` rebuilds the right-click menu per row.
5. **App Launcher** — scrollable `tk.Canvas` icon grid; click selects, drag reorders, double-click launches; `PhotoImage`s cached in `self._images` (cleared on `reload()`).
6. **Tools** — panels stacked in `self.panels`; `self._tool_row` places the spreadsheet (left) and the reverser (right); copy buttons share `_make_copy_button` / `_copy_value` / `_draw_copy_icon` / `_bind_tooltip`.
7. **To-do** — `ToDoTab` filters the original item order into Pending/Done, saves every mutation to `todos.json`, and uses a canvas plus scrollbar for long lists.
8. **Settings** — **Browse…** → `set_data_folder()` → `on_change()`; **Export data…** / **Import data…** hand the whole archive to `backup.py`.
9. **About** — `AboutTab`, two centered labels: `f"{APP_NAME} v{VERSION}"` (bold) + `f"updated {LAST_UPDATED}"`.

**Startup:** a named mutex (`Local\OmniHub.SingleInstance`) is claimed before Tk init — a duplicate launch raises the running window (Win32 EnumWindows: visible, unowned, non-console, titled `OmniHub`) and exits 0. Then root stays `withdraw()`n until the data folder resolves; a missing configured folder prompts for an **existing** one (cancel → default) and is never recreated.

**Data flow:** load settings → set data folder → load JSON → build UI → refresh. Every mutation = mutate → save → rebuild (no undo, no event bus).

## Status & Constraints

- **Current status:** feature-complete; see **Latest Session Delta** for recent changes.
- **Known gaps:** folder paths aren't validated at load time — a deleted folder surfaces only when opened. Long paths clip visually in the reverser's output box; copying still yields the full value.

## Decisions & Gotchas

- **Destructive actions confirm** via `messagebox.askyesno(APP_NAME, ...)`.
- **Dialog pattern:** `tk.Toplevel` + `_safe_grab()` + focus, cancel returns `None`; mutation helpers return a success flag and the caller persists/refreshes.
- **Tk/Python gotchas** (`event_generate` reaches only **mapped** widgets, `Menu.index("end")` is the last index, …): `docs/architecture.md`.
- `APP_NAME`/`VERSION`/`LAST_UPDATED` at the top of `app.py` are the single source of truth; bump `LAST_UPDATED` with `VERSION`, and `README.md`'s H1 with it.
- **venv is a local artifact** (git-ignored): recreation recipe in `docs/architecture.md`; never copy from another project.

## Latest Session Delta

HEAD is **Add persistent to-do tab** (v0.8.0.0); the working tree adds Done-item hover deletion with a smaller adjacent × icon (v0.8.0.2, uncommitted).

- **Done-item deletion** — hovering any part of a Done row reveals a 16×16 × canvas immediately after the natural-width item text, not at the far right. Enter/Leave handlers keep it visible while moving within the row and hide it after leaving. Clicking asks `messagebox.askyesno`; cancel and pending-item guards are no-ops, while confirmation deletes and saves. Size, adjacent position, real pointer enter/leave, within-row movement, icon click, cancel/confirm, persistence, and pending guard checks passed; original to-do regression checks also passed. The running instance was closed gracefully and relaunched with `omnihub.bat`; the new 0.8.0.2 window was verified. Version 0.8.0.1 → 0.8.0.2.

## Immediate Next Actions

1. Optionally validate folder entries at load time in `load_store()` (flag/drop missing paths) — `app.py`.
