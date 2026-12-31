# Headless Verification

Recipe for checking Tk widgets without opening a visible window, plus what the
current checks cover. Stdlib only; run from the project root.

## Covered in the current run (note dialog centering)

- `py_compile app.py backup.py` passed. Isolated Tk checks used a real 800×520 parent and Win32 `GetWindowRect`; New note, Edit note and Choose a category each had an exact (0, 0) center delta from the parent after mapping.
- The note editor remains 520×360. Its text, scrollbar, Save and Cancel are all mapped and inside the dialog, with Save/Cancel below the editor. Packing the bottom row and scrollbar before the expanding widgets prevents cropping.

## Covered in the current run (Note box padding)

- Temporary-folder Tk checks confirmed that both text widgets have **5 px internal `padx`/`pady` padding** between the border and text. The editor remains 520×360, and existing font, timestamp, grid, pinning, and ordering checks still pass.

## Covered in the current run (Notes action icons)

- Notes edit and delete canvases are both 16×16. The edit canvas contains a filled pointed pen polygon and cap line; the delete canvas has the same two red × line segments as the To-do delete canvas.

## Covered in the current run (Notes pinning)

- `py_compile app.py backup.py` passed. Functional Tk checks used a throwaway data folder; real settings and live app data were not used.
- Legacy notes without `pinned` load as unpinned. Pin/unpin updates the saved JSON and survives `reload()`; invalid indexes are no-ops.
- Full view packs Pin, Edit, and Delete in that order. The pin uses the shared To-do polygon and switches between gray and `#1769aa`.
- Pinned cards and the full text view have 2px `#1769aa` highlight borders; unpinning removes them. Editing preserves the pin state, adding starts unpinned, and confirmed deletion still works.
- Existing To-do pinning and its pinned-label color still pass regression checks.

## Covered in the current run (Full-note font)

- The full-note `Text` widget and note editor both resolve to **Segoe UI 10 pt, normal weight** in a temporary Tk instance. The editor dialog remains 520×360.

## Covered in the current run (Notes pinned-first ordering)

- Four notes with interleaved pinned states display pinned notes first, while the JSON retains original insertion order and relative order within each group.
- Clicking the first displayed card opens the correct original note index. Pin/unpin and `reload()` preserve pinned-first ordering and saved state.
- Editing by original index after reordering changes the intended note without changing its pin state.
- Tests used a throwaway data folder; real settings and live app data were not used.

## Covered in the current run (Notes card layout)

- In the real 800×520 `MainApp` layout, the canvas is 751 px wide, cards are uniformly **177×110**, and the rightmost card ends at 743 px. At 600×520, cards are uniformly **127×110** and still fit. Four columns and row wrapping pass at both sizes.
- A separate six-note standalone check confirmed uniform **180×110** cards at 800×520, including a pinned card. All checks used throwaway data; real settings and live app data were not used.

## Covered in the current run (Note timestamps)

- `py_compile app.py backup.py` passed. Functional Tk checks used a throwaway data folder; real settings and live app data were not used.
- Legacy notes without timestamps receive a stable fallback from the notes file's modification time. New notes store equal `date_added` and `last_updated` values; editing text preserves `date_added`, updates `last_updated`, and both values survive save/reload.
- The full view shows **Date added** and **Last updated** on the same line below the text box, right-aligned in gray `#666666` **Segoe UI 9 pt**. Existing grid, pinning, and ordering checks still pass.

## Covered in the current run (Notes tab)

Isolated Tk and backup checks passed in throwaway data folders; `py_compile app.py backup.py` is clean. Real settings and live data were not used.

- The notebook order is Folder Launcher / App Launcher / Tools / **Notes** / To-do / Settings / About.
- Notes render as consistent card boxes in a four-column scrollable grid, narrowed uniformly to fit the canvas beside the scrollbar. Previews normalize whitespace and truncate long text with an ellipsis; clicking a card opens the exact full text in a disabled, scrollable full-view `Text` widget.
- Full view has Back, Pin, Edit and Trash canvas icons at the top right. The real multiline editor saves trimmed text, rejects whitespace-only input, and returns `None` on cancel.
- Add, edit, cancel, confirmed deletion, invalid-index guards, reload, and persistence in `notes.json` pass. Export includes `notes.json`, and import restores it into another temporary data folder.

