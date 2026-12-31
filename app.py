"""OmniHub — a tabbed desktop app with one tab per tool.

Tabs:
  * Folder Launcher — keep track of frequently used folders, organized by category.
    Double-click a folder to open it with Windows Explorer; right-click for extra
    actions (copy the folder's path to the clipboard, change category, remove entry,
    rename/delete categories).
    Categories are always listed in alphabetical order.
    The list is persisted to folders.json next to this script.
  * App Launcher — shortcuts to frequently used app files, with icons.
    Each app shows an icon: for .exe files, the icon embedded in the executable
    itself; otherwise a .ico file with the same name as the app file
    (e.g. app-name.ico next to app-name.bat) if one exists, otherwise a favicon.ico
    in the same folder if that exists, otherwise a generic folder icon. Double-click to
    launch the app.
  * Tools — small utility panels.
  * Notes — multiline notes in a card grid, with full-view pin, edit, and delete actions.
  * To-do — pending and completed items, persisted to todos.json.
  * Settings — choose the data folder where apps.json, folders.json, todos.json and notes.json are
    stored; all files are created automatically if they don't exist. Also
    exports everything (data plus app icons) to one dated .zip archive, and
    imports such an archive back.
  * About — show the app name, version (see VERSION), and last updated date.
"""

import ctypes
import json
import os
import struct
import tkinter as tk
import zlib
from datetime import datetime
from tkinter import filedialog, font as tkfont, messagebox, simpledialog, ttk

import backup

APP_NAME = "OmniHub"
VERSION = "0.9.0.14"  # single source of truth — bump here, nowhere else
LAST_UPDATED = "2026-12-31"  # date of the latest feature release (YYYY-MM-DD)
PIN_COLOR = "#1769aa"
NOTE_TEXT_FONT_SIZE = 10
NOTE_BOX_PADDING = 5
CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "folders.json")


# ---------------------------------------------------------------------------
# Single-instance guard
#
# Only one OmniHub may run at a time. The first instance claims a named
# mutex; a second launch sees it already exists, brings the running
# instance's window to the front, and exits without opening a window.

SINGLE_INSTANCE_MUTEX = r"Local\OmniHub.SingleInstance"  # per-session namespace
ERROR_ALREADY_EXISTS = 183
SW_RESTORE = 9


def _find_main_window():
    """HWND of the running instance's main window, or None if there is none.

    Enumerates top-level windows titled exactly like the app and picks a
    visible, unowned one — message boxes and dialogs are owned by the main
    window, so they don't match. Consoles are skipped too: omnihub.bat titles
    its console "OmniHub" as well, and raising that would flash the launcher
    instead of the app.
    """
    user32 = ctypes.windll.user32
    GW_OWNER = 4
    found = []

    def _callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd) or user32.GetWindow(hwnd, GW_OWNER):
            return True
        cls = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, cls, 64)
        if cls.value in ("ConsoleWindowClass", "VirtualTerminalWindow"):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length > 0:
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            if buf.value == APP_NAME:
                found.append(hwnd)
        return True

    proc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)(_callback)
    user32.EnumWindows(proc, None)
    return found[0] if found else None


def _activate_running_instance():
    """Bring the running instance's main window to the front, restoring it
    if minimized. Attaching to the foreground thread's input queue is what
    lets this process raise a window it doesn't own; it just received the
    user's click, so the foreground thread is the one that launched it.
    """
    user32 = ctypes.windll.user32
    hwnd = _find_main_window()
    if not hwnd:
        return  # nothing found — the duplicate just exits quietly
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    fg_thread = user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), None)
    target_thread = user32.GetWindowThreadProcessId(hwnd, None)
    attached = fg_thread != target_thread
    if attached:
        user32.AttachThreadInput(fg_thread, target_thread, True)
    user32.BringWindowToTop(hwnd)
    user32.SetForegroundWindow(hwnd)
    if attached:
        user32.AttachThreadInput(fg_thread, target_thread, False)


def _acquire_single_instance():
    """Claim the single-instance slot; True if this process is the only one.

    Creates the app's named mutex and keeps the handle open until the process
    exits (the OS releases it then, even after a crash, so no stale lock is
    ever left behind). If the mutex already exists, another instance owns the
    slot: its window is brought to the front and False is returned, so the
    caller exits without opening a window.
    """
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateMutexW.restype = ctypes.c_void_p  # 64-bit-safe handle
    kernel32.GetLastError.restype = ctypes.c_ulong
    handle = kernel32.CreateMutexW(None, False, SINGLE_INSTANCE_MUTEX)
    if not handle:
        return True  # can't claim the slot — run anyway rather than block
    if kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
        _activate_running_instance()
        return False
    return True


def load_store():
    """Load the category store. Returns {"categories": [{"name", "entries": [...]}]}.

    Migrates the legacy flat format ({"folders": [...]}) into a single
    "Uncategorized" category.
    """
    if not os.path.exists(CONFIG_FILE):
        return {"categories": []}
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError):
        return {"categories": []}

    if "folders" in data and "categories" not in data:
        entries = [e for e in data["folders"] if isinstance(e, dict) and e.get("path")]
        data = {
            "categories": [{"name": "Uncategorized", "entries": entries}] if entries else []
        }

    categories = data.get("categories", [])
    cleaned = []
    for cat in categories:
        if not isinstance(cat, dict) or not cat.get("name"):
            continue
        entries = [e for e in cat.get("entries", []) if isinstance(e, dict) and e.get("path")]
        cleaned.append({"name": cat["name"], "entries": entries})
    return {"categories": cleaned}


def _atomic_write(path, text):
    """Write `text` to `path` atomically (temp file + rename).

    A crash mid-write can never leave a half-written (corrupt) JSON file
    behind, because the target is only replaced once fully written.
    """
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def save_store(store):
    """Persist the category store to the config file."""
    _atomic_write(CONFIG_FILE, json.dumps(store, ensure_ascii=False, indent=2))


def sorted_categories(store):
    """Return the store's categories in alphabetical order (case-insensitive)."""
    return sorted(store["categories"], key=lambda c: c["name"].lower())


def sorted_entries(entries):
    """Return entries in alphabetical order by name (case-insensitive), path as tie-break."""
    return sorted(entries, key=lambda e: (e["name"].lower(), e["path"].lower()))


APPS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "apps.json")


def load_apps():
    """Load the app shortcuts from apps.json. Returns a list of {name, path}."""
    if not os.path.exists(APPS_FILE):
        return []
    try:
        with open(APPS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        apps = data.get("apps", [])
        return [a for a in apps if isinstance(a, dict) and a.get("path")]
    except (json.JSONDecodeError, OSError):
        return []


def save_apps(apps):
    """Persist the app shortcuts to apps.json."""
    _atomic_write(APPS_FILE, json.dumps({"apps": apps}, ensure_ascii=False, indent=2))


TODOS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "todos.json")


def load_todos():
    """Load to-do items from todos.json. Returns a list of {text, done, pinned}."""
    if not os.path.exists(TODOS_FILE):
        return []
    try:
        with open(TODOS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict) or not isinstance(data.get("todos", []), list):
            return []
        todos = []
        for item in data.get("todos", []):
            if not isinstance(item, dict):
                continue
            text = item.get("text")
            if not isinstance(text, str) or not text.strip():
                continue
            todos.append(
                {
                    "text": text,
                    "done": item.get("done") is True,
                    "pinned": item.get("pinned") is True,
                }
            )
        return todos
    except (json.JSONDecodeError, OSError):
        return []


def save_todos(todos):
    """Persist to-do items to todos.json."""
    _atomic_write(TODOS_FILE, json.dumps({"todos": todos}, ensure_ascii=False, indent=2))


NOTES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "notes.json")
NOTE_TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M:%S"


def _note_timestamp():
    """Return the current local timestamp for a note."""
    return datetime.now().strftime(NOTE_TIMESTAMP_FORMAT)


def _legacy_note_timestamp():
    """Use the notes file's modification time for notes without timestamps."""
    try:
        return datetime.fromtimestamp(os.path.getmtime(NOTES_FILE)).strftime(
            NOTE_TIMESTAMP_FORMAT
        )
    except OSError:
        return _note_timestamp()


def load_notes():
    """Load notes from notes.json, including persistent timestamps."""
    if not os.path.exists(NOTES_FILE):
        return []
    try:
        with open(NOTES_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict) or not isinstance(data.get("notes", []), list):
            return []
        legacy_timestamp = _legacy_note_timestamp()
        notes = []
        for item in data.get("notes", []):
            if not isinstance(item, dict):
                continue
            text = item.get("text")
            if not isinstance(text, str) or not text.strip():
                continue
            date_added = item.get("date_added")
            if not isinstance(date_added, str) or not date_added.strip():
                date_added = legacy_timestamp
            last_updated = item.get("last_updated")
            if not isinstance(last_updated, str) or not last_updated.strip():
                last_updated = date_added
            notes.append(
                {
                    "text": text,
                    "pinned": item.get("pinned") is True,
                    "date_added": date_added,
                    "last_updated": last_updated,
                }
            )
        return notes
    except (json.JSONDecodeError, OSError):
        return []


def save_notes(notes):
    """Persist notes to notes.json."""
    _atomic_write(NOTES_FILE, json.dumps({"notes": notes}, ensure_ascii=False, indent=2))


SETTINGS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "settings.json")


def default_data_folder():
    """The default data folder: the `data` subdirectory next to this script."""
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")


def load_settings():
    """Load app settings. Returns {"data_folder": <str>}.

    The data folder defaults to the `data` subdirectory next to this script,
    which is where the data files live out of the box.
    """
    default = default_data_folder()
    if not os.path.exists(SETTINGS_FILE):
        return {"data_folder": default}
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError):
        return {"data_folder": default}
    folder = data.get("data_folder")
    if isinstance(folder, str) and folder.strip():
        return {"data_folder": folder}
    return {"data_folder": default}


def save_settings(settings):
    """Persist app settings to settings.json."""
    _atomic_write(SETTINGS_FILE, json.dumps(settings, ensure_ascii=False, indent=2))


def same_path(a, b):
    """True if two strings name the same file-system path on this machine."""
    return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


def start_file(path, directory=None):
    """Open `path` with its default handler, like a double-click in Explorer.

    Unlike `os.startfile`, the launched program runs with `directory` as its
    working directory, so files that use relative paths (e.g. ComfyUI's
    run_nvidia_gpu.bat resolving `.\\python_embeded\\python.exe` against its own
    folder) work no matter where OmniHub itself lives.
    """
    result = ctypes.windll.shell32.ShellExecuteW(
        None, "open", str(path), None, str(directory) if directory else None, 1
    )
    if int(result) <= 32:
        raise OSError(f"Could not open '{path}' (ShellExecute error {int(result)})")


def set_data_folder(folder):
    """Point the data-file paths at `folder`, creating missing data files.

    `folder` must already exist; callers guarantee this (the startup prompt
    and the Settings tab both use a directory picker, and the default is the
    app's own directory). A missing folder is never created silently.
    """
    global CONFIG_FILE, APPS_FILE, TODOS_FILE, NOTES_FILE
    CONFIG_FILE = os.path.join(folder, "folders.json")
    APPS_FILE = os.path.join(folder, "apps.json")
    TODOS_FILE = os.path.join(folder, "todos.json")
    NOTES_FILE = os.path.join(folder, "notes.json")
    if not os.path.exists(CONFIG_FILE):
        save_store({"categories": []})
    if not os.path.exists(APPS_FILE):
        save_apps([])
    if not os.path.exists(TODOS_FILE):
        save_todos([])
    if not os.path.exists(NOTES_FILE):
        save_notes([])


# ---------------------------------------------------------------------------
# Icon loading (stdlib only)
#
# Tk's PhotoImage cannot display .ico files, so we parse the ICO container
# ourselves and build a PhotoImage from the raw DIB/PNG pixels it contains.
# The generic folder fallback is drawn pixel by pixel.

def _parse_ico(data):
    """Return (width, height, bitcount, blob) for each image in an ICO file."""
    _, _, count = struct.unpack_from("<HHH", data, 0)
    entries = []
    for i in range(count):
        w, h, _colors, _reserved, _planes, bitcount, size, offset = (
            struct.unpack_from("<BBBBHHII", data, 6 + i * 16)
        )
        entries.append((w or 256, h or 256, bitcount, data[offset:offset + size]))
    return entries


