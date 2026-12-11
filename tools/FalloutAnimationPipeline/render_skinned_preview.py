"""Render decoded HKX on isolated vanilla body/hand skinning, without game changes."""
from pathlib import Path
import argparse, json, sys
import bpy
from mathutils import Matrix, Quaternion, Vector

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
from pipeline import nifly_directory
sys.path.insert(0,str(nifly_directory()))
from validate_hkx import load_reader
from root_motion import read_root_motion
from pipeline import profile_data
import addon_utils

p=argparse.ArgumentParser();p.add_argument('--input',required=True);p.add_argument('--output',required=True);p.add_argument('--frame',type=int,default=60)
p.add_argument('--animate',action='store_true')
p.add_argument('--profile',default='human_third');p.add_argument('--meshes',nargs='+',type=Path);p.add_argument('--skeleton',type=Path)
p.add_argument('--gender',choices=('male','female'),default='male')
p.add_argument('--assets',type=Path,default=ROOT/'reference/preview/meshes/actors/character/characterassets')
a=p.parse_args(sys.argv[sys.argv.index('--')+1:])
bpy.ops.wm.read_factory_settings(use_empty=True)
addon_utils.enable('io_scene_nifly',default_set=True,persistent=False)
assets=a.assets
mesh_names=[a.gender+'body.nif',a.gender+'hands.nif']
mesh_paths=a.meshes or [assets/name for name in mesh_names]
if len({m.parent.resolve() for m in mesh_paths})!=1:raise ValueError('Preview meshes must be in the same directory')
result=bpy.ops.import_scene.pynifly(filepath=str(mesh_paths[0]),files=[{'name':m.name} for m in mesh_paths],directory=str(mesh_paths[0].parent),
    reference_skel=str(a.skeleton or assets/'skeleton.nif') if (a.skeleton or (assets/'skeleton.nif').is_file()) else '',rename_bones=False,rotate_bones_pretty=False,
    blender_xf=False,import_tris=False,import_cutpoints=False,import_animations=False,import_collisions=False,
    apply_skinning=True,import_shapekeys=False)
if 'FINISHED' not in result:raise RuntimeError('NIF import failed')
arms=[o for o in bpy.data.objects if o.type=='ARMATURE']
if len(arms)!=1:raise RuntimeError(f'Expected one skin armature; got {len(arms)}')
arm=arms[0]
profile=profile_data(a.profile)
animation=load_reader().load_fo4_animation(a.input)
motion=read_root_motion(a.input)
def trajectory(sample):
    if not motion['present']:return Matrix.Identity(4)
    values=motion['samples'];position=sample*(len(values)-1)/max(1,animation.num_frames-1);lo=int(position);hi=min(lo+1,len(values)-1);f=position-lo
    t=[v+(w-v)*f for v,w in zip(values[lo],values[hi])]
    return Matrix.Translation(Vector(t[:3])) @ Matrix.Rotation(t[3],4,'Z')
frame=min(a.frame,animation.num_frames-1)
def depth(b):return 1+depth(b.parent) if b.parent else 0
ordered=sorted(arm.data.bones,key=depth)
previous_quaternions={}
head_samples=[]
for sample in (range(animation.num_frames) if a.animate else [frame]):
    if a.animate:bpy.context.scene.frame_set(sample+1)
    world={}
    for i,name in enumerate(profile['bones']):
        track=animation.tracks[i];q=track.rotations[sample]
        m=Matrix.LocRotScale(Vector(track.translations[sample]),Quaternion((q[3],*q[:3])),Vector(track.scales[sample]))
        parent=profile['parents'][i]
        world[name.casefold()]=world[profile['bones'][parent].casefold()] @ m if parent>=0 else trajectory(sample) @ m
    if 'head' in world:head_samples.append((sample,world['head'].copy()))
    posed={}
    for bone in ordered:
        parent=bone.parent
        local=parent.matrix_local.inverted_safe() @ bone.matrix_local if parent else bone.matrix_local
        target=world.get(bone.name.casefold())
        if target is None:target=posed[parent.name] @ local if parent else bone.matrix_local.copy()
        posed[bone.name]=target
        current_local=posed[parent.name].inverted_safe() @ target if parent else target
        basis=local.inverted_safe() @ current_local
        pb=arm.pose.bones[bone.name];pb.rotation_mode='QUATERNION';pb.location=basis.translation
        rotation=basis.to_quaternion()
        if bone.name in previous_quaternions:rotation.make_compatible(previous_quaternions[bone.name])
        previous_quaternions[bone.name]=rotation.copy()
        pb.rotation_quaternion=rotation;pb.scale=basis.to_scale()
        if a.animate:
            for channel in ('location','rotation_quaternion','scale'):pb.keyframe_insert(channel,frame=sample+1)
