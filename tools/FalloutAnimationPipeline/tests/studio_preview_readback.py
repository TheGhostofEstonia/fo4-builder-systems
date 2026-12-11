"""Check saved preview poses and deformed hand vertices against decoded HKX."""
from pathlib import Path
import bpy,json,math,sys
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from validate_hkx import load_reader
from pipeline import profile_data
from root_motion import read_root_motion
from skeleton_pose import world_positions
folder=Path(sys.argv[sys.argv.index('--')+1]);report=json.loads((folder/'pose.json').read_text())
bpy.ops.wm.open_mainfile(filepath=str(folder/'pose.blend'));scene=bpy.context.scene;scene.frame_set(report['frame']+1);bpy.context.view_layer.update()
profile=profile_data('human_third');animation=load_reader().load_fo4_animation(report['input']);frame=report['frame']
expected=world_positions(animation,profile['parents'],frame);motion=read_root_motion(report['input'])
if motion['present']:
    samples=motion['samples'];position=frame*(len(samples)-1)/(animation.num_frames-1);lo=int(position);hi=min(lo+1,len(samples)-1);f=position-lo
    t=[a+(b-a)*f for a,b in zip(samples[lo],samples[hi])];c=math.cos(t[3]);s=math.sin(t[3])
    expected=[[p[0]*c-p[1]*s+t[0],p[0]*s+p[1]*c+t[1],p[2]+t[2]] for p in expected]
arm=next(o for o in scene.objects if o.type=='ARMATURE');by_name=dict(zip(profile['bones'],expected))
error=max(math.dist((arm.matrix_world @ arm.pose.bones[name].matrix).translation,by_name[name]) for name in ('Pelvis','RArm_Hand','LArm_Hand','LLeg_Foot','RLeg_Foot'))
assert error<.01,error
deps=bpy.context.evaluated_depsgraph_get();hand_points=[]
for obj in scene.objects:
    if obj.type=='MESH' and 'hands' in obj.name.lower():
        evaluated=obj.evaluated_get(deps);mesh=evaluated.to_mesh()
        hand_points.extend([list(evaluated.matrix_world @ v.co) for v in mesh.vertices]);evaluated.to_mesh_clear()
distance=max(min(math.dist(p,by_name[n]) for n in ('RArm_Hand','LArm_Hand')) for p in hand_points)
assert distance<30,distance
(folder/'pose-readback.json').write_text(json.dumps({'maximum_joint_error':error,'maximum_hand_vertex_distance_from_wrist':distance,'hand_vertices':len(hand_points)},indent=2))
