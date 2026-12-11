"""Exercise installed stencil operators in factory-startup background Blender.

Run with --background --factory-startup --python-exit-code 1 --python <this file>.
Only creates an isolated in-memory scene and writes this folder's JSON proof.
It never opens/saves the user's .blend, alters preferences, or changes assets.
"""
from array import array
import hashlib
import json
from pathlib import Path
import sys
import traceback

import bpy

ROOT = Path(__file__).resolve().parent
PROOF = ROOT / 'blender_validation.json'
ADDONS = Path.home() / r'AppData\Roaming\Blender Foundation\Blender\5.2\scripts\addons'
sys.path.insert(0, str(ADDONS))


def snapshot(brush):
    slot = brush.mask_texture_slot
    return {
        'size': brush.size,
        'strength': brush.strength,
        'color': tuple(brush.color),
        'secondary_color': tuple(brush.secondary_color),
        'spacing': brush.spacing,
        'stroke_method': brush.stroke_method,
        'mask_map_mode': slot.mask_map_mode,
        'angle': slot.angle,
        'use_rake': slot.use_rake,
        'use_random': slot.use_random,
        'random_angle': slot.random_angle,
        'falloff': [tuple(point.location) for point in brush.curve_distance_falloff.curves[0].points],
    }


def pixels_digest(image):
    pixels = array('f', [0.0]) * len(image.pixels)
    image.pixels.foreach_get(pixels)
    return hashlib.sha256(pixels.tobytes()).hexdigest()


