"""Checkbox-driven, non-destructive static collision for Fallout 4/PyNifly."""

bl_info = {
    "name": "Fallout 4 Auto Collision",
    "author": "Taavi / Codex",
    "version": (1, 2, 0),
    "blender": (4, 1, 0),
    "location": "Properties > Object > Fallout 4 Auto Collision",
    "description": "Generate reduced, full-detail or convex-piece static collision and export through PyNifly, optionally as object LOD",
    "category": "Object",
}

import importlib
import json
import math
import os
from pathlib import Path
import tempfile
import textwrap
from contextlib import contextmanager

import bpy
import bmesh
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, PointerProperty, StringProperty
from bpy_extras.io_utils import ExportHelper
from mathutils import Matrix

from . import lod, reduce, post_export

MIN_PYNIFLY = (28, 0, 0)
OWNER = "f4ac_source"
LINK = "pynCollisionTarget"
_updating = set()


def exporter_module():
    """Find an enabled legacy or extension installation without importing others."""
    import sys
    for name, module in tuple(sys.modules.items()):
        if (name == "io_scene_nifly" or name.endswith(".io_scene_nifly")) and module:
            if tuple(getattr(module, "bl_info", {}).get("version", ())) >= MIN_PYNIFLY:
                if hasattr(bpy.types.Object, "pyn_fo4phys") and hasattr(bpy.types.Object, "pyn_bsxflags"):
                    return module
    return None


def generated_for(source):
    # Object pointers survive renames and avoid duplicate-name/UUID ownership mistakes.
    return [o for o in bpy.data.objects
            if getattr(o, OWNER, None) == source]


def delete_object(obj):
    mesh = obj.data if obj.type == 'MESH' else None
    bpy.data.objects.remove(obj, do_unlink=True)
    if mesh and mesh.users == 0:
        bpy.data.meshes.remove(mesh)


def check_source(source, context):
    if not source or source.type != 'MESH' or source.get("pynRigidBody"):
        raise ValueError("Select a visible mesh, not a collision object")
    if getattr(source, OWNER, None):
        raise ValueError("Select the original mesh")
    if source.library or source.override_library or source.data.library:
        raise ValueError("Make the object and mesh local before generating collision")
    if context.mode != 'OBJECT':
        raise ValueError("Switch to Object Mode first")
    if source.data.shape_keys or any(m.type == 'ARMATURE' for m in source.modifiers):
        raise ValueError("Static meshes only: skinned meshes and shape keys are unsupported")
    if source.rigid_body:
        raise ValueError("Remove Blender rigid-body physics from the visible mesh; this tool creates static FO4 collision")
    node = source
    while node:
        anim = node.animation_data
        if anim and (anim.action or anim.drivers or anim.nla_tracks):
            raise ValueError("Animated objects/parents are unsupported; use a static mesh")
        node = node.parent
    if abs(source.matrix_world.determinant()) < 1e-12:
        raise ValueError("Zero scale cannot produce valid collision")
    ours = set(generated_for(source))
    target = source.get(LINK)
    # An owned collider may have been renamed since the last export link was set.
    if target and bpy.data.objects.get(target) not in ours and (bpy.data.objects.get(target) or not ours):
        raise ValueError("Mesh already has a PyNifly collision link; remove it explicitly first")
    if any(c.type == 'COPY_TRANSFORMS' and c.target for c in source.constraints):
        raise ValueError("Mesh has a Copy Transforms constraint; resolve its collision/transform link first")
    for obj in bpy.data.objects:
        if obj not in ours and (obj.rigid_body or obj.get('pynCollisionBlockname')):
            if any(c.type == 'COPY_TRANSFORMS' and c.target == source for c in obj.constraints):
                raise ValueError("Mesh already has a following collision; remove it explicitly first")
    if source.instance_type != 'NONE':
        raise ValueError("Make instances real first")
    if any(i.is_instance and i.parent and i.parent.original == source
           for i in context.evaluated_depsgraph_get().object_instances):
        raise ValueError("Realize geometry instances before generating collision")


def evaluated_mesh(source, context):
    obj = source.evaluated_get(context.evaluated_depsgraph_get())
    return bpy.data.meshes.new_from_object(
        obj, preserve_all_data_layers=True, depsgraph=context.evaluated_depsgraph_get())


