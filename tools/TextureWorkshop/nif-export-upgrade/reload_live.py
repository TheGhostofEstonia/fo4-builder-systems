"""Update functions in place without unregistering settings or touching paint data."""
import ast, importlib, json
from pathlib import Path
import bpy
import texture_workshop
from texture_workshop import fo4_export,bake_jobs,fo4_ui

assert bake_jobs._running is None, 'Wait for the active bake before updating'
root=Path(r'D:\SteamLibrary\steamapps\common\Fallout 4\Tools\TextureWorkshop\nif-export-upgrade')
def state():
    return {'objects':[(o.name,o.as_pointer(),o.data.as_pointer() if o.data else 0) for o in bpy.data.objects],
            'images':[(i.name,i.as_pointer(),i.is_dirty) for i in bpy.data.images],
            'active':bpy.context.view_layer.objects.active.name if bpy.context.view_layer.objects.active else None,
            'filepath':bpy.data.filepath}
before=state()
importlib.invalidate_caches()
from texture_workshop import nif_export
importlib.reload(nif_export)
importlib.reload(fo4_export)
def method(module,cls_name,method_name):
    tree=ast.parse(Path(module.__file__).read_text(encoding='utf-8-sig'))
    cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name==cls_name)
    function=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name==method_name)
    local={}
    exec(compile(ast.Module(body=[function],type_ignores=[]),module.__file__,'exec'),module.__dict__,local)
    setattr(getattr(module,cls_name),method_name,local[method_name])
method(bake_jobs,'BakeJob','__init__')
for panel in ('TW_PT_FO4Bake','TW_PT_FO4HighLow'):method(fo4_ui,panel,'draw')
fo4_ui.TW_OT_FO4HighLow.bl_label='Bake high detail to low mesh - Fallout NIF + DDS'
texture_workshop.bl_info['version']=(2,11,0)
assert state()==before, 'Unexpected scene data change during function reload'
if hasattr(bpy.context.scene,'tw_fo4'):
    bpy.context.scene.tw_fo4.status='NIF export ready: NIF + BGSM + DDS install automatically.'
    bpy.context.scene.tw_fo4.last_export=r'E:\000BACKUP\001_v002'
report={'ok':True,'version':list(texture_workshop.bl_info['version']),
        'scene_object_image_data_preserved':True,'file':bpy.data.filepath,
        'writer':nif_export.preflight()}
(root/'live_reload_report.json').write_text(json.dumps(report,indent=2))
if bpy.context.area and bpy.context.area.type=='CONSOLE':bpy.context.area.type='VIEW_3D'
for window in bpy.context.window_manager.windows:
    for area in window.screen.areas:area.tag_redraw()
print('Texture Workshop 2.11 loaded. Existing scene and paint preserved.')
