"""Read and write Fallout 4 HKX animation annotations without touching animation data.

Annotations are the text events stored in a clip (HitFrame, FootLeft, SoundPlay.X ...).
The game and Creation Kit read them from the first annotation track, which is where
every vanilla clip keeps them.

write_annotations() edits an HCT-made 64-bit hk_2014 packfile in place:
  * the annotation hkArray header of track 0 is pointed at a new block,
  * the new block (annotation entries + strings) is appended after the object data,
  * the local fixup table gains the new pointers, and the later tables shift.
Compressed spline data, bindings and extracted root motion keep their exact bytes,
so no recompression error is introduced (PyNifly's writer re-encodes the clip).

  python hkx_annotations.py list CLIP.hkx
  python hkx_annotations.py set CLIP.hkx EVENTS.json [--output OUT.hkx]
"""
from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import struct
import uuid

HAVOK_MAGIC = bytes.fromhex("57e0e05710c0c010")
HAVOK_VERSION = b"hk_2014.1.0-r1"
SECTION_TABLE = 0x50          # first section header in a v11 packfile
SECTION_HEADER_SIZE = 0x40
ARRAY_FLAGS = 0x80000000      # hkArray "do not deallocate", as written by HCT
ANNOTATION_TRACKS = 0x28      # hkaAnimation.annotationTracks offset (64-bit)
DURATION = 0x14               # hkaAnimation.duration offset
TRACK_SIZE = 0x18             # hkaAnnotationTrack: hkStringPtr name + hkArray annotations
EVENT_SIZE = 0x10             # hkaAnnotation: float time, 4 pad bytes, hkStringPtr text
MAX_TEXT = 255
TIME_TOLERANCE = 1e-4


class AnnotationError(ValueError):
    pass


# ---------------------------------------------------------------------------
# Packfile layout
# ---------------------------------------------------------------------------

def _u32(data, offset):
    return struct.unpack_from("<I", data, offset)[0]


def _align(value, alignment=16):
    return (value + alignment - 1) // alignment * alignment


class Packfile:
    """The parts of a v11 packfile needed to locate and edit annotation tracks."""

    def __init__(self, raw: bytes):
        if len(raw) < SECTION_TABLE + 3 * SECTION_HEADER_SIZE or raw[:8] != HAVOK_MAGIC:
            raise AnnotationError("Not a Havok binary packfile")
        if _u32(raw, 12) != 11 or raw[16] != 8 or raw[17] != 1:
            raise AnnotationError("Expected a little-endian 64-bit packfile version 11")
        if raw[40:56].split(b"\0")[0] != HAVOK_VERSION:
            raise AnnotationError("Expected Havok contents version hk_2014.1.0-r1")
        self.raw = raw
        self.sections = {}
        for index in range(3):
            header = SECTION_TABLE + index * SECTION_HEADER_SIZE
            name = raw[header:header + 16].split(b"\0")[0].decode("ascii", "replace")
            start = _u32(raw, header + 0x14)
            # Offsets of the fixup tables and section end, relative to the section start.
            offsets = [_u32(raw, header + field) for field in range(0x18, 0x30, 4)]
            self.sections[name] = dict(header=header, start=start, offsets=offsets)
        if "__data__" not in self.sections or "__classnames__" not in self.sections:
            raise AnnotationError("Packfile lacks __data__ or __classnames__")
        data = self.sections["__data__"]
        local, global_, virtual, exports, imports, end = data["offsets"]
        if data["start"] + end != len(raw):
            raise AnnotationError("__data__ must be the last section (HCT layout); file not edited")
        if not local <= global_ <= virtual <= exports <= imports <= end:
            raise AnnotationError("Unexpected __data__ table order")
        self.data_start = data["start"]
        self.local = self._pairs(local, global_)
        self.objects = self._objects(virtual, exports)

    def _pairs(self, begin, end):
        """Local fixups: (pointer field, target) offsets, both relative to __data__."""
        result, position = {}, self.data_start + begin
        while position + 8 <= self.data_start + end:
            source, target = struct.unpack_from("<II", self.raw, position)
            if source == 0xFFFFFFFF:
                break
            result[source] = target
            position += 8
        return result

    def _objects(self, begin, end):
        """Virtual fixups: [(object offset, class name)]."""
        names = self.sections["__classnames__"]["start"]
        result, position = [], self.data_start + begin
        while position + 12 <= self.data_start + end:
            source, _section, name = struct.unpack_from("<III", self.raw, position)
            if source == 0xFFFFFFFF:
                break
            text = self.raw[names + name:self.raw.index(b"\0", names + name)]
            result.append((source, text.decode("ascii", "replace")))
            position += 12
        return result

    def string(self, pointer_field):
        target = self.local.get(pointer_field)
        if target is None:
            return ""
        start = self.data_start + target
        return self.raw[start:self.raw.index(b"\0", start)].decode("utf-8", "replace")

    def animation(self):
        """Offset of the single hkaSplineCompressedAnimation object."""
        found = [offset for offset, name in self.objects if name == "hkaSplineCompressedAnimation"]
        if len(found) != 1:
            raise AnnotationError("Expected exactly one hkaSplineCompressedAnimation")
        return found[0]

    def table_offsets(self):
        return self.sections["__data__"]["offsets"]


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------

