"""Blender: author a low, open-ended flatcar for moving-collision ride tests.

blender --background --factory-startup --python examples/make_ride_flatcar.py -- OUTPUT.blend
Metric units, origin at the car centre, +Y forward. Deck top 0.21 m above the rails so the
player can step or hop on; low side rails show whether walls of a moving body push the player.
"""
import sys
from pathlib import Path
import bpy

out = Path(sys.argv[sys.argv.index("--") + 1])
bpy.ops.wm.read_factory_settings(use_empty=True)

def box(name, size, location):
    bpy.ops.mesh.primitive_cube_add(size=1, location=location)
    obj = bpy.context.object; obj.name = name; obj.data.name = name; obj.scale = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    return obj

box("deck", (3.0, 12.0, 0.09), (0, 0, 0.165))
box("rail_left", (0.08, 12.0, 0.6), (-1.46, 0, 0.51))
box("rail_right", (0.08, 12.0, 0.6), (1.46, 0, 0.51))
for i, (x, y) in enumerate(((-1.1, 4.5), (1.1, 4.5), (-1.1, -4.5), (1.1, -4.5)), 1):
    bpy.ops.mesh.primitive_cylinder_add(radius=0.1, depth=0.12, vertices=16, location=(x, y, 0.1), rotation=(0, 1.5707963, 0))
    wheel = bpy.context.object; wheel.name = f"wheel{i}"
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=False)
bpy.context.scene.unit_settings.scale_length = 1
out.parent.mkdir(parents=True, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=str(out))
print("OK", out)
