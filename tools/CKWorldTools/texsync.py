"""Converts changed source images to Fallout 4 DDS textures, with formats chosen by suffix.

The source folder mirrors Data\\Textures: <source>\\SafeHaven\\Wall_d.png becomes
<textures>\\SafeHaven\\Wall_d.dds. Only images newer than their DDS are converted, several
at a time. With --watch the folder is checked again every two seconds, so saving a PNG in
GIMP or Blender updates the game texture.

Formats follow the vanilla textures: _n (normal) and _s (specular/gloss) BC5, _d and _g
BC1, or BC3 when the image has an alpha channel, anything else BC7. Full mip chains,
no sRGB flag (the vanilla files have none).

usage: python texsync.py <source folder> <Data\\Textures folder> [--watch] [--force]
"""
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import time

TEXCONV = Path(__file__).resolve().parents[1] / "Elric" / "texconv.exe"
SOURCES = {".png", ".tga"}
WORKERS = max(1, (os.cpu_count() or 4) // 2)


def has_alpha(path):
    """True if the image stores an alpha channel (PNG color type 4/6, TGA alpha bits)."""
    with open(path, "rb") as file:
        head = file.read(32)
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return head[25] in (4, 6)
    if path.suffix.lower() == ".tga" and len(head) >= 18:
        return head[17] & 0x0F > 0
    return False


def format_for(path):
    """DXGI format name for a source image, from its FO4 suffix."""
    suffix = path.stem.lower().rsplit("_", 1)[-1]
    if suffix in ("n", "s"):
        return "BC5_UNORM"
    if suffix in ("d", "g"):
        return "BC3_UNORM" if has_alpha(path) else "BC1_UNORM"
    return "BC7_UNORM"


def changed(source, textures, force, failed):
    """(source image, target DDS) pairs whose DDS is missing or older than the image.
    Images that failed are skipped until they are saved again."""
    pairs = []
    for image in sorted(source.rglob("*")):
        if image.suffix.lower() not in SOURCES or failed.get(image) == image.stat().st_mtime:
            continue
        target = textures / image.relative_to(source).with_suffix(".dds")
        if force or not target.exists() or target.stat().st_mtime < image.stat().st_mtime:
            pairs.append((image, target))
    return pairs


def convert(image, target):
    """Runs texconv on a short temporary copy (it is not long-path aware), then moves
    the result into place, so a failed conversion leaves the old DDS untouched."""
    fmt = format_for(image)
    with tempfile.TemporaryDirectory(prefix="texsync-") as folder:
        work = Path(folder)
        shutil.copyfile(image, work / ("t" + image.suffix.lower()))
        run = subprocess.run([str(TEXCONV), "-nologo", "-f", fmt, "-m", "0", "-if", "FANT", "-o", str(work),
                              str(work / ("t" + image.suffix.lower()))],
                             capture_output=True, text=True, timeout=600,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        output = work / "t.dds"
        if run.returncode or not output.exists():
            return f"FAILED {image}: {(run.stdout + run.stderr).strip()[-300:]}"
        height, width = struct.unpack_from("<II", output.read_bytes(), 12)
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(output, target)
    note = "" if width % 4 == 0 and height % 4 == 0 else "  (size not a multiple of 4)"
    return f"{fmt:10} {width}x{height}  {target}{note}"


def sync(source, textures, failed, force=False):
    """Converts every changed image. Returns how many were attempted."""
    pairs = changed(source, textures, force, failed)
    with ThreadPoolExecutor(WORKERS) as pool:
        for (image, _), line in zip(pairs, pool.map(lambda pair: convert(*pair), pairs)):
            if line.startswith("FAILED"):
                failed[image] = image.stat().st_mtime
            print(line, flush=True)
    return len(pairs)


def main(args):
    flags = {a for a in args if a.startswith("--")}
    paths = [Path(a) for a in args if not a.startswith("--")]
    if len(paths) != 2 or not paths[0].is_dir() or flags - {"--watch", "--force"}:
        raise SystemExit(__doc__)
    if not TEXCONV.exists():
        raise SystemExit(f"texconv not found at {TEXCONV}")
    source, textures = paths
    start, failed = time.perf_counter(), {}
    count = sync(source, textures, failed, "--force" in flags)
    print(f"{count - len(failed)} converted, {len(failed)} failed in {time.perf_counter() - start:.1f} s")
    while "--watch" in flags:
        time.sleep(2)
        sync(source, textures, failed)


if __name__ == "__main__":
    main(sys.argv[1:])
