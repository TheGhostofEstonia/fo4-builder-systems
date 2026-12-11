"""Author absolute first/third person poses against Fallout's reference skeletons."""
from pathlib import Path
import json
import math
import shutil
import sys
from mathutils import Matrix, Vector, Quaternion
here=Path(__file__).resolve().parent
pipeline=here.parents[2]/'Tools/FalloutAnimationPipeline'
sys.path.insert(0,str(pipeline))
from validate_hkx import load_reader
reader=load_reader()
data=here/'build/Data/Meshes'
v=Vector
unit=v((1,1,1))
def spline(time,points):
    for (a,start),(b,end) in zip(points,points[1:]):
        if time<=b:
            x=max(0,(time-a)/(b-a));return start+(end-start)*x*x*(3-2*x)
    return points[-1][1]
def rotation(axis,degrees):
    return Quaternion(v(axis),math.radians(degrees))

def generate(perspective,action,names):
    profile=json.loads((pipeline/'profiles'/('human_'+perspective+'.json')).read_bytes())
    bones=profile['bones'];parents=profile['parents'];lookup={s:i for i,s in enumerate(bones)}
    rest=[]
    for p in profile['reference_pose']:
        x,y,z,w=p['rotation'];rest.append(Matrix.LocRotScale(v(p['translation']),Quaternion((w,x,y,z)),v(p['scale'])))
    fp=perspective=='first';reload=action=='reload';shot=action.startswith('shot')
    seconds=1.8 if reload else (.3 if shot else .4)
    frames=round(30*seconds)+1
    tracks=[reader.TrackData() for _ in bones]
    for f in range(frames):
        t=f/30
        kick=spline(t,[(0,0),(.055,1),(.12,.70),(.26,0)]) if shot else 0
        cant=spline(t,[(0,0),(.31,1),(1.3,1),(1.75,0)]) if reload else 0
        drop=spline(t,[(0,0),(.25,0),(.55,1),(.87,1),(1.12,0)]) if reload else 0
        reach=spline(t,[(0,0),(.2,1),(1.24,1),(1.62,0)]) if reload else 0
        rack=spline(t,[(0,0),(1.19,0),(1.38,1),(1.49,0)]) if reload else 0
        latch=spline(t,[(0,0),(1.04,0),(1.19,1),(1.44,1),(1.63,0)]) if reload else 0
        settle=spline(t,[(0,0),(.10,0),(.17,1),(.29,0)]) if shot else 0
        sight=action.endswith('sighted')
        pos=v((0 if sight else 6.8,24 if fp else 29,115 if sight else 109))
        pos+=v((-5*cant,-3*kick+2*cant,1.3*kick+8.5*cant))
        orient=rotation((0,1,0),-48*cant+2.7*kick)@rotation((1,0,0),9*kick-1.6*settle+6*cant)
        gun=Matrix.LocRotScale(pos,orient,unit)
        local=[m.copy() for m in rest]
        def worlds():
            result=[]
            for i,m in enumerate(local):result.append(result[parents[i]]@m if parents[i]>=0 else m)
            return result
        def put(name,world):
            i=lookup[name];local[i]=worlds()[parents[i]].inverted()@world
        def direct(i,child,target):
            world=worlds();axis=(world[child].translation-world[i].translation).normalized()
            rot=axis.rotation_difference((target-world[i].translation).normalized())@world[i].to_quaternion()
            put(bones[i],Matrix.LocRotScale(world[i].translation,rot,unit))
        for side in ('R','L'):
            right=side=='R'
            grip=v((2.7,-5.7,-3.2)) if right else v((-2.0,-1.7,-3.1)).lerp(v((-1.5,-3.5,-6.5-9*drop)),reach)
            if not right:
                grip=grip.lerp(v((-2.3,-1.4-2.65*rack,3.4)),latch)
            wrist=gun@grip
            p=side+'Arm_';upper,fore,hand=[lookup[p+n] for n in ('UpperArm','ForeArm1','Hand')]
            world=worlds();a=world[upper].translation;b=world[fore].translation;c=world[hand].translation
            l1=(b-a).length;l2=(c-b).length
            d=wrist-a;n=d.normalized();length=min(l1+l2-.03,d.length)
            along=(length*length+l1*l1-l2*l2)/(2*length)
            pole=v((1 if right else -1,-.38,-1.2));pole=(pole-n*n.dot(pole)).normalized()
            elbow=a+n*along+pole*math.sqrt(max(0,l1*l1-along*along))
            direct(upper,fore,elbow);direct(fore,hand,wrist)
            rot=(rotation((0,0,1),91)@rotation((1,0,0),171) if right else rotation((0,0,1),79)@rotation((1,0,0),-12))
            if not right:rot=rot@rotation((1,0,0),27*reach-45*latch)
            put(p+'Hand',Matrix.LocRotScale(wrist,orient@rot,unit))
        put('WEAPON',gun)
        for name,offset in [('WeaponMagazine',(0,-2.8*drop,-10.0*drop)),('WeaponBolt',(0,-2.65*max(kick,rack),0)),('WeaponTrigger',(0,-.39*kick,0))]:
            local[lookup[name]]=Matrix.Translation(v(offset))
        for i,name in enumerate(bones):
            if 'Finger' in name:
                digit,segment=map(int,name[-2:])
                curl=(12 if digit<=2 else 32)*(0.65 if segment==1 else 1)
                if name.startswith('R') and digit==2:curl+=15*kick
                if name.startswith('L'):curl+=9*reach-8*latch
                local[i]=local[i]@rotation((0,0,1),(-1 if name.startswith('L') else 1)*curl).to_matrix().to_4x4()
            tr,qu,sc=local[i].decompose()
            if f:
                last=tracks[i].rotations[-1];qu.make_compatible(Quaternion((last[3],*last[:3])))
            tracks[i].translations.append(list(tr));tracks[i].rotations.append([qu.x,qu.y,qu.z,qu.w]);tracks[i].scales.append(list(sc))
    events=[]
    if shot:
        events=[(0,'weaponFire')] if fp else []
    if reload:
        events=[(.23,'SoundPlay.M64CassetteOut'),(1.09,'SoundPlay.M64CassetteIn'),
                (1.11,'reloadComplete'),(1.43,'SoundPlay.M64Slide'),(1.61,'initiateStart'),(1.76,'reloadEnd')]
    clip=reader.AnimationData(duration=seconds,num_frames=frames,num_tracks=len(bones),tracks=tracks,
        bone_names=bones,track_to_bone_indices=list(range(len(bones))),original_skeleton_name='Root',
        annotations=[reader.Annotation(t,s) for t,s in events])
    folder=data/'Actors/Character'/('_1stPerson/Animations' if fp else 'Animations/Weapon')/'Meridian64'
    folder.mkdir(parents=True,exist_ok=True);target=folder/(names[0]+'.hkx');reader.write_fo4_animation(str(target),clip)
    checked=reader.load_fo4_animation(str(target))
    assert checked.num_frames==frames and {e.text for e in checked.annotations}=={s for _,s in events}
    for name in names[1:]:shutil.copyfile(target,folder/(name+'.hkx'))
generate('first','ready',['WPNIdleReady'+s for s in ('','A','B','C','D')])
generate('first','sighted',['WPNIdleSighted'])
generate('first','shot',['WPNFireSingleReady'+s for s in ('','A','B')])
generate('first','shot-sighted',['WPNFireSingleSighted'])
generate('first','reload',['WPNReload'])
generate('third','shot',['WPNFireSingleReadySlave'])
generate('third','reload',['WPNReload'])
