"""Reimport the exported train car and render it at route markers: door closed, door open, travelling.

The car is placed the way the plugin places the reference (marker position and heading),
so the renders show the exported geometry and sequences, not game screenshots.
"""
from pathlib import Path
import json,sys,math
import bpy,addon_utils
from mathutils import Vector
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE));import route
sys.path.insert(0,str(HERE.parent/'BlenderAutoCollision/reference/pynifly-29.1.0'))
bpy.ops.wm.read_factory_settings(use_empty=True)
addon_utils.enable('io_scene_nifly',default_set=True,persistent=False)
scene=bpy.context.scene;scene.render.fps=route.FPS
U=route.UNITS_PER_METER


def load(name,animated=False):
    before=set(bpy.data.objects)
    result=bpy.ops.import_scene.pynifly(filepath=str(HERE/'assets'/name),rename_bones=False,
        rotate_bones_pretty=False,blender_xf=False,import_animations=animated,import_collisions=False,
        import_shapekeys=False,import_tris=False)
    assert 'FINISHED' in result
    return [o for o in bpy.data.objects if o not in before]


def place(objects,x,y,heading):
    """Move the imported root like a reference at (x, y) with Bethesda heading (clockwise radians)."""
    for obj in objects:
        if obj.parent not in objects:
            obj.location=(x,y,0);obj.rotation_euler=(0,0,-heading)


def apply_sequence(name,frame):
    """Show one NIF sequence at a frame on the objects it animates."""
    from io_scene_nifly.nif.controller import apply_animation
    apply_animation(name,scene);scene.frame_set(frame)


car=load('TrainCar.nif',True)
station=load('Station.nif');track=load('CircularTrack.nif')
place(station,route.RADIUS*U,0,0)
for obj in car+station+track:
    if obj.type=='MESH':
        obj.data.materials.clear();obj.hide_render=False
        obj.color=(.32,.43,.5,1) if 'body' in obj.name else (.75,.4,.14,1) if 'door' in obj.name else (.17,.19,.22,1)
        if 'RotationMark' in obj.name:obj.color=(.85,.85,.8,1)
        if obj in station:obj.color=(.48,.48,.43,1)

bpy.ops.mesh.primitive_plane_add(size=18000);bpy.context.object.color=(.24,.26,.27,1)
scene.render.engine='BLENDER_WORKBENCH';scene.display.shading.light='STUDIO'
scene.display.shading.color_type='OBJECT';scene.display.shading.show_shadows=True;scene.display.shading.show_cavity=True
if scene.world is None:scene.world=bpy.data.worlds.new('PreviewWorld')
scene.world.color=(.055,.065,.08)
scene.render.resolution_x=1200;scene.render.resolution_y=800
bpy.ops.object.camera_add();camera=bpy.context.object;camera.data.type='ORTHO';camera.data.ortho_scale=1250;scene.camera=camera
camera.data.clip_start=.1;camera.data.clip_end=50000
out=HERE/'preview';out.mkdir(exist_ok=True)

points=route.waypoints();checks=[]
for name,index,sequence,frame in (('closed',0,'DoorClose',1+route.DOOR_FRAMES),('open',0,'DoorOpen',1+route.DOOR_FRAMES),
                                  ('travelling',4,'WheelsFast',1)):
    point=points[index];x,y=point['x']*U,point['y']*U
    place(car,x,y,point['heading']);apply_sequence(sequence,frame)
    theta=-point['heading'];right=Vector((math.cos(theta),math.sin(theta),0));forward=Vector((-math.sin(theta),math.cos(theta),0))
    target=Vector((x,y,120));camera.location=target+right*1150-forward*950+Vector((0,0,500))
    camera.rotation_euler=(target-camera.location).to_track_quat('-Z','Y').to_euler()
    scene.render.filepath=str(out/(name+'.png'));scene.render.image_settings.file_format='PNG'
    bpy.ops.render.render(write_still=True)
    checks.append({'name':name,'marker':index,'sequence':sequence,'frame':frame})
bpy.ops.wm.save_as_mainfile(filepath=str(out/'ExportedTrainPreview.blend'))
(out/'readback.json').write_text(json.dumps({'input':'TrainCar.nif','animation_actions':sorted(a.name for a in bpy.data.actions),
    'train_meshes':[o.name for o in car if o.type=='MESH'],'checks':checks,'runtime_test':False},indent=2))
