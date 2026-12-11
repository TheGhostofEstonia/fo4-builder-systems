"""Saved-copy creature authoring. Export/template operations require background Blender."""
from pathlib import Path, PurePosixPath
import argparse
import hashlib
import json
import math
import re
import sys
import uuid

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def clip_path(value):
    """A portable donor-relative clip path, without an optional FBX/HKX suffix."""
    text = str(value).replace("\\", "/")
    if text.lower().endswith((".fbx", ".hkx")):
        text = text[:-4]
    parts = text.split("/")
    reserved = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}
    if len(text) > 240 or not parts or any(not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_-]{0,79}", p) or p.lower() in reserved for p in parts):
        raise ValueError("Use a donor-relative clip path with ASCII letters, numbers, underscores and hyphens; no traversal or absolute paths")
    return PurePosixPath(*parts).as_posix()


def action_curves(action):
    """Support legacy and Blender 4.4+/5.x layered Actions without changing them."""
    found = []
    for curve in getattr(action, "fcurves", ()):
        found.append(curve)
    for layer in getattr(action, "layers", ()):
        for strip in layer.strips:
            for bag in getattr(strip, "channelbags", ()):
                found.extend(bag.fcurves)
    return list({curve.as_pointer(): curve for curve in found}.values())


def action_specs(actions):
    result, names = [], set()
    for action in actions:
        if isinstance(action, dict):
            name, clip = action["action"], action["clip"]
        else:
            name, clip = str(action), str(action)
        clip = clip_path(clip)
        if clip.casefold() in names:
            raise ValueError("Two selected Actions would write the same clip path")
        names.add(clip.casefold())
        result.append({"action": name, "clip": clip})
    if len(result) > 256:
        raise ValueError("Select at most 256 Actions per export")
    return result


