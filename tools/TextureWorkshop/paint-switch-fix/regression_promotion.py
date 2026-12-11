"""Background checks for layer promotion; only disposable factory scenes are used."""
from pathlib import Path
import hashlib
import json
import sys
import traceback

import bpy
import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(Path.home() / r'AppData\Roaming\Blender Foundation\Blender\5.2\scripts\addons'))
from texture_workshop import ui, layers, material_paint, core

bpy.ops.wm.read_factory_settings(use_empty=True)
ui.register()
layers.register()
report = {'blender': bpy.app.version_string, 'checks': [], 'scenarios': []}

def check(value, name):
    assert value, name
    report['checks'].append(name)

def order(obj):
    return [[parts['mask']['tw_material_key'] for parts in layers.stack(slot.material)[1]]
            for slot in obj.material_slots]

def fingerprint(obj):
    result = {'uvs': {}, 'layers': []}
    for uv in obj.data.uv_layers:
        values = np.empty(len(uv.data) * 2, np.float32)
        uv.data.foreach_get('uv', values)
        result['uvs'][uv.name] = hashlib.sha256(values.tobytes()).hexdigest()
    for slot in obj.material_slots:
        values = {}
        for parts in layers.stack(slot.material)[1]:
            pixels = core.pixels(parts['mask'].image)
            controls = {}
            for socket in parts['surface'].inputs:
                if hasattr(socket, 'default_value') and not socket.is_linked:
                    value = socket.default_value
                    controls[socket.name] = list(value) if socket.type in {'VECTOR', 'RGBA'} else value
            values[parts['mask']['tw_material_key']] = {
                'mask': hashlib.sha256(pixels.tobytes()).hexdigest(),
                'controls': controls,
                'opacity': parts['opacity'].inputs[1].default_value,
                'tiling': parts['tiling'].inputs['Scale'].default_value,
                'uv': parts['uv'].uv_map,
                'source_uv': parts['surface']['tw_source_uv'],
                'source_images': sorted((n.name, n.image.name, n.image.filepath)
                                        for n in parts['surface'].node_tree.nodes
                                        if n.type == 'TEX_IMAGE' and n.image),
            }
        result['layers'].append(values)
    return result

