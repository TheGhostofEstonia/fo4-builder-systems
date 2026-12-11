"""Blender fixture for tests/test_depot_lights.py: a small cube train on a loop with two trains, a depot spur, head/tail
lights, a crossing with flashers and generated track; the same project without the new keys built by the current and the
pre-depot exporter; and a shuttle with lights. Writes results.json with manifests and decoded NIF contents."""
import importlib.util,json,math,sys,traceback
from pathlib import Path
import bpy
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
out=Path(sys.argv[sys.argv.index('--')+1]).resolve();out.mkdir(parents=True,exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
def cube(name,location=(0,0,0),scale=(1,1,1)):
    bpy.ops.mesh.primitive_cube_add(size=2,location=location);obj=bpy.context.object;obj.name=obj.data.name=name;obj.scale=scale;return obj
# An 8 m car body (x +-1.2, y +-4, z +-1 m) whose wheel bottoms (z=-1.6 m) are the lowest point.
cube('Body',(0,0,0),(1.2,4,1));cube('Door',(1.25,0,0),(.05,.6,.8));cube('Wheel',(0,2.5,-1.3),(.1,.3,.3))
source=out/'DepotSource.blend';bpy.ops.wm.save_as_mainfile(filepath=str(source))
import blender_object_export as exporter
from object_route import Route
from io_scene_nifly.pyn.pynifly import NifFile
from io_scene_nifly.pyn.nifconstants import ShaderFlags2
LOOP={'radius_m':20,'station_spacing_m':42,'speed_m_s':8,'fps':10}
route=Route(LOOP);(jx,jy,_),yaw=route.point(9);h=yaw+math.pi/2;tx,ty=math.cos(h),math.sin(h)
# The spur leaves straight along the tangent 9 m past station 0, then bends away from the circle.
SPUR=[[jx+tx*2,jy+ty*2,0],[jx+tx*30,jy+ty*30,0],[jx+tx*30-28,jy+ty*30+10,0]]
BASE=dict(LOOP,source=str(source),units_per_meter=70,body=['Body'],doors=['Door'],wheels=['Wheel'],trains=2,min_headway_m=5,
          track={},schedule={'note':'parked'})
NEW=dict(lights={},depot={'path_m':SPUR,'from_station':0,'slot_gap_m':3},crossings=[{'at_m':60,'warning_s':6,'flashers':True}])
results={'spur_input':SPUR}
def run(name,module=exporter,**extra):
    config=dict(BASE,output=str(out/name),**extra);path=out/(name+'.json');path.write_text(json.dumps(config))
    try:return module.export(path)
    except Exception as error:traceback.print_exc();return {'error':f'{type(error).__name__}: {error}'}
def decode(model):
    def keys(seq):
        blocks={}
        for b in seq.controlled_blocks:
            data=b.interpolator.data
            if not data:blocks[b.node_name]=None;continue
            item={'t':[[k.time,list(k.value)] for k in (data.translations or [])],'q':[[k.time,list(k.value)] for k in (getattr(data,'qrotations',None) or [])]}
            for axis in 'xyz':item[axis]=[[k.time,k.value] for k in (getattr(data,axis+'rotations',None) or [])]
            blocks[b.node_name]=item
        return blocks
    def xf(o):
        try:return bytes(o.transform).hex()
        except TypeError:return repr(o.transform)
    with NifFile(model) as nif:
        controller=nif.rootNode.controller;sequences=controller.sequences if controller else {}
        seqs={name:keys(seq) for name,seq in sequences.items()};cycles={name:int(seq.properties.cycleType) for name,seq in sequences.items()}
        nodes={n:{'parent':o.parent.name if o.parent else None,'translation':list(o.transform.translation),'xf':xf(o)} for n,o in nif.nodes.items()}
        shapes={s.name:{'parent':s.parent.name if s.parent else None,'colors':[list(c) for c in s.colors[:1]] if s.colors else [],
                        'vertex_colors_flag':s.shader.properties.shaderflags2_test(ShaderFlags2.VERTEX_COLORS),
                        'verts':[list(v) for v in s.verts],'tris':[list(t) for t in s.tris],'uvs':[list(t) for t in s.uvs],'shader':s.shader.name,'xf':xf(s)} for s in nif.shapes}
    return {'sequences':seqs,'cycles':cycles,'nodes':nodes,'shapes':shapes,'size':Path(model).stat().st_size}
def tris(model):
    with NifFile(model) as nif:return {s.name:len(s.tris) for s in nif.shapes}
results['depot']=run('depot',**NEW)
results['shuttle']=run('shuttle',route_type='shuttle',path_m=[[0,0,0],[60,0,0]],stations_m=[10,50],trains=1,track={'sleeper_spacing_m':.7},lights={})
results['legacy']=run('legacy',crossings=[{'at_m':60,'warning_s':6}],signals={})
backup=ROOT/'backups/pre-claude-depot-20261109/blender_object_export.py'
if backup.is_file():
    spec=importlib.util.spec_from_file_location('pre_depot_export',backup);old=importlib.util.module_from_spec(spec);spec.loader.exec_module(old)
    results['legacy_backup']=run('legacy_backup',old,crossings=[{'at_m':60,'warning_s':6}],signals={})
for name in ('depot','shuttle','legacy','legacy_backup'):
    if 'model' in results.get(name,{}):
        results[name+'_nif']=decode(results[name]['model'])
        if name.startswith('legacy'):results[name+'_stations']=decode(results[name]['station_model'])
        if 'track_model' in results[name]:results[name+'_track']=tris(results[name]['track_model'])
(out/'results.json').write_text(json.dumps(results,indent=1))
