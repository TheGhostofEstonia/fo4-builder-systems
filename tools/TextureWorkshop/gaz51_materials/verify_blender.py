"""Validate installed DDS maps and real Texture Workshop paint layer setup.
Run in a separate factory Blender session; never touches the user's live scene.
"""
from pathlib import Path
import sys,json
import bpy
import numpy as np
ROOT=Path(__file__).resolve().parent
catalog=json.loads((ROOT/'catalog.json').read_text())
DEST=Path(catalog['destination'])
sys.path.insert(0,str(Path.home()/r'AppData\Roaming\Blender Foundation\Blender\5.2\scripts\addons'))
bpy.ops.preferences.addon_enable(module='texture_workshop')
from texture_workshop import core,library,material_paint
items,warnings=library.discover(DEST)
assert not warnings,warnings
assert len(items)==len(catalog['materials']),len(items)
requested=set(sys.argv[sys.argv.index('--')+1:]) if '--' in sys.argv else set()
by_slug={m['slug'].lower():m for m in catalog['materials']}
scene=bpy.context.scene
scene.render.engine='CYCLES';scene.cycles.device='CPU';scene.cycles.samples=16
scene.cycles.use_denoising=True
scene.render.threads_mode='FIXED';scene.render.threads=4
scene.render.resolution_x=384;scene.render.resolution_y=384;scene.render.resolution_percentage=100
scene.render.image_settings.file_format='PNG';scene.view_settings.view_transform='AgX'
scene.world.use_nodes=True
scene.world.node_tree.nodes['Background'].inputs['Color'].default_value=(.3,.3,.3,1)
scene.world.node_tree.nodes['Background'].inputs['Strength'].default_value=.4
# Factory scene contents are disposable; user session is a separate process.
for obj in list(bpy.data.objects):bpy.data.objects.remove(obj,do_unlink=True)
bpy.ops.object.camera_add(location=(0,-.7,3));camera=bpy.context.object
camera.rotation_euler=(-camera.location).to_track_quat('-Z','Y').to_euler()
camera.data.type='ORTHO';camera.data.ortho_scale=2.3;scene.camera=camera
bpy.ops.object.light_add(type='AREA',location=(-1.2,-1.5,2.5));light=bpy.context.object
light.data.energy=160;light.data.size=2
light.rotation_euler=(-light.location).to_track_quat('-Z','Y').to_euler()
review=ROOT/'review';review.mkdir(exist_ok=True)
proof=[]
for item in items:
    m=by_slug[item['name']]
    if requested and m['id'] not in requested: continue
    assert set(item['maps'])==({'color','normal_dx','smoothspec','emissive'} if m['emittance_multiplier'] else {'color','normal_dx','smoothspec'})
    maps={role:core.read_image(path,role not in {'color','emissive'}) for role,path in item['maps'].items()}
    assert all(core.image_size(im)==(2048,2048) for im in maps.values())
    normal=core.pixels(maps['normal_dx'])[::16,::16,:2]*2-1
    assert np.isfinite(normal).all() and float((normal**2).sum(2).max())<1
    alpha=core.pixels(maps['color'])[::16,::16,3]
    assert alpha.max()<.5 if m['opacity_mode']=='BLEND' else alpha.min()>.99
    mat=core.pbr_material(maps,m['slug'],decal=m['opacity_mode']=='BLEND',coverage='ALPHA')
    # Inspect lit maps with emission disabled to expose errors hidden by glow.
    for node in mat.node_tree.nodes:
        if node.type=='BSDF_PRINCIPLED':node.inputs['Emission Strength'].default_value=0
    if m['id'] in {'1','2','7','9','12','14','15','16','20','22','24','26','27','28'}:
        bpy.ops.mesh.primitive_plane_add(size=2);plane=bpy.context.object;plane.data.materials.append(mat)
        scene.render.filepath=str(review/(m['slug']+'.png'));bpy.ops.render.render(write_still=True)
        bpy.data.objects.remove(plane,do_unlink=True)
    proof.append(dict(material=m['slug'],maps=list(maps),dimensions=[2048,2048],nodes=len(mat.node_tree.nodes),alpha_range=[float(alpha.min()),float(alpha.max())]))
    bpy.data.materials.remove(mat,do_unlink=True)
    for im in maps.values():bpy.data.images.remove(im,do_unlink=True)
    print('VERIFIED '+m['slug'],flush=True)

# Exercise the real material-paint preparation path twice on an isolated mesh.
from types import SimpleNamespace
bpy.ops.mesh.primitive_cube_add(size=.6);obj=bpy.context.object
keys=[];mask_names=[]
paint_items=[item for item in items if not requested or by_slug[item['name']]['id'] in requested]
for record in paint_items[:2]:
    item=SimpleNamespace(name=record['name'],source_folder=record['folder'],**record['maps'])
    mat,mask=material_paint.prepare(bpy.context,item,'CUSTOM',256)
    key=material_paint.key(item,'CUSTOM');keys.append(key);mask_names.append(mask.image.name)
    parts=material_paint.nodes_for(mat,key)
    paths={n.image.get('tw_source') for n in parts['surface'].node_tree.nodes if n.type=='TEX_IMAGE' and n.image}
    assert set(record['maps'].values())<=paths
assert len(set(keys))==2 and len(set(mask_names))==2
report=dict(materials=proof,paint_switch=dict(distinct_layer_keys=True,distinct_masks=True,source_maps_match=True),runtime_game_verified=False)
(review/('military_validation.json' if requested else 'validation.json')).write_text(json.dumps(report,indent=2))
print(f'PASS: {len(proof)} materials, {sum(len(p["maps"]) for p in proof)} maps, distinct paint layers',flush=True)