def clean_and_triangulate(mesh, planar_angle):
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        if not bm.faces:
            raise ValueError("Mesh has no faces")
        if any(not all(math.isfinite(v) for v in vert.co) for vert in bm.verts):
            raise ValueError("Mesh has non-finite coordinates")
        # Dissolve planar interior edges only. Boundary loops (doorways/holes) remain.
        if planar_angle > 0:
            bmesh.ops.dissolve_limit(bm, angle_limit=planar_angle,
                                    use_dissolve_boundaries=False,
                                    verts=list(bm.verts), edges=list(bm.edges),
                                    delimit={'NORMAL'})
        bmesh.ops.triangulate(bm, faces=list(bm.faces))
        bad = [f for f in bm.faces if f.calc_area() <= 1e-14]
        if bad:
            bmesh.ops.delete(bm, geom=bad, context='FACES_ONLY')
        loose = [v for v in bm.verts if not v.link_faces]
        if loose:
            bmesh.ops.delete(bm, geom=loose, context='VERTS')
        if not bm.faces:
            raise ValueError("No usable triangles remain")
        bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
        bm.to_mesh(mesh)
        mesh.update()
    finally:
        bm.free()


def shaped_collider(full, settings, context):
    """Turn the cleaned full-detail mesh into the collider for the chosen mode.

    Returns (mesh, report). FULL returns full itself. REDUCED and CONVEX return new
    mesh data and leave full for the caller to free.
    """
    report = {'mode': settings.mode, 'source_triangles': len(full.polygons)}
    if settings.mode == 'FULL':
        return full, report
    error = settings.max_deviation
    full_bvh = reduce.mesh_bvh(full)
    probe = reduce.OpeningProbe(full, full_bvh, error)
    report['openings_probed'] = probe.openings
    if settings.mode == 'REDUCED':
        mesh, info = reduce.reduced_mesh(full, context, error, settings.voxel_proxy, probe, full_bvh,
                                         lambda m: clean_and_triangulate(m, 0.0))
        info.pop('passed')
    else:
        backend = reduce.decomposition_backend()
        hulls = reduce.convex_hulls(full, settings.max_hulls, error, backend)
        if not hulls:
            raise ValueError("Convex decomposition produced no pieces")
        mesh = reduce.merge_hulls(full.name + '_hulls', hulls)
        clean_and_triangulate(mesh, 0.0)
        bvh = reduce.mesh_bvh(mesh)
        blocked, leaks = probe.check(bvh)
        # One-sided: overlapping pieces leave internal faces that are far from the source by
        # design. How much the pieces fill concave gaps shows up in the opening probe instead.
        info = {'method': backend, 'hulls': len(hulls),
                'max_deviation': reduce.distance_to(reduce.surface_samples(full), bvh),
                'deviation_measure': 'source to collider', 'blocked_openings': blocked, 'leaks': leaks}
    info['max_deviation'] = round(info['max_deviation'], 4)
    report.update(info)
    return mesh, report


def summary(report, triangles, budget):
    """One status line: triangle count against the budget, then what the checks found."""
    parts = [f"{triangles:,} triangles ({100 * triangles / budget:.0f}% of {budget:,} budget"
             + (", OVER BUDGET)" if triangles > budget else ")")]
    if report['mode'] != 'FULL':
        measure = "source-to-collider distance" if report.get('deviation_measure') else "deviation"
        parts.append(f"from {report['source_triangles']:,}, {report['method']}, "
                     f"max {measure} {report['max_deviation']:g}")
        if report.get('hulls'):
            parts.append(f"{report['hulls']} convex pieces")
        if report['blocked_openings'] or report['leaks']:
            parts.append(f"WARNING: {report['blocked_openings']} of {report['openings_probed']} clear probe "
                         f"rays blocked, {report['leaks']} rays leak through walls")
        else:
            parts.append(f"all {report['openings_probed']} clear probe rays stay clear, no leaks")
    return "; ".join(parts) + ". Rebuild after mesh edits."


