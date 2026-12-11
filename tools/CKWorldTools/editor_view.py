"""Navigate and capture the English Fallout 4 Creation Kit through its native Cell View."""
import argparse
import ctypes as C
from ctypes import wintypes as W
from contextlib import ExitStack, contextmanager
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import time
import zlib

from quest_ck import Editor, GAME, K, U, api, caption, classname, windows

sys.path.insert(0, str(GAME / "Tools/FalloutAnimationPipeline"))
from game_test.plugin_records import records

api(K, "CreateMutexW", W.HANDLE, W.LPVOID, W.BOOL, W.LPCWSTR)
api(K, "WaitForSingleObject", W.DWORD, W.HANDLE, W.DWORD)
api(K, "ReleaseMutex", W.BOOL, W.HANDLE)
api(U, "GetMenuState", W.UINT, W.HMENU, W.UINT, W.UINT)


@contextmanager
def connected(exclusive=False):
    editor = Editor()  # Exact installation path; bounded control messages.
    mutex, owned = None, False
    try:
        if exclusive:
            mutex = K.CreateMutexW(None, False, f"Local\\CKWorldTools.EditorView.{editor.pid}")
            if not mutex:
                raise OSError("Could not lock this editor session")
            owned = K.WaitForSingleObject(mutex, 0) in (0, 0x80)
            if not owned:
                raise ValueError("Another editor frame or capture is in progress; retry")
        yield editor
    finally:
        if owned:
            K.ReleaseMutex(mutex)
        if mutex:
            K.CloseHandle(mutex)
        editor.close()


def _plugin(editor):
    match = re.search(r" - \[([^\]]+)\]", caption(editor.main))
    return match.group(1).rstrip("*") if match else None


def _check_plugin(editor, plugin):
    if not U.IsWindowEnabled(editor.main):
        raise ValueError("The editor has a modal dialog open")
    if (_plugin(editor) or "").casefold() != plugin.casefold():
        raise ValueError(f"Expected active plugin {plugin}; found {_plugin(editor)}")


def _render(editor):
    candidates = []
    for hwnd in dict.fromkeys(windows() + windows(editor.main)):
        if not editor.same_process(hwnd) or not U.IsWindowVisible(hwnd):
            continue
        title = caption(hwnd)
        if title == "Render Window" or re.search(r" \[.*camera[^\]]*\]", title, re.I):
            candidates.append(hwnd)
    if len(candidates) != 1:
        raise ValueError(f"Expected one visible Render Window; found {len(candidates)}")
    return candidates[0]


def _showing(title, cell):
    return title.casefold().startswith(cell.casefold() + " [")


def _wait_cell_view(editor, pane, deadline):
    # CK publishes the active plugin title before its startup progress dialog closes.
    # Probe the UI thread without sending any list request or pointer while it is busy.
    reply = C.c_size_t()
    while time.monotonic() < deadline:
        editor.guard(pane)
        busy = any(editor.same_process(h) and U.IsWindowVisible(h) and caption(h) == "Progress"
                   for h in windows())
        if not busy and U.SendMessageTimeoutW(pane, 0, 0, 0, 2, 200, C.byref(reply)):
            return
        time.sleep(0.1)
    raise TimeoutError("CK is still loading the plugin; the Cell View has not accepted navigation")


def status():
    with connected() as editor:
        return {"pid": editor.pid, "plugin": _plugin(editor),
                "enabled": bool(U.IsWindowEnabled(editor.main)), "render_title": caption(_render(editor))}


def _chunk(kind, payload):
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload))


@contextmanager
def _lighting(editor, enabled):
    if not enabled:
        yield
        return
    expected = {"VIEW/Bright Light": True, "VIEW/Fog": False}
    commands = {x["label"]: x["id"] for x in editor.menus() if x["label"] in expected}
    if commands.keys() != expected.keys() or not U.IsWindowEnabled(editor.main):
        raise ValueError("Expected both CK lighting commands and an enabled main window")
    menu = U.GetMenu(editor.main)

    def checked(cmd):
        state = U.GetMenuState(menu, cmd, 0)
        if state == 0xFFFFFFFF or state & 3:
            raise ValueError("CK lighting control is unavailable")
        return bool(state & 8)

    def restore(cmd, original):
        if checked(cmd) != original:
            editor.send(editor.main, 0x111, cmd)
        if checked(cmd) != original:
            raise ValueError("CK did not restore its previous view settings")

    with ExitStack() as cleanup:
        for label, desired in expected.items():
            cmd = commands[label]
            old = checked(cmd)
            if old != desired:
                cleanup.callback(restore, cmd, old)
                editor.send(editor.main, 0x111, cmd)
            if checked(cmd) != desired:
                raise ValueError(f"CK did not apply {label}")
        time.sleep(0.35)  # Allow a newly lit frame to reach the compositor.
        yield