## Covered in the current run (To-do pinning)

Functional Tk checks passed in a throwaway data folder; `py_compile app.py backup.py` is clean. Real `settings.json` and live app data were not used.

- Legacy items without `pinned` load as unpinned; pinning and unpinning persist to `todos.json` and survive `reload()`.
- Pinned Pending rows appear before unpinned rows, with stable relative order within each group. Multiple pins, invalid indexes, and Done-item pin guards behave correctly. Pinned Pending labels use `Pinned.TLabel` with foreground `#1769aa`; unpinned Pending and Done labels retain their existing styles.
- Pending rows have an initially unpacked 16×16 pin canvas. The shared hover logic packs it immediately after the natural-width label, keeps it visible while the pointer remains in the row, and unpacks it after leaving.
- A synthesized click on the mapped pin icon invokes the correct original item index. Completing a pinned item preserves its pin state when it returns to Pending.
- Existing Done deletion, confirmation, persistence, and new-item behavior still pass regression checks.
- Pointer-event gotcha: after Win32 `SetCursorPos`, allow a short delay and process updates before asserting hover state; an immediate update can miss the Enter event. A newly packed icon must be mapped with `update()` before `event_generate` can synthesize its click.

## Covered in the current run (To-do tab)

Functional Tk checks plus export/import checks passed in throwaway data folders; `py_compile app.py backup.py` is clean.

- Add button handler, Enter binding and whitespace-only guard; input clears after a successful add.
- Invoking a real checkbox moves the item from Pending to Done; unchecking moves it back. Counts and checkbox values update correctly.
- Changes persist in `todos.json`, and `reload()` restores them.
- Whole-app notebook order is Folder Launcher / App Launcher / Tools / Notes / To-do / Settings / About.
- Export includes `todos.json` and `notes.json`, and import restores their contents into another temporary data folder. Real `settings.json` and live app data are not used by the checks.

## Covered in this run (icon engine: 24-bit DIB icons)

17 checks, all passing; `py_compile app.py backup.py` clean. Trigger: a folder's
`favicon.ico` held a single 48×48 **24-bit** DIB entry (all-opaque AND mask), which
the engine rejected → the grid fell back to the generic folder icon.

- The real favicon now renders 48×48 with exact pixels (corner/center/edge compared
  against values read straight from the DIB, bottom-up row order included).
- A synthetic 24-bit ICO exercises the AND mask: a set bit flattens onto the
  background, unset bits stay opaque; MSB-first bit order within each byte; mask rows
  DWORD-aligned and sitting after all color rows.
- Regressions: `omnihub.ico` still 48×48; the venv `python.exe` embedded icon still
  renders (mixed PNG / 8-bit / 32-bit entries); garbage input → None; a `.bat` beside
  a folder `favicon.ico` resolves and loads end-to-end.
- Fixture gotchas (costly to rediscover): an ICO DIB needs the **full 40-byte**
  BITMAPINFOHEADER (the decoder reads width at offset 4 and pixels at `blob[40:]`),
  `w` pixels per color row, and DWORD-padded mask rows; `PhotoImage.get(x, y)` returns
  an `(r, g, b)` tuple, not a hex string.

## Covered in an earlier run (single-instance guard)

Headless checks plus a real two-process run, all passing; `py_compile` clean.

- First `_acquire_single_instance()` claim → True; a second claim in the same process → False, and the activation spy confirms `_activate_running_instance` was called.
- `_find_main_window()` → None with no app window; with a Tk root titled `APP_NAME` briefly deiconified, it returns a real HWND (`IsWindow` true) — the root is destroyed after the check.
- End-to-end: instance A launched normally; a duplicate exited in ~1s with code 0 (never reached `mainloop`) while A stayed alive — the duplicate's console window title (`OmniHub`, set by `omnihub.bat`) is excluded from the window search via `GetClassNameW` (ConsoleWindowClass / VirtualTerminalWindow).

