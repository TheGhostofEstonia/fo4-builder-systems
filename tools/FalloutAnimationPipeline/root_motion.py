"""Havok 2014 root-motion extraction and independent binary sample readback.

The HCT filter extracts translation/yaw from the skeleton's first (Root) track,
removing those components from its pose track and storing the reference frame.
No binary rewriting or guessed curve offsets are used during conversion.
"""
from __future__ import annotations

import math
from pathlib import Path
import struct
import xml.etree.ElementTree as ET


MODES = ("in_place", "planar", "full")


def configure_root_motion(tree: ET.ElementTree, mode="planar", root_name="Root"):
    """Mutate an export HKO before writing it; return JSON-ready settings.

    Call after the normal HKO substitutions. ``planar`` extracts XY + Z yaw;
    ``full`` also extracts vertical travel. In-place preserves the original HKO
    and must reject source Root travel in the input inspection step.
    """
    if mode not in MODES:
        raise ValueError(f"Unknown root-motion mode: {mode}")
    if not isinstance(root_name, str) or not root_name.strip():
        raise ValueError("Root-motion extraction requires an explicit root bone/node name")
    if mode == "in_place":
        return {"mode": mode, "extracted": False}
    root = tree.getroot()
    configurations = root.findall("hkobject[@class='hctConfigurationData']")
    if len(configurations) != 1:
        raise ValueError("Root-motion configuration requires a single active HKO configuration")
    # FBXImporter already presents the tested Blender exports in Z-up space.
    # The legacy kit's extra axis rotation would turn world-Z yaw into pitch.
    transform = root.find("hkobject[@class='hctSceneTransformOptions']/hkparam[@name='matrix']")
    if transform is None:
        raise ValueError("HKO lacks the explicit scene coordinate transform")
    transform.text = "(1 0 0 0)(0 1 0 0)(0 0 1 0)(0 0 0 1)"
    for name in ("moveToOriginX", "moveToOriginY", "moveToOriginZ"):
        option = root.find(f"hkobject[@class='hctCreateAnimationsOptions']/hkparam[@name='{name}']")
        if option is None:
            raise ValueError(f"HKO lacks Create Animations.{name}")
        option.text = "false"
    # Idempotence matters when a GUI switches between planar and full settings.
    for node in list(root):
        if node.tag == "hkobject" and (node.get("class") == "hctExtractMotionOptions"
                                       or (node.get("class") == "hctFilterData" and node.get("name") == "Extract Motion")):
            root.remove(node)
    compression = root.find("hkobject[@class='hctFilterData'][@name='Spline Compression']")
    if compression is None:
        raise ValueError("HKO lacks Spline Compression insertion point")
    index = list(root).index(compression)
    descriptor = ET.Element("hkobject", name="Extract Motion", **{"class": "hctFilterData"})
    for name, value in (("id", "355779994"), ("ver", "66048"), ("hasOptions", "true")):
        ET.SubElement(descriptor, "hkparam", name=name).text = value
    options = ET.Element("hkobject", name="Extract Motion", **{"class": "hctExtractMotionOptions"})
    values = {"allowUpDown": "true" if mode == "full" else "false", "allowFrontBack": "true",
              "allowRightLeft": "true", "allowTurning": "true", "ignoreUpDown": "false",
              "ignoreFrontBack": "false", "ignoreRightLeft": "false", "customNumSamples": "false",
              "numSamples": "-1", "upAxis": "AXIS_Z", "forwardAxis": "AXIS_X",
              "alternateReferenceFrame": root_name, "useFrameRange": "false", "startFrame": "0",
              "endFrame": "0", "type": "MET_DEFAULT"}
    for name, value in values.items():
        ET.SubElement(options, "hkparam", name=name).text = value
    root.insert(index, descriptor)
    root.insert(index + 1, options)
    count = configurations[0].find("hkparam[@name='numFilters']")
    count.text = str(len(root.findall("hkobject[@class='hctFilterData']")))
    return {"mode": mode, "extracted": True, "translation_axes": "XYZ" if mode == "full" else "XY",
            "turn_axis": "Z", "sample_mode": "every_frame", "source_basis": "blender_z_up",
            "scene_transform": "identity", "root_node": root_name}


