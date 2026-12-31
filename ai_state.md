# AI Project State

Last updated: 2026-12-31 · **v0.8.0.4** · single-window Tk desktop app · project root `D:\Han\Apps\Utils\omnihub`.
Deep detail: `docs/architecture.md`; testing recipe and coverage: `docs/testing.md`.

## Project Overview

One Tk window, six tabs, all persisting to JSON in a configurable data folder:

- **Folder Launcher** — categorized folders opened in Explorer; context menu copies paths and manages entries/categories.
- **App Launcher** — app shortcuts (`.exe`/`.bat`/`.cmd`/`.lnk`/`.html`) in an Android-style icon grid; embedded `.exe` icons, same-name `.ico` twins or shared `favicon.ico`; double-click launches, drag reorders.
- **Tools** — stacked **KB → Bytes**, **Mini Simple Spreadsheet**, and **Slash Reverser** panels.
- **To-do** — directly after Tools; input/Add or Enter adds items. Checkboxes move items between scrollable **Pending** and **Done** panels. Hovering Pending rows reveals **pin/unpin**; pinned items appear first in blue text. Hovering Done rows reveals **×** with confirmed permanent deletion. Changes persist automatically.
- **Settings** — choose the data folder; **Export data…** / **Import data…** move data and app icons through one dated `.zip`.
- **About** — app name/version and last updated date from `VERSION` / `LAST_UPDATED`.

## Stack & Architecture

- **Python 3.12.7 + Tcl/Tk 8.6.13, stdlib only** — no pip packages; Windows-only (`os.startfile`).

| File | Purpose |
|---|---|
| `app.py` (~2720 lines) | Single-instance guard, persistence, settings, icon engine, six tabs, dialogs |
| `backup.py` (~245 lines) | Export/import archive format; never imports `app.py` — caller injects everything |
| `omnihub.bat` | Launcher: activates/creates `venv/`, installs requirements, pauses only on failure |
| `settings.json` | `{"data_folder": ...}`, next to `app.py`, git-ignored; absent/corrupt → default `data/` |
| `apps.json` / `folders.json` / `todos.json` | Tab data in the configured data folder |

Detail in `docs/architecture.md`:

1. **Persistence** — `load_settings()`/`save_settings()` ↔ `settings.json`; `set_data_folder()` repoints data-file globals and creates missing files (**never overwrites, never makes the folder**); `same_path()` compares normalized paths.
2. **Icon engine** — hand-parsed `.ico` → `PhotoImage` (PNG or 24/32-bit DIB; alpha/AND-mask flattened onto caller background); `.exe` icons use a stdlib PE resource walk. `resolve_icon_path` alone implements twin-then-`favicon.ico`.
3. **`MainApp`** — `ttk.Notebook`, six tabs with To-do after Tools, fixed `geometry("800x520")`; `_reload_tabs()` reloads data tabs after folder changes/import.
4. **Folder Launcher** — `ttk.Treeview`; actions route through `_locate(item_id)`; `_populate_menu` rebuilds each row's menu.
5. **App Launcher** — scrollable `tk.Canvas` grid; click selects, drag reorders, double-click launches; `PhotoImage`s cached in `self._images` and cleared on reload.
6. **Tools** — panels in `self.panels`; `_tool_row` places spreadsheet/reverser; copy buttons share `_make_copy_button` / `_copy_value` / `_draw_copy_icon` / `_bind_tooltip`.
7. **To-do** — `ToDoTab` filters items into Pending/Done, stable-sorts pinned Pending items first, saves every mutation to `todos.json`, and uses canvas plus scrollbar.
8. **Settings** — **Browse…** → `set_data_folder()` → `on_change()`; export/import pass the whole archive to `backup.py`.
9. **About** — two centered labels rendered from `VERSION` / `LAST_UPDATED`.

**Startup:** named mutex `Local\OmniHub.SingleInstance` is claimed before Tk init; duplicates raise the running window and exit. Root stays withdrawn until the data folder resolves; a missing configured folder prompts for an existing one (cancel → default), never silently recreated.

**Data flow:** load settings → set data folder → load JSON → build UI → refresh. Every mutation = mutate → save → rebuild.

## Status & Constraints

- **Current status:** feature-complete; see **Latest Session Delta**.
- **Known gaps:** folder paths are not validated at load time; long reverser output clips visually but copying retains the full value.

## Decisions & Gotchas

- **Destructive actions confirm** via `messagebox.askyesno(APP_NAME, ...)`.
- **Dialogs:** `tk.Toplevel` + `_safe_grab()` + focus; cancel returns `None`; mutation helpers return success and callers persist/refresh.
- **Tk/Python:** `event_generate` reaches only mapped widgets; `Menu.index("end")` is the last index; details in `docs/architecture.md`.
- `APP_NAME`/`VERSION`/`LAST_UPDATED` are the single source of truth; bump `LAST_UPDATED` with `VERSION`, and README's H1 with it.
- `venv/` is a local, git-ignored artifact; recreation recipe is in `docs/architecture.md` — never copy from another project.

## Latest Session Delta

HEAD is **Add persistent to-do pinning** (v0.8.0.3); the working tree adds blue text for pinned Pending items (v0.8.0.4, uncommitted).

- **To-do pinning** — `pinned` persists per item and defaults false in older files. Pending rows stable-sort pinned items first; hover shows a pin canvas and clicking toggles pin/unpin. Done deletion shares the hover logic. Pinned Pending labels now use blue `Pinned.TLabel` (`#1769aa`), while unpinned and Done labels retain their styles. Isolated Tk checks cover compatibility, ordering, hover, clicks, persistence, guards, styles, deletion, and adding items; compilation is clean. The previous instance closed gracefully and `omnihub.bat` relaunched; the new window is running. Version 0.8.0.3 → 0.8.0.4.

## Immediate Next Actions

1. Optionally validate folder entries at load time in `load_store()` (flag/drop missing paths) — `app.py`.
