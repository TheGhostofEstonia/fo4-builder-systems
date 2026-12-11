"""Author the GAZ-51 driver on the native Fallout 4 rig. Coordinates in the choreography are truck metres."""
import json
import math
from pathlib import Path

import bpy
import bmesh
from mathutils import Matrix, Quaternion, Vector

HERE = Path(__file__).resolve().parent
BUILD = HERE / 'animation-build'
BUILD.mkdir(exist_ok=True)
U = 69.99125
ANCHOR = Vector((.43, .24, .67))  # Keep the actor root on the furniture marker throughout entry.
CENTER = Vector((.43, -.28, 1.555))
AXIS = Vector((-.06, .525, .44)).normalized()
SIDE = (Vector((1, 0, 0)) - AXIS * AXIS.x).normalized()
RADIUS = .205
LOCK = math.degrees(.49*8)
SAMPLES = 151
SEATED_FRAME = 76
END = 121  # Hold the last keyed pose while the engine claims the furniture.
FLIP = Matrix.Rotation(math.pi, 3, 'Z')
V = Vector


def actor(point):
    return FLIP @ (V(point) - ANCHOR) * U


def curve(keys, frame):
    for (a, pa), (b, pb) in zip(keys, keys[1:]):
        if frame <= b:
            t = max(0, (frame-a)/(b-a))
            return V(pa).lerp(V(pb), t*t*(3-2*t))
    return V(keys[-1][1])


def transform(p, q):
    return Matrix.LocRotScale(p, q, V((1, 1, 1)))


profile = json.loads((HERE.parents[1] / 'profiles/human_third.json').read_text())
names = profile['bones']
parents = dict(zip(names, [names[p] if p >= 0 else None for p in profile['parents']]))
local, rest = {}, {}
for name, data in zip(names, profile['reference_pose']):
    x,y,z,w = data['rotation']
    local[name] = transform(V(data['translation']), Quaternion((w,x,y,z)))
    rest[name] = rest[parents[name]] @ local[name] if parents[name] else local[name]
seated = {n:(FLIP @ Matrix([row[:3] for row in m]).transposed()).to_quaternion()
          for n,m in json.loads((HERE/'seated_reference.json').read_text()).items()}
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.preferences.filepaths.save_version = 0
scene = bpy.context.scene
scene.render.fps = 30
arm = bpy.data.objects.new('Root', bpy.data.armatures.new('Fallout 4 human'))
scene.collection.objects.link(arm)
bpy.context.view_layer.objects.active = arm
arm.select_set(True)
arm.show_in_front = True
bpy.ops.object.mode_set(mode='EDIT')
for name in names[1:]:
    b = arm.data.edit_bones.new(name)
    b.length = 3
    b.matrix = rest[name]
    if parents[name] != 'Root':
        b.parent = arm.data.edit_bones[parents[name]]
bpy.ops.object.mode_set(mode='OBJECT')
arm.animation_data_create()
hip = [(1,(1.42,.18,.98)),(15,(1.34,.16,.91)),(29,(1.22,.13,.98)),
       (43,(1.04,.10,1.31)),(53,(.83,.12,1.47)),(65,(.55,.20,1.34)),(76,(.43,.24,1.188))]
feet = {
    'R':[(1,(1.29,.17,.082)),(12,(1.28,.13,.10)),(21,(1.19,-.02,.78)),(29,(1.04,-.05,.757)),
         (50,(1.04,-.05,.757)),(60,(.81,-.15,1.00)),(71,(.31,-.14,.79))],
    'L':[(1,(1.55,.19,.082)),(31,(1.55,.19,.082)),(40,(1.43,.19,.39)),(54,(1.08,.16,.77)),
         (60,(.94,.09,.94)),(72,(.55,-.13,.79))]}
hands = {
    'R':[(1,(1.17,.16,.94)),(15,(1.08,.04,1.19)),(28,(.90,-.09,1.63)),(45,(.86,-.12,1.66))],
    'L':[(1,(1.65,.17,.94)),(18,(1.62,.12,1.02)),(32,(1.45,.02,1.20)),(48,(1.16,-.05,1.48))]}

def regrip(side, angle):
    # The inside hand repositions first. The other hand holds the rim throughout each transfer.
    first = (side=='L') == (angle>=0)
    intervals = ((30,65,102),(138,173,102)) if first else ((70,105,115),(183,218,115))
    slip, lift = 0,0
    for start,end,travel in intervals:
        t = min(1,max(0,(abs(angle)-start)/(end-start)))
        slip += travel*t*t*(3-2*t)
        lift += math.sin(math.pi*t)**2
    return math.copysign(1,angle)*(abs(angle)-slip),lift


def wheel_grip(side, angle):
    sign = 1 if side == 'L' else -1
    phase, lift = regrip(side,angle)
    spin = Quaternion(AXIS, math.radians(phase))
    palm = CENTER + spin @ (SIDE * sign * RADIUS) + AXIS*(.065*lift)
    # Index knuckles lie about 7.5 game units beyond the wrist along local X.
    reach = (spin @ V((0,-.96,.28))).normalized()
    x = FLIP @ reach
    lateral = FLIP @ (spin @ SIDE) * sign
    z = (lateral-x*lateral.dot(x)).normalized()
    y = z.cross(x).normalized()
    return palm, palm-reach*(7.5/U), Matrix((x,y,z)).transposed().to_quaternion()