def capture(output, cell=None, inspection_light=False):
    """Capture only the CK compositor surface for the visible render client."""
    path = Path(output).resolve()
    if path.suffix.casefold() != ".png" or path.exists():
        raise ValueError("Provide a new .png output path")
    exe = Path(__file__).parent / "native/build/viewport_capture.exe"
    with connected(exclusive=True) as editor:
        pane = _render(editor)
        title = caption(pane)
        plugin = _plugin(editor)
        cell = cell or title.partition(" [")[0]
        if not _showing(title, cell):
            raise ValueError(f"Expected a loaded Render Window for {cell}; found {title}")
        try:
            with _lighting(editor, inspection_light):
                result = subprocess.run([str(exe), str(editor.pid), str(pane)], capture_output=True, timeout=10)
        except subprocess.TimeoutExpired as exc:
            raise TimeoutError("Window-targeted capture did not complete") from exc
        if result.returncode:
            raise ValueError(result.stderr.decode(errors="replace").strip() or "Viewport capture failed")
        if _render(editor) != pane or not _showing(caption(pane), cell) or _plugin(editor) != plugin:
            raise ValueError("The render pane, active plugin or loaded cell changed during capture")
        pid = editor.pid
    data = result.stdout
    if len(data) < 8:
        raise ValueError("Viewport capture returned an incomplete image")
    width, height = struct.unpack_from("<II", data)
    if not (64 <= width <= 8192 and 64 <= height <= 8192 and len(data) == 8 + height * (width * 3 + 1)):
        raise ValueError("Viewport capture returned inconsistent geometry")
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    png = (b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", header)
           + _chunk(b"IDAT", zlib.compress(memoryview(data)[8:], 3)) + _chunk(b"IEND", b""))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(png)
    return {"pid": pid, "plugin": plugin, "cell": cell, "render_title": title, "path": str(path),
            "width": width, "height": height, "source": "Windows Graphics Capture, Render Window client",
            "capture_mode": "inspection_light" if inspection_light else "current",
            **({"view_restored": True} if inspection_light else {})}


def _placement(plugin, cell, reference):
    if Path(plugin).name != plugin or not plugin.lower().endswith((".esp", ".esm", ".esl")):
        raise ValueError("Expected an installed plugin basename")
    if not all(name and len(name) <= 255 and "\0" not in name for name in (cell, reference)):
        raise ValueError("Expected nonempty cell and reference EditorIDs")
    cells, refs = [], []
    for row in records(GAME / "Data" / plugin, {b"CELL", b"REFR", b"ACHR"}):
        if row.flags & 0x20:
            continue
        if row.signature == b"CELL":
            if row.editor_id.casefold() == cell.casefold():
                cells.append(row)
        elif row.editor_id.casefold() == reference.casefold():
            refs.append(row)
    if len(cells) != 1 or len(refs) != 1:
        raise ValueError(f"Plugin must contain one matching cell and reference (found {len(cells)}, {len(refs)})")
    label = struct.pack("<I", cells[0].form_id).hex()
    if (label, 6) not in refs[0].groups:
        raise ValueError("The reference does not belong to the requested cell")
    return cells[0], refs[0]


def _row(editor, listing, record, deadline, max_rows):
    count = editor.send(listing, 0x1004)
    if count > max_rows:
        return None
    for i in range(count):
        if time.monotonic() >= deadline:
            raise TimeoutError("Timed out finding " + record.editor_id)
        if _matches(editor, listing, i, record):
            return i
    return None


def _row_name(text):
    # CK appends " *" to records belonging to the active plugin.
    return text.rstrip().removesuffix("*").rstrip().casefold()


def _matches(editor, listing, index, record):
    if _row_name(editor.row_text(listing, index)) != record.editor_id.casefold():
        return False
    displayed = editor.row_text(listing, index, 1).strip()
    if not re.fullmatch(r"[a-fA-F0-9]{8}", displayed):
        return False
    # The editor remaps the load-order prefix. Light plugins have a 12-bit local ID.
    mask = 0xfff if displayed.upper().startswith("FE") else 0xffffff
    return int(displayed, 16) & mask == record.form_id & mask


