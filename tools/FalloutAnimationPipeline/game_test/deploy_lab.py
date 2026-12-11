"""Install the isolated animation lab, or update its validated human animation."""
from pathlib import Path
import argparse
import hashlib
import json
import shutil
import sys
import time
import uuid

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
GAME = ROOT.parents[1]
sys.path.insert(0, str(ROOT))
from pipeline import load_config, profile_data
from validate_hkx import validate


def install(animation=None, animation_only=True, dance_animation=None, reinstall_lab=False):
    # Existing labs may contain user-created cells. Updating an animation must
    # never replace that edited plugin with the original staged demo.
    if not reinstall_lab:
        from deployment import update
        results=[]
        if animation is not None or dance_animation is None:
            results.append(update(Path(animation or ROOT/'exports/HandWave.hkx'),r'Actors\Character\Animations\FAPLab\FAPDemo.hkx'))
        if dance_animation is not None:
            results.append(update(dance_animation,r'Actors\Character\Animations\FAPLab\FAPDance.hkx'))
        return {'animation_updates':results,'source_plugin_preserved':True}
    animation_only=False
    animation = Path(animation or ROOT / "exports/HandWave.hkx").resolve()
    validation = validate(animation, profile_data("human_third")["bones"],
                          reader_path=load_config()["pynifly_reader"])
    if not validation["valid"]:
        raise ValueError("Test NPC requires the validated 95-bone human third-person profile: " + "; ".join(validation["errors"]))
    pairs = [(animation, GAME / "Data/Meshes/Actors/Character/Animations/FAPLab/FAPDemo.hkx")]
    dance_validation = None
    if not animation_only:
        dance_animation = Path(dance_animation or ROOT / "exports/FAPDance.hkx").resolve()
        dance_validation = validate(dance_animation, profile_data("human_third")["bones"],
                                    reader_path=load_config()["pynifly_reader"])
        if not dance_validation['valid']:
            raise ValueError('Invalid human dance animation: '+ '; '.join(dance_validation['errors']))
        pairs += [(HERE / "staging/FAPAnimationLab.esp", GAME / "Data/FAPAnimationLab.esp"),
                  (HERE / "staging/FAPLabNPC.pex", GAME / "Data/Scripts/FAPLabNPC.pex"),
                  (HERE / "FAPLabNPC.psc", GAME / "Data/Scripts/Source/User/FAPLabNPC.psc"),
                  (dance_animation, GAME / "Data/Meshes/Actors/Character/Animations/FAPLab/FAPDance.hkx"),
                  (HERE / "staging/FAPLabDancer.pex", GAME / "Data/Scripts/FAPLabDancer.pex"),
                  (HERE / "FAPLabDancer.psc", GAME / "Data/Scripts/Source/User/FAPLabDancer.psc")]
        visibility = HERE / "staging/Vis/FAPAnimationLab.esp/00000800.uvd"
        if visibility.is_file():
            pairs.append((visibility, GAME / "Data/Vis/FAPAnimationLab.esp/00000800.uvd"))
    for source, _ in pairs:
        if not source.is_file():raise FileNotFoundError(source)
    backup = HERE / "backups" / (time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6])
    backup.mkdir(parents=True)
    written = []
    for index, (source, destination) in enumerate(pairs):
        previous = None
        if destination.exists():
            previous = backup / (str(index) + "-" + destination.name)
            shutil.copy2(destination, previous)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        written.append({"path": str(destination), "sha256": hashlib.sha256(destination.read_bytes()).hexdigest(),
                        "previous_backup": str(previous) if previous else None})
    if not animation_only:
        local = Path.home() / "AppData/Local/Fallout4"
        for filename, line in (("Plugins.txt", "*FAPAnimationLab.esp"), ("loadorder.txt", "FAPAnimationLab.esp")):
            path = local / filename
            raw = path.read_bytes() if path.exists() else b""
            if path.exists(): shutil.copy2(path, backup / filename)
            lines = raw.decode("utf-8-sig").splitlines()
            matches = [i for i, item in enumerate(lines) if item.lstrip("*").lower() == "fapanimationlab.esp"]
            if matches:
                lines[matches[0]] = line
                path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            else:
                with path.open("ab") as stream:
                    stream.write((("" if not raw or raw.endswith((b"\n", b"\r")) else "\r\n") + line + "\r\n").encode("utf-8"))
    result = {"files": written, "backup": str(backup), "coc": "coc FAPAnimationLab",
              "animation_validation": validation, "dance_validation":dance_validation,
              "game_playback_tested": False}
    (HERE / "latest-installation.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--animation", type=Path)
    parser.add_argument("--dance-animation", type=Path)
    parser.add_argument("--animation-only", action="store_true", help="Keep the installed plugin and update only its demo HKX")
    parser.add_argument('--reinstall-lab',action='store_true',help='Explicitly replace the lab ESP with its original staged demo. This removes later CK edits.')
    args = parser.parse_args()
    print(json.dumps(install(args.animation, args.animation_only, args.dance_animation,args.reinstall_lab), indent=2))