def run(report):
    assert bpy.app.background, 'Run only in a separate background Blender process.'
    bpy.ops.wm.read_factory_settings(use_empty=True)
    import texture_workshop
    from texture_workshop import core, material_paint, stencils

    texture_workshop.register()
    report['blender_version'] = bpy.app.version_string
    report['addon_version'] = list(texture_workshop.bl_info['version'])
    records = stencils.records()
    expected_ids = [f'{n:02d}' for n in range(1, 70)]
    assert [r['id'] for r in records] == expected_ids
    assert [item[0] for item in stencils.enum_items(None, bpy.context)] == expected_ids
    assert len(stencils._previews) == 69
    assert len({r['file'] for r in records}) == 69
    report['selector_count'] = len(records)

    # Existing numeric enum values must survive preview/cache rebuilds.
    bpy.context.scene.tw_stencils.selected = '07'
    before_selected = bpy.context.scene.tw_stencils.selected
    stencils.refresh()
    assert bpy.context.scene.tw_stencils.selected == before_selected
    assert stencils.entry(bpy.context)['id'] == before_selected
    assert [item[0] for item in stencils.enum_items(None, bpy.context)] == expected_ids
    report['refresh_preserved_existing_selection'] = before_selected

    # Own one real local paint mask, satisfying active_brush's ownership checks.
    bpy.ops.mesh.primitive_plane_add(size=2)
    obj = bpy.context.object
    mat = bpy.data.materials.new('Stencil verification material')
    mat.use_nodes = True
    obj.data.materials.append(mat)
    color = bpy.data.images.new('Unchanged material color', width=16, height=16, alpha=False)
    color.generated_color = (.21, .35, .12, 1)
    color.pixels[0:4] = (.21, .35, .12, 1)
    color.update()
    source = mat.node_tree.nodes.new('ShaderNodeTexImage')
    source.image = color
    shader = next(n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    mat.node_tree.links.new(source.outputs['Color'], shader.inputs['Base Color'])
    canvas = bpy.data.images.new('Stencil verification coverage', width=64, height=64, alpha=False)
    canvas.generated_color = (0, 0, 0, 1)
    canvas.pixels[0:4] = (0, 0, 0, 1)
    canvas.update()
    canvas['tw_material_mask'] = True
    mask = mat.node_tree.nodes.new('ShaderNodeTexImage')
    mask.image = canvas
    mask['tw_material_part'] = 'mask'
    mask['tw_material_key'] = 'stencil_verification'
    brush = core.activate_paint(bpy.context, mat, mask, mask_mode=True)
    assert material_paint.active_brush(bpy.context) == brush
    assert bpy.context.scene.tool_settings.image_paint.canvas == canvas
    color_hash = pixels_digest(color)
    canvas_hash = pixels_digest(canvas)
    shader_links = [(l.from_node.name, l.from_socket.name, l.to_node.name, l.to_socket.name)
                    for l in mat.node_tree.links]

    for record in records[49:]:
        ident = record['id']
        bpy.context.scene.tw_stencils.selected = ident
        assert stencils.entry(bpy.context)['id'] == ident
        brush.size = 79
        brush.strength = .37
        brush.color = (.21, .43, .65)
        brush.secondary_color = (.7, .5, .2)
        brush.spacing = 13
        brush.stroke_method = 'SPACE'
        slot = brush.mask_texture_slot
        slot.mask_map_mode = 'STENCIL'
        slot.angle = .41
        slot.use_rake = bool(int(ident) % 2)
        slot.use_random = not slot.use_rake
        slot.random_angle = .82
        before = snapshot(brush)
        result = bpy.ops.tw.use_stencil()
        assert result == {'FINISHED'}, (ident, result)
        assert snapshot(brush) == before, (ident, 'Loading stencil changed brush settings')
        assert brush.get('tw_stencil_id') == ident
        assert brush.texture is None, (ident, 'Stencil must not replace material color')
        texture = brush.mask_texture
        assert texture and texture.type == 'IMAGE' and not texture.use_alpha
        image = texture.image
        expected = stencils.mask_path(record)
        assert Path(image['tw_source']).resolve() == expected
        assert image.colorspace_settings.name == 'Non-Color'
        assert list(core.image_size(image)) == record['resolution']
        assert image.has_data and image.packed_file

        result = bpy.ops.tw.stencil_settings()
        assert result == {'FINISHED'}, (ident, result)
        recommended = snapshot(brush)
        assert recommended['stroke_method'] == 'ANCHORED'
        assert recommended['spacing'] == record.get('spacing', 25)
        assert recommended['mask_map_mode'] == 'VIEW_PLANE'
        assert recommended['angle'] == 0 and not recommended['use_rake']
        assert recommended['use_random'] == (not record['directional'])
        for key in ('size', 'strength', 'color', 'secondary_color', 'falloff'):
            assert recommended[key] == before[key], (ident, key)
        assert bpy.context.scene.tool_settings.image_paint.canvas == canvas
        assert source.image == color and mask.image == canvas
        assert [(l.from_node.name, l.from_socket.name, l.to_node.name, l.to_socket.name)
                for l in mat.node_tree.links] == shader_links
        assert pixels_digest(color) == color_hash and pixels_digest(canvas) == canvas_hash
        report['stencils'].append({
            'id': ident, 'name': record['name'], 'file': str(expected),
            'resolution': list(image.size), 'operator': 'FINISHED',
            'brush_settings_preserved': True, 'recommended_stroke': recommended['stroke_method'],
            'recommended_spacing': recommended['spacing'], 'directional': record['directional'],
            'paint_canvas_unchanged': True, 'material_color_unchanged': True,
        })
        print('VERIFIED_STENCIL ' + ident, flush=True)
        # Release the decoded 2K mask before loading the next one.
        brush.mask_texture = None
        bpy.data.textures.remove(texture)
        assert image.users == 0
        bpy.data.images.remove(image)

    assert [r['id'] for r in report['stencils']] == [str(n) for n in range(50, 70)]
    report['status'] = 'passed'
    report['limitations'] = 'Headless selector and actual operator validation; no live viewport mouse stroke or game rendering claimed.'
    texture_workshop.unregister()


report = {'status': 'running', 'stencils': []}
try:
    run(report)
except Exception:
    report['status'] = 'failed'
    report['error'] = traceback.format_exc()
    raise
finally:
    PROOF.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'status': report['status'], 'verified_new_stencils': len(report['stencils']),
                      'proof': str(PROOF)}), flush=True)
