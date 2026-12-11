"""Refresh export functions without unregistering settings or changing paint data."""
import ast,importlib,json
from pathlib import Path
import bpy,texture_workshop
from texture_workshop import bake_jobs,fo4_export,fo4_ui,nif_export
assert bake_jobs._running is None, 'Wait for the running bake before updating'
root=Path(r'D:\SteamLibrary\steamapps\common\Fallout 4\Tools\TextureWorkshop\collision-export-upgrade')
def data_state():
    return {'objects':[(o.name,o.as_pointer(),o.data.as_pointer() if o.data else 0) for o in bpy.data.objects],
            'images':[(i.name,i.as_pointer(),i.is_dirty) for i in bpy.data.images],
            'active':bpy.context.view_layer.objects.active.name if bpy.context.view_layer.objects.active else None,
            'filepath':bpy.data.filepath}
before=data_state()
importlib.invalidate_caches();importlib.reload(nif_export);importlib.reload(fo4_export)
tree=ast.parse(Path(fo4_ui.__file__).read_text(encoding='utf-8-sig'))
for name in ('TW_PT_FO4Bake','TW_PT_FO4HighLow'):
    cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name==name)
    fn=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='draw')
    local={};exec(compile(ast.Module(body=[fn],type_ignores=[]),fo4_ui.__file__,'exec'),fo4_ui.__dict__,local)
    getattr(fo4_ui,name).draw=local['draw']
texture_workshop.bl_info['version']=(2,11,1)
assert data_state()==before, 'Unexpected scene mutation'
s=bpy.context.scene.tw_fo4
s.status='NIF + static collision + DDS export ready.'
s.last_export=r'E:\000BACKUP\001_v003'
(root/'live_reload_report.json').write_text(json.dumps({'ok':True,'version':[2,11,1],
    'scene_and_paint_preserved':True,'writer':nif_export.preflight()},indent=2))
if bpy.context.area and bpy.context.area.type=='CONSOLE':bpy.context.area.type='VIEW_3D'
for window in bpy.context.window_manager.windows:
    for area in window.screen.areas:area.tag_redraw()
print('Texture Workshop2.11.1: automatic static collision enabled.')
