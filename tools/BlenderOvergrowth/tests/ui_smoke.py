"""Disposable GUI scene for testing native datablock drops. No user prefs saved."""
from pathlib import Path
import json
import sys
import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import verdant_wrap as addon
addon.register()
bpy.context.preferences.view.show_splash = False
source = bpy.context.object
source.name = 'VERDANT_UI_TEST'
source.verdant.samples = 80
source.verdant.enabled = True
for role in ('Leaves', 'Vines', 'Moss'):
    mat = bpy.data.materials.new('DROP_' + role)
    mat.use_nodes = True
    mat.diffuse_color = (0.1, 0.4, 0.08, 1)
image = bpy.data.images.load(str(ROOT / 'test-output' / 'material-test-image.png'), check_existing=True)
image.name = 'DROP_Image'
for screen in bpy.data.screens:
    for area in screen.areas:
        if area.type == 'VIEW_3D':
            area.type = 'PROPERTIES'
        elif area.type == 'PROPERTIES':
            area.type = 'OUTLINER'

def configure():
    for area in bpy.context.screen.areas:
        if area.type == 'PROPERTIES':
            area.spaces.active.context = 'OBJECT'
        elif area.type == 'OUTLINER':
            area.spaces.active.display_mode = 'LIBRARIES'
    bpy.app.timers.register(record, first_interval=0.5)

def record():
    command_path = ROOT / 'test-output' / 'ui-native-command.json'
    if command_path.exists():
        command = json.loads(command_path.read_text(encoding='utf8'))
        if command.get('id') != getattr(record, 'last_id', None):
            record.last_id = command.get('id')
            window = bpy.context.window_manager.windows[0]
            area = next(a for a in window.screen.areas if a.type == 'PROPERTIES')
            region = next(r for r in area.regions if r.type == 'WINDOW')
            try:
                with bpy.context.temp_override(window=window, area=area, region=region):
                    result = sorted(bpy.ops.ui.drop_name('INVOKE_DEFAULT', string=command['name']))
            except Exception as exc:
                result = str(exc)
            (ROOT / 'test-output' / 'ui-native-result.json').write_text(json.dumps({'result': result}), encoding='utf8')
    values = {}
    for role, props in addon.APPEARANCE.items():
        mat, img = getattr(source.verdant, props[0]), getattr(source.verdant, props[1])
        obj = next((o for o in addon.generated(source) if o[addon.TAG] == role), None)
        values[role] = {'material': mat.name if mat else None,
                        'image': img.name if img else None,
                        'applied': obj.data.materials[0].name if obj else None}
    (ROOT / 'test-output' / 'ui-live-state.json').write_text(json.dumps(values, indent=2), encoding='utf8')
    return 0.4
bpy.app.timers.register(configure, first_interval=1.0)
