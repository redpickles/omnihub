# OmniHub — Deep Architecture Reference

Companion to `ai_state.md`. Details too verbose for working memory but costly to re-derive.

## Persistence

- `load_settings()`/`save_settings()` ↔ `settings.json`, which **always lives next to `app.py`** (`SETTINGS_FILE` is derived from `os.path.abspath(__file__)`, so it follows the script, not the CWD).
- Default when absent/corrupt: `{"data_folder": default_data_folder()}` = `<script dir>\data`.
- `set_data_folder(folder)` sets the `CONFIG_FILE`/`APPS_FILE`/`TODOS_FILE`/`NOTES_FILE` globals and creates `folders.json`/`apps.json`/`todos.json`/`notes.json` there if missing — **never overwrites**, and **never creates the folder itself** (`OSError` if a caller passes a nonexistent path).
- Loaders `load_store()`/`load_apps()`/`load_todos()`/`load_notes()` are tolerant: missing or malformed JSON → empty data, never a crash. `load_store()` also migrates the legacy flat `folders.json` into a single "Uncategorized" category.
- All savers go through `_atomic_write()` (temp file + `os.replace`) so a crash can't leave half-written JSON.

## Schemas

`folders.json`:

```json
{"categories": [{"name": "...", "entries": [{"name": "...", "path": "..."}]}]}
```

- `name` is **display-only** and falls back to the path basename; `path` is the truth used for launch/open.
- Duplicate paths are rejected **case-insensitively**.
- Categories are always listed in alphabetical order and start expanded.

`apps.json`:

```json
{"apps": [{"name": "...", "path": "..."}]}
```

- `name` is freely renamable; `path` drives both launch and icon lookup: for `.exe` files the **icon embedded in the executable** is read first (PE resource walk, see Icon Engine), otherwise a **same-basename `.ico` twin** in the same directory (`foo.bat` ↔ `foo.ico`), then a **`favicon.ico`** in the same directory, else the generic folder icon (`_icon_for` in `app.py`).

`todos.json`:

```json
{"todos": [{"text": "...", "done": false, "pinned": false}]}
```

- Items retain insertion order in the file. `done` selects the displayed section; `pinned` is true only for JSON `true` and defaults to false for older files.
- Pending rows show pinned items first, with relative insertion order preserved within pinned and unpinned groups. Done rows preserve insertion order.
- Empty/whitespace-only input is ignored. Loading skips malformed or empty entries and treats only JSON `true` as done or pinned.

`notes.json`:

```json
{"notes": [{"text": "A multiline note", "pinned": false}]}
```

- Notes retain insertion order and their full text, including newlines. Loading skips malformed or whitespace-only entries. `pinned` is true only for JSON `true` and defaults to false for older notes.

## Icon Engine

Tk's `PhotoImage` cannot display `.ico`, so the ICO container is parsed by hand:

- `load_ico_image(ico_path, size, background)` returns a `PhotoImage` built from the decodable entry whose size is closest to the requested one.
- Supported entry encodings: **PNG-compressed** (decoded by a hand-rolled zlib/`struct` PNG reader), **32-bit DIB** (per-pixel alpha) and **24-bit DIB** (BGR rows; transparency comes from the AND mask).
- Interlaced PNGs are not supported → fall back to another entry / generic folder icon.
- `PhotoImage` is RGB-only, so alpha is flattened onto a caller-supplied `background` RGB. `AppLauncherTab._bg_rgb()` obtains it via `winfo_rgb`, which is why the icon must be built after the tab's widget exists.
- The generic folder fallback icon is drawn pixel by pixel.

### Icons embedded in `.exe` files

`load_exe_icon_image(exe_path, size, background)` (tried by `_icon_for` **before** the twin/favicon chain, so an `.exe` always shows its own icon) walks the PE resource directory by hand and reassembles the pieces into an in-memory ICO that the decoders above then render:

