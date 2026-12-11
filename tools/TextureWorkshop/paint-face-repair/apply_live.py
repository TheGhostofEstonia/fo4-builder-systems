import bpy,ast,importlib,json
from pathlib import Path
from texture_workshop import paint_uv,ui
paint_uv.unregister();importlib.reload(paint_uv);paint_uv.register()
old=ui.TW_PT_Apply
tree=ast.parse(Path(ui.__file__).read_text(encoding='utf-8'))
definition=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='TW_PT_Apply')
bpy.utils.unregister_class(old)
exec(compile(ast.Module(body=[definition],type_ignores=[]),ui.__file__,'exec'),ui.__dict__)
ui.CLASSES=tuple(ui.TW_PT_Apply if c is old else c for c in ui.CLASSES)
bpy.utils.register_class(ui.TW_PT_Apply)
obj=bpy.context.object
result=bpy.ops.tw.repair_paint_faces()
Path(__file__).with_name('live_result.json').write_text(json.dumps({'result':list(result),'object':obj.name,'faces':len(obj.data.polygons),'backup_mesh':obj.data.get('tw_face_repair_backup'),'uv_report':obj.data.get('tw_paint_uv_report')},indent=2))
bpy.context.area.type='VIEW_3D'
