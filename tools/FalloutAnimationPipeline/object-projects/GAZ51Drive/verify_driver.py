"""Run in Blender after pack_driver.py. Check the game clip and the editable steering action independently."""
import math
import sys
from pathlib import Path
import bpy
from mathutils import Quaternion, Vector
HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]))
from pipeline import profile_data
from validate_hkx import load_reader
from skeleton_pose import world_positions

U = 69.99125
anchor = Vector((.43,.24,.67))
center = Vector((.43,-.28,1.555))
axis = Vector((-.06,.525,.44)).normalized()
side = (Vector((1,0,0))-axis*axis.x).normalized()

def truck(p):
    return anchor+Vector((-p[0],-p[1],p[2]))/U

def check(label, error, tolerance):
    print(f'{label} = {error*1000:.2f} mm (limit {tolerance*1000:.1f} mm)')
    if error>tolerance: raise ValueError(label)

profile = profile_data('human_third')
clip = load_reader().load_fo4_animation(str(HERE/'Data/Meshes/Actors/Character/Animations/GAZ51Drive/GAZ51Entry.hkx'))
assert clip.bone_names==profile['bones'] and abs(clip.duration-4.0)<.001
hold_error = 0
plant = []
for f in range(clip.num_frames):
    pos = world_positions(clip,profile['parents'],f)
    frame = 1+30*clip.duration*f/(clip.num_frames-1)
    if f==0:
        check('Opening pelvis at the exterior step', (truck(pos[1])-Vector((1.42,.18,.98))).length,.012)
    if frame>=76:
        check_error = (truck(pos[1])-Vector((.43,.24,1.188))).length
        hold_error = max(hold_error,check_error)
    if 29<=frame<=50:
        plant.append((truck(pos[clip.bone_names.index('RLeg_Foot')])-Vector((1.04,-.05,.675+.082))).length)
check('Seated pelvis over the furniture marker during handoff',hold_error,.012)
check('Decoded boot plant',max(plant),.012)
# The middle-finger base is a visible knuckle, offset slightly from the ideal palm center.
check('Decoded final knuckles to rim grips',max((truck(pos[clip.bone_names.index(s+'Arm_Finger31')])
      -(center+side*sign*.205)).length for s,sign in [('L',1),('R',-1)]),.024)

bpy.ops.wm.open_mainfile(filepath=str(HERE/'GAZ51Driver.blend'))
scene=bpy.context.scene
arm=bpy.data.objects['Root']
steering=next(a for a in bpy.data.actions if 'Steer' in a.name)
arm.animation_data.action=steering
wheel=bpy.data.objects['Handwheel']
previous=None
slip=0
rim_error=0
for frame in range(1,152):
    scene.frame_set(frame)
    deg=arm['wheel_degrees']
    if frame in (1,76,151):
        assert abs(deg-(frame-76)/75*math.degrees(.49*8))<.01
    assert abs(wheel.rotation_axis_angle[0]-math.radians(deg))<.001
    hands=[truck(arm.pose.bones[s+'Arm_Hand'].matrix@Vector((7.5,0,0)))-center for s in ('L','R')]
    rim_error=max(rim_error,min(math.hypot(abs(h.dot(axis)),(h-axis*h.dot(axis)).length-.205) for h in hands))
    if previous:
        delta=Quaternion(axis,math.radians(deg-last))
        slip=max(slip,min((h-delta@old).length for h,old in zip(hands,previous)))
    previous,last=hands,deg
check('Holding palm to rim across steering range',rim_error,.003)
check('Holding palm slip per steering sample',slip,.003)