def configure_hko_file(path, mode="planar", root_name="Root"):
    """Integration helper for pipeline.make_hko's returned path."""
    path = Path(path)
    tree = ET.parse(path)
    settings = configure_root_motion(tree, mode, root_name)
    tree.write(path, encoding="utf-8", xml_declaration=True)
    return settings


def read_root_motion(path, reader_path=None):
    """Resolve actual animation.extractedMotion and decode every vec4 sample.

    hkaDefaultAnimatedReferenceFrame stores XYZ translation and unwrapped yaw
    in radians. Resolve global/local fixups rather than trusting a class string.
    Bounds and virtual object identities are validated before reading samples.
    """
    from validate_hkx import load_reader
    data = Path(path).read_bytes()
    if len(data) < 80 or data[:8] != bytes.fromhex("57e0e05710c0c010"):
        raise ValueError("Root-motion reader requires a Havok binary packfile")
    if data[16:20] != bytes((8, 1, 0, 1)) or data[40:56].split(b"\0")[0] != b"hk_2014.1.0-r1":
        raise ValueError("Root-motion reader requires 64-bit little-endian Havok 2014.1")
    reader = load_reader(reader_path)
    sections = reader._parse_hkx_sections(data)
    section = sections["__data__"]
    base = section["offset"]
    if not 0 <= base <= section["data1"] <= section["data2"] <= section["data3"] <= section["exports"] <= section["end"] <= len(data):
        raise ValueError("Invalid HKX data-section bounds")
    objects = dict(reader._parse_virtual_fixups(data, section, sections["__classnames__"]["offset"]))
    animations = [offset for offset, name in objects.items() if name in ("hkaSplineCompressedAnimation", "hkaInterleavedUncompressedAnimation")]
    if len(animations) != 1:
        raise ValueError("Expected one animation when reading root motion")
    animation = animations[0]
    local = reader._parse_local_fixups(data, section)
    global_fixups = {}
    for position in range(section["data2"], section["data3"] - 11, 12):
        source, target_section, target = struct.unpack_from("<III", data, position)
        if source == 0xFFFFFFFF:
            break
        global_fixups[source] = (target_section, target)
    pointer = global_fixups.get(animation + 0x20)
    if pointer is None and animation + 0x20 in local:
        pointer = (2, local[animation + 0x20])
    if pointer is None:
        return {"present": False, "sample_count": 0, "samples": [], "displacement": [0.0] * 3,
                "distance": 0.0, "yaw_radians": 0.0, "yaw_degrees": 0.0}
    if pointer[0] != 2 or objects.get(pointer[1]) != "hkaDefaultAnimatedReferenceFrame":
        raise ValueError("Animation extractedMotion does not resolve to a default animated reference frame")
    ref = pointer[1]

    def checked(offset, size):
        absolute = base + offset
        if offset < 0 or absolute + size > section["data1"]:
            raise ValueError("Root-motion reference-frame field exceeds data bounds")
        return absolute

    checked(ref, 0x60)
    up = list(struct.unpack_from("<4f", data, checked(ref + 0x20, 16)))
    forward = list(struct.unpack_from("<4f", data, checked(ref + 0x30, 16)))
    duration = struct.unpack_from("<f", data, checked(ref + 0x40, 4))[0]
    count = struct.unpack_from("<I", data, checked(ref + 0x50, 4))[0]
    samples_rel = local.get(ref + 0x48)
    if count < 2 or count > 1_000_000 or samples_rel is None:
        raise ValueError("Root-motion reference frame lacks a valid sampled curve")
    start = checked(samples_rel, count * 16)
    samples = [list(struct.unpack_from("<4f", data, start + index * 16)) for index in range(count)]
    if not all(math.isfinite(v) for row in samples + [up, forward, [duration]] for v in row) or duration <= 0:
        raise ValueError("Root-motion samples contain nonfinite values or invalid duration")
    displacement = [samples[-1][axis] - samples[0][axis] for axis in range(3)]
    yaw = samples[-1][3] - samples[0][3]
    return {"present": True, "sample_count": count, "duration": duration, "up": up,
            "forward": forward, "samples": samples, "displacement": displacement,
            "distance": math.sqrt(sum(v * v for v in displacement)),
            "path_length": sum(math.dist(a[:3], b[:3]) for a, b in zip(samples, samples[1:])),
            "yaw_radians": yaw, "yaw_degrees": math.degrees(yaw),
            "max_vertical_displacement": max(abs(row[2] - samples[0][2]) for row in samples)}


