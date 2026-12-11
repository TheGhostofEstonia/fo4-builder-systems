"""Headless checks for Texture Workshop 2.14 packed ORM/ARM/RMA maps.

Run: blender -b --python test_packed_maps.py   (uses the installed add-on; writes test_packed_maps.json)
"""
import json, sys, tempfile, traceback
from pathlib import Path
from types import SimpleNamespace
import bpy, bmesh
import numpy as np

OUT = Path(__file__).with_suffix('.json')
results = []


def check(name, cond, detail=''):
    results.append({'test': name, 'pass': bool(cond), 'detail': str(detail)})


def write_png(path, rgb):
    image = bpy.data.images.new(path.stem, 8, 8, alpha=False)
    image.colorspace_settings.name = 'Non-Color'
    px = np.ones((8, 8, 4), np.float32); px[..., :3] = rgb
    image.pixels.foreach_set(px.ravel()); image.update()  # without update() Blender saves black
    image.filepath_raw = str(path); image.file_format = 'PNG'
    image.save(); bpy.data.images.remove(image)


def item(**maps):
    from texture_workshop import core
    return SimpleNamespace(name='Rock', **{role: maps.get(role, '') for role in core.ROLES})


def plane(material):
    me = bpy.data.meshes.new('plane'); bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=1.0)
    bm.to_mesh(me); bm.free()
    me.uv_layers.new(name='UVMap')
    uv = me.uv_layers['UVMap'].data
    for loop, co in zip(uv, [(0, 0), (1, 0), (1, 1), (0, 1)]):
        loop.uv = co
    obj = bpy.data.objects.new('plane', me); bpy.context.scene.collection.objects.link(obj)
    me.materials.append(material)
    return obj


def bake_socket(obj, material, socket_name):
    """Bake the value feeding a Principled input through a temporary emission shader."""
    nt = material.node_tree
    surface = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
    output = next(n for n in nt.nodes if n.type == 'OUTPUT_MATERIAL')
    source = surface.inputs[socket_name].links[0].from_socket
    emit = nt.nodes.new('ShaderNodeEmission'); nt.links.new(source, emit.inputs['Color'])
    previous = output.inputs['Surface'].links[0].from_socket
    nt.links.new(emit.outputs[0], output.inputs['Surface'])
    target = bpy.data.images.new('bake_' + socket_name, 8, 8, float_buffer=True)
    target.colorspace_settings.name = 'Non-Color'
    tex = nt.nodes.new('ShaderNodeTexImage'); tex.image = target
    nt.nodes.active = tex
    for o in bpy.context.scene.objects: o.select_set(o == obj)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.bake(type='EMIT', margin=0)
    px = np.empty(64 * 4, np.float32); target.pixels.foreach_get(px)
    nt.links.new(previous, output.inputs['Surface'])
    for n in (emit, tex): nt.nodes.remove(n)
    return float(px.reshape(64, 4)[:, 0].mean())


