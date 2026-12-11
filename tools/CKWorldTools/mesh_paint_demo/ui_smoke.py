"""Run in a new visible Blender instance. Test operator lifecycle via Blender API."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import bpy
from mathutils import Vector
from bpy_extras import view3d_utils
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import ck_mesh_paint as paint
paint.register()
bpy.ops.wm.open_mainfile(filepath=str(ROOT / 'demo/MeshPaintDemo.blend'))


def smoke():
    report = {'status': 'failed', 'method': 'Blender operator API and synthetic modal arguments; no desktop automation'}
    area = next(a for a in bpy.context.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    try:
        with bpy.context.temp_override(area=area, region=region):
            context = bpy.context
            obj = context.object
            baseline = paint.mask_arrays(obj)
            result = bpy.ops.ckmp.paint('INVOKE_DEFAULT')
            assert result == {'RUNNING_MODAL'}
            operator = paint.ACTIVE_BRUSH
            # Project an actual surface vertex into the active viewport.
            vertex = min(obj.data.vertices, key=lambda v: (v.co - Vector((0, 0, .2))).length)
            pos = view3d_utils.location_3d_to_region_2d(region, area.spaces.active.region_3d, obj.matrix_world @ vertex.co)
            assert pos is not None
            def event(kind, value='PRESS', **modifiers):
                return SimpleNamespace(type=kind, value=value, mouse_x=region.x + int(pos.x),
                                       mouse_y=region.y + int(pos.y), shift=modifiers.get('shift', False),
                                       ctrl=modifiers.get('ctrl', False))
            obj.ckmp.layer = 14
            operator.modal(context, event('LEFTMOUSE'))
            operator.modal(context, event('LEFTMOUSE', 'RELEASE'))
            painted = paint.mask_arrays(obj)
            assert painted != baseline, 'Screen-space brush hit must change paint masks'
            operator.modal(context, event('Z', ctrl=True))
            assert paint.mask_arrays(obj) == baseline
            operator.modal(context, event('Z', ctrl=True, shift=True))
            assert paint.mask_arrays(obj) == painted
            operator.draw_cursor()  # Exercise the actual GPU brush-circle callback.
            operator.modal(context, event('ESC'))
            assert paint.ACTIVE_BRUSH is None
            paint.set_arrays(obj, baseline)
            # Wake the WM once so its modal handler observes the finished state.
            timer = context.window_manager.event_timer_add(.1, window=context.window)
            def remove_timer():
                bpy.context.window_manager.event_timer_remove(timer)
            bpy.app.timers.register(remove_timer, first_interval=.5)
            report['status'] = 'passed'
            report['checks'] = ['viewport_operator_invoke', 'screen_space_brush_hit', 'undo', 'redo', 'gpu_brush_cursor', 'operator_finish']
            verified = json.loads((ROOT / 'verification.json').read_text())
            verified['checks']['interactive_operator_api_smoke'] = True
            (ROOT / 'verification.json').write_text(json.dumps(verified, indent=2))
    except Exception as error:
        import traceback
        report['error'] = str(error)
        report['traceback'] = traceback.format_exc()
        if paint.ACTIVE_BRUSH:
            with bpy.context.temp_override(area=area, region=region):
                paint.ACTIVE_BRUSH.finish(bpy.context)
    (ROOT / 'demo/ui-smoke.json').write_text(json.dumps(report, indent=2))
    # Leave the clean demo open for the user. No file or preferences are saved.
    return None


bpy.app.timers.register(smoke, first_interval=3)
