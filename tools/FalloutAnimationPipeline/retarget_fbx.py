"""Bake FBX animation onto an exact Fallout 4 profile using Blender.

Run with Blender --background --factory-startup --python retarget_fbx.py --
--input source.fbx --profile profile.json --output target.fbx --report report.json.
Explicit mappings are JSON {"target_bone": "source_bone"}, optionally wrapped in
{"bones": {...}, "translation_scale": 1.0}. Rotations transfer as world-space
rest-pose deltas; every target bone is baked and unmatched accessories stay at rest.
"""
import argparse
import json
import math
from pathlib import Path
import re
import shutil
import statistics
import sys


def normalized(name):
    name = name.rsplit(":", 1)[-1].casefold()
    name = re.sub(r"[^a-z0-9]", "", name.removeprefix("mixamorig"))
    return re.sub(r"^bip0*1", "", name)


ALIASES = {
    "COM": ("hips", "hip", "pelvis"), "Pelvis": ("hips", "hip", "pelvis"),
    "SPINE1": ("spine", "spine01"), "SPINE2": ("spine1", "spine02"),
    "Chest": ("spine2", "spine03", "chest", "upperchest"),
    "Neck": ("neck", "neck01"), "HEAD": ("head",),
}
for side, long_side, suffix in (("L", "left", "l"), ("R", "right", "r")):
    ALIASES.update({
        side + "Leg_Thigh": (long_side + "upleg", "thigh" + suffix, long_side + "thigh", suffix + "thigh"),
        side + "Leg_Calf": (long_side + "leg", "calf" + suffix, long_side + "shin", "shin" + suffix, suffix + "calf"),
        side + "Leg_Foot": (long_side + "foot", "foot" + suffix, suffix + "foot"),
        side + "Leg_Toe1": (long_side + "toebase", "ball" + suffix, long_side + "toe"),
        side + "Arm_Collarbone": (long_side + "shoulder", "clavicle" + suffix, "shoulder" + suffix, suffix + "clavicle"),
        side + "Arm_UpperArm": (long_side + "arm", "upperarm" + suffix, suffix + "upperarm"),
        side + "Arm_ForeArm1": (long_side + "forearm", "lowerarm" + suffix, "forearm" + suffix, suffix + "forearm"),
        side + "Arm_Hand": (long_side + "hand", "hand" + suffix, suffix + "hand"),
    })
    for finger_index, finger in enumerate(("thumb", "index", "middle", "ring", "pinky"), 1):
        for segment in range(1, 4):
            ALIASES[f"{side}Arm_Finger{finger_index}{segment}"] = (
                f"{long_side}hand{finger}{segment}", f"{finger}{segment:02}{suffix}",
                f"{long_side}{finger}{segment}")

ESSENTIAL = ("COM", "HEAD", "LArm_UpperArm", "LArm_ForeArm1", "LArm_Hand",
             "RArm_UpperArm", "RArm_ForeArm1", "RArm_Hand", "LLeg_Thigh",
             "LLeg_Calf", "LLeg_Foot", "RLeg_Thigh", "RLeg_Calf", "RLeg_Foot")


def calibrate_proportions(source_points,target_points,mapping):
    """Bone-head segment lengths do not depend on a T-pose versus an A-pose."""
    segments={}
    for side in ('L','R'):
        for first,last in ((side+'Leg_Thigh',side+'Leg_Calf'),(side+'Leg_Calf',side+'Leg_Foot'),
                           (side+'Arm_UpperArm',side+'Arm_ForeArm1'),(side+'Arm_ForeArm1',side+'Arm_Hand')):
            if first not in mapping or last not in mapping:continue
            source=math.dist(source_points[mapping[first]],source_points[mapping[last]])
            target=math.dist(target_points[first],target_points[last])
            if source>1e-6 and target>1e-6:segments[first+' -> '+last]=target/source
    scale=statistics.median(segments.values()) if len(segments)>=4 else None
    mismatches={name:ratio/scale for name,ratio in segments.items() if scale and abs(ratio/scale-1)>.15}
    return {'strategy':'median_limb_lengths' if scale else 'stature_fallback','suggested_translation_scale':scale,
            'segment_scale_ratios':segments,'proportions_outside_15_percent':mismatches,
            'review':['Limb proportions differ; review hands and feet after retargeting'] if mismatches else []}


