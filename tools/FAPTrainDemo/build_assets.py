"""Export the user's ten-part train and a synchronized circular NIF demonstration."""
from pathlib import Path
import json,math,sys
import bpy,bmesh,addon_utils
from mathutils import Vector,Matrix

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
sys.path.insert(0,str(HERE.parent/'BlenderAutoCollision/reference/pynifly-29.1.0'))
sys.path.insert(0,str(HERE.parent/'BlenderAutoCollision'))
import route
from route import UNITS_PER_METER as U

bpy.ops.wm.open_mainfile(filepath=str(HERE/'UserTrain-original.blend'))
source=[o for o in bpy.context.scene.objects if o.type=='MESH']
assert {o.name for o in source}=={'trainbody','door',*[f'wheel{i}' for i in range(1,9)]}
# Evaluate and copy geometry before resetting; the user's file remains unchanged.
deps=bpy.context.evaluated_depsgraph_get()
parts=[]
for obj in source:
    mesh=bpy.data.meshes.new_from_object(obj.evaluated_get(deps))
    pivot=obj.matrix_world.translation.copy()
    vertices=[list((obj.matrix_world @ v.co-pivot)*U) for v in mesh.vertices]
    faces=[list(p.vertices) for p in mesh.polygons]
    parts.append({'name':obj.name,'pivot':list(pivot*U),'vertices':vertices,'faces':faces})
min_z=min(p['pivot'][2]+min(v[2] for v in p['vertices']) for p in parts)
RAIL_HEIGHT=.15*U
TRAIN_LIFT=-min_z+RAIL_HEIGHT
bpy.ops.wm.read_factory_settings(use_empty=True)
addon_utils.enable('io_scene_nifly',default_set=True,persistent=False)
from io_scene_nifly.nif import pyn_props
scene=bpy.context.scene;scene.render.fps=route.FPS
scene.unit_settings.system='NONE';scene.unit_settings.scale_length=1
assets=HERE/'assets';assets.mkdir(exist_ok=True)

def material(name,color):
    mat=bpy.data.materials.new(name);mat.diffuse_color=(*color,1)
    mat.use_nodes=True;mat.node_tree.nodes.get('Principled BSDF').inputs['Base Color'].default_value=(*color,1)
    return mat
body_mat=material('UntexturedBody',(.30,.42,.49))
door_mat=material('UntexturedDoor',(.65,.35,.12))
wheel_mat=material('UntexturedWheels',(.12,.14,.17))
mark_mat=material('WheelRotationMarkers',(.8,.8,.75))
station_mat=material('StationBoxes',(.48,.48,.43))
rail_mat=material('TrackGuide',(.22,.23,.25))

def empty(name,parent=None):
    obj=bpy.data.objects.new(name,None);scene.collection.objects.link(obj);obj.parent=parent
    return obj
root=empty('TrainRoot');root['pynRoot']=True;root['pynBlockName']='BSFadeNode'
travel=empty('TrainMotion',root);travel.location=(0,0,TRAIN_LIFT)
objects=[];by_name={}
for part in parts:
    data=bpy.data.meshes.new(part['name']);data.from_pydata(part['vertices'],[],part['faces']);data.update()
    pivot=empty(part['name'],travel);pivot.location=part['pivot'];pivot.rotation_mode='XYZ'
    obj=bpy.data.objects.new(part['name']+'_Geometry',data);scene.collection.objects.link(obj)
    obj.parent=pivot
    obj.data.materials.append(body_mat if part['name']=='trainbody' else door_mat if part['name']=='door' else wheel_mat)
    objects.extend((pivot,obj));by_name[part['name']]=pivot

def box(name,center,size,mat,parent=None):
    bpy.ops.mesh.primitive_cube_add(size=1,location=center)
    obj=bpy.context.object;obj.name=name;obj.dimensions=size
    bpy.ops.object.transform_apply(location=False,rotation=False,scale=True)
    obj.data.materials.append(mat)
    if parent:obj.parent=parent
    return obj

