"""Headless checks for Texture Workshop 2.15 per-object map controls.

Run: blender -b --factory-startup --python test_map_controls.py   (installed add-on; writes test_map_controls.json)
Bakes go through the real export path (bake.isolated + bake.run); one full export_stack writes DDS maps.
"""
import json, sys, tempfile, traceback
from pathlib import Path
import bpy, bmesh
import numpy as np

OUT = Path(__file__).with_suffix('.json')
results = []
N = 128 / 255


def check(name, cond, detail=''):
    results.append({'test': name, 'pass': bool(cond), 'detail': str(detail)})
    print(('PASS ' if cond else 'FAIL ') + name, '' if cond else detail, flush=True)


def image(name, rgb, data):
    im = bpy.data.images.new(name, 8, 8, alpha=True, float_buffer=True)
    im.colorspace_settings.name = 'Non-Color' if data else 'Linear Rec.709'
    px = np.ones((64, 4), np.float32); px[:, :3] = rgb
    im.pixels.foreach_set(px.ravel()); im.update(); im.pack()
    return im


def plane(name, material):
    me = bpy.data.meshes.new(name); bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=1.0); bm.to_mesh(me); bm.free()
    uv = me.uv_layers.new(name='UVMap')
    for loop, co in zip(uv.data, [(0, 0), (1, 0), (1, 1), (0, 1)]):
        loop.uv = co
    obj = bpy.data.objects.new(name, me); bpy.context.scene.collection.objects.link(obj)
    me.materials.append(material)
    return obj


def bake(obj, policy='SPECULAR'):
    from texture_workshop import bake as baking
    for o in bpy.context.selected_objects: o.select_set(False)
    bpy.context.view_layer.objects.active = obj; obj.select_set(True)
    with baking.isolated(bpy.context, obj, 'UVMap', False) as (scene, clone, materials, uv):
        data = baking.run(bpy.context, scene, clone, materials, 16, uv, policy)
    return {k: v[4:12, 4:12, :3].reshape(-1, 3).mean(0) for k, v in data.items()}


def close(a, b, tol=1e-4):
    return all(np.max(np.abs(np.asarray(a[k], float) - np.asarray(b[k], float))) <= tol for k in a)


def worst(a, b):
    return {k: float(np.max(np.abs(np.asarray(a[k]) - np.asarray(b[k])))) for k in a}


