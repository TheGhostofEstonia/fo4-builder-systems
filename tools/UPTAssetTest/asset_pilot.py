"""Trace one loose static in the installed UPT test hall, or register a new one."""
import argparse
import hashlib
import json
import math
import os
import re
import struct
import sys
import tempfile
from pathlib import Path

from build_truck_lab import GAME, HERE, i32, rec, records, packed, replace_subs, zstr

PLUGIN = GAME / "Data/000UPT_AssetTest.esp"
MESHES = GAME / "Data/Meshes"
CELL = "UPTAssetTest"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def one(items, label):
    if len(items) != 1:
        raise ValueError(f"Expected one {label}, found {len(items)}")
    return items[0]


def mesh_path(name):
    path = (MESHES / name).resolve()
    if not path.is_relative_to(MESHES.resolve()) or path.suffix.lower() != ".nif":
        raise ValueError("Expected a NIF beneath Data/Meshes")
    if not path.is_file():
        raise FileNotFoundError(path)
    return path


def trace(plugin, editor):
    rows = list(records(plugin, {b"CELL", b"REFR", b"STAT"}))
    cell = one([r for r in rows if r.signature == b"CELL" and r.editor_id == CELL], CELL)
    base = one([r for r in rows if r.signature == b"STAT" and
                r.editor_id.casefold() == editor.casefold()], editor)
    if base.flags & 0x20:
        raise ValueError("Base record is deleted")
    mesh = mesh_path(dict(base.subs())[b"MODL"].rstrip(b"\0").decode())
    refs = []
    for row in rows:
        if row.signature != b"REFR" or row.flags & 0x20 or (i32(cell.form_id).hex(), 6) not in row.groups:
            continue
        fields = dict(row.subs())
        if fields.get(b"NAME") == i32(base.form_id):
            transform = struct.unpack("<6f", fields[b"DATA"])
            refs.append(dict(editor_id=row.editor_id, file_form_id=f"{row.form_id:08X}",
                             position=transform[:3], rotation_radians=transform[3:],
                             scale=struct.unpack("<f", fields.get(b"XSCL", struct.pack("<f", 1)))[0]))
    if not refs:
        raise ValueError("No matching placement in the test hall")
    return dict(cell=CELL, static=base.editor_id, file_form_id=f"{base.form_id:08X}",
                references=refs, mesh=str(mesh), bytes=mesh.stat().st_size, sha256=digest(mesh))


def append_groups(raw, header, additions):
    # Copy existing record bytes. Only the TES4 header and enclosing group sizes change.
    remaining = dict(additions)

    def walk(start, end):
        pieces = []
        cursor = start
        while cursor < end:
            tag, size = struct.unpack_from("<4sI", raw, cursor)
            if tag == b"GRUP":
                key = struct.unpack_from("<4si", raw, cursor + 8)
                group_end = cursor + size
                body = walk(cursor + 24, group_end) + remaining.pop(key, b"")
                pieces.extend((tag, i32(24 + len(body)), raw[cursor + 8:cursor + 24], body))
                cursor = group_end
            else:
                stop = cursor + 24 + size
                pieces.append(packed(header) if tag == b"TES4" else raw[cursor:stop])
                cursor = stop
        return b"".join(pieces)

    data = walk(0, len(raw))
    if remaining:
        raise ValueError("Target record group missing")
    return data


