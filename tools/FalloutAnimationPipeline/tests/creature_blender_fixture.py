"""Private background-only molerat authoring/export/readback evidence."""
from pathlib import Path
import hashlib
import json
import math
import sys
import bpy
from mathutils import Matrix, Quaternion, Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "blender_addon"))
from creature_project import new_project, read_project
import blender_creature_export as author
from installation import digest

assert bpy.app.background
output = Path(sys.argv[sys.argv.index("--") + 1]).resolve()
output.mkdir(parents=True, exist_ok=True)
project = output / "BlockCreature.creature.json"
new_project(project, identifier="BlockCreature", display_name="Block creature authoring fixture",
            donor={"folder": "molerat", "race": "0001D810", "npc": "0001D966"})
descriptor_before = project.read_bytes()
template = author.create_donor_template(project)
assert template["bones"] == 39
rig = bpy.data.objects[template["armature"]]
mesh = bpy.data.objects[template["meshes"][0]]
assert author.validate_selection(rig, [mesh], list(bpy.data.actions))["valid"]
original = output / "original-authoring.blend"
bpy.ops.wm.save_as_mainfile(filepath=str(original))
original_hash = digest(original)
mesh.data.vertices[0].co.x += .025  # A real unsaved edit must survive the add-on call.
mesh.data.update()
import fap_animation_studio as addon
addon.register()
settings = bpy.context.scene.fap_studio
settings.pipeline = str(ROOT)
settings.creature_project = str(project)
settings.creature_armature = rig
for obj in bpy.context.selected_objects:
    obj.select_set(False)
rig.select_set(True)
mesh.select_set(True)
bpy.context.view_layer.objects.active = rig
assert bpy.ops.fap_studio.creature_actions() == {"FINISHED"}
assert len(settings.creature_actions) == 2
for row in settings.creature_actions:
    row.enabled = True
assert bpy.ops.fap_studio.creature_validate() == {"FINISHED"}
captured = []
addon.launch = lambda context, command, log: captured.append({"command": [str(v) for v in command], "log": str(log)})
scene_name = bpy.context.scene.name
objects_before = sorted(o.name for o in bpy.data.objects)
selection_before = sorted(o.name for o in bpy.context.selected_objects)
vertex_before = list(mesh.data.vertices[0].co)
frame_before = bpy.context.scene.frame_current
bpy.ops.ed.undo_push(message="Unsaved creature authoring fixture edit")
dirty_before = bpy.data.is_dirty
assert bpy.ops.fap_studio.creature_export() == {"FINISHED"}
assert bpy.data.filepath == str(original) and digest(original) == original_hash
assert bpy.context.scene.name == scene_name and sorted(o.name for o in bpy.data.objects) == objects_before
assert sorted(o.name for o in bpy.context.selected_objects) == selection_before
assert list(mesh.data.vertices[0].co) == vertex_before and bpy.context.scene.frame_current == frame_before
assert not dirty_before or bpy.data.is_dirty
job = json.loads(Path(captured[0]["command"][-1]).read_text())
assert Path(job["source"]).is_file()
# Read-only validation must diagnose bad weights/scales without repairing user data.
group = next(g for g in mesh.vertex_groups if any(v.index == 0 for v in mesh.data.vertices if any(w.group == g.index for w in v.groups)))
group.remove([0])
assert not author.validate_selection(rig, [mesh])["valid"]
group.add([0], 1, "REPLACE")
rig.scale.x = 1.2
bpy.context.view_layer.update()
assert not author.validate_selection(rig, [mesh])["valid"]
rig.scale.x = 1
bpy.context.view_layer.update()
material = mesh.data.materials[0]
mesh.data.materials.clear()
assert not author.validate_selection(rig, [mesh])["valid"]
mesh.data.materials.append(material)
coordinate = mesh.data.vertices[0].co.x
mesh.data.vertices[0].co.x = float("nan")
assert not author.validate_selection(rig, [mesh])["valid"]
mesh.data.vertices[0].co.x = coordinate
bad_action = bpy.data.actions[template["actions"][0]["action"]].copy()
author.action_curves(bad_action)[0].data_path = 'pose.bones["NoSuchBone"].location'
assert not author.validate_selection(rig, [mesh], [bad_action])["valid"]
bpy.data.actions.remove(bad_action)
result = author.export_creature(**job)
assert project.read_bytes() == descriptor_before
assert len(result["clips"]) == 2 and not result["native_records_written"]
receipt = result["model"]
profile = json.loads(Path(receipt["profile"]).read_text())
assert Path(profile["reference_path"]).resolve() == Path(receipt["skeleton"]).resolve()
assert profile["reference_sha256"] == digest(receipt["skeleton"])
assert receipt["profile_sha256"] == digest(receipt["profile"])
# Make every generated job's staged asset directory unavailable without deleting
# evidence or touching older fixtures. Published profile/skeleton loading must work.
retained_staging = []
for assets in (output / ".creature-jobs").glob("*/assets"):
    retained = assets.with_name("assets-retained-after-publication")
    assert assets.resolve().is_relative_to(output) and retained.resolve().is_relative_to(output)
    assets.rename(retained)
    retained_staging.append({"original": str(assets), "retained": str(retained)})