try:
    paths = []
    for label, color in [('A_red', (1, 0, 0, 1)), ('B_blue', (0, 0, 1, 1))]:
        path = ROOT / (label + '.png')
        check(path.is_file(), 'source ' + label)
        paths.append(path)
    window = bpy.context.window_manager.windows[0]
    area = next(a for a in window.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    with bpy.context.temp_override(window=window, area=area, region=region):
        for count in (1, 2):
            if bpy.context.object and bpy.context.object.mode != 'OBJECT':
                bpy.ops.object.mode_set(mode='OBJECT')
            bpy.ops.object.select_all(action='SELECT')
            bpy.ops.object.delete(use_global=False)
            bpy.ops.mesh.primitive_cube_add()
            obj = bpy.context.object
            for index in range(count):
                mat = bpy.data.materials.new(f'Promotion_base_{count}_{index}')
                mat.use_nodes = True
                obj.data.materials.append(mat)
            for index, polygon in enumerate(obj.data.polygons):
                polygon.material_index = index % count
            settings = bpy.context.scene.tw_settings
            settings.category = 'CUSTOM'
            settings.items.clear()
            settings.resolution = '1024'
            settings.paint_on_top = True
            keys = []
            for index, path in enumerate(paths):
                item = settings.items.add()
                item.name = ('A_red', 'B_blue')[index]
                item.source_folder = 'Promotion regression'
                item.color = str(path)
                keys.append(material_paint.key(item, settings.category))
                settings.index = index
                check(bpy.ops.tw.paint() == {'FINISHED'}, f'{count} slots initial paint {index}')
                for slot_index, slot in enumerate(obj.material_slots):
                    parts = material_paint.nodes_for(slot.material, keys[-1])
                    image = parts['mask'].image
                    pixels = np.ones(len(image.pixels), np.float32)
                    # Distinct stable mask content proves no coverage is rewritten.
                    pixels[::4] = .4 + .2 * index
                    pixels[1::4] = pixels[::4]
                    pixels[2::4] = pixels[::4]
                    image.pixels.foreach_set(pixels)
                    image.update()
                    parts['opacity'].inputs[1].default_value = .6 + slot_index * .1
                    parts['tiling'].inputs['Scale'].default_value = 2 + slot_index
                    parts['surface'].inputs['Hue'].default_value = .45
            expected_ba = [keys[::-1] for _ in range(count)]
            expected_ab = [keys[:] for _ in range(count)]
            check(order(obj) == expected_ba, f'{count} slots initial B above A')
            before = fingerprint(obj)
            settings.index = 0
            check(bpy.ops.tw.paint() == {'FINISHED'}, f'{count} slots promote A operator')
            check(order(obj) == expected_ab, f'{count} slots A promoted in every slot')
            check(fingerprint(obj) == before, f'{count} slots mask bytes controls UV and source images preserved')
            check(bpy.context.scene.tool_settings.image_paint.canvas == material_paint.nodes_for(obj.active_material, keys[0])['mask'].image,
                  f'{count} slots promoted canvas is A')
            settings.paint_on_top = False
            settings.index = 1
            check(bpy.ops.tw.paint() == {'FINISHED'}, f'{count} slots paint with promotion disabled')
            check(order(obj) == expected_ab, f'{count} slots disabled setting preserves order')
            settings.paint_on_top = True
            check(bpy.ops.tw.layer_paint(layer_key=keys[1]) == {'FINISHED'}, f'{count} slots row Paint')
            check(order(obj) == expected_ab, f'{count} slots row Paint preserves order')
            check(bpy.ops.tw.layer_paint(layer_key=keys[1], erase=True) == {'FINISHED'}, f'{count} slots row Erase')
            check(order(obj) == expected_ab, f'{count} slots row Erase preserves order')
            check(bpy.ops.tw.erase_material() == {'FINISHED'}, f'{count} slots library Erase')
            check(order(obj) == expected_ab, f'{count} slots library Erase preserves order')
            check(bpy.ops.tw.update_material() == {'FINISHED'}, f'{count} slots update material')
            check(order(obj) == expected_ab, f'{count} slots update preserves order')
            check(fingerprint(obj) == before, f'{count} slots all activation controls preserve data')
            if count == 2:
                # A custom side branch in the second slot must prevent BOTH
                # reorder operations, not leave the first slot partly changed.
                second = obj.material_slots[1].material
                a = material_paint.nodes_for(second, keys[0])
                side = second.node_tree.nodes.new('ShaderNodeAddShader')
                second.node_tree.links.new(a['mix'].outputs[0], side.inputs[0])
                pre_failure = fingerprint(obj)
                try:
                    result = bpy.ops.tw.paint()
                    failed = result == {'CANCELLED'}
                except RuntimeError as error:
                    failed = 'custom side links' in str(error)
                check(failed, 'custom second-slot branch rejected')
                check(order(obj) == expected_ab, 'all slot orders unchanged on strict validation failure')
                check(fingerprint(obj) == pre_failure, 'all mask data and controls unchanged on validation failure')
            report['scenarios'].append({'slots': count, 'status': 'passed'})
            print('PROMOTION_SCENARIO_PASSED', count, flush=True)
except Exception:
    report['error'] = traceback.format_exc()
    traceback.print_exc()
finally:
    report['passed'] = 'error' not in report
    report['check_count'] = len(report['checks'])
    (ROOT / 'promotion_regression_report.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print('PROMOTION_RESULT', json.dumps({'passed': report['passed'], 'checks': report['check_count']}), flush=True)
