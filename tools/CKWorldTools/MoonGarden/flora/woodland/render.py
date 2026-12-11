"""Photograph each actual Blender clump with the same lighting and a fitted study view."""
import bpy,json
from mathutils import Vector
from pathlib import Path
here=Path(__file__).resolve().parent
out=here/'previews';out.mkdir(exist_ok=True)
scene=bpy.context.scene;camera=scene.camera
for name in json.loads((here/'manifest.json').read_text()):
    for model in [ob for ob in scene.objects if ob.get('Species asset')]:model.hide_render=model.name!=name
    ob=bpy.data.objects[name]
    p=[ob.matrix_world@v.co for v in ob.data.vertices]
    look=Vector((.37,-1,.48 if name in ('DigitalisPurpurea','IrisPseudacorus','FilipendulaUlmaria') else .75)).normalized()
    view=(-look).to_track_quat('-Z','Y')
    corners=[view.inverted()@v for v in p]
    lo=Vector([min(v[i] for v in corners) for i in range(3)]);hi=Vector([max(v[i] for v in corners) for i in range(3)])
    center=view@((lo+hi)*.5)
    camera.location=center+look*200;camera.rotation_euler=view.to_euler();camera.data.ortho_scale=1.15*max((hi-lo).x,(hi-lo).y)
    scene.render.filepath=str(out/(name+'.jpg'))
    bpy.ops.render.render(write_still=True)