def resolve_mapping(source_names, profile, overrides=None):
    lookup = {}
    for name in source_names:
        lookup.setdefault(normalized(name), []).append(name)
    overrides = overrides or {}
    overrides = overrides.get("bones", overrides)
    unknown = set(overrides) - set(profile["bones"])
    if unknown:
        raise ValueError("Unknown target bone in mapping: " + ", ".join(sorted(unknown)))
    mapping, methods, ambiguous = {}, {}, []
    humanoid = profile.get("category", "humanoid" if "LArm_Hand" in profile["bones"] else "creature") == "humanoid"
    for target in profile["bones"]:
        if target in overrides and overrides[target] is None:
            methods[target] = "rest"  # explicitly left at the reference pose
            continue
        if target in overrides:
            if overrides[target] not in source_names:
                raise ValueError(f"Mapped source bone is absent: {target} -> {overrides[target]}")
            mapping[target], methods[target] = overrides[target], "explicit"
            continue
        if target in source_names:
            mapping[target], methods[target] = target, "exact"
            continue
        candidates = lookup.get(normalized(target), [])
        method = "normalized"
        if not candidates and humanoid:
            for alias in ALIASES.get(target, ()):
                found = lookup.get(normalized(alias), [])
                if found:
                    candidates = found
                    method = "humanoid-alias"
                    break
        if len(candidates) == 1:
            mapping[target], methods[target] = candidates[0], method
        elif len(candidates) > 1:
            ambiguous.append(target)
    if ambiguous:
        raise ValueError("Ambiguous source names; provide explicit mappings: " + ", ".join(ambiguous))
    required = [b for b in ESSENTIAL if b in profile["bones"]] if humanoid else profile["bones"]
    missing = [b for b in required if b not in mapping and methods.get(b) != "rest"]
    if missing:
        raise ValueError("Missing essential mappings: " + ", ".join(missing) +
                         ". Map them, or set them to null to keep them at rest (python pipeline.py mapping makes a template).")
    return mapping, methods


def matches_native_hierarchy(source_parents, object_name, profile, mapping, methods):
    """A complete game skeleton carries absolute animation, even without bind pose."""
    names, parents = profile["bones"], profile["parents"]
    if any(name not in mapping or methods[name] not in ("exact", "normalized") for name in names):
        return False
    for index, name in enumerate(names):
        source_name = mapping[name]
        if index == 0 and source_name == object_name and source_name not in source_parents:
            continue  # Blender promotes the FBX game Root to an armature object.
        if source_name not in source_parents:
            return False
        parent = source_parents[source_name]
        expected = mapping[names[parents[index]]] if parents[index] >= 0 else None
        if parent is None and expected == object_name and object_name not in source_parents:
            parent = object_name
        if parent != expected:
            return False
    return True


