"""Create exact skeleton profiles from Fallout 4 skeleton HKX files.

Creature, weapon and prop profiles preserve their own hierarchy. Automatic name
aliases apply only to humanoids; other assets require exact names or a map.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import re
import struct
import sys

ROOT = Path(__file__).resolve().parent
CATEGORIES = ("humanoid", "creature", "weapon", "prop")


def validate_profile(profile):
    bones, parents, poses = (profile.get(k, []) for k in ("bones", "parents", "reference_pose"))
    if not bones or len(set(bones)) != len(bones) or len(parents) != len(bones) or len(poses) != len(bones):
        raise ValueError("Profile requires unique bones and one parent/reference pose per bone.")
    if sum(p < 0 for p in parents) != 1 or parents[0] != -1:
        raise ValueError("Profile requires one root at index zero.")
    for i, (parent, pose) in enumerate(zip(parents, poses)):
        if parent >= i or parent < -1:
            raise ValueError(f"Invalid parent order for {bones[i]}.")
        values = [*pose["translation"], *pose["rotation"], *pose["scale"]]
        if len(values) != 10 or not all(math.isfinite(float(v)) for v in values):
            raise ValueError(f"Invalid reference pose for {bones[i]}.")
        if any(abs(s - 1) > 1e-3 for s in pose["scale"]):
            raise ValueError(f"Non-unit reference scale is unsupported: {bones[i]}.")
    return profile


def metadata(profile, profile_id=None):
    result = dict(profile)
    inferred = "humanoid" if {"Pelvis", "HEAD", "LArm_Hand", "RArm_Hand"}.issubset(result["bones"]) else "creature"
    result.setdefault("id", profile_id)
    result.setdefault("category", inferred)
    result.setdefault("retargeting", "humanoid-aliases" if result["category"] == "humanoid" else "exact-or-explicit-map")
    result.setdefault("verification", "profile-imported; conversion and in-game playback require asset-specific testing")
    return result


def list_profiles(directory=None):
    return [metadata(json.loads(p.read_text(encoding="utf-8-sig")), p.stem)
            for p in sorted(Path(directory or ROOT / "profiles").glob("*.json"))]


def import_skeleton(path, profile_id, category, label=None, reader_path=None, destination=None):
    if category not in CATEGORIES:
        raise ValueError("Category must be one of: " + ", ".join(CATEGORIES))
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", profile_id):
        raise ValueError("Use a lowercase profile identifier with letters, digits, underscores or hyphens.")
    path = Path(path).resolve()
    data = path.read_bytes()
    if len(data) < 64 or data[:8] != struct.pack("<II", 0x57E0E057, 0x10C0C010):
        raise ValueError("Expected a binary Havok packfile.")
    if data[16] != 8 or data[17] != 1 or data[40:56].split(b"\0")[0] != b"hk_2014.1.0-r1":
        raise ValueError("Expected a little-endian, 64-bit Fallout 4 hk_2014.1.0-r1 skeleton.")
    if reader_path is None:
        reader_path = json.loads((ROOT / "config.json").read_text(encoding="utf-8-sig"))["pynifly_reader"]
    spec = importlib.util.spec_from_file_location("_fo4_profile_reader", reader_path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    skeleton = module.load_fo4_skeleton(str(path))
    if skeleton is None:
        raise ValueError("HKX contains no readable hkaSkeleton.")
    profile = asdict(skeleton)
    validate_profile(profile)
    profile.update(id=profile_id, category=category, label=label or profile_id,
                   reference_path=str(path), reference_sha256=hashlib.sha256(data).hexdigest(),
                   mode="normal; in-place or extracted root motion",
                   verification="Imported skeleton validated; no animation conversion or game playback tested")
    profile = metadata(profile, profile_id)
    target = Path(destination or ROOT / "profiles") / (profile_id + ".json")
    target.parent.mkdir(parents=True, exist_ok=True)
    # Never silently replace another skeleton profile.
    with target.open("x", encoding="utf-8") as stream:
        json.dump(profile, stream, indent=2)
    return target, profile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    add = sub.add_parser("import")
    add.add_argument("skeleton")
    add.add_argument("--id", required=True)
    add.add_argument("--category", choices=CATEGORIES, required=True)
    add.add_argument("--label")
    args = parser.parse_args()
    if args.command == "list":
        print(json.dumps([{"id": p["id"], "label": p.get("label"), "category": p["category"],
                           "bones": len(p["bones"]), "retargeting": p["retargeting"],
                           "verification": p["verification"]} for p in list_profiles()], indent=2))
    else:
        target, profile = import_skeleton(args.skeleton, args.id, args.category, args.label)
        print(json.dumps({"profile": str(target), "bones": len(profile["bones"]), "category": profile["category"]}, indent=2))


if __name__ == "__main__":
    main()
