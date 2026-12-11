import bpy,json
from pathlib import Path
root=Path(__file__).parent
for image in bpy.data.images:
    if image.has_data and image.type!='RENDER_RESULT' and (image.is_dirty or image.get('tw_material_mask')):image.pack()
bpy.data.libraries.write(str(root/'before.blend'),{bpy.context.scene},path_remap='ABSOLUTE')
(root/'current.json').write_text(json.dumps({'scene':bpy.context.scene.name,'object':bpy.context.object.name}))
print('Paint repair snapshot saved')
