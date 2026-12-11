"""Anatomical frames inferred from game joints, without hardcoded facing axes."""
import math
from skeleton_pose import multiply, rotate


def subtract(a,b):return [x-y for x,y in zip(a,b)]
def dot(a,b):return sum(x*y for x,y in zip(a,b))
def cross(a,b):return [a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]]
def unit(a):
    length=math.sqrt(dot(a,a))
    if length<1e-7:raise ValueError('Degenerate anatomical frame')
    return [v/length for v in a]


def reference_positions(profile):
    positions, rotations=[],[]
    for parent,pose in zip(profile['parents'],profile['reference_pose']):
        t,q=pose['translation'],pose['rotation']
        if parent>=0:
            t=[a+b for a,b in zip(positions[parent],rotate(rotations[parent],t))]
            q=multiply(rotations[parent],q)
        positions.append(t);rotations.append(q)
    return dict(zip(profile['bones'],positions))


def body_frame(joints):
    feet=[(a+b)*.5 for a,b in zip(joints['LLeg_Foot'],joints['RLeg_Foot'])]
    up=unit(subtract(joints['HEAD'],feet))
    right=subtract(joints['RArm_UpperArm'],joints['LArm_UpperArm'])
    right=unit([v-up[i]*dot(right,up) for i,v in enumerate(right)])
    forward=unit(cross(up,right))
    return {'right':right,'forward':forward,'up':up}


def palm_frame(joints, side='R'):
    wrist=joints[f'{side}Arm_Hand']
    bases=[joints[f'{side}Arm_Finger{i}1'] for i in range(2,6)]
    center=[sum(p[i] for p in bases)/len(bases) for i in range(3)]
    fingers=unit(subtract(center,wrist))
    thumb=subtract(joints[f'{side}Arm_Finger11'],center)
    thumb=unit([v-fingers[i]*dot(thumb,fingers) for i,v in enumerate(thumb)])
    normal=unit(cross(thumb,fingers))
    if side=='L':normal=[-v for v in normal]
    return {'thumb':thumb,'fingers':fingers,'normal':normal}


def inspect_wave_pose(joints, reference_frame):
    right,forward,up=(reference_frame[n] for n in ('right','forward','up'))
    shoulder,elbow,wrist=(joints[n] for n in ('RArm_UpperArm','RArm_ForeArm1','RArm_Hand'))
    palm=palm_frame(joints)
    finger_bends=[]
    for i in range(2,6):
        a,b,c=[joints[f'RArm_Finger{i}{j}'] for j in range(1,4)]
        cosine=max(-1,min(1,dot(unit(subtract(b,a)),unit(subtract(c,b)))))
        finger_bends.append(math.degrees(math.acos(cosine)))
    values={'wrist_forward_of_shoulder':dot(subtract(wrist,shoulder),forward),
            'elbow_outward':dot(subtract(elbow,shoulder),right),
            'forearm_up_alignment':dot(unit(subtract(wrist,elbow)),up),
            'palm_forward_alignment':dot(palm['normal'],forward),
            'finger_bend_degrees':finger_bends}
    values['valid']=(values['wrist_forward_of_shoulder']>2 and values['elbow_outward']>5
                     and values['forearm_up_alignment']>.8 and values['palm_forward_alignment']>.8
                     and max(finger_bends)<12)
    return values
