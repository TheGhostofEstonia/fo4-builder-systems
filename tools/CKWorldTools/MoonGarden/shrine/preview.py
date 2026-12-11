"""Reopen the delivered source and render its two stored inspection views."""
from pathlib import Path
import bpy

here=Path(__file__).resolve().parent
scene=bpy.context.scene
for view,name in [('Fountain portrait','Fountain'),('Offering detail','Offering'),('Sanctuary portrait','Sanctuary')]:
    bpy.data.collections['05  •  Open stone sanctuary'].hide_render=view!='Sanctuary portrait'
    scene.camera=bpy.data.objects[view]
    scene.render.filepath=str(here/(name+'.png'))
    bpy.ops.render.render(write_still=True)
