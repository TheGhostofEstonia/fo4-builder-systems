"""Measure player support on a placed static using an already running DevBench test session."""
import argparse
import json
import math
import re
import time
import urllib.request
from pathlib import Path

from asset_pilot import MESHES, PLUGIN, one, trace


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("editor")
    parser.add_argument("--point", nargs=2, type=float, required=True, metavar=("X", "Y"))
    parser.add_argument("--floor", nargs=2, type=float, required=True, metavar=("X", "Y"))
    parser.add_argument("--height", type=float, required=True, help="Release Z relative to the reference")
    parser.add_argument("--expected", nargs=2, type=float, required=True, metavar=("MIN", "MAX"),
                        help="Expected support height above the control floor, in game units")
    parser.add_argument("--reference", help="Placed EditorID if the static has multiple placements")
    parser.add_argument("--log", type=Path, default=Path.home() /
                        "Documents/My Games/Fallout4/Logs/Script/User/UPTAssetPilot.0.log")
    parser.add_argument("--out", type=Path, required=True, help="A new evidence JSON file")
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Choose a new report filename")
    coords = [*args.point, *args.floor, args.height]
    if (not all(math.isfinite(v) for v in coords + args.expected) or args.point == args.floor
            or args.height <= 0 or not 0 < args.expected[0] <= args.expected[1] < args.height):
        parser.error("Choose distinct points and a positive expected height below the release")
    asset = trace(PLUGIN, args.editor)
    ref = one([r for r in asset["references"] if not args.reference or
               r["editor_id"].casefold() == args.reference.casefold()], "reference")
    host = "http://127.0.0.1:8930/api/"
    with urllib.request.urlopen(host + "health", timeout=5) as response:
        identity = json.load(response)["instanceId"]

    def call(name, body):
        request = urllib.request.Request(host + "tool/" + name, json.dumps(body).encode(),
                                         {"Content-Type": "application/json", "X-DevBench-Instance": identity})
        with urllib.request.urlopen(request, timeout=12) as response:
            result = json.load(response)
        if "error" in result:
            raise RuntimeError(result["error"])
        return result

    scene = call("inspect", {"kind": "scene"})
    cell = scene.get("cell") or {}
    if not scene.get("playerLoaded") or cell.get("name") != "UPT Asset Test Hall" or cell["formId"] & 0xFFFFFF != 0x800:
        raise ValueError("Enter UPTAssetTest in a disposable game first")
    if "HUDMenu" not in call("menu", {"action": "list"})["openMenus"]:
        raise ValueError("Return to gameplay before starting the probe")
    local_ref = int(ref["file_form_id"], 16) & 0xFFFFFF
    prefix = cell["formId"] & 0xFF000000
    body = call("inspect", {"kind": "ckw.physics", "formId": f"{prefix | local_ref:08X}"})
    model = str(Path(asset["mesh"]).relative_to(MESHES))
    expected_base = prefix | (int(asset["file_form_id"], 16) & 0xFFFFFF)
    if (not body.get("ok") or int(body["baseFormId"], 16) != expected_base or
            body["model"]["path"].casefold() != model.casefold()):
        raise ValueError("Live base or model disagrees with installed plugin")
    old_mtime = args.log.stat().st_mtime_ns if args.log.exists() else None
    command = f'cgf "UPTAssetPilot.Drop" {local_ref} ' + " ".join(f"{n:g}" for n in coords) + " 0"
    if not call("console", {"command": command}).get("queued"):
        raise RuntimeError("Game did not queue the probe")
    deadline = time.monotonic() + 35
    while time.monotonic() < deadline:
        time.sleep(0.5)
        if not args.log.exists() or args.log.stat().st_mtime_ns == old_mtime:
            continue
        lines = args.log.read_text(errors="replace").splitlines()
        line = next((s for s in reversed(lines) if f"ref={local_ref} " in s), "")
        fields = dict(re.findall(r"(\w+)=([-+\d.,]+)", line))
        if not {"test", "floor", "release", "floorZ", "assetZ", "drift"} <= fields.keys():
            continue
        pairs = {k: list(map(float, fields[k].split(","))) for k in ("test", "floor", "floorZ", "assetZ", "drift")}
        if (any(len(v) != 2 for v in pairs.values()) or
                any(abs(a-b) > 0.01 for a, b in zip(pairs["test"] + pairs["floor"], coords)) or
                abs(float(fields["release"]) - body["position"][2] - args.height) > 0.02):
            continue
        break
    else:
        raise TimeoutError("No matching new Papyrus measurement. Check gameplay, logging and the installed PEX.")
    floor_z, asset_z = pairs["floorZ"], pairs["assetZ"]
    delta = asset_z[1] - floor_z[1]
    stable = all(abs(v[0] - v[1]) <= 1 for v in (floor_z, asset_z))
    passed = stable and max(pairs["drift"]) <= 2 and args.expected[0] <= delta <= args.expected[1]
    result = dict(passed=passed, instance=identity, asset=asset, runtime_reference=f"{prefix | local_ref:08X}",
                  expected=args.expected, relative_height=delta, stable=stable, samples=pairs, log=line)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2)
    print(json.dumps({"passed": passed, "relative_height": delta, "report": str(args.out)}))
    return 0 if passed else 2


if __name__ == "__main__":
    raise SystemExit(main())