def validate_selection(armature, meshes, actions=()):
    """Read-only validation. Never changes frames, selection, poses or datablocks."""
    errors, warnings, mesh_rows, action_rows = [], [], [], []
    report = {"valid": False, "errors": errors, "warnings": warnings, "meshes": mesh_rows, "actions": action_rows,
              "units": "Authored game units; no automatic scaling", "physical_skeleton_generated": False}
    if armature is None or armature.type != "ARMATURE":
        errors.append("Choose one armature")
        return report
    bones = armature.data.bones
    names = {b.name for b in bones}
    report.update(armature=armature.name, bones=len(bones))
    if not bones or len(bones) > 1024 or sum(b.parent is None for b in bones) != 1:
        errors.append("The rig needs one root and between 1 and 1024 bones")
    def finite(matrix):
        return all(math.isfinite(v) for row in matrix for v in row)
    if not finite(armature.matrix_world) or any(abs(armature.matrix_world[r][c] - (1 if r == c else 0)) > .001 for r in range(4) for c in range(4)):
        errors.append("Apply armature translation, rotation and scale before exporting")
    for bone in bones:
        if not finite(bone.matrix_local) or any(abs(v - 1) > .001 for v in bone.matrix_local.to_scale()):
            errors.append("Bone rest transforms must be finite with unit scale: " + bone.name)
    meshes = list(meshes)
    if not meshes or len(meshes) > 128 or len({m.name for m in meshes}) != len(meshes):
        errors.append("Choose between 1 and 128 distinct skinned meshes")
    for mesh in meshes:
        if mesh.type != "MESH":
            errors.append("Only mesh objects can be selected as skin: " + mesh.name)
            continue
        if not finite(mesh.matrix_world) or mesh.matrix_world.determinant() <= 0 or any(abs(v - 1) > .001 for v in mesh.matrix_world.to_scale()):
            errors.append("Apply finite, positive unit object scale on mesh: " + mesh.name)
        modifiers = [m for m in mesh.modifiers if m.type == "ARMATURE"]
        if len(modifiers) != 1 or modifiers[0].object != armature:
            errors.append("Mesh must have exactly one Armature modifier targeting the chosen rig: " + mesh.name)
        if any(m.type != "ARMATURE" and m.show_viewport for m in mesh.modifiers):
            errors.append("Apply other visible mesh modifiers on an authoring copy first; export does not silently bake them: " + mesh.name)
        if not mesh.data.vertices or not mesh.data.polygons or len(mesh.data.vertices) > 2000000:
            errors.append("Mesh must contain finite geometry within the 2-million-vertex export bound: " + mesh.name)
        if not mesh.data.uv_layers:
            errors.append("Mesh needs a UV map: " + mesh.name)
        if not mesh.data.materials or any(slot is None for slot in mesh.data.materials):
            errors.append("Assign a material to every mesh material slot: " + mesh.name)
        if any(p.material_index >= len(mesh.data.materials) for p in mesh.data.polygons):
            errors.append("Mesh has an invalid material index: " + mesh.name)
        for material in mesh.data.materials:
            if material and material.use_nodes:
                for node in material.node_tree.nodes:
                    image = getattr(node, "image", None)
                    if image is None:
                        continue
                    if image.source == "FILE" and not image.packed_file:
                        import bpy
                        if not image.filepath or not Path(bpy.path.abspath(image.filepath)).is_file():
                            errors.append("Missing material image file: " + image.name)
                    elif image.packed_file or image.source == "GENERATED":
                        warnings.append("Export/sync packed or generated image through the texture pipeline and attach its game files via data_files: " + image.name)
        unweighted, unnormalized, excess, nonfinite, maximum = 0, 0, 0, 0, 0
        groups = {g.index: g.name for g in mesh.vertex_groups}
        for vertex in mesh.data.vertices:
            if not all(math.isfinite(v) for v in vertex.co):
                nonfinite += 1
            weights = [g.weight for g in vertex.groups if groups.get(g.group) in names and g.weight > 0]
            if any(not math.isfinite(g.weight) or g.weight < 0 for g in vertex.groups):
                nonfinite += 1
            maximum = max(maximum, len(weights))
            if sum(weights) <= 1e-6:
                unweighted += 1
            elif abs(sum(weights) - 1) > .01:
                unnormalized += 1
            if len(weights) > 4:
                excess += 1
        for count, issue in ((unweighted, "unweighted vertices"), (unnormalized, "vertices with unnormalized bone weights"),
                             (excess, "vertices exceeding four bone influences"), (nonfinite, "nonfinite geometry/weights")):
            if count:
                errors.append(f"{mesh.name}: {count} {issue}; correct them before export")
        mesh_rows.append({"name": mesh.name, "vertices": len(mesh.data.vertices), "polygons": len(mesh.data.polygons),
                          "max_influences": maximum, "material_slots": len(mesh.data.materials)})
    for action in actions:
        curves = action_curves(action)
        start, end = action.frame_range
        if not curves or not all(math.isfinite(v) for v in (start, end)) or end - start < 2 or end - start > 36000:
            errors.append("Action needs keyed motion spanning 3–36001 frames: " + action.name)
        if len(getattr(action, "slots", ())) > 1:
            errors.append("Export one rig slot per Action; split multi-object Actions first: " + action.name)
        for curve in curves:
            match = re.match(r'^pose\.bones\["((?:\\.|[^"])*)"\]', curve.data_path)
            if match:
                name = json.loads('"' + match.group(1) + '"')
                if name not in names:
                    errors.append("Action targets a missing bone: " + name)
            elif curve.data_path not in ("location", "rotation_euler", "rotation_quaternion", "scale"):
                warnings.append("Review custom animation channel: " + curve.data_path)
            if any(not all(math.isfinite(v) for v in (*key.co, *key.handle_left, *key.handle_right)) for key in curve.keyframe_points):
                errors.append("Action contains nonfinite keyframes: " + action.name)
        action_rows.append({"name": action.name, "frames": [float(start), float(end)], "channels": len(curves)})
    warnings.append("Model/skeleton/FBX exports do not create a physical Skeleton.nif, controller, ragdoll or native CK actor data")
    report["valid"] = not errors
    return report


def _background():
    import bpy
    if not bpy.app.background:
        raise ValueError("Export/template preparation must run in isolated background Blender from a saved copy")
    return bpy


def _paths(project_path):
    from creature_project import read_project
    from pipeline import game_directory
    path = Path(project_path).resolve()
    raw = read_project(path)
    if path.is_relative_to((game_directory() / "Data").resolve()):
        raise ValueError("Author creature projects outside game Data")
    receipt = (path.parent / raw["model_receipt"]).resolve()
    animations = (path.parent / raw["animations"]).resolve()
    for output in (receipt, animations):
        if not output.is_relative_to(path.parent) or output.is_relative_to((game_directory() / "Data").resolve()):
            raise ValueError("Creature export paths must remain inside their project and outside game Data")
    if receipt.suffix.lower() != ".json" or receipt == path:
        raise ValueError("Choose a separate JSON model receipt path")
    return path, raw, receipt, animations