def _track0(pack):
    """(annotation track 0 offset, its annotations hkArray offset), relative to __data__."""
    animation = pack.animation()
    tracks_field = animation + ANNOTATION_TRACKS
    count = _u32(pack.raw, pack.data_start + tracks_field + 8)
    first = pack.local.get(tracks_field)
    if not count or first is None:
        raise AnnotationError("Animation has no annotation tracks")
    return first, first + 8


def duration(path_or_raw):
    pack = Packfile(Path(path_or_raw).read_bytes() if not isinstance(path_or_raw, bytes) else path_or_raw)
    return struct.unpack_from("<f", pack.raw, pack.data_start + pack.animation() + DURATION)[0]


def read_annotations(path):
    """Annotations of every track as [{'time', 'text', 'track'}], sorted by time."""
    pack = Packfile(Path(path).read_bytes())
    animation = pack.animation()
    tracks_field = animation + ANNOTATION_TRACKS
    track_count = _u32(pack.raw, pack.data_start + tracks_field + 8)
    first = pack.local.get(tracks_field)
    result = []
    for track in range(track_count if first is not None else 0):
        array = first + track * TRACK_SIZE + 8
        count = _u32(pack.raw, pack.data_start + array + 8)
        entries = pack.local.get(array)
        for index in range(count if entries is not None else 0):
            entry = entries + index * EVENT_SIZE
            time = struct.unpack_from("<f", pack.raw, pack.data_start + entry)[0]
            result.append(dict(time=round(time, 6), text=pack.string(entry + 8), track=track))
    return sorted(result, key=lambda item: (item["time"], item["track"]))


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------

def normalize(events, clip_duration):
    """Validate [{'time', 'text'}] and return sorted (time, text) pairs."""
    result = []
    for event in events:
        text = str(event.get("text", "")).strip()
        time = float(event.get("time", math.nan))
        if not text or len(text.encode("utf-8")) > MAX_TEXT or "\0" in text:
            raise AnnotationError(f"Annotation text must be 1..{MAX_TEXT} bytes: {text!r}")
        if not math.isfinite(time) or not -TIME_TOLERANCE <= time <= clip_duration + TIME_TOLERANCE:
            raise AnnotationError(f"{text} at {time} s is outside the clip (0..{clip_duration:.4f} s)")
        result.append((min(max(time, 0.0), clip_duration), text))
    return sorted(result, key=lambda pair: pair[0])


def _block(events, block_start):
    """Annotation entries followed by 16-byte aligned strings; returns bytes and new fixups."""
    entries_size = _align(len(events) * EVENT_SIZE)
    body, strings, fixups = bytearray(entries_size), bytearray(), {}
    for index, (time, text) in enumerate(events):
        entry = index * EVENT_SIZE
        struct.pack_into("<f", body, entry, time)
        fixups[block_start + entry + 8] = block_start + entries_size + len(strings)
        strings += text.encode("utf-8") + b"\0"
        strings += bytes(_align(len(strings)) - len(strings))
    return bytes(body + strings), fixups


def _fixup_table(pairs):
    table = b"".join(struct.pack("<II", source, target) for source, target in sorted(pairs.items()))
    return table + b"\xff" * (_align(len(table)) - len(table))


def build_annotated(raw: bytes, events) -> bytes:
    """Return a copy of raw whose track 0 holds exactly `events` (other tracks unchanged)."""
    pack = Packfile(raw)
    clip_duration = struct.unpack_from("<f", raw, pack.data_start + pack.animation() + DURATION)[0]
    events = normalize(events, clip_duration)
    _track, array = _track0(pack)
    local, global_, virtual, exports, imports, end = pack.table_offsets()
    if local % 16:
        raise AnnotationError("Object data does not end on a 16-byte boundary")

    # New annotation block goes where the local fixup table started.
    block, new_fixups = _block(events, local)
    fixups = {source: target for source, target in pack.local.items() if source != array}
    if events:
        fixups[array] = local
        fixups.update(new_fixups)
    local_table = _fixup_table(fixups)

    # Unchanged global/virtual/export/import tables, copied after the new local table.
    tail = raw[pack.data_start + global_:pack.data_start + end]
    new_global = local + len(block) + len(local_table)
    shift = new_global - global_

    data = bytearray(raw[:pack.data_start + local])
    header = pack.data_start + array
    struct.pack_into("<QII", data, header, 0, len(events), ARRAY_FLAGS | len(events))
    output = data + block + local_table + tail

    section = pack.sections["__data__"]["header"]
    offsets = [local + len(block), new_global, virtual + shift, exports + shift, imports + shift, end + shift]
    struct.pack_into("<6I", output, section + 0x18, *offsets)
    return bytes(output)


