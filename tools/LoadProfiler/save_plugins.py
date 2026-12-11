"""List Fallout 4 saves whose plugins are all active, so they load without the
missing-content or "activate Creations" prompt. Read-only.

usage: python -I save_plugins.py [SAVES_DIR] [--all]
"""
import os
import struct
import sys
from pathlib import Path

GAME = Path(__file__).resolve().parents[2]
SAVES = Path(os.environ["USERPROFILE"]) / "Documents" / "My Games" / "Fallout4" / "Saves"
PLUGINS_TXT = Path(os.environ["LOCALAPPDATA"]) / "Fallout4" / "plugins.txt"


class Reader:
    def __init__(self, data):
        self.d, self.i = data, 0

    def take(self, n):
        b = self.d[self.i:self.i + n]
        if len(b) != n:
            raise ValueError("truncated save")
        self.i += n
        return b

    def u8(self):
        return self.take(1)[0]

    def u16(self):
        return struct.unpack("<H", self.take(2))[0]

    def u32(self):
        return struct.unpack("<I", self.take(4))[0]

    def wstr(self):
        return self.take(self.u16()).decode("cp1252", "replace")


def read_save(path):
    """Returns (header dict, full plugins, light plugins)."""
    with open(path, "rb") as f:
        head = f.read(64)
        r = Reader(head)
        if r.take(12) != b"FO4_SAVEGAME":
            raise ValueError("not a Fallout 4 save")
        header_size = r.u32()
        f.seek(0)
        data = f.read(16 + header_size + 8 * 1024 * 1024)
    r = Reader(data)
    r.take(16)
    h = {"version": r.u32(), "number": r.u32(), "name": r.wstr(), "level": r.u32(),
         "location": r.wstr(), "playtime": r.wstr(), "race": r.wstr()}
    r.take(2 + 4 + 4 + 8)
    width, height = r.u32(), r.u32()
    r.i = 16 + header_size
    r.take(width * height * 4)
    form_version = r.u8()
    if form_version >= 0x40:
        h["game"] = r.wstr()
    r.u32()  # plugin info size
    full = [r.wstr() for _ in range(r.u8())]
    light = [r.wstr() for _ in range(r.u16())] if h["version"] >= 68 else []
    return h, full, light


def implicit_plugins():
    """Base game masters and installed Creation Club files are always active."""
    names = {"fallout4.esm", "dlcrobot.esm", "dlcworkshop01.esm", "dlccoast.esm",
             "dlcworkshop02.esm", "dlcworkshop03.esm", "dlcnukaworld.esm", "dlcultrahighresolution.esm"}
    ccc = GAME / "Fallout4.ccc"
    if ccc.exists():
        for line in ccc.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if line and (GAME / "Data" / line).exists():
                names.add(line.lower())
    return names


def active_plugins():
    names = implicit_plugins()
    for line in PLUGINS_TXT.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("*"):
            names.add(line[1:].strip().lower())
    return names


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    show_all = "--all" in sys.argv
    saves = Path(args[0]) if args else SAVES
    active = active_plugins()
    rows = []
    for path in sorted(saves.glob("*.fos"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            h, full, light = read_save(path)
        except (ValueError, struct.error, OSError) as e:
            print(f"skip {path.name}: {e}")
            continue
        missing = [p for p in full + light if p.lower() not in active]
        rows.append((path, h, missing, len(full) + len(light)))
    clean = [r for r in rows if not r[2]]
    print(f"{len(rows)} saves read, {len(clean)} need only active plugins ({len(active)} active)")
    for path, h, missing, count in (rows if show_all else clean)[:25]:
        state = "ok" if not missing else "missing " + ", ".join(missing[:4]) + (" ..." if len(missing) > 4 else "")
        print(f"{path.name} | {h['name']} L{h['level']} {h['location']} {h['playtime']} | {count} plugins | {state}")


if __name__ == "__main__":
    main()