def export_creature(project_path, source, armature_name, mesh_names, actions=(), expected_project_sha256=None, emit=print):
    """Export an immutable saved source; publish all files in one backed-up transaction."""
    bpy = _background()
    from installation import digest, transact, write
    from blender_model_export import export as export_model
    from production_build import lock
    project, raw, receipt_path, animation_dir = _paths(project_path)
    source = Path(source).resolve()
    if not source.is_file() or source.suffix.lower() != ".blend":
        raise ValueError("Choose an existing saved-copy .blend source")
    if expected_project_sha256 and digest(project) != expected_project_sha256:
        raise ValueError("Creature project changed after the export was requested; nothing was exported")
    project_hash, source_hash = digest(project), digest(source)
    specs = action_specs(actions)
    job = project.parent / ".creature-jobs" / uuid.uuid4().hex
    job.mkdir(parents=True)
    with lock(project.parent / ".creature-export.lock"):
        bpy.ops.wm.open_mainfile(filepath=str(source))
        arm = bpy.data.objects.get(armature_name)
        meshes = [bpy.data.objects.get(name) for name in mesh_names]
        if any(m is None for m in meshes):
            raise ValueError("A selected mesh is absent from the saved source")
        chosen = [bpy.data.actions.get(item["action"]) for item in specs]
        if any(a is None for a in chosen):
            raise ValueError("A selected Action is absent from the saved source")
        report = validate_selection(arm, meshes, chosen)
        fps = bpy.context.scene.render.fps / bpy.context.scene.render.fps_base
        if abs(fps - 30) > .001:
            report["errors"].append("Creature exports require 30 fps; change the source scene rate explicitly")
            report["valid"] = False
        write(job / "validation.json", json.dumps(report, indent=2).encode())
        if not report["valid"]:
            raise ValueError("; ".join(report["errors"][:12]))
        config = {"source": str(source), "output": str(job / "assets"), "armature": armature_name,
                  "meshes": mesh_names, "profile": raw["id"].lower(), "category": "creature"}
        config_path = job / "model.json"
        write(config_path, json.dumps(config, indent=2).encode())
        model = export_model(config_path)  # Reopens only the saved copy in this background process.
        arm = bpy.data.objects[armature_name]
        for obj in bpy.context.selected_objects:
            obj.select_set(False)
        arm.select_set(True)
        bpy.context.view_layer.objects.active = arm
        arm.animation_data_create()
        changes, clips = {}, []
        for spec in specs:
            action = bpy.data.actions[spec["action"]]
            arm.animation_data.action = action
            if getattr(action, "slots", None):
                arm.animation_data.action_slot = action.slots[0]
            scene = bpy.context.scene
            scene.frame_start, scene.frame_end = math.floor(action.frame_range[0]), math.ceil(action.frame_range[1])
            scene.frame_set(scene.frame_start)
            staged = job / "animations" / (spec["clip"] + ".fbx")
            staged.parent.mkdir(parents=True, exist_ok=True)
            result = bpy.ops.export_scene.fbx(filepath=str(staged), use_selection=True, object_types={"ARMATURE"},
                global_scale=1, add_leaf_bones=False, armature_nodetype="ROOT", use_armature_deform_only=False,
                bake_anim=True, bake_anim_use_all_bones=True, bake_anim_use_nla_strips=False,
                bake_anim_use_all_actions=False, bake_anim_force_startend_keying=True, bake_anim_step=1, bake_anim_simplify_factor=0)
            if "CANCELLED" in result or not staged.is_file() or staged.stat().st_size < 64:
                raise ValueError("FBX export failed: " + action.name)
            target = animation_dir / (spec["clip"] + ".fbx")
            changes[target] = staged.read_bytes()
            # An explicit empty sidecar prevents stale donor/user events from surviving a re-export.
            markers = list(scene.timeline_markers) + list(getattr(action, "pose_markers", ()))
            events = sorted(({"time": round((m.frame - scene.frame_start) / fps, 6), "text": m.name.strip()}
                for m in markers if scene.frame_start <= m.frame <= scene.frame_end and m.name.strip()), key=lambda e: e["time"])
            changes[target.with_suffix(".annotations.json")] = json.dumps({"fps": fps, "annotations": events}, indent=2).encode()
            clips.append({**spec, "file": str(target), "sha256": digest(staged), "frames": [scene.frame_start, scene.frame_end]})
        assets = receipt_path.parent
        staged_assets = Path(config["output"])
        for file in staged_assets.rglob("*"):
            if file.is_file() and file.name != "model-export.json":
                changes[assets / file.relative_to(staged_assets)] = file.read_bytes()
        for key in ("model", "skeleton", "profile"):
            model[key] = str(assets / Path(model[key]).relative_to(staged_assets))
        # The profile is a published asset too: it must never retain a reference
        # to a disposable export-job skeleton after its own path is rebased.
        skeleton_target, profile_target = Path(model["skeleton"]), Path(model["profile"])
        profile = json.loads(changes[profile_target].decode("utf-8-sig"))
        skeleton_hash = hashlib.sha256(changes[skeleton_target]).hexdigest()
        if profile.get("reference_sha256") != skeleton_hash or model["skeleton_sha256"] != skeleton_hash:
            raise ValueError("The staged profile/skeleton hashes disagree; nothing was published")
        profile["reference_path"], profile["reference_sha256"] = str(skeleton_target), skeleton_hash
        changes[profile_target] = json.dumps(profile, indent=2).encode("utf-8")
        model["profile_sha256"] = hashlib.sha256(changes[profile_target]).hexdigest()
        model["source"] = str(source)
        changes[receipt_path] = json.dumps(model, indent=2).encode()
        if digest(project) != project_hash or digest(source) != source_hash:
            raise ValueError("The project or saved source changed during export; staged files were not published")
        if project in changes or source in changes:
            raise ValueError("Export destinations overlap the source or project descriptor")
        publication = transact(changes, project.parent / ".creature-history", "creature-authoring-export")
        published_profile = json.loads(profile_target.read_text(encoding="utf-8-sig"))
        if Path(published_profile["reference_path"]).resolve() != skeleton_target.resolve() or published_profile["reference_sha256"] != digest(skeleton_target) or model["profile_sha256"] != digest(profile_target):
            raise ValueError("Published profile readback does not match its final skeleton")
        result = {"project": str(project), "project_sha256": project_hash, "source": str(source), "source_sha256": source_hash,
                  "model_receipt": str(receipt_path), "model": model, "clips": clips, "validation": report,
                  "publication_receipt": publication["receipt"], "physical_skeleton_generated": False,
                  "native_records_written": False, "gameplay_verified": False}
        write(job / "creature-export.json", json.dumps(result, indent=2).encode())
        write(project.parent / "last-creature-export.json", json.dumps(result, indent=2).encode())
        emit("Creature assets exported; use the Creature Workbench to check attachments before staging native data")
        return result