def rebuild(source, context):
    """Prepare first; replace only this source's generated object after success."""
    check_source(source, context)
    settings = source.f4ac
    previous = generated_for(source)
    mesh = evaluated_mesh(source, context)
    collision = None
    try:
        clean_and_triangulate(mesh, settings.planar_angle)
        shaped, report = shaped_collider(mesh, settings, context)
        if shaped is not mesh:
            bpy.data.meshes.remove(mesh)
            mesh = shaped
        collision = bpy.data.objects.new(source.name + "_FO4Collision", mesh)
        context.scene.collection.objects.link(collision)
        triangles = len(mesh.polygons)
        if triangles > settings.triangle_limit:
            raise ValueError(f"{triangles:,} triangles exceeds limit {settings.triangle_limit:,}; "
                             "use Reduced mode, a larger Max Deviation or a simpler source")
        collision.parent = source
        collision.matrix_parent_inverse = Matrix.Identity(4)
        collision.matrix_basis = Matrix.Identity(4)
        collision.display_type = 'WIRE'
        collision.show_in_front = True
        collision.hide_render = True
        collision.hide_select = True
        collision.color = (0.1, 0.8, 0.3, 1.0)
        setattr(collision, OWNER, source)
        collision['pynRigidBody'] = 'bhkPhysicsSystem'
        collision['pynCollisionShapeType'] = 'compressed_mesh'
        collision['pynCollisionRadius'] = 0.0
        collision['pynPhysGravityFactor'] = 0.0
        collision['f4ac_static'] = True
        # No Blender rigid body needed: PyNifly treats a missing body as static.
        module = exporter_module()
        if module:
            props = importlib.import_module(module.__name__ + '.nif.pyn_props')
            props.set_group(collision, 'pyn_fo4phys', filter_hex='1',
                            gravity_factor=0.0, collision_radius=0.0)
        for obj in previous:
            delete_object(obj)
        source[LINK] = collision.name
        settings.triangles = triangles
        report['triangles'] = triangles
        report['budget'] = settings.triangle_budget
        settings.report = json.dumps(report)
        settings.status = summary(report, triangles, settings.triangle_budget)
        return collision
    except Exception:
        if collision:
            delete_object(collision)
        elif mesh.users == 0:
            bpy.data.meshes.remove(mesh)
        raise


def remove_generated(source):
    objects = generated_for(source)
    link = source.get(LINK)
    if link in {obj.name for obj in objects} or (objects and link and bpy.data.objects.get(link) is None):
        del source[LINK]
    for obj in objects:
        delete_object(obj)
    source.f4ac.triangles = 0


def checkbox_changed(self, context):
    source = self.id_data
    key = source.as_pointer()
    if key in _updating:
        return
    _updating.add(key)
    try:
        if self.enabled:
            rebuild(source, context)
        else:
            remove_generated(source)
            self.status = "Collision disabled"
    except Exception as exc:
        self.status = str(exc)
        self.enabled = bool(generated_for(source))
        print("Fallout 4 Auto Collision:", exc)
    finally:
        _updating.discard(key)


class F4AC_Settings(bpy.types.PropertyGroup):
    enabled: BoolProperty(name="Automatic Collision", default=False,
                          description="Generate concave static collision now; uncheck to remove generated collision",
                          update=checkbox_changed)
    mode: EnumProperty(name="Collider", default='REDUCED', items=(
        ('REDUCED', "Reduced", "Fewest triangles within Max Deviation that keep every probed opening"),
        ('FULL', "Full detail", "Every evaluated source triangle"),
        ('CONVEX', "Convex pieces", "Convex decomposition merged into one mesh; fills concave gaps")))
    max_deviation: FloatProperty(name="Max Deviation", default=2.0, min=0.01, soft_max=50.0,
                                 description="Largest allowed distance between collider and source, in NIF units "
                                             "(about 1.4 cm per unit at 70 units per meter)")
    voxel_proxy: BoolProperty(name="Voxel Proxy for Closed Meshes", default=True,
                              description="Also try a voxel remesh shrink-wrapped back onto watertight sources; "
                                          "the smaller valid result wins")
    max_hulls: IntProperty(name="Max Pieces", default=24, min=1, max=256,
                           description="Upper limit on convex pieces in Convex mode")
    triangle_budget: IntProperty(name="Triangle Budget", default=4000, min=12, max=250000,
                                 description="Soft target reported after each rebuild; exceeding it only warns")
    planar_angle: FloatProperty(name="Planar Cleanup", default=0.0, min=0.0,
                                max=math.radians(5), subtype='ANGLE',
                                description="Optional planar edge cleanup; zero preserves all source triangles")
    triangle_limit: IntProperty(name="Triangle Limit", default=50000, min=12, max=250000,
                                description="Refuse oversized collision instead of silently losing detail")
    lod: EnumProperty(name="Also Export as LOD", default='0', items=[('0', "No LOD", "Mesh is not used as object LOD")] + [
        (str(n), f"LOD{n} ({text})", f"The original mesh is also this object's distant LOD, visible up to {text}")
        for n, text in lod.PRESETS.items()])
    triangles: IntProperty(options={'HIDDEN'})
    status: StringProperty(default="Check Automatic Collision to generate", options={'HIDDEN'})
    report: StringProperty(default="", options={'HIDDEN'})