## Environment

- Verified: Python 3.12.7, Tcl/Tk 8.6.13, Windows.
- Syntax check first: `python -m py_compile app.py backup.py`.

## Build a tab in isolation

```python
import sys, tkinter as tk
from tkinter import ttk
sys.path.insert(0, r"D:\Han\Apps\Utils\omnihub")
import app as appmod

root = tk.Tk()
root.withdraw()                      # never shows a window
parent = ttk.Frame(root)             # stands in for the notebook tab
tab = appmod.ToolsTab(parent)
root.update_idletasks()
root.update()                        # needed before geometry asserts
```

Notes:

- Importing `app.py` is safe: `main()` runs only under `__main__`.
- With `withdraw()`, the root's own size reads 1×1, but fixed `pack_propagate(False)`
  cells still reported their real pixel size after `update()` in this project's
  runs (96×26 with exact 2px gaps), so grid geometry asserts worked directly.
  `deiconify()` is only needed when you must measure layout-dependent, non-fixed sizes.
- Set cell values through the Python `StringVar` handles (`tab._spread_vars[i].set(...)`),
  then call `update_idletasks()` before reading derived values.

## Smoke-testing the whole app

```python
folder = os.path.join(tempfile.mkdtemp(), "data")
os.makedirs(folder)                              # set_data_folder never creates it
appmod.set_data_folder(folder)                   # repoints CONFIG_FILE / APPS_FILE only
root = tk.Tk(); root.withdraw()
main = appmod.MainApp(root, {"data_folder": folder})
```

Notes:

- Never call `main()` from a check: it resolves the data folder, may prompt, and writes the real `settings.json`. `set_data_folder()` repoints the module globals (`CONFIG_FILE`, `APPS_FILE`, `TODOS_FILE`) **in-process only** — nothing on disk outside the temp folder is touched.
- `MainApp` doesn't keep a reference to its `SettingsTab`, so reach buttons by walking `root`'s widget tree, and build a standalone `appmod.SettingsTab(...)` when you need to invoke handlers.
- Snapshot the real `settings.json` and a listing of the live data folder before and after, and assert both are unchanged — the one-line guard that proves a test run was harmless.

## Covered by the current run (App Launcher: exe embedded icons)