def _dib_to_photoimage(blob, size, background=(255, 255, 255)):
    """Build a PhotoImage from a 24- or 32-bit DIB (BITMAPINFOHEADER + pixels).

    Icon DIBs store rows bottom-up; this also scales to the requested size
    with nearest-neighbor sampling. PhotoImage has no alpha channel, so
    transparent pixels are flattened onto `background`. 32-bit DIBs carry
    per-pixel alpha; 24-bit DIBs take transparency from the AND mask.
    """
    if len(blob) < 40:
        return None
    w, _h_total, _planes, bitcount, compression = struct.unpack_from("<iiHHI", blob, 4)
    if w <= 0 or compression != 0:
        return None
    if bitcount == 32:
        strides = (w * 4,)              # BGRA rows, DWORD-aligned by definition
    elif bitcount == 24:
        strides = dict.fromkeys(((w * 3 + 3) // 4 * 4, w * 3))  # rows may or may not be padded
    else:
        return None
    data = blob[40:]
    # Below the color rows sits the AND mask: one row per color row, padded
    # to a DWORD boundary. Try the padded mask first, then the raw one, then
    # no mask at all; whichever divides the pixel data exactly gives the true
    # row count. The color rows themselves are `stride` bytes wide.
    mask4 = (w + 31) // 32 * 4
    mask_raw = (w + 7) // 8
    h = stride = mask_row = None
    for s in strides:
        for mask in dict.fromkeys((mask4, mask_raw, 0)):
            row = s + mask
            if row and len(data) % row == 0:
                h, stride, mask_row = len(data) // row, s, mask
                break
        if h is not None:
            break
    if h is None:
        return None
    mask_base = h * stride              # the AND mask sits after all color rows
    img = tk.PhotoImage(width=size, height=size)
    hex_cache = {}  # (r, g, b) -> "#rrggbb"; icons reuse few colors
    step = 4 if bitcount == 32 else 3
    for y in range(size):
        src_y = h - 1 - int(y * h / size)  # DIB rows are bottom-up
        for x in range(size):
            src_x = int(x * w / size)
            o = src_y * stride + src_x * step
            b, g, r = data[o], data[o + 1], data[o + 2]
            if bitcount == 32:
                a = data[o + 3]
            elif mask_row:  # AND mask bit set = transparent
                mo = mask_base + src_y * mask_row + src_x // 8
                a = 0 if data[mo] >> (7 - src_x % 8) & 1 else 255
            else:
                a = 255
            if a < 255:  # flatten transparency onto the background color
                br, bg_c, bb = background
                r = (r * a + br * (255 - a)) // 255
                g = (g * a + bg_c * (255 - a)) // 255
                b = (b * a + bb * (255 - a)) // 255
            color = hex_cache.get((r, g, b))
            if color is None:
                color = f"#{r:02x}{g:02x}{b:02x}"
                hex_cache[(r, g, b)] = color
            img.put(color, (x, y))
    return img


PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _paeth(a, b, c):
    """PNG Paeth predictor (used to unfilter scanlines)."""
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def _decode_png(data):
    """Decode a PNG into (width, height, pixels).

    pixels is a list of rows of (r, g, b, a) tuples. Only the color types
    ICOs actually use are supported: 8/16-bit grayscale, RGB, gray+alpha,
    and RGBA. Returns None on anything it cannot handle.
    """
    if data[:8] != PNG_SIGNATURE:
        return None
    width = height = bitdepth = colortype = None
    idat = b""
    pos = 8
    while pos + 8 <= len(data):
        length, ctype = struct.unpack_from(">I4s", data, pos)
        if ctype == b"IHDR":
            (width, height, bitdepth, colortype, _compression, _filter, interlace) = (
                struct.unpack_from(">IIBBBBB", data, pos + 8)
            )
        elif ctype == b"IDAT":
            idat += data[pos + 8:pos + 8 + length]
        elif ctype == b"IEND":
            break
        pos += 12 + length
    if width is None or height is None:
        return None
    if interlace != 0:  # Adam7 interlaced scanlines are not supported
        return None
    if bitdepth not in (8, 16) or colortype not in (0, 2, 4, 6):
        return None
    try:
        raw = zlib.decompress(idat)
    except zlib.error:
        return None
    channels = {0: 1, 2: 3, 4: 2, 6: 4}[colortype]
    bpp = (bitdepth // 8) * channels
    stride = (width * bitdepth * channels + 7) // 8
    if len(raw) < height * (stride + 1):
        return None
    prev = b"\x00" * stride
    rows = []
    for y in range(height):
        line = raw[y * (stride + 1):(y + 1) * (stride + 1)]
        ftype, cur = line[0], bytearray(line[1:])
        if ftype == 1:  # Sub
            for x in range(bpp, stride):
                cur[x] = (cur[x] + cur[x - bpp]) & 0xFF
        elif ftype == 2:  # Up
            for x in range(stride):
                cur[x] = (cur[x] + prev[x]) & 0xFF
        elif ftype == 3:  # Average
            for x in range(stride):
                left = cur[x - bpp] if x >= bpp else 0
                cur[x] = (cur[x] + (left + prev[x]) // 2) & 0xFF
        elif ftype == 4:  # Paeth
            for x in range(stride):
                left = cur[x - bpp] if x >= bpp else 0
                upleft = prev[x - bpp] if x >= bpp else 0
                cur[x] = (cur[x] + _paeth(left, prev[x], upleft)) & 0xFF
        elif ftype != 0:  # None
            return None
        rows.append(bytes(cur))
        prev = bytes(cur)
    pixels = []
    for row in rows:
        px = []
        for x in range(width):
            if bitdepth == 8:
                s = [row[x * channels + i] for i in range(channels)]
            else:  # 16-bit samples are big-endian; the high byte is enough
                s = [row[x * 2 * channels + 2 * i] for i in range(channels)]
            if colortype == 0:    # grayscale
                r = g = b, a = s[0], 255
            elif colortype == 2:  # RGB
                r, g, b, a = s[0], s[1], s[2], 255
            elif colortype == 4:  # grayscale + alpha
                r = g = b, a = s[0], s[1]
            else:                  # RGBA
                r, g, b, a = s
            px.append((r, g, b, a))
        pixels.append(px)
    return width, height, pixels


def _png_to_photoimage(blob, size, background=(255, 255, 255)):
    """Build a PhotoImage from a PNG-encoded ICO entry.

    PhotoImage has no alpha channel, so transparent pixels are flattened
    onto `background`.
    """
    decoded = _decode_png(blob)
    if decoded is None:
        return None
    w, h, pixels = decoded
    br, bg_c, bb = background
    img = tk.PhotoImage(width=size, height=size)
    hex_cache = {}  # (r, g, b) -> "#rrggbb"; icons reuse few colors
    for y in range(size):
        src_y = int(y * h / size)  # nearest-neighbor scaling
        for x in range(size):
            src_x = int(x * w / size)
            r, g, b, a = pixels[src_y][src_x]
            if a < 255:  # flatten transparency onto the background color
                r = (r * a + br * (255 - a)) // 255
                g = (g * a + bg_c * (255 - a)) // 255
                b = (b * a + bb * (255 - a)) // 255
            color = hex_cache.get((r, g, b))
            if color is None:
                color = f"#{r:02x}{g:02x}{b:02x}"
                hex_cache[(r, g, b)] = color
            img.put(color, (x, y))
    return img


def _entries_to_image(entries, size, background=(255, 255, 255)):
    """Render the best decodable entry of an ICO entry list into a PhotoImage.

    Modern ICOs often store PNG-compressed entries (bitcount 0); classic DIB
    entries must be 24- or 32-bit for us to handle. Returns None if nothing is
    decodable.
    """

    def decodable(e):
        _w, _h, bitcount, blob = e
        return blob[:8] == PNG_SIGNATURE if bitcount == 0 else bitcount in (24, 32)

    candidates = [e for e in entries if decodable(e)]
    if not candidates:
        return None
    candidates.sort(key=lambda e: abs(e[0] - size))
    _w, _h, _bitcount, blob = candidates[0]
    if blob[:8] == PNG_SIGNATURE:
        return _png_to_photoimage(blob, size, background)
    return _dib_to_photoimage(blob, size, background)


def load_ico_image(ico_path, size, background=(255, 255, 255)):
    """Load a .ico file into a tk.PhotoImage. Returns None on failure.

    `background` is the (r, g, b) color transparent pixels are flattened
    onto, since PhotoImage cannot store alpha.
    """
    try:
        with open(ico_path, "rb") as f:
            data = f.read()
        entries = _parse_ico(data)
        if not entries:
            return None
        return _entries_to_image(entries, size, background)
    except Exception:
        return None


# --- icons embedded in Windows PE executables (.exe/.dll) -------------------
#
# An executable keeps its icons in the .rsrc resource directory: a group icon
# (RT_GROUP_ICON, type 14) describes the sizes, and each size's pixels live in
# a separate resource (RT_ICON, type 3) as a PNG blob or a 24/32-bit DIB. We walk
# that tree by hand (stdlib only) and reassemble the pieces into an in-memory
# ICO container, so the existing ICO decoders can render the result.

_RT_ICON = 3
_RT_GROUP_ICON = 14
_UOFFSET_DIR = 0x80000000  # high bit set in an offset field → child directory


def _res_dir_entries(f, dir_off):
    """Return [(name_or_id, offset)] for the resource directory at dir_off.

    The 16-byte header holds the two counts as WORDs at offsets 12 and 14;
    the 8-byte entries follow immediately.
    """
    f.seek(dir_off)
    header = f.read(16)
    if len(header) < 16:
        return []
    named, ident = struct.unpack_from("<HH", header, 12)
    out = []
    for _ in range(named + ident):
        buf = f.read(8)
        if len(buf) < 8:
            break
        out.append(struct.unpack_from("<II", buf))
    return out


def _exe_icon_entries(path):
    """ICO-style entries [(w, h, bitcount, blob)] embedded in a PE executable.

    Returns None if the file is not a PE, carries no icon resources, or
    anything fails to parse. The first group icon that resolves wins.
    """
    try:
        with open(path, "rb") as f:
            dos = f.read(64)
            if len(dos) < 64 or dos[:2] != b"MZ":
                return None
            e_lfanew = struct.unpack_from("<I", dos, 0x3C)[0]
            f.seek(e_lfanew)
            if f.read(4) != b"PE\x00\x00":
                return None
            head = f.read(20)
            if len(head) < 20:
                return None
            nsections = struct.unpack_from("<H", head, 2)[0]
            size_opt = struct.unpack_from("<H", head, 16)[0]
            opt = e_lfanew + 24  # signature (4) + COFF header (20)
            f.seek(opt)
            magic = struct.unpack_from("<H", f.read(2))[0]
            if magic == 0x20B:      # PE32+
                dirs = opt + 112
            elif magic == 0x10B:    # PE32
                dirs = opt + 96
            else:
                return None
            f.seek(dirs + 16)       # third data directory = resources
            res_rva, res_size = struct.unpack_from("<II", f.read(8))
            if not res_rva or not res_size:
                return None

            f.seek(opt + size_opt)  # section table, for RVA → file offset
            sections = []
            for _ in range(nsections):
                sec = f.read(40)
                if len(sec) < 40:
                    break
                vsize, vaddr, rawsize, rawptr = struct.unpack_from("<IIII", sec, 8)
                sections.append((vaddr, max(vsize, rawsize), rawptr))

            def to_off(rva):
                for vaddr, vsize, rawptr in sections:
                    if vaddr <= rva < vaddr + vsize:
                        return rawptr + rva - vaddr
                return None

            def read_at(rva, size):
                off = to_off(rva)
                if off is None or size <= 0:
                    return None
                f.seek(off)
                return f.read(size)

            base = to_off(res_rva)
            if base is None:
                return None

            def type_dir(type_id):
                """Offset of a resource type's directory, or None."""
                for nid, off in _res_dir_entries(f, base):
                    if nid == type_id and off & _UOFFSET_DIR:
                        return base + (off & 0x7FFFFFFF)
                return None

            # Every RT_ICON blob, keyed by its resource id.
            icon_blobs = {}
            icons = type_dir(_RT_ICON)
            if icons is not None:
                for icon_id, off in _res_dir_entries(f, icons):
                    if icon_id & _UOFFSET_DIR or not off & _UOFFSET_DIR:
                        continue  # named entry, or no language subdirectory
                    for _lid, loff in _res_dir_entries(f, base + (off & 0x7FFFFFFF)):
                        if loff & _UOFFSET_DIR:
                            continue
                        f.seek(base + loff)  # IMAGE_RESOURCE_DATA_ENTRY
                        entry = f.read(8)
                        if len(entry) < 8:
                            continue
                        blob = read_at(*struct.unpack_from("<II", entry))
                        if blob:
                            icon_blobs.setdefault(icon_id, blob)
                            break

            # The first group icon whose entries resolve to icon resources.
            # Group icons may live under a numeric id or a string name
            # (cmd.exe uses a name); either way the offset points at a child
            # directory of language entries.
            groups = type_dir(_RT_GROUP_ICON)
            if groups is None:
                return None
            for gid, goff in _res_dir_entries(f, groups):
                if not goff & _UOFFSET_DIR:
                    continue
                grp = None
                for _lid, loff in _res_dir_entries(f, base + (goff & 0x7FFFFFFF)):
                    if loff & _UOFFSET_DIR:
                        continue
                    f.seek(base + loff)
                    entry = f.read(8)
                    if len(entry) < 8:
                        continue
                    grp = read_at(*struct.unpack_from("<II", entry))
                    if grp and len(grp) >= 6:
                        break
                if not grp:
                    continue
                _res0, _res1, count = struct.unpack_from("<HHH", grp, 0)
                if count == 0:
                    continue
                # Reassemble an in-memory ICO: header + directory + blobs.
                # Group entries are 14 bytes: width, height, color count,
                # reserved, planes, bit count, the icon image's size (DWORD),
                # and the RT_ICON resource id.
                parts = []
                data = b""
                offset = 6 + count * 16
                for i in range(count):
                    if len(grp) < 6 + (i + 1) * 14:
                        break
                    w, h, _c, _r, _planes, bits, _size, icon_id = struct.unpack_from(
                        "<BBBBHHIH", grp, 6 + i * 14
                    )
                    blob = icon_blobs.get(icon_id)
                    if blob is None:
                        continue
                    if blob[:8] == PNG_SIGNATURE:
                        bits = 0  # marks the entry PNG-compressed for the decoders
                        if len(blob) >= 24:
                            w, h = struct.unpack_from(">II", blob, 16)  # real size
                    # ICO stores 256 as 0; _parse_ico maps it back.
                    parts.append(struct.pack(
                        "<BBBBHHII",
                        w if w < 256 else 0, h if h < 256 else 0,
                        0, 0, 1, bits, len(blob), offset,
                    ))
                    data += blob
                    offset += len(blob)
                if not parts:
                    continue
                ico = struct.pack("<HHH", 0, 1, len(parts)) + b"".join(parts) + data
                return _parse_ico(ico)
            return None
    except Exception:
        return None


def load_exe_icon_image(exe_path, size, background=(255, 255, 255)):
    """The icon embedded in a Windows PE executable, or None if it has none
    (or is unreadable). Renders with the same rules as `load_ico_image`."""
    entries = _exe_icon_entries(exe_path)
    if not entries:
        return None
    return _entries_to_image(entries, size, background)


def resolve_icon_path(app_path):
    """The .ico file shown for `app_path`, or None if it has none.

    Prefers an .ico twin named after the app file, falling back to a shared
    favicon.ico in the same folder. Used both by the grid renderer (`_icon_for`)
    and by backups, so the two can never disagree about which file is "the icon".
    """
    base = os.path.splitext(os.path.basename(app_path))[0]
    folder = os.path.dirname(app_path)
    for candidate in (os.path.join(folder, base + ".ico"), os.path.join(folder, "favicon.ico")):
        if os.path.isfile(candidate):
            return candidate
    return None


def folder_icon(size=32):
    """A generic folder icon drawn pixel by pixel."""
    img = tk.PhotoImage(width=size, height=size)
    outline, fill, top = "#c08a2d", "#f7c856", "#ffdd85"
    tab = (int(size * 0.1), int(size * 0.13), int(size * 0.5), int(size * 0.32))
    body = (int(size * 0.06), int(size * 0.3), int(size * 0.94), int(size * 0.87))
    for y in range(size):
        for x in range(size):
            color = ""
            if tab[0] <= x < tab[2] and tab[1] <= y < tab[3]:
                color = outline if (x == tab[0] or y == tab[1]) else top
            elif body[0] <= x < body[2] and body[1] <= y < body[3]:
                edge = x == body[0] or x == body[2] - 1 or y == body[3] - 1
                color = outline if edge else fill
            img.put(color, (x, y))
    return img


def _safe_grab(widget):
    """grab_set() that tolerates an unmapped window.

    Tk raises TclError if the grab is requested before the Toplevel has been
    mapped; ignoring that keeps the dialog usable instead of crashing.
    """
    try:
        widget.grab_set()
    except tk.TclError:
        pass


# Windows frame offset between the position `wm geometry` requests and
# where the window actually lands (border + title bar). Measured on this
# display setup; centering subtracts it so the dialog lands exactly
# centered. Re-measure if display scaling ever changes.
_DIALOG_FRAME_DX, _DIALOG_FRAME_DY = 8, 31


def _center_dialog_in_window(dialog, parent, width, height):
    """Center a dialog within the main app's window."""
    top = parent.winfo_toplevel()
    top.update_idletasks()
    rect = (ctypes.c_long * 4)()  # left, top, right, bottom
    ctypes.windll.user32.GetWindowRect(top.winfo_id(), rect)
    x = rect[0] + max(0, (rect[2] - rect[0] - width) // 2) - _DIALOG_FRAME_DX
    y = rect[1] + max(0, (rect[3] - rect[1] - height) // 2) - _DIALOG_FRAME_DY
    dialog.geometry(f"{width}x{height}+{x}+{y}")


class _DestinationDialog(tk.Toplevel):
    """Ask where the entries of a deleted category should go."""

    DELETE = "__delete__"

    def __init__(self, parent, options, count):
        super().__init__(parent)
        self.title("Move folders to…")
        self.geometry("340x280")
        self.transient(parent)
        self.result = None

        ttk.Label(
            self,
            text=f"The category you're deleting has {count} folder(s).\nWhere should they go?",
            padding=(12, 8, 12, 0),
        ).pack(fill="x", anchor="w")

        frame = ttk.Frame(self, padding=(12, 4))
        frame.pack(fill="both", expand=True)
        self.listbox = tk.Listbox(frame, exportselection=False)
        for opt in options:
            self.listbox.insert("end", opt)
        self.listbox.insert("end", "(Delete these folders)")
        self.listbox.pack(fill="both", expand=True)

        buttons = ttk.Frame(self, padding=(12, 8))
        buttons.pack(fill="x")
        ttk.Button(buttons, text="OK", command=self._ok).pack(side="right", padx=(6, 0))
        ttk.Button(buttons, text="Cancel", command=self.destroy).pack(side="right")

        self.listbox.selection_set(0)
        _safe_grab(self)
        self.focus_set()

    def _ok(self):
        sel = self.listbox.curselection()
        if not sel:
            return
        idx = sel[0]
        if idx == self.listbox.size() - 1:
            self.result = self.DELETE
        else:
            self.result = self.listbox.get(idx)
        self.destroy()

    def wait_for_result(self):
        self.wait_window()
        return self.result


def delete_category_with_migration(parent, store, cat):
    """Ask where a category's entries go, then remove the category.

    Returns True if the deletion went ahead, False if the user cancelled.
    The store is mutated in place; the caller persists and refreshes.
    """
    if cat["entries"]:
        remaining = [c["name"] for c in store["categories"] if c is not cat]
        options = list(remaining)
        if not any(n.lower() == "uncategorized" for n in options):
            options.append("Uncategorized")
        result = _DestinationDialog(parent, options, len(cat["entries"])).wait_for_result()
        if result is None:  # cancelled
            return False
    else:
        if not messagebox.askyesno(APP_NAME, f"Delete category '{cat['name']}'?"):
            return False
        result = _DestinationDialog.DELETE

    store["categories"].remove(cat)
    if result != _DestinationDialog.DELETE:
        target = next(
            (c for c in store["categories"] if c["name"].lower() == result.lower()),
            None,
        )
        if target is None:  # "Uncategorized" was offered but doesn't exist yet
            target = {"name": "Uncategorized", "entries": []}
            store["categories"].append(target)
        for entry in cat["entries"]:
            if not any(e["path"].lower() == entry["path"].lower() for e in target["entries"]):
                target["entries"].append(entry)
    return True


class _CategoryPickerDialog(tk.Toplevel):
    """Let the user pick an existing category, or create a new one."""

    NEW = "(New category…)"

    def __init__(self, parent, categories, default=None):
        super().__init__(parent)
        self.title("Choose a category")
        width, height = 360, 190
        self.geometry(f"{width}x{height}")
        self.transient(parent)
        _center_dialog_in_window(self, parent, width, height)
        self.result = None

        ttk.Label(
            self,
            text="Which category should this folder go in?",
            padding=(12, 8, 12, 4),
        ).pack(fill="x", anchor="w")

        frame = ttk.Frame(self, padding=(12, 0))
        frame.pack(fill="both", expand=True)

        values = [self.NEW] + sorted(categories, key=str.lower)
        self.combo = ttk.Combobox(frame, values=values, state="readonly")
        self.combo.pack(fill="x", pady=(0, 4))
        if default in values:
            self.combo.current(values.index(default))
        else:
            self.combo.current(0)

        self.new_entry = ttk.Entry(frame)
        self.new_entry.pack(fill="x")
        self.new_entry.configure(state="disabled")
        self.combo.bind("<<ComboboxSelected>>", self._on_combo_select)

        buttons = ttk.Frame(self, padding=(12, 8))
        buttons.pack(fill="x")
        ttk.Button(buttons, text="OK", command=self._ok).pack(side="right", padx=(6, 0))
        ttk.Button(buttons, text="Cancel", command=self.destroy).pack(side="right")

        self._on_combo_select()  # sync entry state with the initial selection
        _safe_grab(self)
        if self.combo.get() == self.NEW:
            self.new_entry.focus_set()
        else:
            self.focus_set()

    def _on_combo_select(self, event=None):
        if self.combo.get() == self.NEW:
            self.new_entry.configure(state="normal")
            self.new_entry.focus_set()
        else:
            self.new_entry.configure(state="disabled")
            self.new_entry.delete(0, "end")

    def _ok(self):
        choice = self.combo.get()
        if choice == self.NEW:
            name = self.new_entry.get().strip()
            if not name:
                messagebox.showwarning(APP_NAME, "Category name cannot be empty.")
                return
            self.result = name
        else:
            self.result = choice
        self.destroy()

    def wait_for_result(self):
        self.wait_window()
        return self.result


class CategoryManagerDialog(tk.Toplevel):
    """Manage categories: add, rename, and delete (listed alphabetically)."""

    def __init__(self, parent, store, on_change):
        super().__init__(parent)
        self.store = store
        self.on_change = on_change
        self.title("Manage Categories")
        self.geometry("380x420")
        self.transient(parent)

        toolbar = ttk.Frame(self, padding=(8, 8))
        toolbar.pack(fill="x")
        for text, cmd in (
            ("New…", self.add_category),
            ("Rename…", self.rename_category),
            ("Delete", self.delete_category),
        ):
            ttk.Button(toolbar, text=text, command=cmd).pack(side="left", padx=(0, 6))

        frame = ttk.Frame(self, padding=(8, 4))
        frame.pack(fill="both", expand=True)
        self.listbox = tk.Listbox(frame, exportselection=False)
        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=self.listbox.yview)
        self.listbox.configure(yscrollcommand=scrollbar.set)
        self.listbox.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        bottom = ttk.Frame(self, padding=(8, 8))
        bottom.pack(fill="x")
        ttk.Button(bottom, text="Close", command=self.destroy).pack(side="right")

        self._refresh()

    # ------------------------------------------------------------- helpers

    def _refresh(self):
        self._display = sorted_categories(self.store)
        self.listbox.delete(0, "end")
        for cat in self._display:
            count = len(cat["entries"])
            self.listbox.insert("end", f"{cat['name']}  ({count})")

    def _selected_index(self):
        sel = self.listbox.curselection()
        return sel[0] if sel else None

    def _after_change(self):
        save_store(self.store)
        self._refresh()
        self.on_change()

    # ------------------------------------------------------------- actions

    def add_category(self):
        name = simpledialog.askstring("New category", "Category name:", parent=self)
        if name is None:
            return
        name = name.strip()
        if not name:
            messagebox.showwarning(APP_NAME, "Category name cannot be empty.")
            return
        if any(c["name"].lower() == name.lower() for c in self.store["categories"]):
            messagebox.showinfo(APP_NAME, f"A category named '{name}' already exists.")
            return
        self.store["categories"].append({"name": name, "entries": []})
        self._after_change()

    def rename_category(self):
        idx = self._selected_index()
        if idx is None:
            return
        cat = self._display[idx]
        old = cat["name"]
        name = simpledialog.askstring(
            "Rename category", "Category name:", initialvalue=old, parent=self
        )
        if name is None:
            return
        name = name.strip()
        if not name:
            messagebox.showwarning(APP_NAME, "Category name cannot be empty.")
            return
        if any(c["name"].lower() == name.lower() for c in self.store["categories"] if c is not cat):
            messagebox.showinfo(APP_NAME, f"A category named '{name}' already exists.")
            return
        cat["name"] = name
        self._after_change()

    def delete_category(self):
        idx = self._selected_index()
        if idx is None:
            return
        cat = self._display[idx]
        if not delete_category_with_migration(self, self.store, cat):
            return
        self._after_change()

class FolderLauncherApp:
    """The Folder Launcher tab: frequently used folders, organized by category."""

    def __init__(self, parent):
        self.parent = parent
        self.store = load_store()
        self._status_job = None  # pending after() that restores the status line
        self._build_ui()
        self._refresh_tree()

    # ------------------------------------------------------------------ UI

    def _build_ui(self):
        toolbar = ttk.Frame(self.parent, padding=(8, 8))
        toolbar.pack(fill="x")
        ttk.Button(toolbar, text="Add folder…", command=self.add_folder).pack(side="left")
        self.remove_btn = ttk.Button(
            toolbar, text="Remove selected", command=self.remove_selected, state="disabled"
        )
        self.remove_btn.pack(side="left", padx=(8, 0))
        ttk.Button(toolbar, text="Manage categories…", command=self.manage_categories).pack(
            side="left", padx=(8, 0)
        )

        list_frame = ttk.Frame(self.parent, padding=(8, 4))
        list_frame.pack(fill="both", expand=True)

        columns = ("path",)
        self.tree = ttk.Treeview(list_frame, columns=columns, show="tree", selectmode="browse")
        self.tree.heading("#1", text="Name")
        self.tree.heading("path", text="Path")
        self.tree.column("#1", width=180, anchor="w")
        self.tree.column("path", width=420, anchor="w")
        self.tree.tag_configure("category", font=("Segoe UI", 9, "bold"))

        scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        self.tree.bind("<Double-Button-1>", self.open_selected)
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        # Right-click context menu (populated per item type in _show_menu)
        self.menu = tk.Menu(self.parent, tearoff=0)
        self.tree.bind("<Button-3>", self._show_menu)

        self.status = ttk.Label(self.parent, padding=(8, 4))
        self.status.pack(fill="x")

    def _refresh_tree(self):
        self.tree.delete(*self.tree.get_children())
        for cat in sorted_categories(self.store):
            # open=True: categories start expanded (Treeview inserts them closed).
            cat_id = self.tree.insert(
                "", "end", text=cat["name"], values=(), tags=("category",), open=True
            )
            for entry in sorted_entries(cat["entries"]):
                self.tree.insert(
                    cat_id, "end", text=entry["name"], values=(entry["path"],), tags=("entry",)
                )
        if self._status_job is not None:
            self.parent.after_cancel(self._status_job)
            self._status_job = None
        self.status.configure(text=self._status_text())

    def _status_text(self):
        """The default status-line text: entry/category counts plus a hint."""
        total = sum(len(c["entries"]) for c in self.store["categories"])
        return (
            f"{total} folder(s) in {len(self.store['categories'])} category(ies) · "
            "double-click a folder to open it"
        )

    def _flash_status(self, text):
        """Show `text` in the status line briefly, then restore the default text.

        Used by actions with no other visual feedback (e.g. copying a path), so a
        copy confirms itself without needing a dialog.
        """
        if self._status_job is not None:
            self.parent.after_cancel(self._status_job)
        self.status.configure(text=text)
        self._status_job = self.parent.after(2500, self._reset_status)

    def _reset_status(self):
        self._status_job = None
        self.status.configure(text=self._status_text())

    def reload(self):
        """Re-read the store from disk (used when the data folder changes)."""
        top = self.parent.winfo_toplevel()
        for child in top.winfo_children():
            if isinstance(child, CategoryManagerDialog) and child.winfo_exists():
                child.destroy()  # it holds a reference to the old store
        self.store = load_store()
        self._refresh_tree()

    def _on_select(self, event=None):
        has_selection = bool(self.tree.selection())
        self.remove_btn.configure(state="normal" if has_selection else "disabled")

    # ------------------------------------------------------------- helpers

    def _selected_item(self):
        sel = self.tree.selection()
        return sel[0] if sel else None

    def _locate(self, item_id):
        """Return (category_index, entry_index) for an item, or (cat_index, None) for a category.

        The entry is found by matching the row's path (display order is alphabetical,
        the stored order is not), so rows and store entries stay in sync.
        Note: Treeview.parent() returns '' (not None) for top-level items.
        """
        parent = self.tree.parent(item_id)
        cat_name = self.tree.item(parent if parent else item_id, "text")
        cat_index = next(
            i for i, c in enumerate(self.store["categories"]) if c["name"] == cat_name
        )
        if not parent:  # a category row
            return cat_index, None
        path = self.tree.item(item_id, "values")[0]
        entries = self.store["categories"][cat_index]["entries"]
        entry_index = next(
            i for i, e in enumerate(entries) if e["path"].lower() == path.lower()
        )
        return cat_index, entry_index

    # ------------------------------------------------------------- actions

    def add_folder(self):
        path = filedialog.askdirectory(title="Choose a folder to add")
        if not path:
            return
        path = os.path.normpath(path)
        for cat in self.store["categories"]:
            for entry in cat["entries"]:
                if entry["path"].lower() == path.lower():
                    messagebox.showinfo(APP_NAME, "That folder is already in your list.")
                    return

        categories = [c["name"] for c in self.store["categories"]]
        default = categories[0] if categories else None
        category = _CategoryPickerDialog(self.parent, categories, default=default).wait_for_result()
        if category is None:  # cancelled
            return

        cat = next(
            (c for c in self.store["categories"] if c["name"].lower() == category.lower()),
            None,
        )
        if cat is None:
            cat = {"name": category, "entries": []}
            self.store["categories"].append(cat)

        name = os.path.basename(path.rstrip("\\/")) or path
        cat["entries"].append({"name": name, "path": path})
        save_store(self.store)
        self._refresh_tree()

    def remove_selected(self, event=None):
        item_id = self._selected_item()
        if item_id is None:
            return
        cat_index, entry_index = self._locate(item_id)
        if entry_index is None:
            messagebox.showinfo(
                APP_NAME, "Select a folder (not a category) to remove it."
            )
            return
        del self.store["categories"][cat_index]["entries"][entry_index]
        save_store(self.store)
        self._refresh_tree()

    def change_category(self, event=None):
        item_id = self._selected_item()
        if item_id is None:
            return
        cat_index, entry_index = self._locate(item_id)
        if entry_index is None:
            messagebox.showinfo(
                APP_NAME, "Select a folder (not a category) to change its category."
            )
            return
        current = self.store["categories"][cat_index]
        others = [c["name"] for c in self.store["categories"] if c is not current]
        result = _CategoryPickerDialog(self.parent, others).wait_for_result()
        if result is None:  # cancelled
            return
        target = next(
            (c for c in self.store["categories"] if c["name"].lower() == result.lower()),
            None,
        )
        if target is None:
            target = {"name": result, "entries": []}
            self.store["categories"].append(target)
        entry = current["entries"].pop(entry_index)
        target["entries"].append(entry)
        save_store(self.store)
        self._refresh_tree()

    def edit_folder_name(self, event=None):
        item_id = self._selected_item()
        if item_id is None:
            return
        cat_index, entry_index = self._locate(item_id)
        if entry_index is None:
            messagebox.showinfo(APP_NAME, "Select a folder (not a category) to edit its name.")
            return
        entry = self.store["categories"][cat_index]["entries"][entry_index]
        old_name = entry["name"]
        new_name = simpledialog.askstring(
            APP_NAME, "Edit folder name:", initialvalue=old_name, parent=self.parent
        )
        if new_name is None:  # cancelled
            return
        new_name = new_name.strip()
        if not new_name:
            messagebox.showwarning(APP_NAME, "Folder name cannot be empty.")
            return
        if new_name == old_name:
            return
        entry["name"] = new_name
        save_store(self.store)
        self._refresh_tree()

    def open_selected(self, event=None):
        item_id = self._selected_item()
        if item_id is None:
            return
        cat_index, entry_index = self._locate(item_id)
        if entry_index is None:
            return  # a category row was double-clicked; nothing to open
        path = self.store["categories"][cat_index]["entries"][entry_index]["path"]
        if not os.path.isdir(path):
            messagebox.showwarning(APP_NAME, f"Folder no longer exists:\n{path}")
            return
        # Opens with the default handler — Windows Explorer on Windows.
        os.startfile(path)

    def copy_path(self, event=None):
        """Copy the selected folder's path to the clipboard."""
        item_id = self._selected_item()
        if item_id is None:
            return
        cat_index, entry_index = self._locate(item_id)
        if entry_index is None:
            return  # categories have no path of their own
        path = self.store["categories"][cat_index]["entries"][entry_index]["path"]
        top = self.parent.winfo_toplevel()
        try:
            top.clipboard_clear()
            top.clipboard_append(path)
        except tk.TclError:
            self._flash_status("Copy failed: clipboard unavailable")
            return
        self._flash_status(f"Copied to clipboard: {path}")

    def rename_category(self, event=None):
        item_id = self._selected_item()
        if item_id is None:
            return
        cat_index, entry_index = self._locate(item_id)
        if entry_index is not None:
            messagebox.showinfo(APP_NAME, "Select a category to rename it.")
            return
        old_name = self.store["categories"][cat_index]["name"]
        new_name = simpledialog.askstring(
            APP_NAME, "Rename category:", initialvalue=old_name, parent=self.parent
        )
        if new_name is None:  # cancelled
            return
        new_name = new_name.strip()
        if not new_name:
            messagebox.showwarning(APP_NAME, "Category name cannot be empty.")
            return
        if any(
            c["name"].lower() == new_name.lower()
            for i, c in enumerate(self.store["categories"])
            if i != cat_index
        ):
            messagebox.showinfo(APP_NAME, f"A category named '{new_name}' already exists.")
            return
        self.store["categories"][cat_index]["name"] = new_name
        save_store(self.store)
        self._refresh_tree()

    def delete_category(self, event=None):
        item_id = self._selected_item()
        if item_id is None:
            return
        cat_index, entry_index = self._locate(item_id)
        if entry_index is not None:
            messagebox.showinfo(APP_NAME, "Select a category to delete it.")
            return
        cat = self.store["categories"][cat_index]
        if not delete_category_with_migration(self.parent, self.store, cat):
            return
        save_store(self.store)
        self._refresh_tree()

    def manage_categories(self):
        # Reuse an already-open dialog instead of opening a second one.
        top = self.parent.winfo_toplevel()
        for child in top.winfo_children():
            if isinstance(child, CategoryManagerDialog) and child.winfo_exists():
                child.lift()
                child.focus_set()
                return
        CategoryManagerDialog(self.parent, self.store, self._refresh_tree)

    def _show_menu(self, event):
        row = self.tree.identify_row(event.y)  # item under the cursor
        if not row:
            return
        self.tree.selection_set(row)
        self._populate_menu(row)
        self.menu.post(event.x_root, event.y_root)

    def _populate_menu(self, row):
        """Fill the context menu with the actions relevant to the item type."""
        _, entry_index = self._locate(row)
        self.menu.delete(0, "end")
        if entry_index is not None:  # a folder entry
            self.menu.add_command(label="Open in Explorer", command=self.open_selected)
            self.menu.add_command(label="Copy to clipboard", command=self.copy_path)
            self.menu.add_command(label="Change category…", command=self.change_category)
            self.menu.add_command(label="Edit folder name…", command=self.edit_folder_name)
            self.menu.add_command(label="Remove entry", command=self.remove_selected)
        else:  # a category
            self.menu.add_command(label="Rename category…", command=self.rename_category)
            self.menu.add_command(label="Delete category", command=self.delete_category)


class AppLauncherTab:
    """The App Launcher tab: shortcuts to frequently used app files.

    Laid out as a grid of icons like an Android home screen: icon on top,
    label below. Click to select, drag to reorder, double-click to launch,
    right-click for options.
    """

    ICON_SIZE = 48
    CELL_W = 76
    CELL_H = 96
    SELECT_BG = "#d8e6f5"
    DRAG_BG = "#bcd6f0"

    def __init__(self, parent):
        self.parent = parent
        self.apps = load_apps()
        self._images = {}  # keep PhotoImages alive (Tk GCs unreferenced images)
        self._selected = None
        self._drag = None
        self.cells = []
        self._build_ui()
        self._refresh_grid()

    # ------------------------------------------------------------------ UI

    def _build_ui(self):
        toolbar = ttk.Frame(self.parent, padding=(8, 8))
        toolbar.pack(fill="x")
        ttk.Button(toolbar, text="Add app…", command=self.add_app).pack(side="left")
        self.remove_btn = ttk.Button(
            toolbar, text="Remove selected", command=self.remove_selected, state="disabled"
        )
        self.remove_btn.pack(side="left", padx=(8, 0))

        list_frame = ttk.Frame(self.parent, padding=(8, 4))
        list_frame.pack(fill="both", expand=True)

        # Scrollable canvas hosting the icon grid.
        self.canvas = tk.Canvas(list_frame, highlightthickness=0)
        scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)

        self.inner = tk.Frame(self.canvas)
        self._default_bg = self.inner.cget("background")  # for restoring selection
        self.inner.bind("<B1-Motion>", self._on_drag)
        self.inner.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind(
            "<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        )
        self.canvas.bind("<Configure>", self._relayout)

        self.menu = tk.Menu(self.parent, tearoff=0)
        self.menu.add_command(label="Open", command=self.open_selected)
        self.menu.add_command(label="Rename…", command=self.rename_selected)
        self.menu.add_command(label="Remove", command=self.remove_selected)

        self.status = ttk.Label(self.parent, padding=(8, 4))
        self.status.pack(fill="x")

    def _bind_wheel(self, widget):
        widget.bind("<MouseWheel>", self._on_mousewheel)
        widget.bind("<Button-4>", self._on_mousewheel)  # X11 scroll up/down
        widget.bind("<Button-5>", self._on_mousewheel)

    def _on_mousewheel(self, event):
        up = getattr(event, "delta", 0) > 0 or getattr(event, "num", 0) == 4
        down = getattr(event, "delta", 0) < 0 or getattr(event, "num", 0) == 5
        if up:
            self.canvas.yview_scroll(-1, "units")
        elif down:
            self.canvas.yview_scroll(1, "units")

    def _relayout(self, event=None):
        """Re-flow the grid so the column count follows the window width."""
        cols = max(1, self.canvas.winfo_width() // (self.CELL_W + 8))
        for i, cell in enumerate(self.cells):
            cell.grid(row=i // cols, column=i % cols, padx=4, pady=6)
        self.inner.configure(width=cols * (self.CELL_W + 8))

    def _refresh_grid(self):
        for w in self.inner.winfo_children():
            w.destroy()
        self.cells = []
        if not self.apps:
            hint = tk.Label(
                self.inner, text="No apps yet — click 'Add app…' to get started.", padx=16, pady=16
            )
            hint.grid(row=0, column=0)
        for i, app in enumerate(self.apps):
            cell = tk.Frame(self.inner, width=self.CELL_W, height=self.CELL_H)
            cell.pack_propagate(False)
            icon = tk.Label(cell, image=self._icon_for(app["path"]), borderwidth=0, takefocus=0)
            icon.pack(pady=(10, 2))
            label = tk.Label(
                cell,
                text=self._wrap_name(app["name"]),
                width=10,
                anchor="center",
                justify="center",
                takefocus=0,
            )
            label.pack()
            for w in (cell, icon, label):
                w.bind("<Button-1>", self._on_press)
                w.bind("<B1-Motion>", self._on_drag)
                w.bind("<ButtonRelease-1>", self._on_release)
                w.bind("<Double-Button-1>", lambda e, i=i: self.open_selected())
                w.bind("<Button-3>", lambda e, i=i: self._show_menu(e, i))
                self._bind_wheel(w)
            self.cells.append(cell)
        self._selected = None
        self.remove_btn.configure(state="disabled")
        self._relayout()
        self.status.configure(
            text=f"{len(self.apps)} app(s) · drag to reorder, double-click to launch"
        )

    def reload(self):
        """Re-read the app list from disk (used when the data folder changes)."""
        self.apps = load_apps()
        self._images.clear()
        self._selected = None
        self._drag = None
        self._refresh_grid()

    def _bg_rgb(self):
        """The grid's background color as an (r, g, b) tuple of 0-255 values."""
        r, g, b = self.inner.winfo_rgb(self._default_bg)
        return r // 257, g // 257, b // 257

    @staticmethod
    def _wrap_name(name, width=10, max_lines=2):
        """Word-wrap `name` into at most max_lines of ~width characters each.

        tk.Label has no built-in wrapping, so newlines are inserted manually;
        any line that doesn't fit its width is truncated with an ellipsis
        (this also covers a single long word, which can't be wrapped).
        """
        words = name.split()
        lines, line = [], ""
        for word in words:
            if not line or len(line) + 1 + len(word) <= width:
                line = word if not line else line + " " + word
            else:
                lines.append(line)
                line = word
                if len(lines) >= max_lines:
                    break  # `line` would become a (max_lines+1)-th line
        if line and len(lines) < max_lines:
            lines.append(line)
        for i, l in enumerate(lines):
            if len(l) > width:
                lines[i] = l[: max(width - 1, 0)] + "…"
        return "\n".join(lines)

    def _icon_for(self, path):
        """Icon for an app: for .exe files the icon embedded in the executable
        itself; otherwise its .ico twin, else a favicon.ico in the same folder,
        else the folder icon. The exe's embedded icon is tried first, so an
        .exe always shows its own icon even if a twin/favicon exists.

        PhotoImage has no alpha channel, so transparent pixels are flattened
        onto the grid's background color to stay invisible against it.
        """
        if path in self._images:
            return self._images[path]
        img = None
        if path.lower().endswith(".exe"):
            img = load_exe_icon_image(path, self.ICON_SIZE, background=self._bg_rgb())
        if img is None:
            icon_path = resolve_icon_path(path)
            if icon_path is not None:
                img = load_ico_image(icon_path, self.ICON_SIZE, background=self._bg_rgb())
        if img is None:
            img = folder_icon(self.ICON_SIZE)
        self._images[path] = img
        return img

    def _select(self, index):
        self._selected = index
        for i, cell in enumerate(self.cells):
            bg = self.SELECT_BG if i == index else self._default_bg
            for w in (cell,) + tuple(cell.winfo_children()):
                w.configure(background=bg)
        self.remove_btn.configure(state="normal" if index is not None else "disabled")

    # ------------------------------------------------------ drag to reorder

    def _cell_of(self, widget):
        """Index of the cell containing `widget`, or None."""
        for i, cell in enumerate(self.cells):
            if widget is cell or widget in cell.winfo_children():
                return i
        return None

    def _cell_at(self, x_root, y_root):
        """Index of the cell under the given root coordinates, or None."""
        for i, cell in enumerate(self.cells):
            if not cell.winfo_exists():
                continue
            x, y = cell.winfo_rootx(), cell.winfo_rooty()
            if x <= x_root < x + cell.winfo_width() and y <= y_root < y + cell.winfo_height():
                return i
        return None

    def _set_cell_bg(self, index, bg):
        cell = self.cells[index]
        for w in (cell,) + tuple(cell.winfo_children()):
            w.configure(background=bg)

    def _on_press(self, event):
        index = self._cell_of(event.widget)
        self._drag = None if index is None else {
            "index": index, "x": event.x_root, "y": event.y_root, "active": False
        }

    def _on_drag(self, event):
        drag = self._drag
        if drag is None:
            return
        if not drag["active"]:
            if abs(event.x_root - drag["x"]) < 4 and abs(event.y_root - drag["y"]) < 4:
                return  # barely moved — still just a click
            drag["active"] = True
        target = self._cell_at(event.x_root, event.y_root)
        if target is not None and target != drag["index"]:
            app = self.apps.pop(drag["index"])
            self.apps.insert(target, app)
            # Swap the two cells' grid slots so the icons visibly follow the
            # new order (and cells[i] stays in sync with apps[i]).
            a, b = drag["index"], target
            cols = max(1, self.canvas.winfo_width() // (self.CELL_W + 8))
            self.cells[a].grid(row=b // cols, column=b % cols, padx=4, pady=6)
            self.cells[b].grid(row=a // cols, column=a % cols, padx=4, pady=6)
            self.cells[a], self.cells[b] = self.cells[b], self.cells[a]
            drag["index"] = target
        self._set_cell_bg(drag["index"], self.DRAG_BG)

    def _on_release(self, event):
        drag, self._drag = self._drag, None
        if drag is None:
            return
        index = drag["index"]
        if drag["active"]:
            save_apps(self.apps)
            self._refresh_grid()
        self._select(index)

    # ------------------------------------------------------------- actions

    def add_app(self):
        path = filedialog.askopenfilename(
            title="Choose an app file",
            parent=self.parent,
            filetypes=[
                ("All supported", "*.exe;*.bat;*.cmd;*.lnk;*.html"),
                ("Executables", "*.exe"),
                ("Batch files", "*.bat;*.cmd"),
                ("Shortcuts", "*.lnk"),
                ("Web pages", "*.html"),
                ("All files", "*.*"),
            ],
        )
        if not path:
            return
        path = os.path.normpath(path)
        if any(a["path"].lower() == path.lower() for a in self.apps):
            messagebox.showinfo(APP_NAME, "That app is already in your list.")
            return
        self.apps.append({"name": os.path.basename(path), "path": path})
        save_apps(self.apps)
        self._refresh_grid()

    def rename_selected(self, event=None):
        if self._selected is None:
            return
        current = self.apps[self._selected]["name"]
        name = simpledialog.askstring(
            APP_NAME, "Rename app:", initialvalue=current, parent=self.parent
        )
        if name is None:  # cancelled
            return
        name = name.strip()
        if not name:
            messagebox.showwarning(APP_NAME, "App name cannot be empty.")
            return
        self.apps[self._selected]["name"] = name
        save_apps(self.apps)
        self._refresh_grid()

    def remove_selected(self, event=None):
        if self._selected is None:
            return
        name = self.apps[self._selected]["name"]
        if not messagebox.askyesno(APP_NAME, f"Remove '{name}' from your apps?"):
            return
        del self.apps[self._selected]
        save_apps(self.apps)
        self._refresh_grid()

    def open_selected(self, event=None):
        if self._selected is None:
            return
        path = self.apps[self._selected]["path"]
        if not os.path.isfile(path):
            messagebox.showwarning(APP_NAME, f"File no longer exists:\n{path}")
            return
        # Launch with the file's own folder as the working directory — the same
        # cwd a double-click in Explorer gives it. os.startfile would instead
        # inherit OmniHub's folder and break files that use relative paths.
        start_file(path, os.path.dirname(path))

    def _show_menu(self, event, index):
        self._select(index)
        self.menu.post(event.x_root, event.y_root)


class SettingsTab:
    """The Settings tab: choose where the data files are stored, and back them up.

    apps.json, folders.json, todos.json and notes.json live in the data folder; all are created
    automatically if they don't exist there. **Export data…** packs those files
    plus every icon the App Launcher uses into one dated .zip; **Import data…**
    restores such an archive. The archive format itself lives in `backup.py`.
    """

    def __init__(self, parent, settings, on_change):
        self.parent = parent
        self.settings = settings
        self.on_change = on_change
        self._build_ui()

    def _build_ui(self):
        # Bold section headings, derived from the theme's default font so they keep
        # the same family and size as the text around them. Kept on self: a Font
        # object deletes its named font once it is garbage-collected. It also has
        # to be configured separately — with `font` given, tkfont ignores every
        # other option, so Font(font=..., weight="bold") quietly stays normal.
        self._heading_font = tkfont.Font(font="TkDefaultFont")
        self._heading_font.configure(weight="bold")

        frame = ttk.Frame(self.parent, padding=(8, 8))
        frame.pack(fill="both", expand=True)

        ttk.Label(
            frame, text="Data folder", font=self._heading_font, padding=(0, 0, 0, 4)
        ).pack(anchor="w")

        folder_row = ttk.Frame(frame)
        folder_row.pack(fill="x")
        self.path_label = ttk.Label(folder_row, text=self.settings["data_folder"], anchor="w")
        self.path_label.pack(side="left", fill="x", expand=True)
        ttk.Button(folder_row, text="Browse…", command=self.browse).pack(side="right")

        ttk.Label(
            frame,
            text="apps.json, folders.json, todos.json and notes.json are stored in this folder. "
                 "They're created automatically if they don't exist.",
            padding=(0, 8, 0, 0),
            justify="left",
        ).pack(anchor="w")

        ttk.Label(
            frame, text="Backup", font=self._heading_font, padding=(0, 16, 0, 4)
        ).pack(anchor="w")

        backup_row = ttk.Frame(frame)
        backup_row.pack(fill="x")
        ttk.Button(backup_row, text="Export data…", command=self.export_data).pack(side="left")
        ttk.Button(backup_row, text="Import data…", command=self.import_data).pack(
            side="left", padx=(8, 0)
        )

        ttk.Label(
            frame,
            text="Export collects your folders, app shortcuts and their icons into one "
                 "dated .zip file.\nImport replaces the current data with what's inside "
                 "an archive made by Export.",
            padding=(0, 8, 0, 0),
            justify="left",
        ).pack(anchor="w")

    def browse(self):
        folder = filedialog.askdirectory(title="Choose the data folder", parent=self.parent)
        if not folder:
            return
        folder = os.path.normpath(folder)
        self.settings["data_folder"] = folder
        save_settings(self.settings)
        set_data_folder(folder)  # creates apps.json / folders.json if missing
        self.path_label.configure(text=folder)
        self.on_change()

    # ---------------------------------------------------------------- backup

    def _zip_filetypes(self):
        return [("Zip archive", "*" + backup.COMPRESSED), ("All files", "*.*")]

    def export_data(self):
        """Save-as a backup of the data files and every icon they use."""
        folder = self.settings["data_folder"]
        dest = filedialog.asksaveasfilename(
            title="Export data",
            parent=self.parent,
            defaultextension=backup.COMPRESSED,
            initialfile=backup.default_export_name(APP_NAME.lower() + "-backup"),
            filetypes=[("Zip archive", "*" + backup.COMPRESSED)],
            # Start where the data lives, so backups collect in one place.
            # Omitted when that folder is gone (a network or removable drive can
            # vanish mid-session); Tk drops a None option rather than showing a
            # dialog pointed at nothing.
            initialdir=folder if os.path.isdir(folder) else None,
        )
        if not dest:
            return
        if not dest.lower().endswith(backup.COMPRESSED):
            # The save dialog appends the extension only when the name has none,
            # so an explicit wrong one would otherwise produce a .zip called .7z.
            messagebox.showwarning(
                APP_NAME, f"Backups are zip archives, so the name must end in "
                          f"{backup.COMPRESSED}:\n{dest}"
            )
            return
        try:
            report = backup.export_zip(
                dest,
                data_folder=folder,
                settings_file=SETTINGS_FILE,
                apps=load_apps(),
                icon_resolver=resolve_icon_path,
                app_name=APP_NAME,
                version=VERSION,
            )
        except (OSError, backup.BackupError) as exc:
            messagebox.showerror(APP_NAME, f"Export failed:\n{exc}")
            return

        text = (
            f"Backup saved to:\n{dest}\n\n"
            f"{len(report['data'])} data file(s) and {len(report['icons'])} icon(s)."
        )
        if report["notes"]:
            text += "\n\nNot included:\n" + "\n".join("- " + n for n in report["notes"])
        messagebox.showinfo(APP_NAME, text)

    def import_data(self):
        """Restore a backup archive over the current data folder."""
        folder = self.settings["data_folder"]
        src = filedialog.askopenfilename(
            title="Import data",
            parent=self.parent,
            filetypes=self._zip_filetypes(),
            # Same folder as Export: backups tend to sit next to the data.
            initialdir=folder if os.path.isdir(folder) else None,
        )
        if not src:
            return
        try:
            manifest = backup.read_manifest(src, app_name=APP_NAME)
        except backup.BackupError as exc:
            messagebox.showerror(APP_NAME, str(exc))
            return

        question = (
            f"Replace everything in:\n{folder}\n\n"
            f"with the backup made {manifest['exported']}?"
        )
        made_in = manifest.get("data_folder")
        if made_in and not same_path(made_in, folder):
            question += f"\n\n(it was made in:\n{made_in})"
        question += (
            "\n\nData files are overwritten, and icons are put back next to "
            "their app files."
        )
        if not messagebox.askyesno(APP_NAME, question):
            return
        try:
            report = backup.import_zip(src, folder, app_name=APP_NAME)
        except backup.BackupError as exc:
            messagebox.showerror(APP_NAME, str(exc))
            return

        # The tabs read from disk, so make them re-load what we just wrote
        # (this also clears the App Launcher's icon cache).
        self.on_change()

        text = (
            f"Restored {len(report['data'])} data file(s) and {len(report['icons'])} icon(s)."
        )
        if report["identical"]:
            text += f" {report['identical']} icon(s) were already up to date."
        if report["notes"]:
            text += "\n\nSkipped:\n" + "\n".join("- " + n for n in report["notes"])
        messagebox.showinfo(APP_NAME, text)


class ToolsTab:
    r"""The Tools tab: small, self-contained utility tools.

    Holds independent stacked panels, one per tool:

    * KB → Bytes — numbers-only input, live × 1024 result, copy button.
    * Mini Simple Spreadsheet — a 3-column grid: five editable rows plus a
      sixth row of live, bold, non-editable totals — the three column sums
      and a fourth grand-total box (pale yellow `#f9fcb2`) that adds them
      up. Clicking any total selects it (no editing possible); Ctrl+C copies
      the selected total to the clipboard; a "Clear all" button empties the
      grid.
    * Slash Reverser — a path in, the same path with every `/` and `\`
      swapped, live as you type, with a copy icon beside the result.

    Tools are independent panels so more can be added without restructuring
    the tab. They stack vertically, except the spreadsheet and the Slash
    Reverser, which share one row side by side.
    """

    _SPREAD_ROWS = 5  # editable rows; the sixth row holds the column sums
    _SPREAD_COLS = 3
    _SPREAD_CELL_W = 96  # fixed cell size in px (inputs and sums match)
    _SPREAD_CELL_H = 26
    _SPREAD_BG = "#f5f5f5"  # sum cell color (matches the KB tool's result)
    _SPREAD_SELECTED_BG = "#b6d7f0"  # sum cell color while selected
    _SPREAD_GRAND_BG = "#f9fcb2"  # grand-total cell color (always, never selected)

    # Slash Reverser: swap `/` (60) and `\` (92) in both directions; every
    # other character is left alone, so dots in versions and the drive colon
    # survive untouched. Both characters must appear in *both* strings: a
    # two-argument `maketrans` pairs them positionally, so a one-character
    # pair would only ever map `/` → `\`.
    _SLASH_TRANS = str.maketrans("/\\", "\\/")

    def __init__(self, parent):
        self.parent = parent
        self._build_ui()

    def _build_ui(self):
        frame = ttk.Frame(self.parent, padding=(8, 8))
        frame.pack(fill="both", expand=True)

        # One panel per tool, stacked top to bottom; add more panels below.
        self.panels = ttk.Frame(frame)
        self.panels.pack(fill="x")

        self._add_bytes_to_kb_tool()

        # The spreadsheet and the Slash Reverser share one row: the grid
        # hugs the left, the reverser fills the space to its right.
        self._tool_row = ttk.Frame(self.panels)
        self._tool_row.pack(fill="x", pady=(10, 0))

        self._add_mini_spreadsheet_tool()
        self._add_slash_reverser_tool()

    def _add_bytes_to_kb_tool(self):
        panel = ttk.LabelFrame(self.panels, text="KB → Bytes", padding=(10, 8))
        panel.pack(fill="x")

        row = ttk.Frame(panel)
        row.pack(fill="x")

        ttk.Label(row, text="Enter KB:").pack(side="left")

        self._bytes_var = tk.StringVar(value="")
        vcmd = self.parent.register(self._validate_bytes)
        self.bytes_entry = tk.Entry(
            row,
            textvariable=self._bytes_var,
            width=14,
            validate="key",
            validatecommand=(vcmd, "%P"),
        )
        self.bytes_entry.pack(side="left", padx=(6, 0))
        self._bytes_var.trace_add("write", self._update_result)

        ttk.Label(row, text="× 1024 =").pack(side="left", padx=(10, 0))

        self.result_var = tk.StringVar(value="0")
        self.result_label = tk.Label(
            row,
            textvariable=self.result_var,
            width=18,
            anchor="w",
            relief="sunken",
            borderwidth=1,
            background="#f5f5f5",
        )
        self.result_label.pack(side="left", padx=(4, 0))

        self._copy_canvas = self._make_copy_button(
            row, lambda: self.result_var.get(), padx=(10, 0)
        )

    def _add_mini_spreadsheet_tool(self):
        panel = ttk.LabelFrame(
            self._tool_row, text="Mini Simple Spreadsheet", padding=(10, 8)
        )
        panel.pack(side="left", fill="y")

        # "Clear all" hugs the top-right corner of the panel, opposite the
        # panel's label text.
        head = ttk.Frame(panel)
        head.pack(fill="x")
        self._clear_btn = ttk.Button(
            head, text="Clear all", command=self._clear_spreadsheet
        )
        self._clear_btn.pack(side="right")

        table = ttk.Frame(panel)
        table.pack(fill="both", expand=True)

        # Five editable rows of signed-number cells. Each cell lives in a
        # fixed-size box, so input boxes and sum boxes are exactly equal;
        # padx/pady=(0, 2) leaves only a 2px gap between rows and columns.
        vcmd = self.parent.register(self._validate_signed_number)
        self._spread_vars = []
        self._spread_entries = []
        self._spread_boxes = []
        for r in range(self._SPREAD_ROWS):
            for c in range(self._SPREAD_COLS):
                var = tk.StringVar(value="")
                var.trace_add("write", self._update_spread_sums)
                box = tk.Frame(
                    table, width=self._SPREAD_CELL_W, height=self._SPREAD_CELL_H
                )
                box.grid(row=r, column=c, padx=(0, 2), pady=(0, 2))
                box.pack_propagate(False)
                entry = tk.Entry(
                    box,
                    textvariable=var,
                    validate="key",
                    validatecommand=(vcmd, "%P"),
                )
                entry.pack(fill="both", expand=True)
                self._spread_boxes.append(box)
                self._spread_entries.append(entry)
                self._spread_vars.append(var)

        # Sixth row: live totals. Labels, not Entries — totals can never be
        # edited, so clicking one just selects it (light blue). The fourth
        # cell is the grand total: the three column sums added together, on
        # its own pale-yellow background. All four are selectable and
        # Ctrl+C-able; `_spread_sum_bg` remembers each cell's own default
        # color so deselecting restores that one instead of the shared gray.
        self._spread_sum_vars = []
        self._spread_sum_labels = []
        self._spread_sum_bg = []
        for c in range(self._SPREAD_COLS):
            var = tk.StringVar(value="0")
            box = tk.Frame(
                table, width=self._SPREAD_CELL_W, height=self._SPREAD_CELL_H
            )
            box.grid(row=self._SPREAD_ROWS, column=c, padx=(0, 2), pady=(0, 2))
            box.pack_propagate(False)
            label = tk.Label(
                box,
                textvariable=var,
                anchor="c",
                relief="sunken",
                borderwidth=1,
                background=self._SPREAD_BG,
                font=("Segoe UI", 10, "bold"),
            )
            label.pack(fill="both", expand=True)
            label.bind(
                "<Button-1>", lambda e, cell=c: self._select_spread_sum(cell)
            )
            self._spread_boxes.append(box)
            self._spread_sum_vars.append(var)
            self._spread_sum_labels.append(label)
            self._spread_sum_bg.append(self._SPREAD_BG)

        # Grand total: same fixed box and gap, one column further right, wired
        # exactly like the column sums (click to select, Ctrl+C to copy) — the
        # only difference is its own default background color.
        self._spread_grand_var = tk.StringVar(value="0")
        box = tk.Frame(
            table, width=self._SPREAD_CELL_W, height=self._SPREAD_CELL_H
        )
        box.grid(
            row=self._SPREAD_ROWS, column=self._SPREAD_COLS, padx=(0, 2), pady=(0, 2)
        )
        box.pack_propagate(False)
        label = tk.Label(
            box,
            textvariable=self._spread_grand_var,
            anchor="c",
            relief="sunken",
            borderwidth=1,
            background=self._SPREAD_GRAND_BG,
            font=("Segoe UI", 10, "bold"),
        )
        label.pack(fill="both", expand=True)
        label.bind(
            "<Button-1>",
            lambda e, cell=self._SPREAD_COLS: self._select_spread_sum(cell),
        )
        self._spread_boxes.append(box)
        self._spread_sum_vars.append(self._spread_grand_var)
        self._spread_sum_labels.append(label)
        self._spread_sum_bg.append(self._SPREAD_GRAND_BG)
        self._spread_grand_label = label

        self._spread_selected = None

        # Ctrl+C anywhere in the window copies the selected total box to the
        # clipboard. Bound on the top window so the event is caught no
        # matter which widget currently holds keyboard focus. A plain Ctrl+C
        # on Windows sends the lowercase virtual event <Control-c> (the
        # uppercase <Control-C> only arrives with Shift), and non-Latin
        # keyboard layouts can match neither name — so every <Key> event is
        # bound too, and the handler checks for the Ctrl+C character code 3.
        top = self.parent.winfo_toplevel()
        top.bind("<Control-c>", self._copy_selected_sum)
        top.bind("<Control-C>", self._copy_selected_sum)
        top.bind("<Key>", self._copy_selected_sum)

    def _add_slash_reverser_tool(self):
        panel = ttk.LabelFrame(self._tool_row, text="Slash Reverser", padding=(10, 8))
        panel.pack(side="left", fill="both", expand=True, padx=(10, 0))

        ttk.Label(panel, text="Enter path:").pack(anchor="w")

        self._path_var = tk.StringVar(value="")
        self._path_var.trace_add("write", self._update_reversed_path)
        # A `tk.Entry` defaults to 60 characters wide, which would make this
        # panel wider than the space beside the spreadsheet and force the
        # window to grow. `width=1` keeps the *request* small; `fill="x"`
        # then stretches it to whatever the row actually offers.
        self.path_entry = tk.Entry(panel, textvariable=self._path_var, width=1)
        self.path_entry.pack(fill="x", pady=(2, 6))
        # Clicking the box selects the whole path, so the next paste or
        # keystroke replaces it instead of inserting into the middle.
        self.path_entry.bind("<Button-1>", self._select_all_on_click)

        ttk.Label(panel, text="Output:").pack(anchor="w")

        row = ttk.Frame(panel)
        row.pack(fill="x")

        # Same story as the entry: `width=1` means a long path can never
        # widen the window — the text is shown left-aligned and clipped by
        # the panel, and the copy icon still yields the full value.
        self._slash_var = tk.StringVar(value="")
        self._slash_result = tk.Label(
            row,
            textvariable=self._slash_var,
            width=1,
            anchor="w",
            relief="sunken",
            borderwidth=1,
            background="#f5f5f5",
        )
        self._slash_result.pack(side="left", fill="x", expand=True)

        self._slash_copy_canvas = self._make_copy_button(
            row, lambda: self._slash_var.get(), padx=(10, 0)
        )

    # -------------------------------------------------------------- helpers

    def _make_copy_button(self, parent, get_value, padx=(0, 0)):
        """A 30×30 copy button: a hand-drawn 24×24 glyph on a canvas, with a
        hand cursor, a tooltip, and click-to-copy.

        `get_value()` supplies the text to copy at click time (an empty value
        is ignored). The glyph flashes green on a successful copy. Returns
        the canvas, which `_draw_copy_icon` repaints.
        """
        btn = tk.Frame(parent, width=30, height=30, takefocus=0)
        btn.pack(side="left", padx=padx)
        btn.pack_propagate(False)
        canvas = tk.Canvas(
            btn,
            width=24,
            height=24,
            highlightthickness=0,
            background=btn.cget("background"),
            takefocus=0,
        )
        canvas.pack(side="left")
        canvas.bind("<Button-1>", lambda e: self._copy_value(canvas, get_value))
        canvas.bind("<Enter>", lambda e: canvas.configure(cursor="hand2"))
        canvas.bind("<Leave>", lambda e: canvas.configure(cursor=""))
        self._draw_copy_icon(canvas)
        self._bind_tooltip(canvas, "Copy to clipboard")
        return canvas

    def _copy_value(self, canvas, get_value):
        """Copy `get_value()` to the clipboard, then flash the glyph green."""
        value = get_value().strip()
        if not value:
            return
        top = self.parent.winfo_toplevel()
        try:
            top.clipboard_clear()
            top.clipboard_append(value)
        except tk.TclError:
            return
        top.update_idletasks()
        self._draw_copy_icon(canvas, accent=True)
        canvas.after(350, lambda: self._draw_copy_icon(canvas))

    @staticmethod
    def _validate_bytes(new):
        """Allow an empty field, digits, and at most one decimal point."""
        if new == "":
            return True
        if new.count(".") > 1:
            return False
        return new.replace(".", "", 1).isdigit()

    @staticmethod
    def _validate_signed_number(new):
        """Spreadsheet cells: empty, an optional leading minus, digits, and
        at most one decimal point. A lone "-" is accepted while typing so
        negatives can start with the minus; such cells are skipped by the
        sum until they parse as numbers."""
        if new.startswith("-"):
            new = new[1:]
        if new == "":
            return True
        if new.count(".") > 1:
            return False
        return new.replace(".", "", 1).isdigit()

    @staticmethod
    def _format_number(n):
        """Show whole numbers without a trailing .0; compact otherwise."""
        if n == int(n):
            return str(int(n))
        return f"{n:g}"

    def _update_result(self, *args):
        text = self._bytes_var.get()
        if text == "":
            self.result_var.set("")
            return
        try:
            value = float(text)
        except ValueError:
            return
        self.result_var.set(self._format_number(value * 1024))

    def _draw_copy_icon(self, canvas, accent=False):
        """Draw the copy glyph (two overlapping documents) on `canvas`.

        `accent` paints it green — the brief "copied!" feedback flash.
        """
        c = canvas
        c.delete("all")
        if accent:
            back_fill, back_outline = "#8bc34a", "#4caf50"
            front_fill, front_outline, line = "#e8f5e9", "#2e7d32", "#2e7d32"
        else:
            back_fill, back_outline = "#c5c5c5", "#8a8a8a"
            front_fill, front_outline, line = "#ffffff", "#3a3a3a", "#3a3a3a"
        # Rear document: a box offset up-and-to-the-right.
        c.create_rectangle(10, 4, 18, 14, outline=back_outline, fill=back_fill, width=1.5)
        # Front document: same size, offset down-and-to-the-left — the classic
        # "copy" glyph.
        c.create_rectangle(
            6, 8, 14, 18, outline=front_outline, fill=front_fill, width=2
        )
        # Two lines of "text" on the front document.
        c.create_line(8, 12, 12, 12, fill=line, width=1.5, capstyle="round")
        c.create_line(8, 15, 11, 15, fill=line, width=1.5, capstyle="round")

    def _bind_tooltip(self, widget, text):
        """Show a small stdlib tooltip near `widget` on hover."""
        label = tk.Label(
            self.parent.winfo_toplevel(),
            text=text, relief="solid", borderwidth=1,
            background="#ffffd0", foreground="#222222",
            font=("Segoe UI", 8),
        )
        state = {"id": None}

        def show():
            state["id"] = None
            x = widget.winfo_rootx() + widget.winfo_width() + 4
            y = widget.winfo_rooty()
            label.place(x=x, y=y, anchor="w")

        def schedule_show():
            label.place_forget()
            state["id"] = widget.after(400, show)

        def hide():
            if state["id"] is not None:
                widget.after_cancel(state["id"])
            state["id"] = None
            label.place_forget()

        widget.bind("<Enter>", lambda e: schedule_show())
        widget.bind("<Leave>", lambda e: hide())

    # -------------------------------------------------------- slash reverser

    def _select_all_on_click(self, event):
        """Click handler: highlight the whole path so the next input replaces it.

        The binding deliberately does *not* return `break`. Returning `break`
        swallows Tk's own click handling, and that handling is what gives the
        box the focus — an unfocused Entry draws no caret and no highlight at
        all, which is exactly what an empty box looked like. So Tk processes
        the click (focus + caret) as usual, and the select-all is deferred one
        event-loop step to land after it.
        """
        event.widget.after(0, self._select_all_path)

    def _select_all_path(self):
        """Give the path box the focus, then select the whole path.

        `focus_set()` first is not cosmetic: calling `selection_range()` on an
        entry that does not own the focus makes the entry *give up* focus — it
        jumps back to the previously focused widget, which is exactly how the
        caret vanished. An empty box is never selected (there is nothing to
        replace), but it still gets focus so the caret stays visible while you
        start typing.
        """
        entry = self.path_entry
        entry.focus_set()
        if not entry.get():
            return
        entry.selection_range(0, "end")

    def _update_reversed_path(self, *args):
        """Trace callback: flip every separator in the path, live as you type.

        Backslashes become forward slashes and vice versa, character by
        character, so a Windows path comes out in URL/forward-slash form and
        a forward-slash path comes back as Windows-style. Mixed input flips
        each separator individually. `str.translate` never scans for
        substrings, so everything else (drive colon, underscores, the `v1.0.0`
        dots) is kept exactly as typed.
        """
        self._slash_var.set(self._path_var.get().translate(self._SLASH_TRANS))

    # ------------------------------------------ mini simple spreadsheet

    def _update_spread_sums(self, *args):
        """Trace callback: recompute the column sums and the grand total.

        The grand total adds the columns' float totals (not their rounded
        display strings), so it always equals what the sum boxes show.
        """
        grand_total = 0.0
        for c in range(self._SPREAD_COLS):
            total = 0.0
            for r in range(self._SPREAD_ROWS):
                text = self._spread_vars[r * self._SPREAD_COLS + c].get()
                if text:
                    try:
                        total += float(text)
                    except ValueError:
                        pass
            grand_total += total
            self._spread_sum_vars[c].set(self._format_number(total))
        self._spread_grand_var.set(self._format_number(grand_total))

    def _select_spread_sum(self, cell):
        """Toggle a total cell's selection; totals can't be edited, only selected.

        Clicking selects (light blue background); clicking the selected cell
        again deselects it. Clicking another total moves the selection. Each
        cell restores its own default color from `_spread_sum_bg` (the grand
        total is paler yellow), so deselecting never flattens it to gray.
        """
        label = self._spread_sum_labels[cell]
        if self._spread_selected == cell:
            self._spread_selected = None
            label.configure(background=self._spread_sum_bg[cell])
        else:
            if self._spread_selected is not None:
                self._spread_sum_labels[self._spread_selected].configure(
                    background=self._spread_sum_bg[self._spread_selected]
                )
            self._spread_selected = cell
            label.configure(background=self._SPREAD_SELECTED_BG)

    def _clear_spreadsheet(self):
        """Empty every editable cell; the write traces reset the sums to 0."""
        for var in self._spread_vars:
            var.set("")

    def _copy_selected_sum(self, event):
        """Ctrl+C handler: copy the selected total box's value to the clipboard.

        Proceeds only for Ctrl+C: the typed character code 3 (which Windows
        reports on every keyboard layout) or events without a keysym (named
        bindings / synthetic events). Other keystrokes — including Enter and
        Backspace, whose char is not code 3 — are ignored.
        """
        if self._spread_selected is None:
            return
        if event is not None:
            if event.char:
                if event.char != "\x03":
                    return
            elif event.keysym not in ("", None):
                return
        value = self._spread_sum_vars[self._spread_selected].get().strip()
        if not value:
            return
        top = self.parent.winfo_toplevel()
        try:
            top.clipboard_clear()
            top.clipboard_append(value)
        except tk.TclError:
            return
        top.update_idletasks()


def _draw_pin_icon(icon, pinned=False):
    """Draw the pin shared by To-do and Notes pin actions."""
    color = PIN_COLOR if pinned else "#555555"
    icon.create_polygon(
        4, 2, 12, 2, 12, 6, 9, 9, 9, 14, 7, 14, 7, 9, 4, 6,
        fill=color, outline=""
    )


def _draw_delete_icon(icon):
    """Draw the red × shared by To-do and Notes delete actions."""
    icon.create_line(4, 4, 12, 12, fill="#a33", width=2)
    icon.create_line(12, 4, 4, 12, fill="#a33", width=2)


class ToDoTab:
    """A persistent to-do list with hover pin and delete actions."""

    def __init__(self, parent):
        self.parent = parent
        self.todos = load_todos()
        self._check_vars = []
        self._build_ui()
        self._refresh_list()

    def _build_ui(self):
        frame = ttk.Frame(self.parent, padding=10)
        frame.pack(fill="both", expand=True)

        input_row = ttk.Frame(frame)
        input_row.pack(fill="x", pady=(0, 10))
        ttk.Label(input_row, text="New item:").pack(side="left", padx=(0, 6))
        self.input_var = tk.StringVar()
        self.input_entry = ttk.Entry(input_row, textvariable=self.input_var, width=32)
        self.input_entry.pack(side="left", fill="x", expand=True)
        self.input_entry.bind("<Return>", self.add_item)
        ttk.Button(input_row, text="Add", command=self.add_item).pack(
            side="left", padx=(8, 0)
        )

        list_frame = ttk.Frame(frame)
        list_frame.pack(fill="both", expand=True)
        style = ttk.Style(self.parent)
        background = style.lookup("TFrame", "background") or "#f0f0f0"
        style.configure("Done.TLabel", foreground="#666666")
        style.configure("Pinned.TLabel", foreground=PIN_COLOR)

        self.canvas = tk.Canvas(
            list_frame, background=background, highlightthickness=0
        )
        self.scrollbar = ttk.Scrollbar(
            list_frame, orient="vertical", command=self.canvas.yview
        )
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.scrollbar.pack(side="right", fill="y")

        self.content = ttk.Frame(self.canvas)
        self._canvas_window = self.canvas.create_window(
            (0, 0), window=self.content, anchor="nw"
        )
        self.content.bind("<Configure>", self._on_content_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)

        self.pending_section = ttk.LabelFrame(
            self.content, text="Pending", padding=10
        )
        self.pending_section.pack(fill="x")
        self.done_section = ttk.LabelFrame(self.content, text="Done", padding=10)
        self.done_section.pack(fill="x", pady=(12, 0))

    def _on_content_configure(self, event=None):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas_configure(self, event):
        self.canvas.itemconfigure(self._canvas_window, width=event.width)

    def _refresh_list(self):
        for section in (self.pending_section, self.done_section):
            for child in section.winfo_children():
                child.destroy()
        self._check_vars = []

        pending = [
            (index, item) for index, item in enumerate(self.todos) if not item["done"]
        ]
        # Stable sort keeps pinned items together at the top without changing
        # the relative order of either pinned or unpinned items.
        pending.sort(key=lambda pair: not pair[1].get("pinned", False))
        done = [
            (index, item) for index, item in enumerate(self.todos) if item["done"]
        ]
        self.pending_section.configure(text=f"Pending ({len(pending)})")
        self.done_section.configure(text=f"Done ({len(done)})")
        self._populate_section(
            self.pending_section, pending, empty="No pending items."
        )
        self._populate_section(
            self.done_section, done, empty="No completed items."
        )
        self._on_content_configure()

    def _populate_section(self, section, items, empty):
        if not items:
            ttk.Label(section, text=empty).pack(anchor="w")
            return

        for index, item in items:
            row = ttk.Frame(section)
            row.pack(fill="x", pady=(0, 4))
            check_var = tk.BooleanVar(value=item["done"])
            self._check_vars.append(check_var)
            checkbox = ttk.Checkbutton(
                row,
                variable=check_var,
                command=lambda index=index: self.toggle_item(index),
            )
            checkbox.pack(side="left")
            if item["done"]:
                label_style = "Done.TLabel"
            elif item.get("pinned", False):
                label_style = "Pinned.TLabel"
            else:
                label_style = "TLabel"
            label = ttk.Label(
                row, text=item["text"], wraplength=650, style=label_style
            )
            # Keep the label at its natural width so the hover action sits
            # immediately after the text instead of at the row's far right.
            label.pack(side="left", padx=(6, 0))
            if item["done"]:
                icon = self._make_done_delete_icon(row, index)
            else:
                icon = self._make_pin_icon(row, index)
            for widget in (row, checkbox, label, icon):
                self._bind_row_hover(widget, row, icon)

    def _make_done_delete_icon(self, row, index):
        background = (
            ttk.Style(self.parent).lookup("TFrame", "background") or "#f0f0f0"
        )
        icon = tk.Canvas(
            row, width=16, height=16, background=background,
            highlightthickness=0, cursor="hand2"
        )
        _draw_delete_icon(icon)
        icon.bind(
            "<Button-1>",
            lambda event, index=index: self.delete_done_item(index),
        )
        return icon

    def _make_pin_icon(self, row, index):
        background = (
            ttk.Style(self.parent).lookup("TFrame", "background") or "#f0f0f0"
        )
        icon = tk.Canvas(
            row, width=16, height=16, background=background,
            highlightthickness=0, cursor="hand2"
        )
        _draw_pin_icon(icon, self.todos[index].get("pinned", False))
        icon.bind(
            "<Button-1>",
            lambda event, index=index: self.toggle_pin(index),
        )
        return icon

    def _bind_row_hover(self, widget, row, icon):
        widget.bind("<Enter>", lambda event: self._show_row_icon(row, icon))
        widget.bind(
            "<Leave>", lambda event: self._hide_row_icon(row, icon, event)
        )

    def _show_row_icon(self, row, icon):
        if not icon.winfo_manager():
            icon.pack(side="left", padx=(4, 0))

    def _hide_row_icon(self, row, icon, event):
        # Moving between widgets within the row must not hide the icon before
        # the pointer can reach it. Hide only after leaving the whole row.
        x_root = getattr(event, "x_root", None)
        y_root = getattr(event, "y_root", None)
        if x_root is not None and y_root is not None:
            left = row.winfo_rootx()
            top = row.winfo_rooty()
            inside = (
                left <= x_root < left + row.winfo_width()
                and top <= y_root < top + row.winfo_height()
            )
            if inside:
                return
        icon.pack_forget()

    def delete_done_item(self, index):
        if not 0 <= index < len(self.todos) or not self.todos[index]["done"]:
            return
        text = self.todos[index]["text"]
        if not messagebox.askyesno(
            APP_NAME,
            f"Permanently delete this Done item?\n\n{text}",
            parent=self.parent,
        ):
            return
        del self.todos[index]
        save_todos(self.todos)
        self._refresh_list()

    def add_item(self, event=None):
        text = self.input_var.get().strip()
        if not text:
            return
        self.todos.append({"text": text, "done": False, "pinned": False})
        save_todos(self.todos)
        self.input_var.set("")
        self._refresh_list()
        self.input_entry.focus_set()

    def toggle_pin(self, index):
        if (
            not 0 <= index < len(self.todos)
            or self.todos[index]["done"]
        ):
            return
        self.todos[index]["pinned"] = not self.todos[index].get("pinned", False)
        save_todos(self.todos)
        self._refresh_list()

    def toggle_item(self, index):
        if not 0 <= index < len(self.todos):
            return
        self.todos[index]["done"] = not self.todos[index]["done"]
        save_todos(self.todos)
        self._refresh_list()

    def reload(self):
        self.todos = load_todos()
        self._refresh_list()


class NoteEditorDialog(tk.Toplevel):
    """Ask for multiline note text; return None when the dialog is cancelled."""

    def __init__(self, parent, title, initial_text=""):
        super().__init__(parent)
        self.title(title)
        width, height = 520, 360
        self.geometry(f"{width}x{height}")
        self.transient(parent.winfo_toplevel())
        _center_dialog_in_window(self, parent, width, height)
        self.result = None

        # Reserve the bottom row before the expanding editor so the buttons stay visible.
        buttons = ttk.Frame(self, padding=(12, 8))
        buttons.pack(side="bottom", fill="x")
        ttk.Button(buttons, text="Save", command=self._save).pack(
            side="right", padx=(6, 0)
        )
        ttk.Button(buttons, text="Cancel", command=self.destroy).pack(side="right")

        editor = ttk.Frame(self)
        editor.pack(fill="both", expand=True, pady=(12, 0))
        self.text = tk.Text(
            editor,
            wrap="word",
            font=("Segoe UI", NOTE_TEXT_FONT_SIZE),
            padx=NOTE_BOX_PADDING,
            pady=NOTE_BOX_PADDING,
            undo=False,
        )
        scrollbar = ttk.Scrollbar(editor, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=scrollbar.set)
        # Reserve the scrollbar's width before the expanding text widget.
        scrollbar.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)
        self.text.insert("1.0", initial_text or "")

        _safe_grab(self)
        self.text.focus_set()

    def _save(self):
        text = self.text.get("1.0", "end-1c").strip()
        if not text:
            messagebox.showwarning(APP_NAME, "Note text cannot be empty.", parent=self)
            return
        self.result = text
        self.destroy()

    def wait_for_result(self):
        self.wait_window()
        return self.result


class NotesTab:
    """A persistent grid of note cards with a full-text detail view."""

    CARD_W = 180  # maximum width; _relayout shrinks cards to fit the canvas
    CARD_H = 110
    COLUMNS = 4
    CARD_PAD = 5
    PREVIEW_CHARS = 120
    CARD_BG = "#ffffff"

    def __init__(self, parent):
        self.parent = parent
        self.notes = load_notes()
        self._selected_index = None
        self.cards = []
        self._build_ui()
        self._refresh_grid()

    def _build_ui(self):
        frame = ttk.Frame(self.parent, padding=8)
        frame.pack(fill="both", expand=True)

        toolbar = ttk.Frame(frame)
        toolbar.pack(fill="x", pady=(0, 8))
        ttk.Button(toolbar, text="Add note…", command=self.add_note).pack(side="left")
        self.count_label = ttk.Label(toolbar, text="")
        self.count_label.pack(side="right")

        self.grid_view = ttk.Frame(frame)
        self.grid_view.pack(fill="both", expand=True)
        list_frame = ttk.Frame(self.grid_view)
        list_frame.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(list_frame, highlightthickness=0)
        scrollbar = ttk.Scrollbar(
            list_frame, orient="vertical", command=self.canvas.yview
        )
        self.canvas.configure(yscrollcommand=scrollbar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        self.inner = tk.Frame(self.canvas)
        self._canvas_window = self.canvas.create_window(
            (0, 0), window=self.inner, anchor="nw"
        )
        self.inner.bind("<Configure>", self._on_inner_configure)
        self.canvas.bind("<Configure>", self._relayout)

        self.full_view = ttk.Frame(frame)
        self.full_view.pack(fill="both", expand=True)
        self.full_view.pack_forget()
        header = ttk.Frame(self.full_view)
        header.pack(fill="x", pady=(0, 8))
        ttk.Button(
            header, text="← Back to notes", command=self.show_grid
        ).pack(side="left")
        actions = ttk.Frame(header)
        actions.pack(side="right")
        self.pin_icon = self._make_action_icon(
            actions, "pin", lambda: self.toggle_pin(self._selected_index)
        )
        self.pin_icon.pack(side="left")
        self.edit_icon = self._make_action_icon(
            actions, "edit", lambda: self.edit_note(self._selected_index)
        )
        self.edit_icon.pack(side="left", padx=(6, 0))
        self.delete_icon = self._make_action_icon(
            actions, "delete", lambda: self.delete_note(self._selected_index)
        )
        self.delete_icon.pack(side="left", padx=(6, 0))

        body = ttk.Frame(self.full_view)
        body.pack(fill="both", expand=True)
        metadata = ttk.Frame(body)
        metadata.pack(side="bottom", fill="x", pady=(8, 0))
        metadata.columnconfigure(0, weight=1)
        metadata.columnconfigure(1, weight=0)
        self.date_added_label = tk.Label(
            metadata, foreground="#666666", font=("Segoe UI", 9), anchor="e"
        )
        self.date_added_label.grid(row=0, column=0, sticky="e")
        self.last_updated_label = tk.Label(
            metadata, foreground="#666666", font=("Segoe UI", 9), anchor="e"
        )
        self.last_updated_label.grid(row=0, column=1, sticky="e", padx=(12, 0))

        text_area = ttk.Frame(body)
        text_area.pack(fill="both", expand=True)
        self.full_text = tk.Text(
            text_area,
            wrap="word",
            state="disabled",
            font=("Segoe UI", NOTE_TEXT_FONT_SIZE),
            padx=NOTE_BOX_PADDING,
            pady=NOTE_BOX_PADDING,
            background=self.CARD_BG,
            relief="flat",
            highlightthickness=0,
            highlightbackground=PIN_COLOR,
            highlightcolor=PIN_COLOR,
        )
        full_scrollbar = ttk.Scrollbar(
            text_area, orient="vertical", command=self.full_text.yview
        )
        self.full_text.configure(yscrollcommand=full_scrollbar.set)
        self.full_text.pack(side="left", fill="both", expand=True)
        full_scrollbar.pack(side="right", fill="y")

    def _on_inner_configure(self, event=None):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _relayout(self, event=None):
        """Fit four uniform columns within the available canvas width."""
        available_width = max(self.canvas.winfo_width(), 1)
        card_width = min(
            self.CARD_W,
            max(
                1,
                (available_width - self.COLUMNS * 2 * self.CARD_PAD) // self.COLUMNS,
            ),
        )
        for i, card in enumerate(self.cards):
            card.configure(width=card_width)
            for preview in card.winfo_children():
                preview.configure(wraplength=max(1, card_width - 20))
            card.grid(
                row=i // self.COLUMNS,
                column=i % self.COLUMNS,
                padx=self.CARD_PAD,
                pady=self.CARD_PAD,
            )
        self.inner.configure(
            width=self.COLUMNS * (card_width + 2 * self.CARD_PAD)
        )

    @staticmethod
    def _preview(text):
        """Return a single-line, ellipsized preview for a card."""
        preview = " ".join(text.split())
        if len(preview) > NotesTab.PREVIEW_CHARS:
            return preview[: NotesTab.PREVIEW_CHARS - 1] + "…"
        return preview

    def _refresh_grid(self):
        for child in self.inner.winfo_children():
            child.destroy()
        self.cards = []
        if not self.notes:
            hint = tk.Label(
                self.inner,
                text="No notes yet — click 'Add note…' to get started.",
                padx=16,
                pady=16,
            )
            hint.grid(row=0, column=0)
        else:
            # Stable-sort pinned notes first without changing the persisted order.
            # Keeping original indexes ensures card clicks still open the right note.
            display_notes = sorted(
                enumerate(self.notes),
                key=lambda pair: not pair[1].get("pinned", False),
            )
            for index, note in display_notes:
                pinned = note.get("pinned", False)
                card = tk.Frame(
                    self.inner,
                    width=self.CARD_W,
                    height=self.CARD_H,
                    background=self.CARD_BG,
                    relief="solid",
                    borderwidth=1,
                    highlightthickness=2 if pinned else 0,
                    highlightbackground=PIN_COLOR,
                    highlightcolor=PIN_COLOR,
                )
                # Previews are packed inside each card, so disable pack propagation
                # to keep every card at the requested width and height.
                card.pack_propagate(False)
                preview = tk.Label(
                    card,
                    text=self._preview(note["text"]),
                    background=self.CARD_BG,
                    foreground="#222222",
                    font=("Segoe UI", 10),
                    justify="left",
                    anchor="nw",
                    wraplength=self.CARD_W - 20,
                )
                preview.pack(fill="both", expand=True, padx=10, pady=10)
                for widget in (card, preview):
                    widget.bind(
                        "<Button-1>",
                        lambda event, index=index: self.open_note(index),
                    )
                self.cards.append(card)
        self._relayout()
        self.count_label.configure(text=f"{len(self.notes)} note(s)")

    def _set_full_text(self, text):
        self.full_text.configure(state="normal")
        self.full_text.delete("1.0", "end")
        self.full_text.insert("1.0", text)
        self.full_text.configure(state="disabled")
        self.full_text.see("1.0")

    def open_note(self, index):
        if not 0 <= index < len(self.notes):
            return
        self._selected_index = index
        self._refresh_pin_icon()
        self._update_full_border(self.notes[index].get("pinned", False))
        note = self.notes[index]
        self._set_full_text(note["text"])
        self.date_added_label.configure(
            text=f"Date added: {note.get('date_added') or 'Not recorded'}"
        )
        self.last_updated_label.configure(
            text=f"Last updated: {note.get('last_updated') or 'Not recorded'}"
        )
        self.grid_view.pack_forget()
        self.full_view.pack(fill="both", expand=True)

    def _refresh_pin_icon(self):
        pinned = (
            self._selected_index is not None
            and self.notes[self._selected_index].get("pinned", False)
        )
        self.pin_icon.delete("all")
        _draw_pin_icon(self.pin_icon, pinned)

    def _update_full_border(self, pinned):
        self.full_text.configure(
            highlightthickness=2 if pinned else 0,
            highlightbackground=PIN_COLOR,
            highlightcolor=PIN_COLOR,
        )

    def show_grid(self):
        self.full_view.pack_forget()
        self.grid_view.pack(fill="both", expand=True)
        self._selected_index = None
        self._refresh_grid()

    def _make_action_icon(self, parent, kind, command):
        background = (
            ttk.Style(self.parent).lookup("TFrame", "background") or "#f0f0f0"
        )
        icon = tk.Canvas(
            parent,
            width=16,
            height=16,
            background=background,
            highlightthickness=0,
            cursor="hand2",
        )
        if kind == "edit":
            # A filled diagonal pen with a pointed tip and separated cap.
            icon.create_polygon(
                2, 14, 4, 10, 10, 4, 12, 6, 6, 12,
                fill="#555555", outline=""
            )
            icon.create_line(9, 5, 11, 7, fill=background, width=1)
        elif kind == "pin":
            _draw_pin_icon(icon)
        else:
            _draw_delete_icon(icon)
        icon.bind("<Button-1>", lambda event, command=command: command())
        return icon

    def add_note(self):
        text = NoteEditorDialog(self.parent, "New note").wait_for_result()
        if text is None:
            return
        timestamp = _note_timestamp()
        self.notes.append(
            {
                "text": text,
                "pinned": False,
                "date_added": timestamp,
                "last_updated": timestamp,
            }
        )
        save_notes(self.notes)
        self.show_grid()

    def edit_note(self, index):
        if not 0 <= index < len(self.notes):
            return
        text = NoteEditorDialog(
            self.parent, "Edit note", self.notes[index]["text"]
        ).wait_for_result()
        if text is None:
            return
        timestamp = _note_timestamp()
        self.notes[index]["text"] = text
        self.notes[index]["last_updated"] = timestamp
        if not self.notes[index].get("date_added"):
            self.notes[index]["date_added"] = timestamp
        save_notes(self.notes)
        self._refresh_grid()
        self.open_note(index)

    def toggle_pin(self, index):
        if not 0 <= index < len(self.notes):
            return
        self.notes[index]["pinned"] = not self.notes[index].get("pinned", False)
        save_notes(self.notes)
        self._refresh_pin_icon()
        self._update_full_border(self.notes[index]["pinned"])
        self._refresh_grid()

    def delete_note(self, index):
        if not 0 <= index < len(self.notes):
            return
        if not messagebox.askyesno(
            APP_NAME, "Delete this note?", parent=self.parent
        ):
            return
        del self.notes[index]
        save_notes(self.notes)
        self.show_grid()

    def reload(self):
        self.notes = load_notes()
        self.show_grid()


class AboutTab:
    """The About tab: app name, version, and last updated date.

    Both values come from the module-level constants VERSION and
    LAST_UPDATED — the single source of truth for the app's identity.
    """

    def __init__(self, parent):
        frame = ttk.Frame(parent)
        frame.pack(expand=True)  # center the block in the tab

        ttk.Label(
            frame,
            text=f"{APP_NAME} v{VERSION}",
            font=("Segoe UI", 16, "bold"),
        ).pack()
        ttk.Label(frame, text=f"updated {LAST_UPDATED}", padding=(0, 8, 0, 0)).pack()


class MainApp:
    """The main window: a notebook with one tab per app."""

    def __init__(self, root: tk.Tk, settings):
        root.title("OmniHub")
        # 800 wide: the Tools tab places the Mini Simple Spreadsheet and the
        # Slash Reverser side by side, and at 700 the reverser's output box is
        # too narrow to show a typical Windows path.
        root.geometry("800x520")

        notebook = ttk.Notebook(root)
        notebook.pack(fill="both", expand=True, padx=6, pady=6)

        folder_tab = ttk.Frame(notebook)
        notebook.add(folder_tab, text="Folder Launcher")
        self.folder_app = FolderLauncherApp(folder_tab)

        apps_tab = ttk.Frame(notebook)
        notebook.add(apps_tab, text="App Launcher")
        self.apps_tab = AppLauncherTab(apps_tab)

        tools_tab = ttk.Frame(notebook)
        notebook.add(tools_tab, text="Tools")
        self.tools_tab = ToolsTab(tools_tab)

        notes_tab = ttk.Frame(notebook)
        notebook.add(notes_tab, text="Notes")
        self.notes_tab = NotesTab(notes_tab)

        todo_tab = ttk.Frame(notebook)
        notebook.add(todo_tab, text="To-do")
        self.todo_tab = ToDoTab(todo_tab)

        settings_tab = ttk.Frame(notebook)
        notebook.add(settings_tab, text="Settings")
        SettingsTab(settings_tab, settings, self._reload_tabs)

        about_tab = ttk.Frame(notebook)
        notebook.add(about_tab, text="About")
        AboutTab(about_tab)

    def _reload_tabs(self):
        """Re-read data tabs after the data folder changes or an import."""
        self.folder_app.reload()
        self.apps_tab.reload()
        self.notes_tab.reload()
        self.todo_tab.reload()


def main():
    if not _acquire_single_instance():
        return  # another instance owns the slot; its window was just raised
    root = tk.Tk()
    root.withdraw()  # stay hidden while the data folder is resolved
    settings = load_settings()
    folder = settings["data_folder"]
    if not os.path.isdir(folder):
        if folder == default_data_folder():
            # First run (no settings.json yet): bootstrap the app's own
            # data folder.
            os.makedirs(folder, exist_ok=True)
        else:
            # The configured data folder is gone (deleted or moved). Ask the
            # user to pick an existing one; on cancel, revert to the default.
            # A stale folder is never recreated silently.
            messagebox.showinfo(
                APP_NAME,
                f"The data folder no longer exists:\n{folder}\n\n"
                "Please choose an existing folder where your data should be stored.",
            )
            chosen = filedialog.askdirectory(title="Choose the data folder", parent=root)
            if chosen:
                settings["data_folder"] = os.path.normpath(chosen)
            else:  # cancelled — revert to the default data folder
                settings["data_folder"] = default_data_folder()
                os.makedirs(settings["data_folder"], exist_ok=True)
            save_settings(settings)
    set_data_folder(settings["data_folder"])  # creates the data files if missing
    icon = os.path.join(os.path.dirname(os.path.abspath(__file__)), "omnihub.ico")
    if os.path.isfile(icon):
        try:
            root.iconbitmap(icon)
        except tk.TclError:  # e.g. unsupported .ico on this Tk build
            pass
    MainApp(root, settings)
    root.deiconify()
    root.mainloop()


if __name__ == "__main__":
    main()