class F4AC_OT_rebuild(bpy.types.Operator):
    bl_idname = "object.f4ac_rebuild"
    bl_label = "Rebuild Collision"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        try:
            source = context.object
            if not source or not source.f4ac.enabled:
                raise ValueError("Enable Automatic Collision first")
            rebuild(source, context)
        except Exception as exc:
            if context.object:
                context.object.f4ac.status = str(exc)
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


def export_nif(source, context, filepath, visible=None):
    """Export isolated evaluated copies, leaving source materials/properties untouched.

    visible: optional object exported as the visible mesh instead of source (for example a
    baked game copy). Collision is always built from source.
    """
    module = exporter_module()
    if not module:
        raise ValueError("Enable a compatible PyNifly with native Fallout 4 physics before exporting")
    if not source.f4ac.enabled:
        raise ValueError("Enable Automatic Collision first")
    # Export always refreshes geometry; stale collisions cannot silently ship.
    collision = rebuild(source, context)
    path = Path(bpy.path.abspath(filepath)).resolve()
    if path.suffix.lower() != '.nif':
        raise ValueError("Choose a .nif filename")
    if not path.parent.is_dir():
        raise ValueError("Choose an existing output folder")
    selected = list(context.selected_objects)
    active = context.view_layer.objects.active
    copies = []
    temp_path = None
    try:
        for original in (visible or source, collision):
            mesh = evaluated_mesh(original, context)
            mesh.transform(original.matrix_world)
            if original.matrix_world.determinant() < 0:
                mesh.flip_normals()
            mesh.update()
            duplicate = original.copy()
            duplicate.data = mesh
            copies.append(duplicate)
            duplicate.parent = None
            duplicate.constraints.clear()
            duplicate.modifiers.clear()
            duplicate.animation_data_clear()
            duplicate.matrix_world = Matrix.Identity(4)
            context.scene.collection.objects.link(duplicate)
            duplicate.hide_set(False)
            duplicate.hide_select = False
        visual, physics = copies
        # FO4 collision belongs on a NiNode. A collision attached straight to a
        # BSTriShape is not retained by the tested PyNifly native writer.
        root = bpy.data.objects.new(source.name + '_Root', None)
        copies.append(root)
        context.scene.collection.objects.link(root)
        root['pynRoot'] = True
        root['pynBlockName'] = 'BSFadeNode'
        root[LINK] = physics.name
        if LINK in visual:
            del visual[LINK]
        visual.parent = root
        # Do not carry a link back to the real source on temporary physics data.
        setattr(physics, OWNER, None)
        props = importlib.import_module(module.__name__ + '.nif.pyn_props')
        props.set_group(physics, 'pyn_fo4phys', filter_hex='1',
                        gravity_factor=0.0, collision_radius=0.0)
        bsx = bpy.data.objects.new('BSXFlags_AutoCollision', None)
        copies.append(bsx)
        context.scene.collection.objects.link(bsx)
        bsx.parent = root
        props.set_group(bsx, 'pyn_bsxflags', name='BSX', value='HAVOC')
        for obj in context.selected_objects:
            obj.select_set(False)
        for obj in copies:
            obj.select_set(True)
        context.view_layer.objects.active = visual
        context.view_layer.update()
        # Write beside the destination, then replace only after validation.
        fd, temp_path = tempfile.mkstemp(prefix=".f4ac-", suffix='.nif', dir=path.parent)
        os.close(fd)
        result = bpy.ops.export_scene.pynifly(
            filepath=temp_path, target_game='FO4', intuit_defaults=False,
            export_modifiers=False, export_animations=False,
            write_tris=False, export_full_precision=True, blender_xf=False)
        # PyNifly 29.1 returns an empty operator status on successful exports.
        # The file read-back below is authoritative; explicit cancellation is failure.
        if 'CANCELLED' in result or Path(temp_path).stat().st_size == 0:
            raise ValueError("PyNifly export failed; previous destination was preserved")
        validate_nif(module, temp_path)
        os.replace(temp_path, path)
        temp_path = None
        return path
    finally:
        for obj in reversed(copies):
            delete_object(obj)
        for obj in context.selected_objects:
            obj.select_set(False)
        for obj in selected:
            if obj.name in context.view_layer.objects:
                obj.select_set(True)
        context.view_layer.objects.active = active
        if temp_path and os.path.exists(temp_path):
            os.unlink(temp_path)


