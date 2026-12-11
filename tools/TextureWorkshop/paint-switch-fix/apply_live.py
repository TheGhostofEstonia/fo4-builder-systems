"""Preserve the unsaved scene, hot-load only changed methods, resume visible paint."""
from pathlib import Path
import ast, bpy, hashlib, json, time
import texture_workshop
from texture_workshop import core, layers, material_paint, ui, bake_jobs

ROOT=Path(__file__).parent
if bake_jobs._running:raise RuntimeError('Wait for the active bake before updating painting.')
obj=bpy.context.active_object
if not obj or obj.type!='MESH':raise RuntimeError('Keep the painted mesh selected.')
selected=ui.current(bpy.context)
key=material_paint.key(selected,bpy.context.scene.tw_settings.category)
if not material_paint.nodes_for(obj.active_material,key):raise RuntimeError('The selected painted layer is missing.')

def masks():
    return {im.name:hashlib.sha256(core.pixels(im).tobytes()).hexdigest()
            for im in bpy.data.images if im.get('tw_material_mask') and im.has_data}

before={'file':bpy.data.filepath,'object':obj.as_pointer(),'mesh':obj.data.as_pointer(),
        'masks':masks(),'stack':[layers.layer_name(p) for p in layers.stack(obj.active_material)[1]]}
backup=ROOT/'BeforePaintOrderFix.blend'
if backup.exists():backup=ROOT/f'BeforePaintOrderFix-{int(time.time())}.blend'
for im in bpy.data.images:
    if im.get('tw_material_mask') and im.has_data and im.is_dirty:im.pack()
bpy.ops.wm.save_as_mainfile(filepath=str(backup),copy=True,compress=False)
assert bpy.data.filepath==before['file']

def load_function(module,name,class_name=None):
    tree=ast.parse(Path(module.__file__).read_text(encoding='utf-8'))
    body=tree.body
    if class_name:body=next(n for n in body if isinstance(n,ast.ClassDef) and n.name==class_name).body
    definition=next(n for n in body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name==name)
    namespace={}
    exec(compile(ast.Module(body=[definition],type_ignores=[]),module.__file__,'exec'),module.__dict__,namespace)
    if class_name:setattr(getattr(module,class_name),name,namespace[name])
    else:setattr(module,name,namespace[name])

for name in ('_connect_stack','bring_to_top','move'):load_function(layers,name)
load_function(material_paint,'activate')
if 'paint_on_top' not in ui.TW_Settings.bl_rna.properties:
    tree=ast.parse(Path(ui.__file__).read_text(encoding='utf-8'))
    cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='TW_Settings')
    definition=next(n for n in cls.body if isinstance(n,ast.AnnAssign) and n.target.id=='paint_on_top')
    ui.TW_Settings.paint_on_top=eval(compile(ast.Expression(definition.annotation),ui.__file__,'eval'),ui.__dict__)
load_function(ui,'execute','TW_OT_Paint')
load_function(ui,'draw','TW_PT_Apply')
texture_workshop.bl_info['version']=(2,10,3)
bpy.context.scene.tw_settings.paint_on_top=True

# Use the same safe ownership/routing path as the Paint button on every used slot.
area=bpy.context.area
area.type='VIEW_3D'
region=next(r for r in area.regions if r.type=='WINDOW')
with bpy.context.temp_override(area=area,region=region):
    material_paint.activate(bpy.context,obj.active_material,material_paint.nodes_for(obj.active_material,key)['mask'],paint_on_top=True)
after={'file':bpy.data.filepath,'object':obj.as_pointer(),'mesh':obj.data.as_pointer(),
       'masks':masks(),'stack':[layers.layer_name(p) for p in layers.stack(obj.active_material)[1]],
       'canvas':bpy.context.scene.tool_settings.image_paint.canvas.name}
assert before['file']==after['file'] and before['object']==after['object'] and before['mesh']==after['mesh']
assert before['masks']==after['masks'],'Painting pixels unexpectedly changed'
assert after['stack'][0]==selected.name
(ROOT/'live-fix-verification.json').write_text(json.dumps({'backup':str(backup),'before':before,'after':after,'version':[2,10,3]},indent=2),encoding='utf-8')
print('Paint order fixed. Saved strokes and mesh preserved.')
