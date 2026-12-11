"""Reproduce the user's export UV failure and verify the disposable-copy fix."""
from pathlib import Path
import hashlib,json,sys
import bpy
import numpy as np

ROOT=Path(__file__).resolve().parent
JOB=ROOT.parent/'bake-jobs'/'20261121-175630-wgv24swy'
sys.path.insert(0,str(Path.home()/r'AppData\Roaming\Blender Foundation\Blender\5.2\scripts\addons'))
import texture_workshop
from texture_workshop import bake,uv_audit
texture_workshop.register()
bpy.ops.wm.open_mainfile(filepath=str(JOB/'source.blend'),load_ui=False)
job=json.loads((JOB/'job.json').read_text())
bpy.context.window.scene=bpy.data.scenes[job['scene']]
obj=bpy.context.scene.objects[job['target']]
bpy.context.view_layer.objects.active=obj
obj.select_set(True)
if obj.mode!='OBJECT':bpy.ops.object.mode_set(mode='OBJECT')

def source_state():
    data=dict(vertices=[tuple(v.co) for v in obj.data.vertices],faces=[list(p.vertices) for p in obj.data.polygons],
        matrix=[list(row) for row in obj.matrix_world],uv={u.name:[tuple(d.uv) for d in u.data] for u in obj.data.uv_layers},
        materials=[m.name if m else None for m in obj.data.materials],
        masks={im.name:hashlib.sha256(im.packed_file.data).hexdigest() for im in bpy.data.images if im.get('tw_material_mask') and im.packed_file})
    return hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest()

phase=sys.argv[sys.argv.index('--')+1] if '--' in sys.argv else 'after'
audits=[]
original_measure=uv_audit.measure
def capture_measure(target,*args,**kwargs):
    result=original_measure(target,*args,**kwargs)
    uv=target.data.uv_layers.get(args[0])
    flagged=result['degenerate_faces']+result['distortion_over_2_faces']
    result['flagged_geometry']=[dict(index=i,vertices=[tuple(target.data.vertices[v].co) for v in target.data.polygons[i].vertices],uv=[tuple(uv.data[j].uv) for j in target.data.polygons[i].loop_indices],area=target.data.polygons[i].area) for i in flagged]
    audits.append(result)
    return result
uv_audit.measure=capture_measure
before=source_state();counts=(len(bpy.data.meshes),len(bpy.data.objects),len(bpy.data.materials),len(bpy.data.node_groups),len(bpy.data.scenes))
report=dict(phase=phase,object=obj.name,faces=len(obj.data.polygons),scale=list(obj.scale),modifiers=[(m.name,m.type) for m in obj.modifiers])
try:
    with bake.isolated(bpy.context,obj,new_uv=True) as (scene,clone,materials,uv):
        quality=uv_audit.measure(clone,uv,2048,2048)
        clone.data.calc_loop_triangles()
        report.update(success=True,export_faces=len(clone.data.polygons),export_triangles=len(clone.data.loop_triangles),uv=quality)
        assert all(p.loop_total==3 for p in clone.data.polygons)
        assert not quality['degenerate_faces'] and not quality['outside_0_1_faces'] and quality['distortion_max']<=1.02
        assert obj.data!=clone.data
except ValueError as error:
    report.update(success=False,error=str(error))
report['source_unchanged']=source_state()==before
report['audits']=audits
report['temporary_data_cleaned']=counts==(len(bpy.data.meshes),len(bpy.data.objects),len(bpy.data.materials),len(bpy.data.node_groups),len(bpy.data.scenes))
assert report['source_unchanged'] and report['temporary_data_cleaned']
(ROOT/f'{phase}.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(report),flush=True)
if phase=='before':assert not report['success'] and 'warped faces' in report['error']
else:assert report['success']