def _find_filtered(editor, stack, listing, field, record, deadline):
    # Avoid changing user filters when a short visible list already includes the exact row.
    index = _row(editor, listing, record, deadline, 32 if field else 10000)
    if index is not None or not field:
        return index
    original = editor.text(field)
    if original != record.editor_id:
        def restore():
            if editor.text(field) == record.editor_id:
                editor.set_text(field, original)
        stack.callback(restore)
        editor.set_text(field, record.editor_id)
    # CKPE rebuilds filtered lists asynchronously.
    until = min(deadline, time.monotonic() + 4)
    while time.monotonic() < until:
        index = _row(editor, listing, record, deadline, 64)
        if index is not None:
            return index
        time.sleep(0.1)
    return None


def frame(plugin, cell, reference, timeout=30):
    """Queue CK's normal Cell View double-clicks, verifying active plugin and exact rows."""
    if not 1 <= timeout <= 120:
        raise ValueError("Timeout must be between 1 and 120 seconds")
    cell_record, ref_record = _placement(plugin, cell, reference)
    cell, reference = cell_record.editor_id, ref_record.editor_id
    expected_headings = {(cell + " Objects").casefold()}
    coordinates = dict(cell_record.subs()).get(b"XCLC")
    if coordinates is not None:
        x, y = struct.unpack_from("<ii", coordinates)
        expected_headings.add(f"{cell} ({x}, {y}) Objects".casefold())
    deadline = time.monotonic() + timeout
    with connected(exclusive=True) as editor, ExitStack() as filters:
        _check_plugin(editor, plugin)
        pane = editor.find("Cell View")
        _wait_cell_view(editor, pane, deadline)
        _check_plugin(editor, plugin)
        cells = editor.control(pane, 1155, "SysListView32")
        refs = editor.control(pane, 1156, "SysListView32")
        ref_filter = editor.control(pane, 2581, "Edit")
        heading = editor.control(pane, 1163, "Static")
        render = _render(editor)
        def loaded():
            if not _showing(caption(render), cell):
                return False
            try:
                return editor.text(heading).strip().casefold() in expected_headings
            except TimeoutError:
                return False
        if not loaded():
            # CKPE adds a left-hand cell filter. Vanilla CK still supports the native list.
            cell_filter = U.GetDlgItem(pane, 2584)
            if cell_filter and classname(cell_filter).lower() != "edit":
                raise ValueError("Unexpected CK cell filter layout")
            index = _find_filtered(editor, filters, cells, cell_filter, cell_record, deadline)
            if index is None:
                raise ValueError(f"Cell {cell} is absent from the current worldspace or Cell View filters")
            _check_plugin(editor, plugin)
            try:
                editor.open_row(cells, index)
            except TimeoutError:
                pass  # The native cell selection can itself start a long load.
            while not loaded():
                if time.monotonic() >= deadline:
                    raise TimeoutError("Cell load is still pending; retry when its Render Window has opened")
                time.sleep(0.15)
        index = _find_filtered(editor, filters, refs, ref_filter, ref_record, deadline)
        if index is None:
            raise ValueError("Exact reference did not appear; check Cell View worldspace and visibility filters")
        _check_plugin(editor, plugin)
        if not loaded() or not _matches(editor, refs, index, ref_record):
            raise ValueError("Cell or reference changed before framing")
        editor.open_row(refs, index)
        time.sleep(0.2)  # Keep the filtered row available for the posted double-click.
        return {"pid": editor.pid, "plugin": plugin, "cell": cell, "reference": reference,
                "file_form_id": f"{ref_record.form_id:08X}", "row": index,
                "frame_queued": True, "render_title": caption(render)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("status")
    snap = commands.add_parser("capture")
    snap.add_argument("output")
    snap.add_argument("--cell")
    snap.add_argument("--inspection-light", action="store_true")
    pick = commands.add_parser("frame")
    for name in ("plugin", "cell", "reference"):
        pick.add_argument(name)
    pick.add_argument("--timeout", type=float, default=30)
    args = parser.parse_args()
    action = vars(args).pop("action")
    try:
        print(json.dumps({"ok": True, **{"status": status, "frame": frame, "capture": capture}[action](**vars(args))}))
        return 0
    except (OSError, ValueError, KeyError) as err:
        print(json.dumps({"ok": False, "error": str(err)}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