- Header walk: `e_lfanew` @0x3C → `PE\0\0` → COFF (section count @+2, optional-header size @+16) → optional-header magic (`0x20B` → data directories @+112, `0x10B` → @+96) → resource data directory (index 2) → section table for RVA → file offset.
- Resource tree: 16-byte directory headers with the two entry counts as WORDs @12/@14 and 8-byte entries @16 (`NameOrId`, `OffsetToData`); the high bit `0x80000000` on an offset means a child directory. Level order: type → id-or-name → language → data entry `{RVA, size}`.
- `RT_GROUP_ICON` (type 14) entries are **14 bytes**: width, height, colors, reserved, planes(2), bitcount(2), image size DWORD @8, RT_ICON id WORD @12. Group icons may sit under a **string name** instead of a numeric id (cmd.exe does) — named entries are descended into, not skipped.
- `RT_ICON` (type 3) blobs are PNG or DIB; PNG blobs get their real size from IHDR and are marked bitcount 0. The group's image-size DWORD is validated against the blob lengths during development; only PNG and 24/32-bit DIB blobs are kept (8-bit DIBs are not decodable and fall back to another entry or the folder icon).
- DIB row layout: color rows (32-bit: `w*4` bytes; 24-bit: `w*3`, tried both DWORD-aligned and unpadded), bottom-up, followed by the AND mask, one row per color row, **DWORD-aligned** (`(w+31)//32*4`). The row count is derived by trying aligned / raw / no mask and taking whichever divides the pixel data exactly; the mask sits after all color rows, never interleaved (treating it as color shears the image diagonally). In 24-bit DIBs a set mask bit means transparent; in 32-bit DIBs the per-pixel alpha decides.
- `resolve_icon_path` (backup side) is unchanged: embedded icons live inside the exe, so there is nothing to back up.

## Dialog Pattern

- `tk.Toplevel` + `grab_set()` (wrapped by `_safe_grab()`, which tolerates an unmapped window) + `focus_set()`; the result is read with `wait_window()`.
- Cancel means `None`; every caller checks for it.
- In-place mutation helpers return a success flag; the caller persists and refreshes.
- `_CategoryPickerDialog` (Add folder… and Change category…) and `NoteEditorDialog` (New note and Edit note) share `_center_dialog_in_window`. It takes the top-level's final screen rect from Win32 `GetWindowRect` (identical to `winfo_rootx`) and requests the centered position minus the measured frame offset `_DIALOG_FRAME_DX/_DIALOG_FRAME_DY` (8×31 = border + title bar), because `wm geometry` positions land shifted by exactly that on map. Re-measure if display scaling changes.

## Folder Launcher Internals

- Built on `ttk.Treeview`: categories (bold, `open=True`) with folder entries as children.
- `_locate(item_id)` maps a Treeview item ID → `(category_index, entry_index)`; every action routes through it, so nothing else may assume positional indices.
- `CategoryManagerDialog` is destroyed by `reload()` because it holds a reference to the store it was built from; otherwise it would mutate a stale copy.
- The right-click menu is one `tk.Menu`, emptied and refilled per row in `_populate_menu` (`_locate(row)` decides entry vs. category). Entry actions: Open in Explorer / **Copy to clipboard** (`copy_path`) / Change category… / Remove entry; category actions: Rename category… / Delete category.
- `copy_path` uses the same clipboard idiom as the Tools tab (`toplevel.clipboard_clear()` + `clipboard_append()` inside `try/except tk.TclError`) and reports through the status line instead of a dialog: `_flash_status(text)` shows the message for 2.5 s, `_reset_status` puts `_status_text()` back. `_refresh_tree()` cancels any pending flash (`self._status_job`) so a rebuild can't be overwritten by a stale timer.

## Mini Simple Spreadsheet Internals (Tools tab)

- One `ttk.Frame table` holds 19 fixed-size `tk.Frame` boxes placed on the ttk grid: rows 0–4 × cols 0–2 are editable `tk.Entry` cells, row `_SPREAD_ROWS` (the sixth row) holds the three column-sum `tk.Label`s plus the **grand-total** label at column `_SPREAD_COLS`. All four totals live in the same lists — `_spread_sum_vars` / `_spread_sum_labels` / `_spread_sum_bg`, index `_SPREAD_COLS` being the grand total (aliased by `self._spread_grand_var` / `_spread_grand_label`) — so selection and Ctrl+C treat it exactly like a column sum. `pack_propagate(False)` keeps every box exactly `_SPREAD_CELL_W` × `_SPREAD_CELL_H` (96×26), so input and total boxes match; `padx/pady=(0, 2)` leaves exactly a 2px gap between rows **and** columns.
- Colors: `_SPREAD_BG` `#f5f5f5` (unselected column sums, matches the KB tool's result), `_SPREAD_SELECTED_BG` `#b6d7f0` (any total while selected), `_SPREAD_GRAND_BG` `#f9fcb2` (grand total's **default**). `_spread_sum_bg[cell]` remembers each cell's own default, so deselecting restores `#f9fcb2` on the grand total instead of the shared gray.
- Validation `_validate_signed_number`: empty, optional leading `-`, digits, at most one `.`. A lone `-` is accepted so negatives can start mid-typing; such cells are skipped by the sums until they parse.
- Sums: only the 15 input StringVars carry a `write` trace → `_update_spread_sums` recomputes the three column totals (unparsable cells skipped) and the grand total, writing `_spread_sum_vars` / `_spread_grand_var` with `_format_number` (whole numbers drop `.0`, otherwise `%g`). Sum vars carry **no** trace, so the callback can't recurse. The grand total adds the three **float** column totals and formats once — rounding in the display strings can never make it disagree with the sum boxes.
- Selection: all four total labels bind `<Button-1>` → `_select_spread_sum(cell)` with `cell` 0–3 tracked in `self._spread_selected`; clicking the selected cell deselects, clicking another moves.
- Copy: `_copy_selected_sum` (bound per the keyboard gotchas above) copies `self._spread_sum_vars[self._spread_selected]`, which resolves index `_SPREAD_COLS` to the grand total.
- `_clear_spreadsheet` only blanks the 15 input vars; the write traces reset the sums and the grand total to 0.

