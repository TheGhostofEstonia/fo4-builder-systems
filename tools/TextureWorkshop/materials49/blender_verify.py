"""Verify the delivered library through the installed Texture Workshop loader.

Runs only in a factory-startup background Blender process, never a user's scene.
"""
import json
import sys
from pathlib import Path

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parent
DEST = Path(r'E:\000EXTRACT\UPT_RetroWasteland49')
sys.path.insert(0, str(Path.home() / r'AppData\Roaming\Blender Foundation\Blender\5.2\scripts\addons'))
from texture_workshop import core, library

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.engine = 'CYCLES'
scene.cycles.device = 'CPU'
scene.cycles.samples = 24
scene.cycles.use_denoising = True
scene.render.threads_mode = 'FIXED'
scene.render.threads = 4
scene.render.resolution_x = 768
scene.render.resolution_y = 768
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = 'PNG'
scene.view_settings.view_transform = 'AgX'
world = bpy.data.worlds.new('Neutral review world')
world.use_nodes = True
world.node_tree.nodes['Background'].inputs['Color'].default_value = (.3,.3,.3,1)
world.node_tree.nodes['Background'].inputs['Strength'].default_value = .35
scene.world = world
bpy.ops.object.camera_add(location=(0,-.45,3))
camera = bpy.context.object
camera.rotation_euler = (-camera.location).to_track_quat('-Z','Y').to_euler()
camera.data.type = 'ORTHO'
camera.data.ortho_scale = 2.23
scene.camera = camera
bpy.ops.object.light_add(type='AREA',location=(-1.5,-1,2.4))
light = bpy.context.object
light.data.energy = 190
light.data.shape = 'DISK'
light.data.size = 2.5
light.rotation_euler = (-light.location).to_track_quat('-Z','Y').to_euler()

items,warnings = library.discover(DEST)
assert not warnings
requested = sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else []
render_ids = set(requested or ['03','04','11','20','27','31','35','44','46'])
proof = []
for item in items:
    slug = item['name']
    ident = slug[:2]
    if requested and ident not in requested:
        continue
    maps = {role:core.read_image(path, data=role not in {'color','emissive'}) for role,path in item['maps'].items()}
    assert all(tuple(im.size) == (2048,2048) and im.has_data for im in maps.values())
    cutout = ident in ('31','35')
    mat = core.pbr_material(maps,slug,decal=cutout,coverage='ALPHA')
    proof.append({'material':slug,'maps':list(maps),'image_size':[2048,2048],
                  'material_nodes':len(mat.node_tree.nodes),'rendered':ident in render_ids})
    if ident in render_ids:
        bpy.ops.mesh.primitive_plane_add(size=2)
        plane = bpy.context.object
        plane.data.materials.append(mat)
        scene.render.filepath = str(ROOT/'review'/f'{slug}_blender.png')
        bpy.ops.render.render(write_still=True)
        bpy.data.objects.remove(plane,do_unlink=True)
    bpy.data.materials.remove(mat,do_unlink=True)
    for im in list(maps.values()):
        bpy.data.images.remove(im,do_unlink=True)
    print('VERIFIED '+slug, flush=True)
(ROOT/'review'/'blender_validation.json').write_text(json.dumps(proof,indent=2),encoding='utf-8')
print('VERIFIED_TOTAL '+str(len(proof)),flush=True)