def retarget(input_path, profile_path, output_path, report_path, mapping_path=None, translation_scale="auto", root_motion_source="root"):
    import bpy
    from mathutils import Matrix, Quaternion, Vector
    from profiles_manager import validate_profile

    profile = validate_profile(json.loads(Path(profile_path).read_text(encoding="utf-8-sig")))
    explicit = json.loads(Path(mapping_path).read_text(encoding="utf-8-sig")) if mapping_path else {}
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=str(input_path), use_anim=True, automatic_bone_orientation=False)
    arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    if len(arms) != 1:
        raise ValueError("Retargeting requires exactly one source armature.")
    source = arms[0]
    action = source.animation_data.action if source.animation_data else None
    if action is None or len(bpy.data.actions) != 1:
        raise ValueError("Retargeting requires one active FBX action/take.")
    names = [b.name for b in source.data.bones]
    # FBX may encode its true Root as the armature object, outside pose.bones.
    object_root = source.name in profile["bones"] and source.name not in names
    if object_root:
        names.append(source.name)
    mapping, methods = resolve_mapping(names, profile, explicit)
    bones, parents = profile["bones"], profile["parents"]
    native = matches_native_hierarchy({b.name: b.parent.name if b.parent else None for b in source.data.bones},
                                      source.name, profile, mapping, methods)
    if native and not explicit and translation_scale == "auto" and root_motion_source != "hips":
        # Havok2FBX exports can use the first animated pose as their FBX rest pose.
        # Subtracting that pose would erase the authored shoulder/wrist placement.
        # An exact native skeleton already has the required game-space transforms.
        if all(name == mapping[name] for name in bones):
            Path(output_path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(input_path, output_path)
        else:
            for name in bones:
                if mapping[name] in source.data.bones:
                    source.data.bones[mapping[name]].name = name
            if object_root:
                source.name = bones[0]
            scene = bpy.context.scene
            scene.frame_start, scene.frame_end = (math.floor(action.frame_range[0]), math.ceil(action.frame_range[1]))
            bpy.ops.object.select_all(action="DESELECT")
            source.select_set(True);bpy.context.view_layer.objects.active = source
            bpy.ops.export_scene.fbx(filepath=str(output_path), use_selection=True, object_types={"ARMATURE"},
                add_leaf_bones=False, armature_nodetype="ROOT", bake_anim_use_all_bones=True,
                bake_anim_use_nla_strips=False, bake_anim_use_all_actions=False, bake_anim_simplify_factor=0)
        report = {"valid": True, "strategy": "native_absolute", "source": str(input_path),
                  "output": str(output_path), "profile": str(profile_path), "mapping": mapping,
                  "mapping_methods": methods, "mapped_count": len(mapping), "target_bones": len(bones),
                  "frames": int(action.frame_range[1] - action.frame_range[0]) + 1,
                  "translation_scale": 1.0, "fps": bpy.context.scene.render.fps / bpy.context.scene.render.fps_base,
                  "source_to_target_basis": [[1,0,0],[0,1,0],[0,0,1]],
                  "root_motion_source_resolved": "native-root",
                  "calibration":{"strategy":"native_preserved","suggested_translation_scale":1.0},
                  "limitations": ["Native hierarchy and authored transforms preserved; no new bind-pose offset applied."]}
        Path(report_path).write_text(json.dumps(report, indent=2), encoding="utf-8")
        return report
    local_rest, world_rest = {}, {}
    for i, name in enumerate(bones):
        pose = profile["reference_pose"][i]
        q = pose["rotation"]
        local = Matrix.LocRotScale(Vector(pose["translation"]), Quaternion((q[3], *q[:3])), Vector((1, 1, 1)))
        local_rest[name] = local
        world_rest[name] = world_rest[bones[parents[i]]] @ local if parents[i] >= 0 else local
    # Keep the game root in an FBX armature object, matching the existing HCT kit.
    root_name = bones[0]
    single_bone = len(bones) == 1
    arm_data = bpy.data.armatures.new("Fallout4Retarget")
    target = bpy.data.objects.new("Fallout4Target", arm_data)
    bpy.context.collection.objects.link(target)
    bpy.context.view_layer.objects.active = target
    target.select_set(True)
    source.select_set(False)
    bpy.ops.object.mode_set(mode="EDIT")
    for i, name in (enumerate(bones) if single_bone else enumerate(bones[1:], 1)):
        edit = arm_data.edit_bones.new(name)
        edit.length = 1.0
        edit.matrix = world_rest[name]
        if parents[i] > 0:
            edit.parent = arm_data.edit_bones[bones[parents[i]]]
    bpy.ops.object.mode_set(mode="OBJECT")
    source_rest = {b.name: b.matrix_local.copy() for b in source.data.bones}
    source_rest[source.name] = Matrix.Identity(4) if object_root else source_rest.get(source.name, Matrix.Identity(4))
    alignment = Matrix.Identity(3)
    frame_bones = ("LLeg_Thigh", "RLeg_Thigh", "HEAD", "LLeg_Foot", "RLeg_Foot")
    if all(b in mapping for b in frame_bones):
        def character_basis(rests, names):
            left, right, head, lf, rf = (rests[names[b]].translation for b in frame_bones)
            up = (head - (lf + rf) * 0.5).normalized()
            lateral = right - left
            lateral = (lateral - up * lateral.dot(up)).normalized()
            if lateral.length < 0.5 or up.length < 0.5:
                raise ValueError("Cannot infer character facing from degenerate reference pose.")
            forward = up.cross(lateral).normalized()
            return Matrix((lateral, forward, up)).transposed()
        alignment = character_basis(world_rest, {b: b for b in frame_bones}) @ character_basis(source_rest, mapping).inverted()
    alignment_q = alignment.to_quaternion()
    calibration=calibrate_proportions({n:tuple(m.translation) for n,m in source_rest.items()},
                                     {n:tuple(m.translation) for n,m in world_rest.items()},mapping)
    # Match character stature in armature coordinates, rather than FBX scene units.
    if translation_scale == "auto":
        translation_scale = explicit.get("translation_scale", "auto")
    if translation_scale == "auto":
        pairs = [(a, b) for a, b in (("HEAD", "LLeg_Foot"), ("HEAD", "RLeg_Foot")) if a in mapping and b in mapping]
        ratios = [(world_rest[a].translation - world_rest[b].translation).length /
                  max((source_rest[mapping[a]].translation - source_rest[mapping[b]].translation).length, 1e-8)
                  for a, b in pairs]
        scale = calibration['suggested_translation_scale'] or (sum(ratios) / len(ratios) if ratios else 1.0)
    else:
        scale = float(translation_scale)
    if not math.isfinite(scale) or scale <= 0:
        raise ValueError("Translation scale must be finite and positive.")
    scene = bpy.context.scene
    start, end = (math.floor(action.frame_range[0]), math.ceil(action.frame_range[1]))
    if end <= start:
        raise ValueError("Source action has no duration.")
    scene.frame_start, scene.frame_end = start, end
    target.rotation_mode = "QUATERNION"
    target.name = root_name + "_Retarget"
    target.animation_data_create()
    result_action = bpy.data.actions.new("Retarget_" + action.name)
    target.animation_data.action = result_action
    max_rotation = 0.0
    # A root/hips pair absent in Mixamo is intentionally synthesized from the
    # profile: COM receives hip translation; Pelvis receives hip rotation once.
    pelvis_shared = mapping.get("COM") == mapping.get("Pelvis") and "COM" in mapping
    mapped_root_is_object = object_root and mapping.get(root_name) == source.name
    # A real animated FBX Root object already defines the actor trajectory.
    # Prefer it over hip sway; use hips only when that Root is stationary/absent.
    scene.frame_set(start)
    bpy.context.view_layer.update()
    source_initial_object = source.matrix_world.copy()
    moving_object_root = False
    if mapped_root_is_object and root_motion_source == "auto":
        for sample_frame in range(start, end + 1):
            scene.frame_set(sample_frame)
            bpy.context.view_layer.update()
            matrix = source.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world
            if max(abs(matrix[row][column] - source_initial_object[row][column])
                   for row in range(4) for column in range(4)) > 1e-5:
                moving_object_root = True
                break
    transfer_hips = root_motion_source == "hips" or (root_motion_source == "auto" and
                    (root_name not in mapping or (mapped_root_is_object and not moving_object_root)))
    if transfer_hips and "COM" not in mapping:
        if root_motion_source == "hips":
            raise ValueError("Hip root-motion extraction requires a mapped COM/hips bone.")
        transfer_hips = False
    for frame in range(start, end + 1):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        evaluated = source.evaluated_get(bpy.context.evaluated_depsgraph_get())
        object_delta = source_initial_object.inverted_safe() @ evaluated.matrix_world
        object_q = alignment_q @ object_delta.to_quaternion() @ alignment_q.inverted()
        hip_transfer = Vector((0, 0, 0))
        hips_yaw = Quaternion()
        if transfer_hips:
            hip_name = mapping["COM"]
            hip_pose, hip_rest = evaluated.pose.bones[hip_name].matrix, source_rest[hip_name]
            hip_transfer = alignment @ (hip_pose.translation - hip_rest.translation) * scale
            hip_transfer.z = 0.0
            # Automatic mode preserves gait yaw on the body. Explicit hips mode
            # additionally transfers the projected hip yaw onto the game Root.
            if root_motion_source == "hips":
                hip_delta = alignment_q @ (hip_pose.to_quaternion() @ hip_rest.to_quaternion().inverted()) @ alignment_q.inverted()
                rot = hip_delta.to_matrix()
                hips_yaw = Quaternion((0, 0, 1), math.atan2(rot[1][0], rot[0][0]))
        desired = {}
        for i, name in enumerate(bones):
            parent = bones[parents[i]] if parents[i] >= 0 else None
            rest = world_rest[name]
            mapped = mapping.get(name)
            mapped_as_object = object_root and mapped == source.name
            if mapped and not mapped_as_object:
                src_pose = evaluated.pose.bones[mapped].matrix
                src_rest = source_rest[mapped]
                delta_q = src_pose.to_quaternion() @ src_rest.to_quaternion().inverted()
                delta_q = alignment_q @ delta_q @ alignment_q.inverted()
                if name == "COM" and pelvis_shared:
                    delta_q = Quaternion()
                rotation = object_q @ delta_q @ rest.to_quaternion()
                max_rotation = max(max_rotation, abs(delta_q.angle))
            else:
                rotation = (desired[parent].to_quaternion() @ local_rest[name].to_quaternion()) if parent else rest.to_quaternion()
            if name == root_name:
                # The source armature object may carry motion; strip its static
                # import scale/orientation but preserve the animated delta.
                translation = alignment @ object_delta.translation * scale
                root_q = object_q
                if mapped and not mapped_as_object:
                    translation += alignment @ (src_pose.translation - src_rest.translation) * scale
                    root_q = rotation
                if transfer_hips:
                    # The COM channel is compensated below, preserving the
                    # world-space pose instead of applying the travel twice.
                    translation += hip_transfer
                    root_q = root_q @ hips_yaw
                mat = Matrix.LocRotScale(translation, root_q, Vector((1, 1, 1)))
                desired[name] = mat
                if single_bone:
                    pb = target.pose.bones[name]
                    basis = local_rest[name].inverted_safe() @ mat
                    pb.rotation_mode = "QUATERNION"
                    pb.location = basis.to_translation()
                    pb.rotation_quaternion = basis.to_quaternion().normalized()
                    pb.scale = (1, 1, 1)
                    pb.keyframe_insert("location", frame=frame)
                    pb.keyframe_insert("rotation_quaternion", frame=frame)
                    pb.keyframe_insert("scale", frame=frame)
                else:
                    target.matrix_world = mat
                    target.keyframe_insert("location", frame=frame)
                    target.keyframe_insert("rotation_quaternion", frame=frame)
                continue
            translation = (desired[parent] @ local_rest[name]).translation
            if mapped and name == "COM":
                translation += alignment @ (src_pose.translation - source_rest[mapped].translation) * scale
                if transfer_hips:
                    translation -= hip_transfer
            mat = Matrix.LocRotScale(translation, rotation, Vector((1, 1, 1)))
            desired[name] = mat
            pb = target.pose.bones[name]
            pb.rotation_mode = "QUATERNION"
            # Compute local channels directly. Assigning pose matrices while
            # parents await dependency-graph evaluation introduces scale drift.
            posed_local = desired[parent].inverted_safe() @ mat
            basis = local_rest[name].inverted_safe() @ posed_local
            pb.location = basis.to_translation()
            pb.rotation_quaternion = basis.to_quaternion().normalized()
            pb.scale = (1.0, 1.0, 1.0)
            pb.keyframe_insert("location", frame=frame)
            pb.keyframe_insert("rotation_quaternion", frame=frame)
            pb.keyframe_insert("scale", frame=frame)
    # Export only the newly baked rig; original input remains untouched.
    bpy.ops.object.select_all(action="DESELECT")
    source.name = "RetargetSource"
    target.name = "RetargetArmature" if single_bone else root_name
    target.select_set(True)
    bpy.context.view_layer.objects.active = target
    scene.frame_set(start)
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.fbx(filepath=str(output_path), use_selection=True, object_types={"ARMATURE"},
        add_leaf_bones=False, armature_nodetype="ROOT", use_armature_deform_only=False,
        bake_anim=True, bake_anim_use_all_bones=True, bake_anim_use_nla_strips=False,
        bake_anim_use_all_actions=False, bake_anim_force_startend_keying=True,
        bake_anim_step=1.0, bake_anim_simplify_factor=0.0)
    report = {"valid": True, "strategy": "rest_pose_delta", "source": str(input_path), "output": str(output_path),
              "profile": str(profile_path), "category": profile.get("category", "humanoid"),
              "mapping": mapping, "mapping_methods": methods,
              "mapped_count": len(mapping), "target_bones": len(bones),
              "unmapped_at_rest": [b for b in bones if b not in mapping],
              "translation_scale": scale, "frames": end - start + 1,
              "calibration":calibration,
              "root_motion_source_requested": root_motion_source,
              "root_motion_source_resolved": "hips-planar-and-yaw" if transfer_hips and root_motion_source == "hips" else "hips-planar" if transfer_hips else "root",
              "source_to_target_basis": [list(row) for row in alignment],
              "fps": scene.render.fps / scene.render.fps_base,
              "max_source_delta_rotation_radians": max_rotation,
              "limitations": ["Rest-pose delta retargeting; no contact IK or foot locking.",
                              "Extreme proportion/rest-pose differences require visual review.",
                              "Unmapped accessory and twist bones inherit their parent at rest."]}
    Path(report_path).write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("input", "profile", "output", "report"):
        parser.add_argument("--" + field, required=True)
    parser.add_argument("--mapping")
    parser.add_argument("--translation-scale", default="auto")
    parser.add_argument("--root-motion-source", choices=("auto", "root", "hips"), default="root")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        result = retarget(args.input, args.profile, args.output, args.report, args.mapping, args.translation_scale, args.root_motion_source)
        print(json.dumps({k: result[k] for k in ("valid", "mapped_count", "target_bones", "frames", "translation_scale")}))
    except Exception as exc:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(json.dumps({"valid": False, "error": str(exc)}, indent=2), encoding="utf-8")
        raise


if __name__ == "__main__":
    main()
