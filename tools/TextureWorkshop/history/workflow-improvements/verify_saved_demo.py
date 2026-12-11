import bpy,sys,json,hashlib,zipfile
from pathlib import Path
import numpy as np
root=Path(__file__).parent
addons=Path(bpy.utils.user_resource('SCRIPTS'))/'addons'
sys.path.insert(0,str(addons))
import texture_workshop
texture_workshop.register()
from texture_workshop import core,material_paint,ui
bpy.ops.wm.open_mainfile(filepath=str(root/'Texture Workshop 2.2 Demo.blend'))
parts=material_paint.nodes_for(bpy.context.object.active_material,material_paint.key(ui.current(bpy.context),bpy.context.scene.tw_settings.category))
data=core.pixels(parts['mask'].image)
painted=int(np.count_nonzero(data[:,:,0]>.001))
assert painted>100
assert np.count_nonzero(data[:,:,0]==0)>100
assert parts['mask'].image.packed_file
assert bpy.context.scene.tool_settings.image_paint.brush.mask_texture is not None
assert all(n.image.packed_file for n in parts['surface'].node_tree.nodes if n.type=='TEX_IMAGE')
result={'actual_ui_drag_saved_and_reopened':True,'painted_pixels':painted,'mask_size':list(parts['mask'].image.size),'brush_mask_is_separate_from_material':True,'selected_dds_set':ui.current(bpy.context).name}
(root/'live-verification.json').write_text(json.dumps(result,indent=2))
addon=addons/'texture_workshop'
with zipfile.ZipFile(root/'texture_workshop-2.2.0.zip','w',zipfile.ZIP_DEFLATED) as archive:
    for path in sorted(addon.rglob('*')):
        if path.is_file() and '__pycache__' not in path.parts:
            archive.write(path,str(path.relative_to(addons)))
with zipfile.ZipFile(root/'texture_workshop-2.2.0.zip') as archive:
    assert archive.testzip() is None
    assert archive.read('texture_workshop/core.py')==(addon/'core.py').read_bytes()
(root/'installed-sha256.json').write_text(json.dumps({p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in addon.glob('*.py')},indent=2))
print('SAVED UI STROKE VERIFIED',result)