## Slash Reverser + Copy-Button Helpers (Tools tab)

- `_add_slash_reverser_tool` builds a `Slash Reverser` `ttk.LabelFrame`. `_path_var` carries a `write` trace → `_update_reversed_path`, which sets `_slash_var` via `str.translate(self._SLASH_TRANS)`. `_SLASH_TRANS = str.maketrans("/\\", "\\/")` — **both** strings must contain both separators: two-argument `maketrans` pairs them *positionally*, so `maketrans("/", "\\")` only maps `/` → `\` and leaves backslashes untouched (that was the first-version bug). Per-character translate means mixed-separator input flips each separator individually and never touches `:`, `.` or `_`.
- Layout: the spreadsheet panel and the reverser share `self._tool_row` (a `ttk.Frame` in `self.panels`). The spreadsheet packs `side="left", fill="y"` at its natural ~416px, the reverser packs `side="left", fill="both", expand=True, padx=(10, 0)` and takes the rest. `MainApp` sizes the window to **800×520** (was 700×520): at 700 the reverser's output box is only 194px and clips a typical 37-char path (needs ~234px in Segoe UI 9); 800 gives it 294px.
- **Click-to-select-all:** `path_entry.bind("<Button-1>", self._select_all_on_click)` so a click highlights the whole path and the next keystroke or paste replaces it. The handler **must not return `break`**: Tk's own click handling is what gives the box the focus, and an unfocused `tk.Entry` draws no caret and no highlight — a `break` here made the empty box look dead (caret never appearing). The select-all is deferred one event-loop step so it lands after that handling.
- **`selection_range()` focus gotcha (measured):** calling `entry.selection_range(0, "end")` on an entry that does **not** own the focus makes the entry *give up* focus — it jumps back to the previously focused widget. So `_select_all_path` does `focus_set()` **first**, then selects. It skips the select when the box is empty: nothing to replace, and leaving the selection alone keeps the caret visible while typing.
- Tk draws **no caret while text is selected**, so after clicking a filled box there is no caret by design — it reappears the moment the selection goes (typing, arrows, Escape).
- Because the click is no longer swallowed, drag-selecting a range inside the box works again.
- Both the entry and the output label are created with `width=1`. A `tk.Entry` defaults to **60 characters**, which would request more width than the space beside the spreadsheet and silently grow the window; `width=1` keeps the *request* tiny while `fill="x"`/`fill="x", expand=True` stretches the widget to whatever the row offers. Long text is clipped at the panel edge — the copy icon still hands over the full value.
- `_make_copy_button(parent, get_value, padx=…)` is the shared 30×30 button (24×24 `tk.Canvas` glyph, hand cursor, tooltip, click-to-copy) used by both tools; it returns the canvas. `_copy_value(canvas, get_value)` copies `get_value().strip()` (empty = no-op, no clipboard write) and flashes the glyph via `_draw_copy_icon(canvas, accent=True)`, redrawn after 350ms. `_draw_copy_icon` now takes the canvas it paints — it no longer touches a single shared `self._copy_canvas`, so each tool's icon flashes independently.

## To-do internals

- `ToDoTab` stores the original list in `self.todos`; each checkbox command toggles that original index, then `save_todos()` and `_refresh_list()` move the row visually between the Pending and Done `LabelFrame`s. Unchecking a done item returns it to Pending.
- The input supports both **Add** and **Return**. `_refresh_list()` destroys old rows and retains their `BooleanVar`s in `_check_vars` while widgets are alive.
- A `tk.Canvas` with a `ttk.Scrollbar` holds both sections. Content `<Configure>` updates the canvas scroll region; canvas `<Configure>` sets the embedded frame width to the available list width.
- Every row owns an initially unpacked 16×16 action `tk.Canvas`: a pin for Pending rows and a **×** for Done rows. Labels keep their natural width, and shared `<Enter>` bindings pack the icon with `side="left"` immediately after the text. `<Leave>` hides it only when the pointer is outside the row bounds, so moving between child widgets does not hide it prematurely. Pending pin clicks toggle `pinned`, save, and refresh; Done clicks ask for confirmation, then delete the original list index and save. Pinned Pending items are stable-sorted ahead of unpinned items without reordering the persisted list, and use the blue `Pinned.TLabel` style (`#1769aa`).

