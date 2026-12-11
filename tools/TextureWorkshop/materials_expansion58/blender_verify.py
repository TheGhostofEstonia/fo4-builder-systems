"""Load every material through the installed add-on in a separate factory session."""
import json,sys
from pathlib import Path
import bpy

ROOT=Path(__file__).resolve().parent
catalog=json.loads((ROOT/'catalog.json').read_text(encoding='utf-8'))
DEST=Path(catalog['destination']); by_slug={m['slug']:m for m in catalog['materials']}
sys.path.insert(0,str(Path.home()/r'AppData\Roaming\Blender Foundation\Blender\5.2\scripts\addons'))
from texture_workshop import core,library

bpy.ops.wm.read_factory_settings(use_empty=True)
scene=bpy.context.scene;scene.render.engine='CYCLES';scene.cycles.device='CPU'
scene.cycles.samples=24;scene.cycles.use_denoising=True
scene.render.threads_mode='FIXED';scene.render.threads=4
scene.render.resolution_x=768;scene.render.resolution_y=768;scene.render.resolution_percentage=100
scene.render.image_settings.file_format='PNG';scene.view_settings.view_transform='AgX'
world=bpy.data.worlds.new('Neutral review world');world.use_nodes=True
world.node_tree.nodes['Background'].inputs['Color'].default_value=(.3,.3,.3,1)
world.node_tree.nodes['Background'].inputs['Strength'].default_value=.35;scene.world=world
bpy.ops.object.camera_add(location=(0,-.45,3));camera=bpy.context.object
camera.rotation_euler=(-camera.location).to_track_quat('-Z','Y').to_euler()
camera.data.type='ORTHO';camera.data.ortho_scale=2.23;scene.camera=camera
bpy.ops.object.light_add(type='AREA',location=(-1.5,-1,2.4));light=bpy.context.object
light.data.energy=190;light.data.shape='DISK';light.data.size=2.5
light.rotation_euler=(-light.location).to_track_quat('-Z','Y').to_euler()
requested=sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else []
render_ids=set(requested or ['51','57','64','71','83','96','99','100','103','105'])
items,warnings=library.discover(DEST);assert not warnings,warnings
proof=[];(ROOT/'review').mkdir(exist_ok=True)
for item in items:
    slug=item['name'];m=by_slug[slug];ident=m['id']
    maps={role:core.read_image(path,data=role not in {'color','emissive'}) for role,path in item['maps'].items()}
    assert all(tuple(im.size)==(2048,2048) and im.has_data for im in maps.values())
    mat=core.pbr_material(maps,slug,decal=m['opacity_mode']=='BLEND',coverage='ALPHA')
    # The library preview does not parse BGSM multipliers; set the same value here.
    for node in mat.node_tree.nodes:
        if node.type=='BSDF_PRINCIPLED' and 'Emission Strength' in node.inputs and m['emittance_multiplier']:
            node.inputs['Emission Strength'].default_value=m['emittance_multiplier']
    proof.append(dict(material=slug,maps=list(maps),image_size=[2048,2048],
        material_nodes=len(mat.node_tree.nodes),rendered=ident in render_ids,alpha_mode=m['opacity_mode']))
    if ident in render_ids:
        bpy.ops.mesh.primitive_plane_add(size=2);plane=bpy.context.object;plane.data.materials.append(mat)
        scene.render.filepath=str(ROOT/'review'/f'{slug}_blender.png')
        bpy.ops.render.render(write_still=True);bpy.data.objects.remove(plane,do_unlink=True)
    bpy.data.materials.remove(mat,do_unlink=True)
    for im in list(maps.values()):bpy.data.images.remove(im,do_unlink=True)
    print('VERIFIED '+slug,flush=True)
(ROOT/'review'/'blender_validation.json').write_text(json.dumps(proof,indent=2),encoding='utf-8')
print('VERIFIED_TOTAL '+str(len(proof)),flush=True)