def solve_chain(first, middle, end, target, pole, pose):
    def aim(bone, child, direction):
        q = pose[bone].to_quaternion()
        along = rest[bone].to_quaternion().inverted() @ (rest[child].translation-rest[bone].translation)
        return (q @ along).rotation_difference(direction) @ q

    start = pose[first].translation
    delta = target - start
    axis = delta.normalized()
    a = (rest[middle].translation-rest[first].translation).length
    b = (rest[end].translation-rest[middle].translation).length
    dist = max(abs(a-b)+.01,min(delta.length,a+b-.01))
    along = (a*a-b*b+dist*dist)/(2*dist)
    bend = (pole-axis*pole.dot(axis)).normalized()
    elbow = start+axis*along+bend*math.sqrt(max(0,a*a-along*along))
    return {first:aim(first,middle,elbow-start), middle:aim(middle,end,start+axis*dist-elbow)}


def make_pose(frame, angle, steer):
    mix = min(1,max(0,(frame-28)/48))
    mix = mix*mix*(3-2*mix)
    leaning = Quaternion((1,0,0), math.radians(-29)*mix)
    rots = {n:rest[n].to_quaternion().slerp(q,mix) for n,q in seated.items()}
    for n in ('SPINE1','SPINE2','Chest','LArm_Collarbone','RArm_Collarbone','Neck','HEAD'):
        if n in rots: rots[n] = leaning @ rots[n]
    hip_pos = actor(curve(hip,frame))
    def fk():
        out = {}
        for n in names:
            m = out[parents[n]] @ local[n] if parents[n] else local[n].copy()
            if n in rots: m = transform(m.translation, rots[n])
            if n == 'COM': m.translation = hip_pos
            out[n] = m
        return out
    pose = fk()
    aims = {}
    for side in ('L','R'):
        leg,armname = side+'Leg_',side+'Arm_'
        foot = actor(curve(feet[side],frame))
        rots.update(solve_chain(leg+'Thigh',leg+'Calf',leg+'Foot',foot,V((0,1,.05)),pose))
        rots[leg+'Foot'] = rest[leg+'Foot'].to_quaternion()
        palm,wrist,grip = wheel_grip(side,angle)
        wristkeys = hands[side]+[(69 if side=='R' else 76,tuple(wrist))]
        wrist_target = actor(wrist if steer else curve(wristkeys,frame))
        rots.update(solve_chain(armname+'UpperArm',armname+'ForeArm1',armname+'Hand',wrist_target,
                                V((-.50 if side=='L' else .50,-.22,-1)),pose))
        weight = min(1,max(0,(frame-37)/35))
        relaxed = (V((1,0,0)).rotation_difference(V((0,.12,-1)).normalized()))
        rots[armname+'Hand'] = relaxed.slerp(grip,weight)
        aims[side] = (foot,actor(palm))
    result = fk()
    # Curl fingers around the rim, preserving each digit's native spread and thumb opposition.
    for n in names:
        if 'Finger' not in n: continue
        curl = (.22 if 'Finger1' in n else .78)*min(1,max(0,(frame-43)/29))
        if steer: curl *= 1-.85*regrip(n[0],angle)[1]
        b = result[parents[n]] @ local[n]
        result[n] = b @ Matrix.Rotation(curl*(1 if n.startswith('L') else -1),4,'Z')
    return result, aims


def action(name):
    a = bpy.data.actions.new(name)
    a.use_fake_user = True
    arm.animation_data.action = a
    return a


def key_pose(pose, frame, previous):
    for n in names[1:]:
        pb = arm.pose.bones[n]
        pb.rotation_mode = 'QUATERNION'
        basis = local[n].inverted() @ pose[parents[n]].inverted() @ pose[n]
        q = basis.to_quaternion()
        if n in previous: q.make_compatible(previous[n])
        previous[n] = q.copy()
        pb.rotation_quaternion = q
        pb.keyframe_insert('rotation_quaternion', frame=frame,group=n)
        if n == 'COM':
            pb.location = basis.translation
            pb.keyframe_insert('location',frame=frame,group=n)


entry = action('GAZ51 • Step onto running board and take wheel')
arm['wheel_degrees'] = 0.0
arm.keyframe_insert('["wheel_degrees"]',frame=1)
prev = {}
plant_error = 0
for f in range(1,END+1):
    pose,targets = make_pose(f,0,False)
    key_pose(pose,f,prev)
    if 29<=f<=50: plant_error = max(plant_error,(pose['RLeg_Foot'].translation-targets['R'][0]).length/U)
scene.frame_start,scene.frame_end = 1,END
scene.frame_set(1)
bpy.ops.export_scene.fbx(filepath=str(BUILD/'GAZ51Entry.fbx'),use_selection=True,object_types={'ARMATURE'},
    add_leaf_bones=False,armature_nodetype='ROOT',bake_anim_use_all_bones=True,
    bake_anim_use_nla_strips=False,bake_anim_use_all_actions=False,bake_anim_simplify_factor=0)