# Raised bars make wheel rotation visible without textures, only on the exported demo copy.
marks=[]
for name,obj in by_name.items():
    if not name.startswith('wheel'):continue
    sign=1 if obj.location.x>0 else -1
    for j,size in enumerate(((.015,.48,.035),(.015,.035,.48))):
        mark=box(name+'_RotationMark'+str(j),(sign*.056*U,0,0),tuple(v*U for v in size),mark_mat,obj)
        marks.append(mark)

def select_only(items):
    bpy.ops.object.select_all(action='DESELECT')
    for obj in items:obj.select_set(True)
    bpy.context.view_layer.objects.active=next((o for o in items if o.type=='MESH'),items[0])

def export(path,items,animated=False,bsx_flags=1):
    """Export through PyNifly; animated files get BSX flags (1 = animated, 2 = Havok)."""
    for obj in items:
        if obj.type=='MESH' and not obj.data.uv_layers:
            uv=obj.data.uv_layers.new(name='UVMap')
            for loop in obj.data.loops:
                p=obj.data.vertices[loop.vertex_index].co
                uv.data[loop.index].uv=(p.x/U,p.y/U)
    select_only(items)
    result=bpy.ops.export_scene.pynifly(filepath=str(path),target_game='FO4',intuit_defaults=False,
        export_modifiers=False,export_animations=animated,export_full_precision=True,
        write_tris=False,blender_xf=False,preserve_hierarchy=True)
    if 'CANCELLED' in result or not path.is_file() or path.stat().st_size==0:raise RuntimeError('NIF export failed: '+str(path))
    if animated:
        from io_scene_nifly.pyn.pynifly import NifFile,BSXFlags
        with NifFile(str(path)) as nif:
            flags=nif.rootNode.get_extra_data('BSXFlags')
            if flags:flags.flags=bsx_flags
            else:BSXFlags.New(nif,flags=bsx_flags,parent=nif.rootNode)
            nif.save()

export(assets/'Train.nif',[root,travel,*objects,*marks])

# ---------------------------------------------------------------------------
# Moving train car (version 2)
# The car is its own reference, moved by Papyrus along route markers, so its
# bounds, culling and collision follow it. The NIF only animates local parts:
# door open/close and wheel rotation at the three route speeds.
# ---------------------------------------------------------------------------

def named_action(name,cyclic,frames):
    """A NiControllerSequence action spanning `frames` (frame 1 = time 0)."""
    action=bpy.data.actions.new(name);action['pynController']='NiControllerSequence'
    action.use_frame_range=True;action.frame_start=1;action.frame_end=1+frames;action.use_cyclic=cyclic
    return action

def bind(obj,action):
    """Give obj a slot in action and record it so PyNifly exports the sequence for obj."""
    obj.animation_data_create();obj.animation_data.action=action
    slot=action.slots.new(id_type='OBJECT',name=obj.name);obj.animation_data.action_slot=slot
    slots=json.loads(obj.get('pynActionSlots','{}'));slots[action.name]=slot.name_display
    obj['pynActionSlots']=json.dumps(slots)

def make_linear(action):
    for layer in action.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                for curve in bag.fcurves:
                    for key in curve.keyframe_points:key.interpolation='LINEAR'

door=by_name['door'];wheels=[by_name[f'wheel{i}'] for i in range(1,9)]
door_rest=door.location.copy()

# Door: open over DOOR_FRAMES with the route's smooth easing, and the reverse.
for name,opening in (('DoorOpen',True),('DoorClose',False)):
    action=named_action(name,False,route.DOOR_FRAMES);bind(door,action)
    for frame in range(route.DOOR_FRAMES+1):
        amount=route.smooth(frame/route.DOOR_FRAMES)
        amount=amount if opening else 1-amount
        door.location=door_rest+Vector((0,-route.DOOR_SLIDE*amount*U,0));door.keyframe_insert('location',frame=frame+1)
    make_linear(action)

# Wheels: one revolution per cycle at each segment speed used by the controller script.
WHEEL_SPEEDS={'WheelsSlow':route.PEAK_SPEED*route.RAMP[0],'WheelsMedium':route.PEAK_SPEED*route.RAMP[1],
              'WheelsFast':route.PEAK_SPEED}