assert retained_staging and all(not Path(item["original"]).exists() for item in retained_staging)
from profiles_manager import validate_profile
validate_profile(json.loads(Path(receipt["profile"]).read_text()))
from pipeline import nifly_directory
sys.path.insert(0, str(nifly_directory()))
from io_scene_nifly.hkx.anim_fo4 import load_fo4_skeleton
from io_scene_nifly.pyn.pynifly import NifFile
donor = load_fo4_skeleton(template["donor_skeleton"])
exported = load_fo4_skeleton(receipt["skeleton"])
independent = load_fo4_skeleton(profile["reference_path"])
assert independent is not None and independent.bones == exported.bones
assert exported.bones == donor.bones and exported.parents == donor.parents
pose_error, pose_differences = 0, []
world = []
for i, (a, b) in enumerate(zip(donor.reference_pose, exported.reference_pose)):
    # Compare matrices so equivalent quaternion signs are accepted.
    def matrix(p):
        q = p.rotation
        return Matrix.LocRotScale(Vector(p.translation), Quaternion((q[3], *q[:3])), Vector(p.scale))
    expected, actual = matrix(a), matrix(b)
    delta = max(abs(expected[r][c] - actual[r][c]) for r in range(4) for c in range(4))
    pose_error = max(pose_error, delta)
    if delta > .0001:
        pose_differences.append({"bone": donor.bones[i], "error": delta, "expected": [list(row) for row in expected], "actual": [list(row) for row in actual]})
    # NIF binds must match the exported animation skeleton, independently of the
    # separately measured donor-to-Blender reconstruction tolerance.
    world.append(world[donor.parents[i]] @ actual if donor.parents[i] >= 0 else actual)
(output / "skeleton-pose-differences.json").write_text(json.dumps({"max_error": pose_error, "differences": pose_differences}, indent=2))
assert pose_error < .001, "Skeleton pose error: " + str(pose_error)  # Blender rest bones reconstruct float32 matrices.
weight_error, bind_error, vertices, bind_differences = 0, 0, 0, []
with NifFile(receipt["model"]) as nif:
    assert nif.shapes
    for shape in nif.shapes:
        assert shape.bone_names and set(shape.bone_names) <= set(donor.bones)
        sums = [0.0] * len(shape.verts)
        vertices += len(sums)
        for name, weights in shape.bone_weights.items():
            for vertex, weight in weights:
                assert math.isfinite(weight) and weight > 0
                sums[vertex] += weight
            skin = shape.get_shape_skin_to_bone(name)
            assert skin is not None
            bind = Matrix.Identity(4)
            for r in range(3):
                for c in range(3):
                    bind[r][c] = skin.rotation[r][c] * skin.scale
                bind[r][3] = skin.translation[r]
            expected = world[donor.bones.index(name)].inverted()
            error = max(abs(bind[r][c] - expected[r][c]) for r in range(4) for c in range(4))
            bind_error = max(bind_error, error)
            if error > .002:
                bind_differences.append({"bone": name, "error": error, "expected": [list(row) for row in expected], "actual": [list(row) for row in bind]})
        weight_error = max(weight_error, max(abs(total - 1) for total in sums))
(output / "skin-bind-differences.json").write_text(json.dumps({"weight_error": weight_error, "bind_error": bind_error, "differences": bind_differences}, indent=2))
assert weight_error < .001 and bind_error < .002, f"Weight error {weight_error}, skin bind error {bind_error}"
fbx_checks = []
for clip in result["clips"]:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    assert bpy.ops.import_scene.fbx(filepath=clip["file"], automatic_bone_orientation=False) == {"FINISHED"}
    arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    assert len(arms) == 1
    arm = arms[0]
    assert set(profile["bones"]) <= set(arm.data.bones.keys())
    for name, parent in zip(profile["bones"], profile["parents"]):
        bone = arm.data.bones[name]
        assert (bone.parent.name if bone.parent else None) == (profile["bones"][parent] if parent >= 0 else None)
    bpy.context.scene.frame_set(1)
    a = {b.name: b.matrix.copy() for b in arm.pose.bones}
    bpy.context.scene.frame_set(6)
    motion = max(abs(b.matrix[r][c] - a[b.name][r][c]) for b in arm.pose.bones for r in range(4) for c in range(4))
    assert motion > .001
    fbx_checks.append({"clip": clip["clip"], "bones": len(arm.data.bones), "motion_delta": motion, "sha256": digest(clip["file"])})
existing_scene = bpy.context.scene
existing_objects = sorted(o.name for o in existing_scene.objects)
settings = existing_scene.fap_studio
settings.pipeline, settings.creature_project = str(ROOT), str(project)
assert bpy.ops.fap_studio.creature_import_template() == {"FINISHED"}
assert existing_scene.name in bpy.data.scenes and sorted(o.name for o in existing_scene.objects) == existing_objects
assert bpy.context.scene != existing_scene
assert sum(o.type == "ARMATURE" for o in bpy.context.scene.objects) == 1
proof = {"pass": True, "template": template, "project": str(project), "result": result,
         "original_source_unchanged": digest(original) == original_hash, "dirty_scene_preserved": bool(dirty_before),
         "descriptor_preserved": project.read_bytes() == descriptor_before, "vertices_read_back": vertices,
         "skeleton_pose_max_error": pose_error, "skin_bind_max_error": bind_error,
         "normalized_weight_max_error": weight_error, "fbx_readback": fbx_checks, "template_import_preserved_existing_scene": True,
         "profile_published_reference_verified": True, "profile_sha256": digest(receipt["profile"]),
         "published_skeleton_sha256": digest(receipt["skeleton"]), "staging_independence": retained_staging}
(output / "blender-creature-proof.json").write_text(json.dumps(proof, indent=2), encoding="utf-8")
print(json.dumps({k: v for k, v in proof.items() if k not in ("result", "template")}, indent=2))