try:
    import texture_workshop
    from texture_workshop import library, core, blending
    check('addon version 2.14+', tuple(texture_workshop.bl_info['version'])[:2] >= (2, 14), texture_workshop.bl_info['version'])
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'; scene.cycles.device = 'CPU'; scene.cycles.samples = 1
    for o in list(bpy.data.objects): bpy.data.objects.remove(o)

    with tempfile.TemporaryDirectory(prefix='tw-packed-') as folder:
        root = Path(folder)
        (root / 'rock').mkdir(); (root / 'metal').mkdir(); (root / 'mixed').mkdir(); (root / 'fx').mkdir()
        write_png(root / 'rock/Rock_BaseColor_2K.png', (.5, .4, .3))
        write_png(root / 'rock/Rock_ORM_2K.png', (.2, .6, .9))      # AO .2, rough .6, metal .9
        write_png(root / 'metal/plate_albedo.png', (.7, .7, .7))
        write_png(root / 'metal/plate_rma.png', (.35, .8, .1))      # rough .35, metal .8, AO .1
        write_png(root / 'mixed/tile_color.png', (.3, .3, .3))
        write_png(root / 'mixed/tile_arm.png', (.5, .25, .75))
        write_png(root / 'mixed/tile_roughness.png', (.05, .05, .05))
        write_png(root / 'fx/pipe_d.png', (1, 1, 1))
        write_png(root / 'fx/pipe_env.png', (1, 1, 1))
        write_png(root / 'fx/farm_color.png', (1, 1, 1))            # 'arm' inside a word is not a packed map
        records, warnings = library.discover(root)
        sets = {r['name']: r['maps'] for r in records}
        check('ORM token joins its family', set(sets.get('rock', {})) == {'color', 'orm'}, sets.get('rock'))
        check('RMA token joins its family', set(sets.get('plate', {})) == {'color', 'rma'}, sets.get('plate'))
        check('ARM classifies as ORM layout', set(sets.get('tile', {})) == {'color', 'orm', 'roughness'}, sets.get('tile'))
        check('word containing arm stays colour', sets.get('farm', {}).keys() == {'color'}, sets.get('farm'))
        check('specialized env map still skipped with a note',
              any('pipe_env.png' in w for w in warnings)
              and not any(n in w for w in warnings for n in ('_ORM_', '_rma', '_arm')), warnings)

        def material_for(name, maps):
            loaded = core.load_maps(item(**maps))
            check(name + ' packed image is Non-Color',
                  all(loaded[r].colorspace_settings.name == 'Non-Color' for r in ('orm', 'rma') if r in loaded))
            return core.pbr_material(loaded, name)

        orm_mat = material_for('ORM', sets['rock'])
        obj = plane(orm_mat)
        rough, metal = bake_socket(obj, orm_mat, 'Roughness'), bake_socket(obj, orm_mat, 'Metallic')
        check('ORM green drives roughness', abs(rough - .6) < .01, rough)
        check('ORM blue drives metallic', abs(metal - .9) < .01, metal)

        rma_mat = material_for('RMA', sets['plate'])
        obj.data.materials[0] = rma_mat
        rough, metal = bake_socket(obj, rma_mat, 'Roughness'), bake_socket(obj, rma_mat, 'Metallic')
        check('RMA red drives roughness', abs(rough - .35) < .01, rough)
        check('RMA green drives metallic', abs(metal - .8) < .01, metal)

        mixed_mat = material_for('Mixed', sets['tile'])
        obj.data.materials[0] = mixed_mat
        rough, metal = bake_socket(obj, mixed_mat, 'Roughness'), bake_socket(obj, mixed_mat, 'Metallic')
        check('separate roughness file overrides packed green', abs(rough - .05) < .01, rough)
        check('packed blue still supplies metallic', abs(metal - .75) < .01, metal)

        both = dict(sets['rock']); both['rma'] = sets['plate']['rma']
        try:
            core.load_maps(item(**both)); check('ORM plus RMA refused', False)
        except ValueError as error:
            check('ORM plus RMA refused', 'not both' in str(error), error)

        # SmoothSpec must not replace roughness that already comes from a packed map.
        ss = dict(sets['rock']); write_png(root / 'rock/Rock_smoothspec.png', (.5, .1, 0)); ss['smoothspec'] = str(root / 'rock/Rock_smoothspec.png')
        ss_mat = material_for('SmoothSpec', ss)
        obj.data.materials[0] = ss_mat
        rough = bake_socket(obj, ss_mat, 'Roughness')
        check('packed roughness takes precedence over SmoothSpec', abs(rough - .6) < .01, rough)

        # Vertex blend overlay uses the same channel helper.
        bpy.context.view_layer.objects.active = obj; obj.select_set(True)
        if not hasattr(bpy.types.Scene, 'tw_settings'):
            texture_workshop.register()
        obj.data.materials[0] = orm_mat
        blending.build(bpy.context, core.load_maps(item(**sets['plate'])), 'Plate')
        blend = next(n for n in obj.active_material.node_tree.nodes if n.name == 'Blend surface')
        sources = {s: blend.inputs[s].links[0].from_node.name if blend.inputs[s].links else None for s in ('Roughness', 'Metallic')}
        check('vertex blend wires packed RMA channels', all(v and 'RMA' in v for v in sources.values()), sources)

        # --- 2.14 performance paths keep their decisions -------------------------------
        def rgba_image(name, size, alpha_at=()):
            im = bpy.data.images.new(name, size, size, alpha=True)
            px = np.ones((size * size, 4), np.float32)
            for i in alpha_at: px[i, 3] = 0
            im.pixels.foreach_set(px.ravel()); im.update()
            return im
        n = 64 * 64; stride = max(1, n // 257)
        try:
            core.coverage_mode({'color': rgba_image('opaque', 64)}, 'AUTO'); check('opaque image refused for AUTO alpha', False)
        except ValueError:
            check('opaque image refused for AUTO alpha', True)
        check('transparent sampled texel selects ALPHA',
              core.coverage_mode({'color': rgba_image('sampled', 64, [stride * 5])}, 'AUTO') == 'ALPHA')
        try:
            core.coverage_mode({'color': rgba_image('unsampled', 64, [stride * 5 + 1])}, 'AUTO')
            check('unsampled transparency keeps the original sampling', False)
        except ValueError:
            check('unsampled transparency keeps the original sampling', True)

        owned = rgba_image('owned canvas', 32); owned['tw_owned'] = True
        first = core.pack_workshop_images()
        check('unchanged packed images are not re-encoded', core.pack_workshop_images() == 0, first)
        px = np.zeros(32 * 32 * 4, np.float32); owned.pixels.foreach_set(px); owned.update()
        before = owned.packed_file.data
        check('edited image is packed again', core.pack_workshop_images() >= 1 and owned.packed_file.data != before)

        from texture_workshop import uv_audit
        report = uv_audit.measure(obj, 'UVMap', 1024, 1024)
        # Reference: the original per-element reads for the same plane.
        verts = np.array([tuple(v.co) for v in obj.data.vertices], float) @ np.array(obj.matrix_world)[:3, :3].T
        check('UV audit density matches per-element reference',
              abs(report['density_area_weighted'] - 1024 / np.ptp(verts[:, 0])) < 1e-6 and report['triangles'] == 2, report)
except Exception:
    check('script completed', False, traceback.format_exc())

OUT.write_text(json.dumps(results, indent=2))
failed = [r for r in results if not r['pass']]
print(json.dumps({'passed': len(results) - len(failed), 'total': len(results), 'failed': failed}, indent=1))
sys.exit(1 if failed else 0)
