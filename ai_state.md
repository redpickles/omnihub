# AI Project State

Last updated: 2026-12-31 · **v0.9.0.10** · single-window Tk desktop app · project root `D:\Han\Apps\Utils\omnihub`.
Deep detail: `docs/architecture.md`; testing recipe and coverage: `docs/testing.md`.

## Project Overview

One Tk window, seven tabs, all persisting to JSON in a configurable data folder:

- **Folder Launcher** — categorized folders opened in Explorer; context menu copies paths and manages entries/categories.
- **App Launcher** — app shortcuts (`.exe`/`.bat`/`.cmd`/`.lnk`/`.html`) in an Android-style icon grid; embedded `.exe` icons, same-name `.ico` twins or shared `favicon.ico`; double-click launches, drag reorders.
- **Tools** — stacked **KB → Bytes**, **Mini Simple Spreadsheet**, and **Slash Reverser** panels.
- **Notes** — directly after Tools; multiline notes appear as consistent preview cards, four per row in a scrollable grid, with pinned notes first. Cards narrow uniformly to fit beside the scrollbar. Click a card for full text; full view has smaller pin, pen/edit, and red ×/delete icons and Segoe UI 10 pt text. Right-aligned gray 9 pt labels on the same line below the text box show Date added and Last updated. New notes store both timestamps; text edits update Last updated. Pinning persists and gives the card/full view a #1769aa blue border. Add/edit use a multiline dialog, and delete asks for confirmation.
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
7. **Notes** — `NotesTab` loads `notes.json`, renders uniform cards in four columns with a stable pinned-first display order and truncated previews, sizes the shared card width to fit beside the scrollbar, opens a disabled full-text view with right-aligned timestamp labels, and supports add/edit/delete/pin through `NoteEditorDialog` and shared icon helpers. `date_added`/`last_updated` persist in each note; legacy missing values use the file modification time as a fallback.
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

This session adds note timestamps in the full view (v0.9.0.10).

- New notes store `date_added` and `last_updated`; editing text updates `last_updated` while preserving `date_added`. Legacy missing values use the notes file's modification time as a fallback until the next save.
- The full view has right-aligned gray **Segoe UI 9 pt** **Date added** and **Last updated** labels on the same line below the text box. Temporary-folder Tk checks verified label placement, add/edit persistence, and reload; existing grid, pinning, and ordering checks also pass. Real settings and live data were not used.

## Immediate Next Actions

1. No follow-up required.