def create_donor_template(project_path):
    """Create an explicit blockmesh rig exercise on the donor's exact rest skeleton."""
    bpy = _background()
    from mathutils import Matrix, Quaternion, Vector
    from pipeline import nifly_directory
    from creature import actor_files
    from ba2_assets import extract
    from installation import digest, write
    project, raw, _, _ = _paths(project_path)
    donor = raw["donor"]["folder"]
    target = project.parent / "templates" / (donor + "-authoring.blend")
    if target.exists():
        raise ValueError("Template already exists; import it or choose a new project instead of overwriting edits")
    target.parent.mkdir(parents=True, exist_ok=True)
    files = actor_files(donor)
    archive, entry = files["characterassets/skeleton.hkx"]
    skeleton_path = extract(archive, entry, target.with_suffix(".donor.hkx"))
    sys.path.insert(0, str(nifly_directory()))
    from io_scene_nifly.hkx.anim_fo4 import load_fo4_skeleton
    skeleton = load_fo4_skeleton(str(skeleton_path))
    if skeleton is None:
        raise ValueError("The donor has no readable FO4 skeleton")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = raw["id"] + "_CreatureTemplate"
    collection = bpy.data.collections.new(raw["id"] + "_Creature")
    scene.collection.children.link(collection)
    rig = bpy.data.objects.new(raw["id"] + "_Rig", bpy.data.armatures.new("ExactDonorRig"))
    collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    rig["PYN_HKX_BONES"] = ";".join(skeleton.bones)
    rig["PYN_HKX_GAME"] = "FO4"
    world = []
    for i, pose in enumerate(skeleton.reference_pose):
        q = pose.rotation
        local = Matrix.LocRotScale(Vector(pose.translation), Quaternion((q[3], *q[:3])), Vector(pose.scale))
        world.append(world[skeleton.parents[i]] @ local if skeleton.parents[i] >= 0 else local)
    bpy.ops.object.mode_set(mode="EDIT")
    for i, name in enumerate(skeleton.bones):
        bone = rig.data.edit_bones.new(name)
        bone.length = 2
        bone.matrix = world[i]
        if skeleton.parents[i] >= 0:
            bone.parent = rig.data.edit_bones[skeleton.bones[skeleton.parents[i]]]
    bpy.ops.object.mode_set(mode="OBJECT")
    vertices, faces, assignments = [], [], []
    for i, name in enumerate(skeleton.bones):
        if i == 0:
            continue
        head = world[i].translation
        children = [j for j, parent in enumerate(skeleton.parents) if parent == i]
        tail = world[children[0]].translation if children else head + world[i].to_3x3() @ Vector((0, 2, 0))
        direction = tail - head
        length = max(direction.length, 1)
        rotation = Vector((0, 1, 0)).rotation_difference(direction.normalized() if direction.length > 1e-5 else Vector((0, 1, 0)))
        radius = min(4, max(1, length * .18))
        start = len(vertices)
        for x, y, z in ((-1,0,-1),(1,0,-1),(1,1,-1),(-1,1,-1),(-1,0,1),(1,0,1),(1,1,1),(-1,1,1)):
            vertices.append(tuple(head + rotation @ Vector((x * radius, y * length, z * radius))))
        faces.extend(tuple(start + k for k in face) for face in ((0,3,2,1),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)))
        assignments.append((name, list(range(start, start + 8))))
    data = bpy.data.meshes.new("WeightedBlockmesh")
    data.from_pydata(vertices, [], faces)
    data.update()
    mesh = bpy.data.objects.new(raw["id"] + "_Blockmesh", data)
    collection.objects.link(mesh)
    for name, indices in assignments:
        mesh.vertex_groups.new(name=name).add(indices, 1, "REPLACE")
    modifier = mesh.modifiers.new("Exact donor skin", "ARMATURE")
    modifier.object = rig
    material = bpy.data.materials.new("CreatureTemplateMaterial")
    material.use_nodes = True
    data.materials.append(material)
    uv = data.uv_layers.new(name="UVMap")
    for polygon in data.polygons:
        for loop, value in zip(polygon.loop_indices, ((0,0),(1,0),(1,1),(0,1))):
            uv.data[loop].uv = value
    clips = sorted(k[len("animations/"):-4] for k in files if k.startswith("animations/") and k.endswith(".hkx"))
    candidates = [next((k for k in clips if "idle" in k), clips[0]), next((k for k in clips if "walkforward" in k), clips[-1])]
    if candidates[0] == candidates[1]:
        raise ValueError("The donor needs distinct idle/walk clips for the template")
    rig.animation_data_create()
    bone_name = next((n for n in skeleton.bones if n.lower() == "pelvis"), skeleton.bones[1])
    actions = []
    for index, clip in enumerate(candidates):
        action = bpy.data.actions.new("TemplateIdle" if index == 0 else "TemplateWalk")
        action.use_fake_user = True
        action["fap_clip_path"] = clip
        rig.animation_data.action = action
        bone = rig.pose.bones[bone_name]
        bone.rotation_mode = "XYZ"
        for frame in range(1, 32, 5):
            bone.rotation_euler = (math.sin((frame - 1) / 30 * math.tau) * (.025 if index == 0 else .1), 0, 0)
            bone.keyframe_insert("rotation_euler", frame=frame)
        actions.append({"action": action.name, "clip": clip_path(clip)})
    rig.animation_data.action = bpy.data.actions[actions[0]["action"]]
    scene.render.fps = 30
    scene.frame_start, scene.frame_end = 1, 31
    scene.frame_set(1)
    mesh.select_set(True)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.wm.save_as_mainfile(filepath=str(target))
    result = {"template": str(target), "template_sha256": digest(target), "donor_skeleton": str(skeleton_path),
              "armature": rig.name, "meshes": [mesh.name], "actions": actions, "bones": len(skeleton.bones),
              "scope": "Weighted blockmesh and two short rig exercises on an unchanged donor skeleton; not production locomotion or a new physical skeleton"}
    write(target.with_suffix(".json"), json.dumps(result, indent=2).encode())
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    export = sub.add_parser("export")
    export.add_argument("job")
    template = sub.add_parser("template")
    template.add_argument("project")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    if args.command == "template":
        result = create_donor_template(args.project)
    else:
        job = json.loads(Path(args.job).read_text(encoding="utf-8-sig"))
        result = export_creature(**job)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