@contextmanager
def read_nif(niflib, filepath):
    """Release native readback ownership on both supported PyNifly wrappers."""
    nif = niflib.NifFile(str(filepath))
    try:
        yield nif
    finally:
        close = getattr(nif, 'close', None)
        if callable(close):
            close()
        else:
            # The installed customized 28 wrapper owns its single native handle
            # in __del__, without close/__enter__. Finalize once, then disarm
            # that same destructor; wrappers are never used beyond this scope.
            try:
                nif.__del__()
            finally:
                nif._handle = None


def validate_nif(module, filepath):
    """Read the actual file back, including its native Havok body and layer."""
    niflib = importlib.import_module(module.__name__ + '.pyn.pynifly')
    unpack = importlib.import_module(module.__name__ + '.pyn.bhk_autounpack')
    with read_nif(niflib, filepath) as nif:
        if not any(ed.blockname == 'BSXFlags' and int(ed.flags) & 2
                   for ed in nif.rootNode.extra_data()):
            raise ValueError("Export validation failed: missing Havok BSX flag")
        nodes = {n.id: n for n in list(nif.nodes.values()) + list(nif.shapes)}
        collisions = [n.collision_object for n in nodes.values() if n.collision_object]
        if not nif.shapes or len(collisions) != 1:
            raise ValueError(f"Export validation failed: expected visible geometry and one collision; "
                             f"got {len(nif.shapes)} shapes, {len(collisions)} collisions, "
                             f"nodes {[(n.name, n.blockname) for n in nodes.values()]}")
        coll = collisions[0]
        if coll.blockname != 'bhkNPCollisionObject' or coll.body_id != 0:
            raise ValueError("Export validation failed: invalid native collision/body ID")
        unpack.material_finish_contract(coll.physics_system.data)
        unpack.compressed_mesh_contract(coll.physics_system.data)
        shapes = unpack.parse_bytes(coll.physics_system.data)
        if not shapes or any(s.shape_type != 'compressed_mesh' or not s.faces for s in shapes):
            raise ValueError("Export validation failed: missing compressed collision geometry")
        if any(s.physics.is_dynamic or s.physics.collision_filter_info != 1 for s in shapes):
            raise ValueError("Export validation failed: expected static collision layer 1")




class F4AC_OT_export(bpy.types.Operator, ExportHelper):
    bl_idname = "export_scene.f4ac_nif"
    bl_label = "Export Fallout 4 NIF"
    filename_ext = '.nif'
    filter_glob: StringProperty(default="*.nif", options={'HIDDEN'})

    def invoke(self, context, event):
        if context.object:
            self.filepath = bpy.path.clean_name(context.object.name) + '.nif'
        return ExportHelper.invoke(self, context, event)

    def execute(self, context):
        try:
            path = export_nif(context.object, context, self.filepath)
        except Exception as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        preset = int(context.object.f4ac.lod)
        model = None
        try:
            # With "No LOD" this removes a stale entry left by an earlier export.
            model = lod.register(path, preset)
        except Exception as exc:
            if preset or not isinstance(exc, ValueError):
                self.report({'WARNING'}, f"Exported {path.name}, but LOD was not listed: {exc}")
        listed = f", listed as LOD{preset} ({model})" if preset and model is not None else ""
        try:
            project = context.scene.f4ac_native_build_project
            result = post_export.notify(bpy.path.abspath(project) if project else '', path)
            context.scene.f4ac_native_build_status = result['message']
            if project and result['state'] in {'unplaced', 'pending', 'error'}:
                self.report({'WARNING'}, result['message'])
        except Exception as exc:
            # The checked NIF is already committed. A queue failure must never
            # misreport that export as cancelled or interrupt existing LOD work.
            context.scene.f4ac_native_build_status = 'Precombine/PreVis error: ' + str(exc)
            self.report({'WARNING'}, f"Exported {path.name}; native build was not queued: {exc}")
        self.report({'INFO'}, f"Exported and checked {path.name}{listed}; test in Fallout 4 next")
        return {'FINISHED'}