steering = action('GAZ51 • Steer left through right')
controlled = [n for n in names if n in ('SPINE1','SPINE2','Chest') or n.startswith(('LArm_','RArm_')) and 'Twist' not in n]
prev, rows, grip_error = {}, [], 0
for index in range(SAMPLES):
    angle = -LOCK+2*LOCK*index/(SAMPLES-1)
    arm['wheel_degrees'] = angle
    arm.keyframe_insert('["wheel_degrees"]',frame=index+1)
    assert min(regrip(side,angle)[1] for side in ('L','R')) < 1e-6
    pose,targets = make_pose(END,angle,True)
    key_pose(pose,index+1,prev)
    for side in ('L','R'):
        palm = pose[side+'Arm_Hand'] @ V((7.5,0,0))
        grip_error = max(grip_error,(palm-targets[side][1]).length/U)
    rows.append([list(pose[n].to_quaternion()) for n in controlled])
def number(v): return f'{v:.8f}f'
def array(seq): return '{'+','.join(seq)+'}'
(HERE/'driver_poses.h').write_text('// Generated from GAZ51Driver.blend by author_driver.py\nnamespace driver_pose {\n'
    +f'constexpr float lock={number(math.radians(LOCK))}, seatTime={number((SEATED_FRAME-1)/30)};\n'
    +'constexpr float shoulders[2][3]='+array(array(map(number,ANCHOR+FLIP @ (pose[side+'Arm_UpperArm'].translation/U))) for side in ('L','R'))+';\n'
    +'constexpr const char* bones[]='+array(map(json.dumps,controlled))+';\n'
    +'constexpr float samples[][sizeof(bones)/sizeof(*bones)][4]='+array(array(array(map(number,q)) for q in row) for row in rows)+';\n}\n')
arm.animation_data.action = entry
for f,label in [(1,'Approach'),(29,'Right boot planted'),(50,'Lift from board'),(69,'Right grip'),(76,'Both hands on wheel')]:
    scene.timeline_markers.new(label,frame=f)
scene.frame_set(1)
source = Path('E:/000UEProjects/Meshes/GAZ51_Complete/GAZ51_Complete.blend')
with bpy.data.libraries.load(str(source)) as (src,dst):
    dst.objects = [n for n in src.objects if n in ('G51_Cab_Running_Boards','G51_Cab_Dashboard_And_Controls','G51_Cab_Bench_Seat')]
mapping = Matrix.Scale(U,4) @ FLIP.to_4x4() @ Matrix.Translation(-ANCHOR)
for ob in dst.objects:
    original = ob.matrix_world.copy()
    ob.parent = None
    scene.collection.objects.link(ob)
    ob.matrix_world = mapping @ original
# Separate the same wheel faces as the production NIF and drive the preview from the armature action.
dashboard = next(ob for ob in dst.objects if 'Dashboard' in ob.name)
bm = bmesh.new()
bm.from_mesh(dashboard.data)
bmesh.ops.triangulate(bm,faces=list(bm.faces))
wheel_faces = [f for f in bm.faces if all(abs((v.co-CENTER).dot(AXIS))<.035 and
                                         (v.co-CENTER).length<.23 for v in f.verts)]
assert wheel_faces
wheel_verts = list(dict.fromkeys(v for f in wheel_faces for v in f.verts))
ids = {v:i for i,v in enumerate(wheel_verts)}
mesh = bpy.data.meshes.new('GAZ51 handwheel')
mesh.from_pydata([FLIP @ (v.co-CENTER)*U for v in wheel_verts],[],[[ids[v] for v in f.verts] for f in wheel_faces])
bmesh.ops.delete(bm,geom=wheel_faces,context='FACES')
bm.to_mesh(dashboard.data)
bm.free()
wheel = bpy.data.objects.new('Handwheel',mesh)
scene.collection.objects.link(wheel)
wheel.location = actor(CENTER)
wheel.rotation_mode = 'AXIS_ANGLE'
wheel.rotation_axis_angle = (0,*(FLIP @ AXIS))
driver = wheel.driver_add('rotation_axis_angle',0).driver
var = driver.variables.new()
var.name = 'degrees'
var.targets[0].id = arm
var.targets[0].data_path = '["wheel_degrees"]'
driver.expression = 'degrees*0.0174532925199433'
for area in bpy.context.screen.areas:
    if area.type == 'VIEW_3D':
        region = area.spaces.active.region_3d
        region.view_distance = 235
        region.view_location = actor((.8,0,1.2))
        region.view_rotation = V((1,-.7,-.35)).to_track_quat('-Z','Y')
bpy.ops.wm.save_as_mainfile(filepath=str(HERE/'GAZ51Driver.blend'))
print(f'Driver clip {(END-1)/30:.2f}s. Board plant max error {plant_error:.5f}m. Steering palm max error {grip_error:.5f}m.')
if max(plant_error,grip_error)>.035:
    raise ValueError('Driver contact error exceeds 3.5 cm')