15 checks, all passing; `py_compile app.py backup.py` clean. Fixtures: real system PEs (the venv's `python.exe`, `cmd.exe`), a fake non-PE file, `omnihub.ico` as regression fixture, a temp data folder with a hand-written `apps.json`.

- `_exe_icon_entries` on real PEs: python.exe → 12 entries, sizes 16–256, mixed encodings (PNG + 8-bit DIB + 32-bit DIB); cmd.exe → 10 entries (its group icon sits under a **string name**, which the walker must descend into), sizes 16/32/48/256.
- Render: `load_exe_icon_image` yields 48×48 `PhotoImage`s for both. The 32-bit DIB path was **visually confirmed** (rendered to PNG through a stdlib writer: python logo, cmd console glyph) — this caught the AND-mask shear: the mask sits after all color rows and is DWORD-aligned, not interleaved; reading it as color shears the image diagonally.
- Blob-size arithmetic for the mask rule, verified per width: 16px → 1088 = 16×(64+4), 24px → 2400 = 24×(96+4), 32px → 4224 = 32×(128+4), 48px → 9600 = 48×(192+8), 64px → 16896 = 64×(256+8).
- GRPICONDIR layout verified across python.exe, cmd.exe, cleanmgr.exe, user32.dll: entries are 14 bytes (size DWORD @8, RT_ICON id WORD @12) and the group blob length equals 6 + 14×count.
- Negative cases: non-PE content → `None`; missing file → `None`.
- Regression: `omnihub.ico` still loads 48×48.
- Wiring through `_icon_for` (stubbed engines): the exe uses its embedded icon and **never consults the .ico chain** (a spy on `load_ico_image` records zero calls); a non-PE exe falls through to the folder icon; a `.bat` with an `.ico` twin still uses the twin.
- Cross-check: Windows' own `ExtractIconExW` reports an icon on python.exe, agreeing with the parser (win=1, parsed=12).

## Covered in an earlier run (backup: Export / Import)

63 checks over `backup.py` plus the Settings tab wiring, all passing and stable across repeated runs. Fixtures: a temp tree with a data folder, fake app folders (one `.ico` twin, two apps sharing one `favicon.ico`, one app with no icon) and a fake `settings.json`.

- `resolve_icon_path`: twin wins over `favicon.ico`, `favicon.ico` used when there's no twin, `None` when there's no icon at all.
- `default_export_name` embeds today's date + `.zip`, and follows a fixed date when given one; the prefix comes from the caller so nothing hard-codes the app name.
- `collect_icons`: a shared `favicon.ico` is stored once, arcnames are unique, each entry keeps the app it came from.
- Export: the archive holds `manifest.json` + both data files + `settings.json` + exactly the icons collected; the manifest records app name, `app_version`, export date, source data folder and every icon's real path; archived JSON matches the source byte-for-byte; `settings.json` is listed under `reference`.
- Round-trip: after deleting an icon and corrupting `folders.json`, import writes both data files back, restores the missing icon with the exported bytes, counts the untouched one as `identical`, leaves no `.tmp` behind, and recreates everything in a second empty data folder.
- Gone app folder: reported in `notes`, and the folder is **not** created.
- Rejections: zip without a manifest, a plain text file, a manifest naming a different app, and a `format` newer than `FORMAT_VERSION`.
- Hostile manifests: data names with path tricks are skipped and nothing lands outside the data folder; entries listed but absent from the archive are reported per item instead of fatal; non-list / non-dict / non-string sections produce notes rather than an exception.
- Settings tab (dialogs monkeypatched): both buttons exist; Export opens *Save As* with the dated, app-named default **and the data folder as `initialdir`**, and reports what it wrote; Import's *Open* dialog gets the same `initialdir`; a name not ending in `.zip` is refused with a warning and writes nothing; Import asks before replacing, the question names the target folder and the export time, then reloads the data tabs and reports the counts; cancelling the prompt asks once, reloads nothing and reports nothing; a foreign archive produces an error dialog and no reload.
- Vanished data folder: with a folder that doesn't exist, both dialogs pass `initialdir=None` — and `tk.Tk()._options({"initialdir": None})` is asserted to drop the option, which is what makes that safe.
- Heading styling: walking the tab's labels shows **Data folder** and **Backup** resolve to `weight=bold` while every other label on the tab is `normal`, and the bold font still reports the default font's family and size (`TkDefaultFont` + `configure(weight="bold")`, since `Font(font=..., weight=...)` drops the weight and `ttk` rejects a `"TkDefaultFont bold"` string).
- Regression: `_icon_for` still returns a `PhotoImage` for an icon'd app and still falls back to the folder icon.
- Whole-app smoke run (the recipe above): `MainApp` builds with **Browse… / Export data… / Import data…** present, a cancelled dialog is a clean no-op, and the real `settings.json` plus the live data folder are provably unchanged.

## Covered in this run (Folder Launcher: alphabetical sort + `_locate` fix)

Built `FolderLauncherApp` against a throwaway data folder (recipe above) with a store whose insertion order differs from alphabetical; 6 checks, all passing; `py_compile` clean.

- Display: categories and entries both alphabetical (`alpha` < `Bravo` < `Charlie`).
- `_locate` returns the entry whose **path** equals the row's `values` path, for every row (category rows → `(cat_index, None)`); store order untouched.
- `open_selected` on each entry row opens exactly that row's path (`os.startfile` stubbed, `isdir` stubbed True).
- `copy_path` puts the row's path on the clipboard.
- Gotcha: `tree.get_children("")` returns **insertion** order, which `_refresh_tree` makes alphabetical — a test indexing `cat_rows[0]` expecting store order failed; look rows up by name.

## Covered in an earlier run (Folder Launcher: Copy to clipboard)

Built `FolderLauncherApp` against a throwaway data folder (`tempfile.mkdtemp()` + `set_data_folder()` + a hand-written `folders.json`, so the app's own data is never touched); 23 checks, all passing.

- Menu contents read back from Tk: an entry row yields exactly **Open in Explorer / Copy to clipboard / Change category… / Remove entry**, a category row yields **Rename category… / Delete category** (no copy item — a category has no path). The copy item's `command` resolves to `copy_path`.
- `copy_path()` on an entry row puts the entry's `path` on the clipboard (`clipboard_get()` matches `tree.item(row, "values")[0]`) and shows `Copied to clipboard: <path>` in the status line; calling `_reset_status()` restores the counts text, and `_status_text()` still starts with `2 folder(s) in 2 category(ies)`.
- Guards: with a **category** row selected, or **no** selection, a `SENTINEL` clipboard value survives untouched.
- Failure path: with `tk.Misc.clipboard_clear` monkeypatched to raise `tk.TclError`, `copy_path()` neither raises nor leaves the clipboard half-written, and the status line reads `Copy failed: clipboard unavailable`.
- Timer hygiene: a flash schedules `_status_job`; `_refresh_tree()` cancels it and rewrites the default status text.
- Regression: all other Folder Launcher methods still exist and the store file still has 2 categories.
- Menu introspection gotcha found here: Tk's `index end` on a menu is the **last index**, not the count (4 entries → `3`) — see `docs/architecture.md`.

## Covered in an earlier run (path box click selects all)

- A `<Button-1>` binding exists on `path_entry` (read back with `entry.bind("<Button-1>")`); the KB `bytes_entry` has none.
- With focus on another widget and a path in the box, a synthesized click (`<Button-1>` + `<ButtonRelease-1>`, `-x`/`-y` inside the box) leaves `selection_present()` true, `selection_get()` equal to the whole path, and `focus_get()` on the entry. The path and the converted output are unchanged by the click.
- Clicking **near the start** and **near the end** of the box both select everything (no caret placement).
- Follow-up input replaces the whole path: `<KeyPress-X>` → `X`; `<<Paste>>` with `D:/…` on the clipboard → that path, and the output flipped back; `<KeyPress-BackSpace>` → empty, and the output went empty too.
- Clicking an **empty** box raises nothing and leaves no selection; output stays empty.
- Regression: KB `2` → `2048`; spreadsheet column sum `1.5 + 3` → `4.5`.
- Visually confirmed by window screenshot: the click paints the blue selection on the path.

### Follow-up run (caret visibility fix)

- Clicking an **empty** box now focuses the entry (`focus_get() is path_entry`) and leaves no selection, with `index("insert") == 0`; window screenshot shows the caret bar in the empty box. Before the fix, `focus_get()` was **not** the entry after an empty click — an unfocused Entry draws no caret, which is what "the cursor doesn't show" was.
- Clicking a box **with** text: focus stays on the entry, selection covers the whole path, output converts (`D:\a\b\c` → `D:/a/b/c`); the screenshot shows the selection band and **no caret** — Tk draws no caret while text is selected.
- Isolated Tk probes (`probe_focus2.py`): click alone → focus on the entry, caret at the click index, no selection; `selection_range()` without focus → focus leaves the entry; `focus_set()` then `selection_range()` → focus stays.
- The 24 checks in `check_select_all.py` all pass after the handler stopped returning `break`.

Caveat: caret **visibility** can only be judged from a screenshot, and the caret blinks (~530 ms), so a single shot may catch the off phase — the empty-box shot caught it, a later text-without-selection shot did not and was not treated as evidence either way.

Click-synthesis notes: `event_generate` on an **unmapped** widget does nothing — these checks need `deiconify()` + `update()` first (that also corrected the old `docs/architecture.md` claim that `<Button-1>` can't be synthesized; a bare `<Key>`/`<KeyPress>` **without** a keysym is still a no-op, so key presses are synthesized as `<KeyPress-X>`).

## Covered in an earlier run (Slash Reverser, + spreadsheet/KB regression)

- Conversion both ways: `D:\Games\MUGEN\Ikemen_GO-v0.99.0-16x9` → `D:/Games/MUGEN/Ikemen_GO-v0.99.0-16x9` and back; `\\server\share\dir` → `//server/share/dir`; mixed `C:\a/b\c` → `C:/a\b/c`; text with no separators and `""` are unchanged. A 68-char path converts exactly.
- Widgets: output is a `tk.Label`, input a `tk.Entry`; the reverser's copy canvas is a **different** canvas from the KB tool's (`_slash_copy_canvas is not _copy_canvas`) and has a real `<Button-1>` binding.
- Copy: `_copy_value(canvas, getter)` puts `D:/Games/MUGEN/Ikemen_GO-v0.99.0-16x9` on the clipboard; an **empty** output leaves a `SENTINEL` clipboard value untouched. The KB tool still shows `2048` for `2` and still copies through the same helper.
- Geometry (window-relative, `WIN_W = 800`): output box x=446 vs grid right x=320 (to the right of the grid), y=178 below the KB tool, right edge 740 < 800 (inside the window), width 294px ≥ the 234px the 37-char sample needs in Segoe UI 9. Setting a 68-char path leaves `winfo_width()` at 800 — it cannot grow the window.
- Spreadsheet regression: sums `12`/`2.25`/`7` → grand `21.25`; Clear all → four `0`s; Ctrl+C on the selected grand box copies `0`.

Geometry notes for this run: positions were compared **relative to the toplevel** (`winfo_rootx()` minus the toplevel's `winfo_rootx()`) — raw `winfo_rootx()` is a *screen* coordinate and comparing it against the window width gave a false failure. `root.deiconify()` + `update()` were required before any `winfo_width()` read (a `withdraw()`n root reports 1×1 for panels too). The sample-width assertion uses `tkinter.font.Font.measure`, not a hand-picked constant.

## Covered in an earlier run (fourth total box, selectable + copyable)

- The grand total is the 4th total cell: `len(_spread_sum_vars) == len(_spread_sum_labels)
  == len(_spread_sum_bg) == 4`, `_spread_sum_vars[3] is _spread_grand_var`,
  `_spread_sum_labels[3] is _spread_grand_label`, `_spread_sum_bg == ["#f5f5f5"]*3 + ["#f9fcb2"]`,
  `len(_spread_boxes) == 19`.
- Geometry: grand box `96×26`, `x=294` vs `sum box[2].x == 196` → exactly the 2px gap, same `y`;
  default background `#f9fcb2`, font `{Segoe UI} 10 bold`, and a real `<Button-1>` binding.
- Math: inputs `1.5/-2/(empty)`, `3/0.25/-`, blank row, `10/(empty)/7`, `-2.5/4/0`
  → totals `12`, `2.25`, `7`, grand `21.25` (float column totals added, formatted once).
- Selecting the grand box paints it `#b6d7f0` and moves the selection away from a
  column sum, which is restored to `#f5f5f5`; deselecting the grand box returns it to
  `#f9fcb2` (not the shared gray).
- Copy: with the grand box selected, the Ctrl+C handler (`event.char == "\x03"`) puts
  `21.25` on the clipboard; after Clear all it puts `0`. A normal keystroke (`char == "a"`)
  leaves the clipboard untouched.
- The KB → Bytes panel is untouched: `2` still shows `2048`.

Note: the Ctrl+C assertion calls `_copy_selected_sum` with a faithful fake event
object (`char = "\x03"`), because `event_generate` cannot synthesize real control-character
chars — see the keyboard gotchas in `docs/architecture.md`.

## Covered in the earlier session (same tool, different run)

Sum math including negatives and `-2.5`; uniform box/gap pixels; `entry == label`
widths; signed-number validator edge cases; selection toggle/move; the Ctrl+C
copy guard (`event.char == "\x03"`) exercised with faithful synthetic events;
Clear all. Ctrl+C key-event facts were confirmed against bpo-46052 and Tk debug
(see `docs/architecture.md`).