for name,speed in WHEEL_SPEEDS.items():
    frames=route.wheel_period(speed)*route.FPS
    action=named_action(name,True,frames)
    for wheel in wheels:
        bind(wheel,action)
        for k in range(9):  # eighth-turn keys keep linear Euler interpolation exact
            wheel.rotation_euler.x=-math.tau*k/8;wheel.keyframe_insert('rotation_euler',frame=1+frames*k/8)
    make_linear(action)
# A stopped pose so arrival can end the cyclic wheel sequence.
action=named_action('WheelsStop',False,1)
for wheel in wheels:
    bind(wheel,action)
    for frame in (1,2):wheel.rotation_euler.x=0;wheel.keyframe_insert('rotation_euler',frame=frame)
make_linear(action)

# Export at the rest pose: door closed, wheels stopped.
door.animation_data.action=bpy.data.actions['DoorOpen'];door.animation_data.action_slot=bpy.data.actions['DoorOpen'].slots[0]
for wheel in wheels:
    stop=bpy.data.actions['WheelsStop'];wheel.animation_data.action=stop
    wheel.animation_data.action_slot=next(s for s in stop.slots if s.name_display==wheel.name)
scene.frame_set(1)

# Moving collision: the body's own triangles as one Havok compressed mesh on the
# ANIMSTATIC layer (2). The body is an open shell with a floor, end openings and a
# doorway, so a convex hull would seal the interior. The door has no collision,
# which keeps the doorway passable. The controller script switches the body to
# keyframed motion, so the collision moves with the reference.
body_part=next(p for p in parts if p['name']=='trainbody')
lift=Vector((0,0,TRAIN_LIFT))
shell=bpy.data.meshes.new('TrainCollision')
shell.from_pydata([Vector(v)+Vector(body_part['pivot'])+lift for v in body_part['vertices']],[],body_part['faces'])
shell.update()
collision=bpy.data.objects.new('TrainCollision',shell);scene.collection.objects.link(collision)
triangulated=bmesh.new();triangulated.from_mesh(shell)
bmesh.ops.triangulate(triangulated,faces=list(triangulated.faces));triangulated.to_mesh(shell);triangulated.free()
collision['pynRigidBody']='bhkPhysicsSystem';collision['pynCollisionShapeType']='compressed_mesh'
pyn_props.set_group(collision,'pyn_fo4phys',filter_hex='2',gravity_factor=0.0,collision_radius=0.0)
root['pynCollisionTarget']=collision.name

bsx=empty('TrainAnimationFlags',root);pyn_props.set_group(bsx,'pyn_bsxflags',name='BSX',value='ANIMATED')
export(assets/'TrainCar.nif',[root,travel,*objects,*marks,bsx,collision],True,bsx_flags=3)
for obj in (collision,bsx):obj.hide_set(True)

# An actual editable cyclic spline accompanies the baked transform animation.
bpy.ops.curve.primitive_bezier_circle_add(radius=route.RADIUS*U,location=(0,0,RAIL_HEIGHT))
curve=bpy.context.object;curve.name='RouteSpline_100mRadius';curve.hide_render=True
curve['radius_m']=route.RADIUS;curve['station_spacing_m']=route.STATION_SPACING

def ring(radius):
    vertices=[];faces=[];count=720
    for i in range(count):
        angle=math.tau*i/count
        for dr,z in ((-.035,0),(.035,0),(.035,.15),(-.035,.15)):
            vertices.append(((radius+dr)*U*math.cos(angle),(radius+dr)*U*math.sin(angle),z*U))
    for i in range(count):
        for j in range(4):faces.append((i*4+j,((i+1)%count)*4+j,((i+1)%count)*4+(j+1)%4,i*4+(j+1)%4))
    mesh=bpy.data.meshes.new('Rail');mesh.from_pydata(vertices,[],faces);mesh.materials.append(rail_mat)
    obj=bpy.data.objects.new('Rail',mesh);scene.collection.objects.link(obj);return obj
rails=[ring(route.RADIUS-.933),ring(route.RADIUS+.933)]
export(assets/'CircularTrack.nif',rails)

