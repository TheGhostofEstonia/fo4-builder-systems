"""Merge CK-generated lab visibility fields into the lab's original CELL."""
from pathlib import Path
import hashlib
import json
import shutil
import struct
from plugin_records import records, replace_subs, packed, Record

HERE = Path(__file__).resolve().parent
GAME = HERE.parent.parents[1]


def merge():
    source = GAME / "Data/PreVis.esp"
    original = GAME / "Data/FAPAnimationLab.esp"
    generated = list(records(source))
    masters = [d.rstrip(b"\0").decode() for s, d in generated[0].subs() if s == b"MAST"]
    if masters != ["Fallout4.esm", "FAPAnimationLab.esp"] or len(generated) != 2:
        raise ValueError("PreVis.esp does not contain only the expected isolated lab output")
    cell = generated[1]
    if cell.signature != b"CELL" or cell.form_id != 0x01000800:
        raise ValueError("Unexpected CK-generated cell")
    additions = {s: d for s, d in cell.subs() if s in (b"VISI", b"XPRI")}
    if set(additions) != {b"VISI", b"XPRI"}:
        raise ValueError("CK visibility fields are incomplete")
    original_cell = next(r for r in records(original) if r.signature == b"CELL")
    replacement = packed(Record(b"CELL", original_cell.form_id, original_cell.flags,
                                replace_subs(original_cell, additions), original_cell.tail))
    raw = original.read_bytes()
    def rewrite(start, end):
        pieces, cursor = [], start
        while cursor < end:
            sig, size = struct.unpack_from("<4sI", raw, cursor)
            if sig == b"GRUP":
                content = rewrite(cursor + 24, cursor + size)
                pieces.append(b"GRUP" + struct.pack("<I", len(content) + 24) + raw[cursor+8:cursor+24] + content)
                cursor += size
            else:
                form_id = struct.unpack_from("<I", raw, cursor + 12)[0]
                pieces.append(replacement if sig == b"CELL" and form_id == 0x01000800 else raw[cursor:cursor+24+size])
                cursor += 24 + size
        return b"".join(pieces)
    result = rewrite(0, len(raw))
    output = HERE / "ck-output"
    output.mkdir(exist_ok=True)
    shutil.copy2(original, output / "lab-before-visibility.esp")
    original.write_bytes(result)
    shutil.copy2(original, HERE / "staging/FAPAnimationLab.esp")
    shutil.copy2(source, output / "PreVis.esp")
    # This exact temporary plugin was produced by our CK command; keep it out of load order.
    source.unlink()
    vis_source = GAME / "Data/Vis/FAPAnimationLab.esp/00000800.uvd"
    vis_dest = HERE / "staging/Vis/FAPAnimationLab.esp/00000800.uvd"
    vis_dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(vis_source, vis_dest)
    report = {"ck_cli_exit": 0, "cell": "FAPAnimationLab", "visibility_merged": True,
              "fields": [s.decode() for s in additions], "plugin_sha256": hashlib.sha256(result).hexdigest(),
              "visibility_file": str(vis_source), "visibility_sha256": hashlib.sha256(vis_source.read_bytes()).hexdigest(),
              "game_playback_tested": False}
    (output / "verification.json").write_text(json.dumps(report, indent=2))
    manifest_path = HERE / "staging/manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest.update(sha256=report["plugin_sha256"], validation="CK command-line visibility build succeeded; generated CELL visibility fields merged; no gameplay observation")
    manifest_path.write_text(json.dumps(manifest, indent=2))
    return report


if __name__ == "__main__":
    print(json.dumps(merge(), indent=2))