def replace_reference_samples(path, samples, *, up=(0., 0., 1., 0.), forward=(0., 1., 0., 0.)):
    """Replace a validated existing fixed-size reference curve, preserving poses.

    Used after spline recompression, whose installed writer emits a zero curve.
    This does not resize arrays or change any fixups, bindings or animation data.
    """
    import uuid
    from hkx_annotations import Packfile
    path = Path(path)
    before = path.read_bytes()
    old = read_root_motion(path)
    rows = [list(row) for row in samples]
    vectors = [list(up), list(forward)]
    if not old['present'] or len(rows) != old['sample_count']:
        raise ValueError('Reference replacement requires the same existing sample count')
    if any(len(row) != 4 or any(not math.isfinite(v) for v in row) for row in rows + vectors):
        raise ValueError('Reference samples and axes must be finite vec4 values')
    if abs(sum(v * v for v in vectors[0][:3]) - 1) > .001 or abs(sum(v * v for v in vectors[1][:3]) - 1) > .001 or abs(sum(a*b for a,b in zip(vectors[0][:3],vectors[1][:3]))) > .001:
        raise ValueError('Reference axes must be orthogonal unit directions')
    pack = Packfile(before)
    refs = [offset for offset, kind in pack.objects if kind == 'hkaDefaultAnimatedReferenceFrame']
    if len(refs) != 1:
        raise ValueError('Expected the one reference frame resolved by the motion reader')
    ref = refs[0]
    start = pack.local.get(ref + 0x48)
    limit = pack.table_offsets()[0]
    if start is None or not 0 <= start <= start + 16 * len(rows) <= limit or not 0 <= ref <= ref + 0x60 <= limit:
        raise ValueError('Reference curve exceeds the object-data bounds')
    output = bytearray(before)
    struct.pack_into('<4f', output, pack.data_start + ref + 0x20, *vectors[0])
    struct.pack_into('<4f', output, pack.data_start + ref + 0x30, *vectors[1])
    for i, row in enumerate(rows):
        struct.pack_into('<4f', output, pack.data_start + start + 16*i, *row)
    temporary = path.with_name(path.name + '.' + uuid.uuid4().hex + '.motion.tmp')
    try:
        temporary.write_bytes(output)
        decoded = read_root_motion(temporary)
        if any(abs(a-b) > max(.001, abs(a)*1e-6) for x,y in zip(rows,decoded['samples']) for a,b in zip(x,y)):
            raise ValueError('Reference replacement readback disagrees')
        if path.read_bytes() != before:
            raise ValueError('Animation changed during reference replacement')
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    return decoded


def validate_root_motion(path, mode="planar", reader_path=None, require_motion=False):
    """Return a fail-closed report suitable for a conversion receipt."""
    result = {"valid": False, "mode": mode, "errors": []}
    try:
        if mode not in MODES:
            raise ValueError(f"Unknown root-motion mode: {mode}")
        result.update(read_root_motion(path, reader_path))
        if mode != "in_place" and not result["present"]:
            result["errors"].append("Extract Motion produced no animated reference frame")
        if mode == "planar" and result.get("max_vertical_displacement", 0) > 0.001:
            result["errors"].append("Planar root-motion curve contains vertical travel")
        if require_motion and result["distance"] < 0.001 and abs(result["yaw_radians"]) < 0.001:
            result["errors"].append("Expected moving Root, but extracted translation and yaw are zero")
        result["valid"] = not result["errors"]
    except Exception as error:
        result["errors"].append(f"{type(error).__name__}: {error}")
    return result