## Notes internals

- `NotesTab` loads `notes.json` and displays uniform white cards in a four-column `tk.Canvas` grid. Cards are at most **180×110**; `_relayout()` calculates one shared width that fits four columns inside the available canvas width beside the scrollbar, and updates each preview's `wraplength`. `pack_propagate(False)` prevents packed previews from changing card dimensions. The display is stable-sorted with pinned notes first, without changing persisted insertion order or relative order within either group. Each card retains its original note index for `open_note(index)`; previews collapse whitespace and truncate at 120 characters with an ellipsis, while the stored text remains unchanged. Notes persist `date_added` and `last_updated`; legacy notes missing either value use the notes file's modification time as a fallback until the next save.
- `open_note()` switches to a disabled, scrollable `tk.Text` full view. The header packs Back on the left and smaller 16×16 pin, pen/edit, and red ×/delete canvases on the right, in that order. The full-note text uses **Segoe UI 10 pt**, and its text widget has **5 px internal padding** between the border and text. Below the text box, two right-aligned gray **Segoe UI 9 pt** labels show `Date added` and `Last updated` on the same line, outside the text widget. The pin and delete drawings are shared with To-do. Pin toggles and persists `pinned`; pinned cards and the full text view use a 2px `#1769aa` highlight border, the same color as pinned To-do labels. Edit opens `NoteEditorDialog` with the current text and preserves the pin state; delete asks for confirmation before deleting. Add uses the same dialog with empty initial text and starts unpinned.
- `NoteEditorDialog` is a modal `tk.Toplevel` fixed at 520×360, centered in the main window. A bottom Save/Cancel row is packed before a full-width editor container; the scrollbar is packed before the expanding text widget so neither is hidden. It returns trimmed text or `None`; whitespace-only saves are rejected. Its text uses the same shared **Segoe UI 10 pt** font size as the full-note view, and its text widget has **5 px internal padding** between the border and text. Every mutation calls `save_notes()` and refreshes the appropriate view. Adding sets both timestamps to the current local time; editing text updates `last_updated` while preserving `date_added`. `reload()` re-reads the file after data-folder changes or imports.

## Backup / Restore (`backup.py`)

