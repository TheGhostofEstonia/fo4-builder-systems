"""Compare the lab's original FBX poses with its decoded HKX in game space."""
from pathlib import Path
import json, math, sys
import bpy
from mathutils import Matrix, Quaternion, Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from validate_hkx import load_reader

out = ROOT / "test-output/hand-diagnosis"
out.mkdir(exist_ok=True)
profile = json.loads((ROOT / "profiles/human_third.json").read_text())
receipt = json.loads((out / "FAPDemo-before-fix.hkx.receipt.json").read_text())
anim = load_reader().load_fo4_animation(out / "FAPDemo-before-fix.hkx")
report = receipt["retarget_report"]
mapping = report["mapping"]
alignment = Matrix(report["source_to_target_basis"])
scale = report["translation_scale"]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.fbx(filepath=str(ROOT / "examples/CharacterAnimation.fbx"), use_anim=True)
source = next(o for o in bpy.data.objects if o.type == "ARMATURE")
scene = bpy.context.scene
start = int(source.animation_data.action.frame_range[0])
names, parents = profile["bones"], profile["parents"]
chains = ["Pelvis", "SPINE1", "SPINE2", "Chest", "Neck", "HEAD",
          "LArm_Collarbone", "LArm_UpperArm", "LArm_ForeArm1", "LArm_ForeArm2", "LArm_ForeArm3", "LArm_Hand",
          "RArm_Collarbone", "RArm_UpperArm", "RArm_ForeArm1", "RArm_ForeArm2", "RArm_ForeArm3", "RArm_Hand",
          "LLeg_Thigh", "LLeg_Calf", "LLeg_Foot", "RLeg_Thigh", "RLeg_Calf", "RLeg_Foot"]
poses = []
for frame in (0, anim.num_frames // 2, anim.num_frames - 1):
    scene.frame_set(start + frame)
    bpy.context.view_layer.update()
    world = {}
    for i, name in enumerate(names):
        track = anim.tracks[i]
        q = track.rotations[frame]
        local = Matrix.LocRotScale(Vector(track.translations[frame]), Quaternion((q[3], *q[:3])), Vector(track.scales[frame]))
        world[name] = world[names[parents[i]]] @ local if parents[i] >= 0 else local
    # Center the two bodies at Pelvis to compare limb positions without root drift.
    src_pelvis = alignment @ source.pose.bones[mapping["Pelvis"]].matrix.translation * scale
    target_pelvis = world["Pelvis"].translation
    src = {name: list(alignment @ source.pose.bones[mapping[name]].matrix.translation * scale - src_pelvis) for name in chains}
    dst = {name: list(world[name].translation - target_pelvis) for name in chains}
    poses.append({"sample": frame, "source": src, "hkx": dst,
                  "wrist_errors": {name: math.dist(src[name], dst[name]) for name in ("LArm_Hand", "RArm_Hand")}})

source_rest = {}
target_rest = {}
for i, name in enumerate(names):
    pose = profile["reference_pose"][i];q = pose["rotation"]
    local = Matrix.LocRotScale(Vector(pose["translation"]), Quaternion((q[3], *q[:3])), Vector(pose["scale"]))
    target_rest[name] = target_rest[names[parents[i]]] @ local if parents[i] >= 0 else local
    if mapping.get(name) in source.data.bones:
        source_rest[name] = source.data.bones[mapping[name]].matrix_local.copy()
rest_errors = {name: {"position_error": (alignment @ source_rest[name].translation * scale - target_rest[name].translation).length,
                     "orientation_error_degrees": math.degrees((alignment.to_quaternion() @ source_rest[name].to_quaternion()).rotation_difference(target_rest[name].to_quaternion()).angle)}
               for name in chains}
result = {"poses": poses, "rest_comparison": rest_errors, "translation_scale": scale,
          "source_kind": "legacy weapon-unequip animation; not a neutral hand-wave test"}
(out / "source-vs-installed-clip.json").write_text(json.dumps(result, indent=2))
print(json.dumps({"wrist_errors": [p["wrist_errors"] for p in poses], "rest": rest_errors}, indent=2))