class F4AC_PT_panel(bpy.types.Panel):
    bl_label = "Fallout 4 Auto Collision"
    bl_idname = "F4AC_PT_panel"
    bl_space_type = 'PROPERTIES'
    bl_region_type = 'WINDOW'
    bl_context = 'object'

    @classmethod
    def poll(cls, context):
        return context.object and context.object.type == 'MESH'

    def draw(self, context):
        obj = context.object
        layout = self.layout
        if getattr(obj, OWNER, None):
            layout.label(text="Select the original mesh for settings", icon='INFO')
            return
        settings = obj.f4ac
        layout.label(text="Fallout 4 static meshes", icon='MESH_DATA')
        layout.prop(settings, 'enabled')
        layout.prop(settings, 'mode')
        if settings.mode != 'FULL':
            layout.prop(settings, 'max_deviation')
        if settings.mode == 'REDUCED':
            layout.prop(settings, 'voxel_proxy')
        if settings.mode == 'CONVEX':
            layout.prop(settings, 'max_hulls')
            backend = reduce.decomposition_backend()
            layout.label(text={'coacd': "Decomposition: CoACD", 'vhacd': "Decomposition: V-HACD"}.get(
                backend, "Decomposition: built-in (install coacd for better pieces)"), icon='INFO')
        layout.prop(settings, 'planar_angle')
        layout.prop(settings, 'triangle_budget')
        layout.prop(settings, 'triangle_limit')
        for line in textwrap.wrap(settings.status, width=44):
            layout.label(text=line)
        row = layout.row()
        row.enabled = settings.enabled and context.mode == 'OBJECT'
        row.operator(F4AC_OT_rebuild.bl_idname, icon='FILE_REFRESH')
        module = exporter_module()
        if not module:
            layout.label(text="Export needs PyNifly with native FO4 physics", icon='ERROR')
        layout.prop(settings, 'lod')
        row = layout.row()
        row.enabled = bool(module) and settings.enabled and context.mode == 'OBJECT'
        row.operator(F4AC_OT_export.bl_idname, icon='EXPORT')
        layout.label(text="Rebuild after edits. Export rebuilds automatically.")
        box = layout.box()
        box.label(text="Precombine / PreVis")
        box.prop(context.scene, 'f4ac_native_build_project', text="Build Project")
        for line in textwrap.wrap(context.scene.f4ac_native_build_status, width=44):
            box.label(text=line)


CLASSES = (F4AC_Settings, F4AC_OT_rebuild, F4AC_OT_export, F4AC_PT_panel)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Object.f4ac = PointerProperty(type=F4AC_Settings)
    bpy.types.Scene.f4ac_native_build_project = StringProperty(name="Native Build Project", subtype='FILE_PATH',
        description="Owning plugin and placed CELL/REFR recipe; automatically queue after a checked export")
    bpy.types.Scene.f4ac_native_build_status = StringProperty(
        default="Precombine/PreVis pending: assign a placed-mesh build project.", options={'SKIP_SAVE'})
    setattr(bpy.types.Object, OWNER, PointerProperty(type=bpy.types.Object))


def unregister():
    # Keep saved collision meshes/structural tags when disabling the add-on.
    del bpy.types.Object.f4ac
    del bpy.types.Scene.f4ac_native_build_project
    del bpy.types.Scene.f4ac_native_build_status
    delattr(bpy.types.Object, OWNER)
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)


if __name__ == '__main__':
    register()
