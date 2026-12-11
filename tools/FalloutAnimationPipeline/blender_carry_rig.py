"""Create the small open-deck carrying test source in a background Blender process."""
import sys
from pathlib import Path
import bpy

out=Path(sys.argv[sys.argv.index('--')+1]).resolve()
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_cube_add(size=1,location=(0,0,.125))
floor=bpy.context.object;floor.name='CarryFloor';floor.dimensions=(2.8,7,.25)
bpy.ops.object.transform_apply(location=False,rotation=False,scale=True)
scene=bpy.context.scene;scene.unit_settings.system='METRIC';scene.unit_settings.scale_length=1;scene.render.fps=30
out.parent.mkdir(parents=True,exist_ok=True);bpy.ops.wm.save_as_mainfile(filepath=str(out))