def verify_lossless(before: bytes, after: bytes, events):
    """Check the edit: object bytes identical apart from the track-0 array header
    and the __data__ section's table offsets."""
    old, new = Packfile(before), Packfile(after)
    _track, array = _track0(old)
    header = old.data_start + array
    offsets = old.sections["__data__"]["header"] + 0x18
    allowed = set(range(header, header + 16)) | set(range(offsets, offsets + 24))
    changed = [i for i in range(old.data_start + old.table_offsets()[0]) if before[i] != after[i]]
    if any(i not in allowed for i in changed):
        raise AnnotationError("Annotation edit changed bytes outside the track-0 array header")
    if old.objects != new.objects:
        raise AnnotationError("Annotation edit changed the object table")
    kept = {k: v for k, v in old.local.items() if k != array}
    if any(new.local.get(k) != v for k, v in kept.items()):
        raise AnnotationError("Annotation edit changed an existing pointer")
    expected = normalize(events, duration(before))
    actual = [(item["time"], item["text"]) for item in read_annotations_bytes(after) if item["track"] == 0]
    if len(actual) != len(expected) or any(abs(a[0] - b[0]) > 1e-6 or a[1] != b[1] for a, b in zip(actual, expected)):
        raise AnnotationError("Annotation readback differs from the requested events")


def read_annotations_bytes(raw):
    import tempfile
    with tempfile.NamedTemporaryFile(suffix=".hkx", delete=False) as handle:
        handle.write(raw)
    try:
        return read_annotations(handle.name)
    finally:
        os.unlink(handle.name)


def write_annotations(source, events, output=None):
    """Write `events` onto track 0 of source (or output); verified, atomic replacement."""
    source = Path(source)
    output = Path(output or source)
    before = source.read_bytes()
    after = build_annotated(before, events)
    verify_lossless(before, after, events)
    # Unique name in the target folder: concurrent writers never collide and nothing is left behind.
    temporary = output.with_name(f"{output.name}.{uuid.uuid4().hex}.annotating.tmp")
    try:
        temporary.write_bytes(after)
        os.replace(temporary, output)
    except PermissionError as error:
        raise AnnotationError(f"Cannot replace {output}: another program has it open. "
                              "Close it in the Creation Kit, NifSkope or the game, then retry.") from error
    finally:
        temporary.unlink(missing_ok=True)
    return read_annotations(output)


# ---------------------------------------------------------------------------
# Event sources
# ---------------------------------------------------------------------------

def load_events(path, fps=30.0):
    """Events from JSON: {"annotations": [{"time": s | "frame": n, "text": ...}], "fps": 30}."""
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    items = data.get("annotations", data) if isinstance(data, dict) else data
    rate = float(data.get("fps", fps)) if isinstance(data, dict) else fps
    events = []
    for item in items:
        if "time" in item:
            time = float(item["time"])
        elif "frame" in item:
            time = float(item["frame"]) / rate
        else:
            raise AnnotationError(f"Annotation needs 'time' or 'frame': {item}")
        events.append(dict(time=time, text=item["text"]))
    return events


def sidecar_for(path):
    """CLIP.fbx -> CLIP.annotations.json beside it (written by the Blender add-on)."""
    path = Path(path)
    return path.with_name(path.stem + ".annotations.json")


def retime(events, old_duration, new_duration):
    """Scale donor events to a clip of another length, keeping their relative position."""
    if old_duration <= 0 or new_duration <= 0:
        raise AnnotationError("Durations must be positive to retime annotations")
    factor = new_duration / old_duration
    return [dict(time=min(new_duration, round(e["time"] * factor, 6)), text=e["text"]) for e in events]


def merge(*groups):
    """Combine event lists, dropping exact duplicates (same text within 1 ms)."""
    result = []
    for group in groups:
        for event in group:
            if not any(e["text"] == event["text"] and abs(e["time"] - event["time"]) < 1e-3 for e in result):
                result.append(dict(time=event["time"], text=event["text"]))
    return sorted(result, key=lambda e: e["time"])


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    show = commands.add_parser("list", help="print a clip's annotations")
    show.add_argument("clip", type=Path)
    replace = commands.add_parser("set", help="replace track-0 annotations from JSON")
    replace.add_argument("clip", type=Path)
    replace.add_argument("events", type=Path)
    replace.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if args.command == "list":
        result = dict(duration=round(duration(args.clip), 6), annotations=read_annotations(args.clip))
    else:
        result = write_annotations(args.clip, load_events(args.events), args.output)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