# Common station platform, boarding ramp and visible station box, located on the outside of the route.
platform_top=TRAIN_LIFT-.855*U
station_parts=[box('Platform',(2.9*U,0,platform_top/2),(3*U,12*U,platform_top),station_mat),
    box('StationMarkerBox',(4.0*U,0,platform_top+1.1*U),(.5*U,.5*U,2.2*U),door_mat)]
verts=[(4.4*U,-2*U,0),(9*U,-2*U,0),(9*U,2*U,0),(4.4*U,2*U,0),
       (4.4*U,-2*U,platform_top),(4.4*U,2*U,platform_top)]
mesh=bpy.data.meshes.new('StationRamp');mesh.from_pydata(verts,[],[(0,1,2,3),(0,4,1),(3,2,5),(4,5,2,1),(0,3,5,4)])
mesh.materials.append(station_mat);ramp=bpy.data.objects.new('StationRamp',mesh);scene.collection.objects.link(ramp);station_parts.append(ramp)
select_only(station_parts);bpy.ops.object.join();station=bpy.context.object;station.name='StationPlatform'
bpy.ops.object.transform_apply(location=True,rotation=True,scale=True)
import fo4_auto_collision
fo4_auto_collision.register()
station.f4ac.enabled=True
fo4_auto_collision.export_nif(station,bpy.context,str(assets/'Station.nif'))
station.hide_render=True;station.hide_set(True)
switch=box('RestartControl',(0,0,.5*U),(.7*U,.7*U,U),door_mat)
switch.f4ac.enabled=True
fo4_auto_collision.export_nif(switch,bpy.context,str(assets/'RestartControl.nif'))
switch.hide_set(True);switch.hide_render=True

# Preview copies show all thirteen station locations; runtime uses separate references to Station.nif.
for i,distance in enumerate(route.STATIONS):
    angle=distance/route.RADIUS
    obj=station.copy();obj.data=station.data.copy();scene.collection.objects.link(obj)
    obj.name=f'Station_{i+1:02d}';obj.hide_set(False);obj.hide_render=False
    obj.location=(route.RADIUS*U*math.cos(angle),route.RADIUS*U*math.sin(angle),0);obj.rotation_euler.z=angle
    for key in list(obj.keys()):
        if key.startswith('pynCollision'):del obj[key]
    marker=bpy.data.objects.new(f'Station_{i+1:02d}_Arc_{distance:g}m',None);scene.collection.objects.link(marker)
    marker.location=obj.location;marker.empty_display_size=50

bpy.ops.wm.save_as_mainfile(filepath=str(HERE/'TrainDemo.blend'))
manifest={'source':'UserTrain-original.blend','source_meshes':[p['name'] for p in parts],
    'units_per_meter':U,'radius_m':route.RADIUS,'station_arcs_m':route.STATIONS,'leg_lengths_m':route.LEGS,
    'duration_seconds':route.TOTAL_FRAMES/route.FPS,'fps':route.FPS,'frames':route.TOTAL_FRAMES+1,
    'station_dwell_seconds':route.DWELL_FRAMES/route.FPS,'door_slide_m':route.DOOR_SLIDE,
    'peak_speed_m_s':route.PEAK_SPEED,'wheel_turns_per_lap':route.WHEEL_TURNS,
    'wheel_speed_error_fraction':route.WHEEL_TURNS*math.tau*route.WHEEL_RADIUS/route.CIRCUMFERENCE-1,
    'train_lift_units':TRAIN_LIFT,'platform_top_units':platform_top,
    'animations':['DoorOpen','DoorClose',*WHEEL_SPEEDS,'WheelsStop'],
    'wheel_speeds_m_s':WHEEL_SPEEDS,'waypoints':len(route.waypoints()),
    'animation_method':'Train car is its own reference moved by Papyrus TranslateToRef along route markers; NIF sequences animate door and wheels',
    'collision':'Train car: compressed mesh of the body shell (interior and doorway open) on ANIMSTATIC layer, switched to keyframed motion at runtime. Station platforms and restart control: static.',
    'nifs':{p.name:p.stat().st_size for p in assets.glob('*.nif')}}
(HERE/'asset-manifest.json').write_text(json.dumps(manifest,indent=2))
print(json.dumps(manifest,indent=2))
