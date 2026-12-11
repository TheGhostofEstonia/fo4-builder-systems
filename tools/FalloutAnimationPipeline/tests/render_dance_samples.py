"""Render front/side checkpoints from the decoded, animated female dance preview."""
from pathlib import Path
import bpy
from mathutils import Vector

output=Path(bpy.data.filepath).parent
scene=bpy.context.scene;camera=scene.camera
for name,frame,position in [('front-start',1,(0,280,90)),('front-quarter',16,(0,280,90)),
                            ('front-middle',31,(0,280,90)),('front-three-quarter',46,(0,280,90)),
                            ('side-middle',31,(280,0,90))]:
    scene.frame_set(frame);camera.location=position
    camera.rotation_euler=(Vector((0,0,70))-camera.location).to_track_quat('-Z','Y').to_euler()
    scene.render.filepath=str(output/(name+'.png'))
    bpy.ops.render.render(write_still=True)
