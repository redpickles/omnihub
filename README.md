# Version 0.9.0.14

# OmniHub

A tabbed Python desktop app with one tab per tool.

## Tabs

### Folder Launcher
Keep track of your frequently used folders — organized by category — and open them with Windows Explorer.

- **Categories** — each folder lives under a category, so related folders stay grouped (e.g. *Work*, *Personal*, *Projects*). Categories and the folders under each are always listed in alphabetical order, and categories start expanded.
- **Add folder…** — pick a folder via a dialog, then choose its category from a dropdown (or create a new one).
- **Manage categories…** — a dedicated dialog for full category management:
  - **New…** — create an empty category
  - **Rename…** — rename the selected category
  - **Delete** — delete a category; if it has folders, choose where they go (another category, *Uncategorized*, or delete them)
- **Double-click** any folder to open it in Windows Explorer.
- **Right-click** for quick actions, depending on what you click:
  - Folder entries: Open in Explorer / **Copy to clipboard** (copies that folder's path, confirmed in the status bar) / Change category… / Remove entry
  - Categories: Rename category… / Delete category
- Your list is persisted automatically in `folders.json` (in the data folder — see Settings), so it survives restarts.
- Old flat-format `folders.json` files are migrated automatically into an *Uncategorized* category.

### App Launcher
Shortcuts to frequently used app files, laid out as a grid of icons like an Android home screen: icon on top, label below.

- **Add app…** — browse for an app file (`*.exe`, `*.bat`, `*.cmd`, `*.lnk`, `*.html`, or any file); it's added to the grid and persisted in `apps.json`. HTML files open in your default browser when launched.
- **Click** an icon to select it; **double-click** to launch it. Apps launch with their own folder as the working directory (like a double-click in Explorer), so launch scripts that use relative paths — such as ComfyUI's `run_nvidia_gpu.bat` — work correctly.
- **Drag** an icon over another to reorder the grid — the new order is saved automatically.
- **Right-click** for quick actions: Open / Rename… / Remove (asking for confirmation).
- **Icons** — `.exe` files show the icon embedded in the executable itself (read straight from the file, no extra files needed). Other app files use a `.ico` file with the same name as the app file sitting next to it (e.g. `app-name.ico` next to `app-name.bat`); otherwise a `favicon.ico` in the same folder is used as a fallback (e.g. one shared `favicon.ico` for a whole folder of apps); otherwise a generic folder icon is shown.

#### Creating icons

`.exe` apps need nothing from you — their embedded icon is used automatically. For other files, save a `.ico` file with the same base name next to the app file (e.g. `app-name.ico` beside `app-name.bat`). If an app has no same-name icon, a `favicon.ico` placed in the same folder is used instead — handy when you want one shared icon for every app in a folder.

- **Size** — 48×48 is ideal: it matches the display size exactly, so no scaling happens. Other sizes also work (the app scales to 48×48), and multi-size `.ico` files automatically use the entry closest to 48px.
- **Format** — both classic 24/32-bit DIB icons and modern PNG-compressed icons (what most tools produce today) are supported. Only decodable entries are read; anything else falls back to the generic folder icon.

**Designing in Photoshop**

1. Set *Image → Mode* to **8 Bits/Channel** (not 16-bit, not Indexed Color).
2. Keep a **transparent background** — don't flatten onto an opaque layer; that drops the alpha channel.
3. Photoshop can't save `.ico` directly: *File → Save As → PNG*, then convert it:

```
magick icon.png icon.ico
```

Or open the PNG in GIMP and use *File → Export As* with the `.ico` format.

### Tools
Small, self-contained utility tools, added one at a time.

- **KB → Bytes** — enter a number of kilobytes and get the byte count instantly. Type a value and the result updates live (value × 1024); click the copy icon to the right of the result to copy it to the clipboard.
- **Mini Simple Spreadsheet** — a small 3-column × 6-row grid of equal-size cells with a slim 2px gap between rows and columns. Type numbers into the top five rows (digits, an optional leading `-` for negatives, and at most one decimal point); the sixth row shows each column's total live, in bold, followed by a **fourth total box** (pale yellow `#f9fcb2`) that adds the three column totals together and updates live as you type. Total cells can't be edited — clicking one simply **selects** it (light blue; click again to deselect, or click another total to move the selection), and pressing **Ctrl+C** copies the selected total to the clipboard, **including the grand total**. A deselected box returns to its own color: gray for the three column sums, pale yellow for the grand total. A **Clear all** button at the top-right of the spreadsheet empties every editable cell.
- **Slash Reverser** — sits to the right of the spreadsheet. Type or paste a path (e.g. `D:\Games\MUGEN\Ikemen_GO-v0.99.0-16x9`) and the **Output** box shows the same path with every slash flipped the other way: `\` → `/` (→ `D:/Games/MUGEN/Ikemen_GO-v0.99.0-16x9`), and `/` → `\` just as easily. It works in both directions, live as you type, and only touches `/` and `\` — the drive colon, underscores and the dots in version numbers stay exactly as typed. **Clicking the path box selects the whole path**, so the next thing you type or paste replaces it instead of being inserted into the middle (an empty box just gets the caret, as usual). Click the copy icon beside the output to put the result on the clipboard.

### Notes
Keep multiline notes in a scrollable card grid.

- **Add note…** opens a centered multiline editor with a full-width text area and Save/Cancel along the bottom; saving creates a new note, while cancel leaves the list unchanged.
- Each card shows a whitespace-normalized, truncated preview. Cards have a consistent size and are arranged **four per row**, narrowing uniformly when needed to fit the available canvas width beside the scrollbar. Pinned notes appear first, with relative order preserved within pinned and unpinned groups. Click a card to expand it into a full-text view.
- Full view has **Back to notes** and smaller **pin**, **pen/edit**, and **red ×/delete** icons at the top right. Full-note text uses **Segoe UI 10 pt**, and the note editor uses the same font size. The pin icon matches To-do and toggles the note's pinned state. Pinned note cards and the full note view have a **#1769aa blue border**, matching pinned To-do text. The delete icon also matches To-do; editing reuses the same editor layout, and deleting asks for confirmation.
- Both the note editor and full-view text boxes have **5 px internal padding** between the box border and the text.
- Below the full-text box, right-aligned gray **Segoe UI 9 pt** labels show **Date added** and **Last updated** on the same line. New notes record both timestamps; editing the text updates **Last updated**. Legacy notes without timestamps use the notes file's modification time as a fallback until the next save.
- Notes are saved automatically in `notes.json` in the configured data folder and are included in backups.

### To-do
Add items with the **New item** input and **Add** button, or press **Enter**. Pending items appear in a separate panel at the top; completed items appear in **Done** at the bottom. Check an item to move it to **Done**, or uncheck a completed item to return it to **Pending**. Hover over a Pending item to reveal a small **pin icon** immediately after its text; clicking it pins or unpins that item, with pinned items shown first in blue text. Hover over a Done item to reveal a **× icon** instead; clicking it asks for confirmation before permanently deleting that item. The list scrolls as it grows and is saved automatically in `todos.json`.

### Settings
Choose where your data is stored, and back it up.

- **Data folder** — `apps.json`, `folders.json`, `todos.json` and `notes.json` live here. Pick a folder with **Browse…**; the choice is remembered in `settings.json`. If any data file doesn't exist in the folder, it's created automatically (existing files are never overwritten).
- The default data folder is the `data` subdirectory next to the app.
- If the configured data folder no longer exists at startup, you're prompted to pick an existing one; cancelling reverts to the default (`data` subdirectory next to the app). A stale folder is never recreated silently.
- **Export data…** — a *Save As* dialog, opening **in the data folder**, for one dated **.zip** archive (default name `omnihub-backup-2026-12-13.zip`) holding `folders.json`, `apps.json`, `todos.json`, `notes.json` and **every icon the App Launcher uses** — icons live next to the app files rather than in the data folder, so they're collected explicitly and their original location recorded. `settings.json` is included for reference only. A dialog afterwards tells you exactly what went in, and lists anything that couldn't be.
- **Import data…** — restores such an archive, with its *Open* dialog starting in the data folder too since that's where backups collect: a confirmation names the folder being replaced and when the backup was made, then the data files are written and each icon is put back next to its app file. Icons that are already identical are left untouched, icons whose app folder has disappeared are skipped and reported, and nothing is ever created outside a folder that already exists. Importing also refreshes the other tabs.
- Zip was chosen over 7z (no Python support without extra software) and `.gz` (a single stream, so multiple files would mean tar.gz): the standard library writes it and Windows Explorer opens it by itself.

### About
Shows the app name, current version and last updated date. Both values come from the `VERSION` and `LAST_UPDATED` constants at the top of `app.py` — the single source of truth; bump them there when releasing.

## Requirements

- Python 3.x (uses only the standard library — `tkinter`, `json`, `os`, `struct`, `zlib`, `zipfile`)
- Windows (`os.startfile` opens folders with Explorer)
- A virtual environment is provided in `venv/`; no system-wide packages are installed.

## Run

```
venv\Scripts\python.exe app.py
```

Or just double-click **omnihub.bat**. It uses the bundled `venv/` automatically; if that folder is missing it creates one (`python -m venv`), upgrades pip, installs `requirements.txt`, then launches. It only keeps the console window open if the app fails to start.

Only one instance can run at a time: launching the app again while it's already open just brings the existing window to the front (restoring it if minimized), and the second launch exits immediately.


