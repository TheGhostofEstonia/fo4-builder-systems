"""Disposable background reproduction; does not read or write the user's scene."""
from pathlib import Path
import json
import sys
import traceback

import bpy
import numpy as np

ROOT = Path(__file__).resolve().parent
ADDONS = Path.home() / r'AppData\Roaming\Blender Foundation\Blender\5.2\scripts\addons'
sys.path.insert(0, str(ADDONS))
from texture_workshop import ui, material_paint, core, layers

ROOT.mkdir(exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
ui.register()
results = {'blender': bpy.app.version_string, 'scenarios': []}

def snapshot(obj, selected_key):
    paint = bpy.context.scene.tool_settings.image_paint
    brush = paint.brush
    slot_records = []
    for index, slot in enumerate(obj.material_slots):
        mat = slot.material
        target = material_paint.nodes_for(mat, selected_key)['mask']
        images = list(mat.texture_paint_images)
        _, entries, _ = layers.stack(mat, strict=True)
        slot_records.append({
            'slot': index, 'material': mat.name, 'target_mask': target.image.name,
            'active_node': mat.node_tree.nodes.active.name if mat.node_tree.nodes.active else None,
            'active_node_matches': mat.node_tree.nodes.active == target,
            'paint_active_slot': mat.paint_active_slot,
            'paint_slot_images': [im.name if im else None for im in images],
            'active_slot_image_matches': bool(images) and images[mat.paint_active_slot] == target.image,
            'stack_top_first': [layers.layer_name(parts) for parts in entries],
            'mask_range': [float(core.pixels(target.image)[:, :, 0].min()), float(core.pixels(target.image)[:, :, 0].max())],
        })
    return {
        'paint_mode': paint.mode, 'object_mode': obj.mode, 'canvas': paint.canvas.name if paint.canvas else None,
        'canvas_matches': paint.canvas == material_paint.nodes_for(obj.active_material, selected_key)['mask'].image,
        'brush': {'name': brush.name, 'color': list(brush.color), 'secondary_color': list(brush.secondary_color),
                  'strength': brush.strength, 'blend': brush.blend, 'image_brush_type': brush.image_brush_type,
                  'use_alpha': brush.use_alpha} if brush else None,
        'slots': slot_records,
    }

try:
    assets = []
    for label, color in [('A_red', (1, 0, 0, 1)), ('B_blue', (0, 0, 1, 1))]:
        im = bpy.data.images.new(label, width=8, height=8, alpha=True)
        im.generated_color = color
        im.pixels.foreach_set(np.tile(np.asarray(color, np.float32), 64))
        im.update()
        im.filepath_raw = str(ROOT / (label + '.png'))
        im.file_format = 'PNG'
        im.save()
        assets.append(im.filepath_raw)
        bpy.data.images.remove(im)

    window = bpy.context.window_manager.windows[0]
    area = next(a for a in window.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    for slot_count in (1, 2):
        if bpy.context.object and bpy.context.object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        bpy.ops.object.select_all(action='SELECT')
        bpy.ops.object.delete(use_global=False)
        bpy.ops.mesh.primitive_cube_add()
        obj = bpy.context.object
        obj.name = f'Probe_{slot_count}_slots'
        for index in range(slot_count):
            mat = bpy.data.materials.new(f'Probe_base_{slot_count}_{index}')
            mat.use_nodes = True
            obj.data.materials.append(mat)
        for index, face in enumerate(obj.data.polygons):
            face.material_index = index % slot_count
        settings = bpy.context.scene.tw_settings
        settings.category = 'CUSTOM'
        settings.items.clear()
        settings.resolution = '1024'
        for index, path in enumerate(assets):
            item = settings.items.add()
            item.name = ('A_red', 'B_blue')[index]
            item.source_folder = 'Reproduction'
            item.color = path
        scenario = {'slot_count': slot_count, 'steps': []}
        results['scenarios'].append(scenario)
        with bpy.context.temp_override(window=window, area=area, region=region):
            for index in (0, 1, 0):
                settings.index = index
                result = bpy.ops.tw.paint()
                key = material_paint.key(settings.items[index], settings.category)
                record = {'requested_item': settings.items[index].name, 'operator_result': list(result)}
                scenario['steps'].append(record)
                record['immediate'] = snapshot(obj, key)
                bpy.context.view_layer.update()
                record['after_depsgraph_update'] = snapshot(obj, key)
                # Make the first layer opaque to emulate prior strokes. This is
                # data setup, not a claim that a real brush stroke was exercised.
                if len(scenario['steps']) == 1:
                    for slot in obj.material_slots:
                        image = material_paint.nodes_for(slot.material, key)['mask'].image
                        pixels = np.ones(len(image.pixels), np.float32)
                        image.pixels.foreach_set(pixels)
                        image.update()
        print('SCENARIO_DONE', slot_count, flush=True)
except Exception:
    results['error'] = traceback.format_exc()
    traceback.print_exc()
finally:
    (ROOT / 'reproduction_report.json').write_text(json.dumps(results, indent=2), encoding='utf-8')
    print('REPORT', str(ROOT / 'reproduction_report.json'), flush=True)
