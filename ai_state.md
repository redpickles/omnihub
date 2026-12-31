# AI Project State

Last updated: 2026-12-31 · **v0.9.0.0** · single-window Tk desktop app · project root `D:\Han\Apps\Utils\omnihub`.
Deep detail: `docs/architecture.md`; testing recipe and coverage: `docs/testing.md`.

## Project Overview

One Tk window, seven tabs, all persisting to JSON in a configurable data folder:

- **Folder Launcher** — categorized folders opened in Explorer; context menu copies paths and manages entries/categories.
- **App Launcher** — app shortcuts (`.exe`/`.bat`/`.cmd`/`.lnk`/`.html`) in an Android-style icon grid; embedded `.exe` icons, same-name `.ico` twins or shared `favicon.ico`; double-click launches, drag reorders.
- **Tools** — stacked **KB → Bytes**, **Mini Simple Spreadsheet**, and **Slash Reverser** panels.
- **Notes** — directly after Tools; multiline notes appear as scrollable preview cards. Click a card for full text; full view has Edit and Trash icons. Add/edit use a multiline dialog, and delete asks for confirmation.
- **To-do** — input/Add or Enter adds items. Checkboxes move items between **Pending** and **Done**. Hovering Pending rows reveals **pin/unpin**; pinned items appear first in blue text. Hovering Done rows reveals **×** with confirmed deletion.
- **Settings** — choose the data folder; **Export data…** / **Import data…** move data and app icons through one dated `.zip`.
- **About** — app name/version and last updated date from `VERSION` / `LAST_UPDATED`.

## Stack & Architecture

- **Python 3.12.7 + Tcl/Tk 8.6.13, stdlib only** — no pip packages; Windows-only (`os.startfile`).

| File | Purpose |
|---|---|
| `app.py` | Single-instance guard, persistence, settings, icon engine, seven tabs, dialogs |
| `backup.py` | Export/import archive format; never imports `app.py` — caller injects everything |
| `omnihub.bat` | Launcher: activates/creates `venv/`, installs requirements, pauses only on failure |
| `settings.json` | `{"data_folder": ...}`, next to `app.py`, git-ignored; absent/corrupt → default `data/` |
| `apps.json` / `folders.json` / `todos.json` / `notes.json` | Tab data in the configured data folder |

Detail in `docs/architecture.md`:

1. **Persistence** — `load_settings()`/`save_settings()` ↔ `settings.json`; `set_data_folder()` repoints data-file globals and creates missing files (**never overwrites, never makes the folder**); `same_path()` compares normalized paths.
2. **Icon engine** — hand-parsed `.ico` → `PhotoImage` (PNG or 24/32-bit DIB; alpha/AND-mask flattened onto caller background); `.exe` icons use a stdlib PE resource walk. `resolve_icon_path` alone implements twin-then-`favicon.ico`.
3. **`MainApp`** — `ttk.Notebook`, seven tabs with Notes after Tools and To-do after Notes, fixed `geometry("800x520")`; `_reload_tabs()` reloads data tabs after folder changes/import.
4. **Folder Launcher** — `ttk.Treeview`; actions route through `_locate(item_id)`; `_populate_menu` rebuilds each row's menu.
5. **App Launcher** — scrollable `tk.Canvas` grid; click selects, drag reorders, double-click launches; `PhotoImage`s cached in `self._images` and cleared on reload.
6. **Tools** — panels in `self.panels`; `_tool_row` places spreadsheet/reverser; copy buttons share `_make_copy_button` / `_copy_value` / `_draw_copy_icon` / `_bind_tooltip`.
7. **Notes** — `NotesTab` loads `notes.json`, renders responsive cards with truncated previews, opens a disabled full-text view, and supports add/edit/delete through `NoteEditorDialog`.
8. **To-do** — `ToDoTab` filters items into Pending/Done, stable-sorts pinned Pending items first, saves every mutation to `todos.json`, and uses canvas plus scrollbar.
9. **Settings** — **Browse…** → `set_data_folder()` → `on_change()`; export/import pass the whole archive to `backup.py`.
10. **About** — two centered labels rendered from `VERSION` / `LAST_UPDATED`.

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

HEAD is **Use blue text for pinned to-do items** (v0.8.0.4); the working tree adds the Notes tab and backup/persistence integration (v0.9.0.0, uncommitted).

- **Notes** — `notes.json` uses `{"notes": [{"text": "..."}]}` and is created when the data folder changes. The notebook order is Folder Launcher / App Launcher / Tools / Notes / To-do / Settings / About. Cards show normalized, ellipsized previews; the full view preserves multiline text and has Back, Edit and Trash controls. Add/edit/cancel/delete, reload, tab order, export and import passed isolated Tk checks. Backup format is now 2 and includes `notes.json`. The previous app instance was closed gracefully and a fresh `omnihub.bat` launch is running.

## Immediate Next Actions

1. Optionally validate folder entries at load time in `load_store()` (flag/drop missing paths) — `app.py`.