- **Why zip:** `zipfile` is stdlib (7z has no stdlib support; `.gz` alone holds one stream, so several files would mean tar.gz) and Windows Explorer opens `.zip` unaided. Compression is `ZIP_DEFLATED` (needs `zlib`, which the icon engine already requires).
- **`backup.py` imports nothing from `app.py`** — the caller passes `data_folder`, `settings_file`, `apps`, `icon_resolver`, `app_name`, `version`. That avoids a circular import (`app.py` → `backup`) and lets the archive format be tested standalone. `APP_NAME`/`VERSION` therefore stay single-sourced in `app.py`; even the export filename prefix comes from `APP_NAME.lower() + "-backup"`.
- **Archive layout:** `manifest.json` (format, app, app_version, `exported` timestamp, source `data_folder`, `data` names, `icons` mappings, `reference`), then `folders.json` / `apps.json` / `todos.json` / `notes.json` at the root, `settings.json` (reference only — **never** restored, it names one machine's paths), and `icons/NNN-name.ico`. `FORMAT_VERSION = 2` gates newer-than-we-can-read archives; older format-1 archives remain importable.
- **Icons are collected, not assumed.** They live next to the app files, so `collect_icons(apps, resolve_icon_path)` walks the app list; a shared `favicon.ico` is stored once (deduped by `os.path.normcase`), and the `NNN-` index keeps arcnames unique across folders. Each manifest entry records `source` (the absolute `.ico` path) and `app` so an import can put it back.
- **`resolve_icon_path(app_path)`** (module level, icon engine) is the *only* place the twin-then-`favicon.ico` rule is written; `AppLauncherTab._icon_for` and backups both use it, so they can't disagree.
- **Restore is deliberately conservative:** data files go through a local atomic write (same idiom as `app.py`'s `_atomic_write`, duplicated on purpose to keep the module standalone); icons are written only when their folder already exists, skipped as `identical` when the bytes match, and never create directories. `import_zip` rejects manifest data names whose `basename != name` (zip-slip), and reports rather than crashes on junk manifest entries. `same_path()` (module level) compares the archive's recorded data folder against the current one, purely for the confirmation wording.
- **Settings tab flow:** Export → `asksaveasfilename` (`defaultextension=".zip"`, `initialfile=backup.default_export_name(prefix)`, `initialdir` = the data folder so backups collect beside it), refuses a name that doesn't end in `.zip` (the dialog only appends the extension when there is none), then `export_zip`; Import → `askopenfilename` (same `initialdir`) → `read_manifest` (rejects non-zip, foreign app, newer format, no data) → `askyesno` confirmation naming the target folder and export time → `import_zip` → `self.on_change()` so the tabs re-read disk **and** the App Launcher's `_images` cache is cleared → result dialog with the `notes` list.
- **Both dialogs start in the data folder, but only while it exists** (`initialdir=folder if os.path.isdir(folder) else None`). A network or removable drive can vanish mid-session, and Tk's `_options` strips a `None` argument entirely rather than pointing the dialog at a missing path — that behavior is asserted in the checks because the guard depends on it.
- **Settings tab layout:** one frame, two sections — **Data folder** and **Backup**, both bold through `self._heading_font` — each a button row with plain-weight wording under it. Only those two headings are bold; the checks assert that too.

## Tk Gotchas

- Treeview items insert **closed** by default — pass `open=True` or children stay hidden.
- `tree.parent()` returns `''`, not `None`, for root items.
- `tree.selection()` returns **string item IDs**, not indices — use `tree.index(id)`.
- `Menu.index("end")` returns the **last entry index**, not the entry count (measured: 4 entries → `3`), so introspect labels with `range(menu.index("end") + 1)`.
- `root.iconbitmap()` may raise `TclError` on an unsupported `.ico`; it is wrapped in `try/except` in `main()`.
- `ttk` widgets reject a font *pattern string*: `font="TkDefaultFont bold"` raises `TclError: expected integer but got "bold"`. Pass a `tkfont.Font` object.
- `tkfont.Font(font="TkDefaultFont", weight="bold")` silently stays **normal** — when `font` is supplied, `Font.__init__` copies `font actual` and discards every other keyword. Create the font, then call `.configure(weight="bold")`.
- A `tkfont.Font` deletes its named font when garbage-collected, so the object must stay referenced (`SettingsTab._heading_font`). The tab object itself survives because Tkinter's callback registry holds the buttons' `command=self.…` bound methods.
- Headless testing: a `withdraw()`n root reports winfo size 1×1 — call `deiconify()` + `update()` before geometry asserts (`pack_propagate(False)` cells then measure their real pixel size).
- On Windows, a `wm geometry` `+x+y` request lands shifted by the window frame (measured here: +8/+31) once mapped, while `winfo_rootx`/`GetWindowRect` report the final rect — center a dialog by requesting its position minus that offset (see `_center_dialog_in_window`).
- Keyboard shortcuts on Windows: a plain Ctrl+letter sends the lowercase-derived virtual event (`<Control-c>`; uppercase `<Control-C>` only with Shift) — bind both. Non-Latin keyboard layouts (e.g. Cyrillic) match **neither** name (bpo-46052), but the `<Key>` event always fires and `event.char` is the control character (code 3 for Ctrl+C) — a `<Key>` binding guarded on `event.char == "\x03"` is layout-proof.
- `event_generate` fires the bindings for the virtual-event name you pass, with caveats measured in this project: the target must be **mapped** (on a `withdraw()`n root, a synthesized `<KeyPress-X>` never reached the Entry), and bare `<Key>`/`<KeyPress>` without a keysym does nothing — use `<KeyPress-X>`. Mapped widgets **do** accept synthesized `<Button-1>`/`<ButtonRelease-1>` (`-x`, `-y`, `-button 1`) and `<<Paste>>`. It still cannot produce a real control-character `event.char`, so the Ctrl+C guard is exercised with a faithful fake event object.

## venv Notes

- The venv is a local artifact (git-ignored) and needs no packages: `requirements.txt` is intentionally empty because the app is stdlib-only.
- If recreating, run `python -m venv --clear venv` from the project root. A venv copied from another project keeps that project's path in `activate.bat`/`pyvenv.cfg` and silently activates the wrong interpreter.
- Verified environment: Python 3.12.7, Tk 8.6.13.
