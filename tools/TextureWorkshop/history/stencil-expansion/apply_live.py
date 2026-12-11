"""Refresh Python methods without unregistering scene settings or discarding paint."""
import bpy, importlib, ast, hashlib, json
from pathlib import Path
import texture_workshop
from texture_workshop import core,ui,material_paint
root=Path(__file__).parent
before={im.name:hashlib.sha256(core.pixels(im).tobytes()).hexdigest() for im in bpy.data.images if im.has_data and (im.get('tw_canvas') or im.get('tw_material_mask'))}
core.pack_workshop_images()
bpy.ops.wm.save_as_mainfile(filepath=str(root/'live-before.blend'),copy=True)
importlib.reload(material_paint)
ui.material_paint=material_paint
tree=ast.parse(Path(ui.__file__).read_text(encoding='utf-8'))
for class_name,method_name in [('TW_OT_EraseMaterial','execute'),('TW_PT_MaterialControls','draw'),('TW_PT_Brush','draw')]:
    cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name==class_name)
    method=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name==method_name)
    namespace={}; exec(compile(ast.Module(body=[method],type_ignores=[]),ui.__file__,'exec'),ui.__dict__,namespace)
    setattr(getattr(ui,class_name),method_name,namespace[method_name])
from texture_workshop import stencils
stencils.register()
texture_workshop.bl_info['version']=(2,3,0)
s=bpy.context.scene.tw_settings
material,mask=material_paint.prepare(bpy.context,ui.current(bpy.context),s.category,int(s.resolution))
assert before=={name:hashlib.sha256(core.pixels(bpy.data.images[name]).tobytes()).hexdigest() for name in before}
area=bpy.context.area; area.type='VIEW_3D'
with bpy.context.temp_override(area=area,region=next(r for r in area.regions if r.type=='WINDOW')):
    material_paint.activate(bpy.context,material,mask)
result={'version':'2.3.0','paint_hashes_preserved':before,'object':bpy.context.object.name,'bundled_stencils':len(stencils.records())}
(root/'live-applied.json').write_text(json.dumps(result,indent=2))
print('STENCIL LIBRARY 2.3 LOADED',result)