if a.animate:
    scene=bpy.context.scene;scene.frame_start=1;scene.frame_end=animation.num_frames
    scene.render.fps=30;scene.render.fps_base=30*animation.frame_duration;scene.frame_set(frame+1)
bpy.context.view_layer.update()
meshes=[o for o in bpy.data.objects if o.type=='MESH']
for obj in meshes:
    obj.data.materials.clear()
    obj.color=(.56,.64,.68,1)
    for polygon in obj.data.polygons:polygon.use_smooth=True
    obj.hide_render=False
arm.hide_render=True
# Simple head form gives orientation context; the imported body and hands retain real skin weights.
head=None
if a.profile=='human_third':
    bpy.ops.mesh.primitive_uv_sphere_add(segments=24,ring_count=16,location=(0,0,124),scale=(8,8,11))
    head=bpy.context.object;head.name='PreviewHead';head.color=(.38,.43,.48,1)
# Body-only NIFs may omit the unweighted head bone. Animate this orientation prop directly.
reference={}
for i,name in enumerate(profile['bones']):
    pose=profile['reference_pose'][i];q=pose['rotation']
    transform=Matrix.LocRotScale(Vector(pose['translation']),Quaternion((q[3],*q[:3])),Vector((1,1,1)))
    parent=profile['parents'][i]
    reference[name]=reference[profile['bones'][parent]] @ transform if parent>=0 else transform
if head:head.rotation_mode='QUATERNION'
for sample,transform in (head_samples if a.profile=='human_third' else []):
    delta=transform @ reference['HEAD'].inverted_safe()
    head.location=delta @ Vector((0,0,124));head.rotation_quaternion=delta.to_quaternion()
    if a.animate:
        head.keyframe_insert('location',frame=sample+1);head.keyframe_insert('rotation_quaternion',frame=sample+1)
if a.animate:scene.frame_set(frame+1)
scene=bpy.context.scene
scene.render.engine='BLENDER_WORKBENCH';scene.display.shading.light='STUDIO'
scene.display.shading.color_type='OBJECT';scene.display.shading.show_shadows=True
scene.display.shading.show_cavity=True;scene.display.shading.cavity_type='BOTH'
scene.display.shading.background_type='WORLD'
if scene.world is None:scene.world=bpy.data.worlds.new('PreviewWorld')
scene.world.color=(.055,.065,.08)
scene.render.resolution_x=900;scene.render.resolution_y=900;scene.render.resolution_percentage=100
bpy.ops.object.camera_add(location=(150,240,140))
camera=bpy.context.object;target=Vector((0,0,70))
if a.profile!='human_third':
    points=[m.matrix_world @ Vector(c) for m in meshes for c in m.bound_box]
    if points:
        low=Vector(tuple(min(p[i] for p in points) for i in range(3)));high=Vector(tuple(max(p[i] for p in points) for i in range(3)))
        target=(low+high)/2;extent=max((high-low).length,1);camera.location=target+Vector((extent,extent,extent*.6));camera.data.ortho_scale=extent*1.2
camera.rotation_euler=(target-camera.location).to_track_quat('-Z','Y').to_euler()
camera.data.type='ORTHO'
if a.profile=='human_third':
    camera.data.ortho_scale=165
    if motion['present']:
        low=Vector(tuple(min(s[i] for s in motion['samples']) for i in range(3)))
        high=Vector(tuple(max(s[i] for s in motion['samples']) for i in range(3)))
        offset=(low+high)/2;camera.location+=offset;target+=offset
        camera.data.ortho_scale=165+max(high-low)
        camera.rotation_euler=(target-camera.location).to_track_quat('-Z','Y').to_euler()
scene.camera=camera
scene.render.image_settings.file_format='PNG';scene.render.filepath=str(Path(a.output).resolve())
scene.view_settings.view_transform='Standard'
bpy.ops.wm.save_as_mainfile(filepath=str(Path(a.output).with_suffix('.blend').resolve()))
bpy.ops.render.render(write_still=True)
summary={'input':a.input,'frame':frame,'source_meshes':[str(m) for m in mesh_paths],'gender':a.gender if not a.meshes else 'custom','armature_bones':len(arm.data.bones),
         'animation_frames':animation.num_frames if a.animate else 1,'extracted_root_trajectory_applied':motion['present'],
         'meshes':[{'name':m.name,'vertices':len(m.data.vertices),'skin_modifiers':[mod.type for mod in m.modifiers]} for m in meshes],
         'limitation':'Decoded animation on imported NIF skin weights; not an in-game screenshot or runtime test'}
Path(a.output).with_suffix('.json').write_text(json.dumps(summary,indent=2))