try:
    import texture_workshop
    from texture_workshop import core, map_controls as mc
    if not hasattr(bpy.types.Object, 'tw_map_controls'):
        texture_workshop.register()
    check('addon version 2.15+', tuple(texture_workshop.bl_info['version'])[:2] >= (2, 15), texture_workshop.bl_info['version'])
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'; scene.cycles.device = 'CPU'; scene.cycles.samples = 1
    for o in list(bpy.data.objects): bpy.data.objects.remove(o)

    maps = {'color': image('c', (.5, .4, .2), False),
            'normal_dx': image('n', (.65, .4, 1), True),        # GL tangent normal x .3, y .2
            'smoothspec': image('s', (.4, .6, 0), True),        # specular .4, smoothness .6
            'emissive': image('e', (.1, .2, .3), False)}
    mat = core.pbr_material(maps, 'Controls')
    obj = plane('Wall', mat)
    shader = next(n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    defaults_before = {s: (tuple(shader.inputs[s].default_value) if hasattr(shader.inputs[s].default_value, '__len__')
                           else shader.inputs[s].default_value) for s in ('Emission Strength', 'Metallic')}
    base = bake(obj)
    check('baseline bake reads the maps', abs(base['roughness'][0] - .4) < 1e-3 and abs(base['specular'][0] - .4) < 1e-3
          and abs(base['color'][0] - .5) < 1e-3, base)

    c = obj.tw_map_controls
    c.diffuse_enabled = True                              # the update callback wires the nodes
    check('enabling wires every surface', mc.status(obj) == (1, 1), mc.status(obj))
    c.diffuse_enabled = False
    off = bake(obj)
    check('all channels off pass through exactly', close(off, base, 1e-6), worst(off, base))
    c.diffuse_enabled = True; c.normal_enabled = True; c.specular_enabled = True; c.glow_enabled = True
    neutral = bake(obj)
    check('enabled at neutral values changes nothing', close(neutral, base, 2e-4), worst(neutral, base))
    c.normal_enabled = c.specular_enabled = c.glow_enabled = False

    c.diffuse_tint = (.5, .25, 1)
    tinted = bake(obj)
    check('diffuse tint multiplies colour', np.allclose(tinted['color'], base['color'] * (.5, .25, 1), atol=1e-4), tinted['color'])
    check('diffuse tint leaves other maps alone', close({k: tinted[k] for k in tinted if k != 'color'},
                                                        {k: base[k] for k in base if k != 'color'}, 1e-6))
    c.diffuse_enabled = False

    c.specular_enabled = True
    for (r, g), (spec, smooth) in {(0, 0): (0, 0), (1, 1): (1, 1), (64 / 255, 192 / 255):
                                   (.4 * (64 / 255) / N, .6 + .4 * (192 / 255 - N) / (1 - N))}.items():
        c.specular_control = (r, g, N)
        got = bake(obj)
        check(f'specular control {round(r * 255)},{round(g * 255)} -> spec {spec:.3f} smooth {smooth:.3f}',
              abs(got['specular'][0] - spec) < 2e-3 and abs(1 - got['roughness'][0] - smooth) < 2e-3,
              (got['specular'], 1 - got['roughness']))
    c.specular_control = (0, N, N)
    metal_base = None
    c.specular_enabled = False
    metal_base = bake(obj, 'METALNESS')
    c.specular_enabled = True
    metal = bake(obj, 'METALNESS')
    check('metalness reflectance follows the specular control', abs(metal['specular'][0]) < 1e-4 and metal_base['specular'][0] > .03,
          (metal['specular'], metal_base['specular']))
    c.specular_enabled = False

    c.normal_enabled = True
    dx0, dy0 = base['normal'][0] - .5, base['normal'][1] - .5
    c.normal_scale = (0, 0, 0)
    flat = bake(obj)
    check('normal scale 0 flattens the bumps', np.allclose(flat['normal'][:2], .5, atol=2e-3), flat['normal'])
    c.normal_scale = (1, N, N)
    wide = bake(obj)
    dx, dy = wide['normal'][0] - .5, wide['normal'][1] - .5
    check('normal red scales only X', dx / dx0 > 1.6 and abs(dy / dy0 - 1) < .2, (dx0, dy0, dx, dy))
    c.normal_enabled = False

    c.glow_enabled = True; c.glow_color = (1, .5, 0); c.glow_strength = 2
    glow = bake(obj)
    check('glow colour adds emission', np.allclose(glow['glow'], base['glow'] + (2, 1, 0), atol=1e-3), glow['glow'])
    c.glow_replace = True
    replaced = bake(obj)
    check('replace discards existing glow', np.allclose(replaced['glow'], (2, 1, 0), atol=1e-3), replaced['glow'])
    c.glow_replace = False; c.glow_color = (0, 0, 0); c.glow_strength = 1; c.glow_enabled = False

    # Controls stay directly in front of the shader even after a later edit bypasses them.
    c.specular_enabled = True; c.specular_control = (N, 0, N)    # smoothness 0 -> roughness 1
    logic = next(n for n in mat.node_tree.nodes if n.get('tw_map_controls') == 'logic')
    later = mat.node_tree.nodes.new('ShaderNodeMath'); later.operation = 'ADD'; later.inputs[1].default_value = .1
    mat.node_tree.links.new(logic.outputs['Roughness'], later.inputs[0])
    mat.node_tree.links.new(later.outputs[0], shader.inputs['Roughness'])
    check('bypassed controls are detected', mc.status(obj) == (1, 0), mc.status(obj))
    reordered = bake(obj)                                          # export rewires its disposable copy
    check('export applies controls last', abs(reordered['roughness'][0] - 1) < 1e-3, reordered['roughness'])
    check('export did not edit the authoring material', mc.status(obj) == (1, 0))
    mc.ensure_object(obj)
    nodes = [n for n in mat.node_tree.nodes if n.get('tw_map_controls') == 'logic']
    check('refresh leaves one controls node, last in line', len(nodes) == 1 and mc.status(obj) == (1, 1)
          and shader.inputs['Roughness'].links[0].from_node == nodes[0], len(nodes))
    mat.node_tree.links.new(later.outputs[0], nodes[0].inputs['Roughness'])  # keep the extra node upstream
    c.specular_enabled = False

    # Two objects sharing one material keep their own values.
    twin = plane('Twin', mat); twin.matrix_world.translation.x = 5
    c.diffuse_enabled = True; c.diffuse_tint = (0, 1, 0)
    a, b = bake(obj), bake(twin)
    check('values are per object on a shared material', np.allclose(a['color'], base['color'] * (0, 1, 0), atol=1e-4)
          and np.allclose(b['color'], base['color'], atol=1e-6), (a['color'], b['color']))

    # Painted layers keep their Principled BSDF inside a node group.
    group = bpy.data.node_groups.new('Layer surface', 'ShaderNodeTree')
    group.interface.new_socket(name='Shader', in_out='OUTPUT', socket_type='NodeSocketShader')
    inner = group.nodes.new('ShaderNodeBsdfPrincipled'); inner.inputs['Base Color'].default_value = (.2, .4, .8, 1)
    gout = group.nodes.new('NodeGroupOutput'); group.links.new(inner.outputs[0], gout.inputs[0])
    layered = bpy.data.materials.new('Layered'); layered.use_nodes = True
    lt = layered.node_tree; lt.nodes.clear()
    gnode = lt.nodes.new('ShaderNodeGroup'); gnode.node_tree = group
    lout = lt.nodes.new('ShaderNodeOutputMaterial'); lt.links.new(gnode.outputs[0], lout.inputs['Surface'])
    painted = plane('Painted', layered); painted.matrix_world.translation.x = 10
    painted.tw_map_controls.diffuse_tint = (.5, .5, .5); painted.tw_map_controls.diffuse_enabled = True
    got = bake(painted)
    check('controls reach a Principled inside a group', mc.status(painted) == (1, 1)
          and np.allclose(got['color'], (.1, .2, .4), atol=1e-4), (mc.status(painted), got['color']))

    # Control materials.
    made = mc.add_presets()
    check('preset control materials created', len(made) == len(mc.PRESETS)
          and all(m.use_fake_user and m.get('tw_control_material') for m in made), len(made))
    check('presets are not duplicated', mc.add_presets() == [])
    rusted = bpy.data.materials[mc.CONTROL_PREFIX + 'Rusted']
    swatch = next(n for n in rusted.node_tree.nodes if n.get('tw_map_controls') == 'swatch')
    rusted.tw_map_controls.specular_control = (.25, .5, N)
    check('editing a control material updates its swatch', tuple(swatch.inputs['Specular control'].default_value)[:2] == (.25, .5))
    check('control materials are not wired as targets', mc.ensure_material(rusted) == (0, 0))
    mc.apply_material(rusted, [twin])
    check('apply copies values to objects', mc.values(twin) == mc.values(rusted) and mc.status(twin) == (1, 1))

    # Values survive save and reload, which is how the background bake worker receives them.
    with tempfile.TemporaryDirectory(prefix='tw-mapctl-') as folder:
        path = str(Path(folder) / 'controls.blend')
        bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
        expected = bake(bpy.data.objects['Wall'])
        bpy.ops.wm.open_mainfile(filepath=path)
        reopened = bpy.data.objects['Wall']
        check('controls persist through save and reload', reopened.tw_map_controls.diffuse_enabled
              and close(bake(reopened), expected, 1e-6))

        # Full export: every control lands in the written game maps.
        wall = bpy.data.objects['Wall']; c = wall.tw_map_controls
        mc.assign(wall, {**mc.DEFAULTS, 'diffuse_enabled': True, 'diffuse_tint': (.5, .5, .5), 'normal_enabled': True,
                         'normal_scale': (0, 0, 0), 'specular_enabled': True, 'specular_control': (1, 0, N),
                         'glow_enabled': True, 'glow_color': (0, 0, 1), 'glow_replace': True})
        mc.ensure_object(wall)
        s = bpy.context.scene.tw_fo4
        s.output_folder = folder; s.asset_name = 'MapControlTest'; s.resolution = '1024'
        for o in bpy.context.selected_objects: o.select_set(False)
        bpy.context.view_layer.objects.active = wall; wall.select_set(True)
        from texture_workshop import fo4_export, map_tools
        bundle = fo4_export.export_stack(bpy.context, s, install=False)
        def png(suffix):
            im = bpy.data.images.load(str(next(bundle.rglob(f'Sources/MapControlTest_{suffix}.png'))))
            im.colorspace_settings.name = 'Non-Color'
            w, h = im.size; px = np.empty(w * h * 4, np.float32); im.pixels.foreach_get(px)
            return px.reshape(h, w, 4)[h // 2 - 8:h // 2 + 8, w // 2 - 8:w // 2 + 8, :3].reshape(-1, 3).mean(0)
        d, n, sp, g = png('d'), png('n'), png('s'), png('g')
        expect_d = map_tools.linear_to_srgb(np.array([.25, .2, .1]))
        check('export _d carries the tint', np.allclose(d, expect_d, atol=3 / 255), (d, expect_d))
        check('export _n is flattened', np.allclose(n[:2], .5, atol=3 / 255), n)
        check('export _s red 255 / green 0', sp[0] > 252 / 255 and sp[1] < 3 / 255, sp)
        check('export _g is the replacement colour', g[2] > .99 and g[0] < 3 / 255, g)
        check('export wrote DDS for all four maps', all((bundle / 'Data' / 'Textures').rglob(f'*_{x}.dds') for x in 'dnsg'))
except Exception:
    check('script completed', False, traceback.format_exc())

OUT.write_text(json.dumps(results, indent=2))
failed = [r for r in results if not r['pass']]
print(json.dumps({'passed': len(results) - len(failed), 'total': len(results), 'failed': failed}, indent=1))
sys.exit(1 if failed else 0)