def register(args):
    raw = PLUGIN.read_bytes()
    prior = list(records(PLUGIN))
    mesh = mesh_path(args.mesh)
    relative = str(mesh.relative_to(MESHES))
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", args.editor):
        raise ValueError("Use a simple alphanumeric EditorID")
    if any(r.editor_id.casefold() in {args.editor.casefold(), (args.editor + "Ref").casefold()}
           or (r.signature == b"STAT" and dict(r.subs()).get(b"MODL", b"").lower() ==
               zstr(relative).lower()) for r in prior):
        raise ValueError("Static, reference name, or mesh already registered. Use trace.")
    if not all(math.isfinite(v) for v in args.position + args.bounds):
        raise ValueError("Bounds and placement must be finite")
    if any(a >= b for a, b in zip(args.bounds[:3], args.bounds[3:])):
        raise ValueError("Invalid bounds; use min XYZ followed by max XYZ in game units")
    bounds = [math.floor(v) for v in args.bounds[:3]] + [math.ceil(v) for v in args.bounds[3:]]
    cell = one([r for r in prior if r.signature == b"CELL" and r.editor_id == CELL], CELL)
    header = prior[0]
    if [v for k, v in header.subs() if k == b"MAST"] != [zstr("Fallout4.esm")] or header.flags & 0x200:
        raise ValueError("Registration expects the full, single-master UPT test plugin")
    version, count, cursor = struct.unpack("<fII", dict(header.subs())[b"HEDR"])
    cursor = max(cursor, max(r.form_id & 0xFFFFFF for r in prior if r.form_id >> 24 == 1) + 1)
    if cursor + 2 > 0xFFFFFF:
        raise ValueError("No available IDs")
    fid = 0x01000000 | cursor
    static = rec("STAT", fid, [("EDID", zstr(args.editor)), ("OBND", struct.pack("<6h", *bounds)),
                               ("MODL", zstr(relative)), ("DNAM", struct.pack("<4f", 90, 0, 1, 1))])
    ref = rec("REFR", fid + 1, [("EDID", zstr(args.editor + "Ref")), ("NAME", i32(fid)),
                                ("DATA", struct.pack("<6f", *args.position, 0, 0, 0))])
    header.payload = replace_subs(header, {b"HEDR": struct.pack("<fII", version, count + 2, cursor + 2)})
    data = append_groups(raw, header, {(b"STAT", 0): packed(static), (i32(cell.form_id), 9): packed(ref)})
    handle, tmp = tempfile.mkstemp(dir=PLUGIN.parent, suffix=".stage")
    stage = Path(tmp)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
        checked = list(records(stage))
        old = {r.form_id: r for r in prior}
        new = {r.form_id: r for r in checked}
        if (len(new) != len(prior) + 2 or len(checked) != len(new)
                or any(new.get(key) != row for key, row in old.items() if key)):
            raise ValueError("Existing record preservation failed")
        result = trace(stage, args.editor)
        backup = HERE / ("000UPT_AssetTest.before-" + hashlib.sha256(raw).hexdigest()[:16] + ".esp")
        if not backup.exists():
            with backup.open("xb") as stream:
                stream.write(raw)
        if backup.read_bytes() != raw or PLUGIN.read_bytes() != raw:
            raise ValueError("Plugin or backup changed during registration")
        os.replace(stage, PLUGIN)
        return dict(**result, backup=str(backup), preserved_nonheader_records=len(prior)-1)
    finally:
        stage.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("trace", help="Resolve placed reference, base, loose NIF and hash")
    inspect.add_argument("editor")
    probe = commands.add_parser("probe", help="Print game console commands for a paired player drop")
    probe.add_argument("editor")
    probe.add_argument("--point", type=float, nargs=2, required=True, metavar=("X", "Y"))
    probe.add_argument("--floor", type=float, nargs=2, required=True, metavar=("X", "Y"))
    probe.add_argument("--height", type=float, required=True, help="Release Z above the reference origin")
    probe.add_argument("--reference", help="Placed EditorID when the static has multiple placements")
    add = commands.add_parser("register", help="Append a static and one placement in a chosen free bay")
    add.add_argument("editor")
    add.add_argument("mesh", help="Path relative to Data/Meshes")
    add.add_argument("--position", type=float, nargs=3, required=True)
    add.add_argument("--bounds", type=float, nargs=6, required=True)
    args = parser.parse_args()
    plugin = PLUGIN if args.command == "register" else PLUGIN.with_name("000UPTFINAL.esp")
    result = register(args) if args.command == "register" else trace(plugin, args.editor)
    if args.command == "probe":
        ref = one([r for r in result["references"] if not args.reference or
                   r["editor_id"].casefold() == args.reference.casefold()], "test reference")
        values = [*args.point, *args.floor, args.height]
        if not all(map(math.isfinite, values)) or args.height <= 0 or args.point == args.floor:
            raise ValueError("Choose distinct asset and floor offsets and a positive release height")
        local_id = int(ref["file_form_id"], 16) & 0xFFFFFF
        coordinates = " ".join(f"{n:g}" for n in values)
        print(f"coc {CELL}")
        print(f'cgf "UPTAssetPilot.Drop" {local_id} {coordinates}')
        return
    print(json.dumps({"plugin": str(plugin), **result}, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, struct.error) as error:
        sys.exit(str(error))
