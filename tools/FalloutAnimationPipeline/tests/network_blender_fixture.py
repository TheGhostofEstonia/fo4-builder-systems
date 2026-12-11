"""Headless real NIF proof for a passing loop and per-leg sequence boundaries."""
import json,sys
from pathlib import Path
import bpy
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
out=Path(sys.argv[sys.argv.index('--')+1]).resolve();out.mkdir(parents=True,exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
def cube(name,location,scale):
    bpy.ops.mesh.primitive_cube_add(size=2,location=location);obj=bpy.context.object;obj.name=name;obj.scale=scale
cube('Body',(0,0,0),(1.2,4,1));cube('Door',(1.25,0,0),(.05,.6,.8));cube('Wheel',(0,2.5,-1.3),(.1,.3,.3))
source=out/'Source.blend';bpy.ops.wm.save_as_mainfile(filepath=str(source))
import blender_object_export as exporter
from rail_network import from_legacy
from io_scene_nifly.pyn.pynifly import NifFile
base={'source':str(source),'fps':10,'units_per_meter':70,'body':['Body'],'doors':['Door'],'wheels':['Wheel'],
      'route_type':'shuttle','path_m':[[0,0,0],[40,0,0]],'stations_m':[0,40],'speed_m_s':8,'max_accel_m_s2':1}
def run(name,**extra):
    config={**base,'output':str(out/name),**extra};p=out/(name+'.json');p.write_text(json.dumps(config),encoding='utf-8');return exporter.export(p)
def curve_data(nif,sequence):
    result={}
    for b in nif.rootNode.controller.sequences[sequence].controlled_blocks:
        d=b.interpolator.data
        def keys(kind):return [[float(k.time),list(k.value) if hasattr(k.value,'__len__') else float(k.value)] for k in (getattr(d,kind,None) or [])]
        result[b.node_name]={kind:keys(kind) for kind in ('translations','xrotations','yrotations','zrotations','qrotations','scales')}
    return result
plain=run('legacy');legacy_graph=run('legacy_graph',network=from_legacy(base))
with NifFile(plain['model']) as a,NifFile(legacy_graph['model']) as b:same=curve_data(a,'FAPObjectLoop')==curve_data(b,'FAPObjectLoop')
network=json.loads((ROOT/'examples/PassingLoop.network.json').read_text(encoding='utf-8'))
report=run('passing',network=network,track={},platforms={})
with NifFile(report['model']) as nif:
    loop=curve_data(nif,'FAPObjectLoop');blades=[v for n,v in loop.items() if n.startswith('FAPSwitch_')];lamps=[v for n,v in loop.items() if n.startswith('FAPJunctionSignal_')]
    blades_checked=len(blades)==2 and all(v['zrotations'] for v in blades)
    signals_checked=len(lamps)==4 and all(v['translations'] for v in lamps)
    if not blades_checked or not signals_checked:raise AssertionError('Junction keys absent from real NIF')
legs=run('legs',leg_sequences=True)
def interpolated(keys,time):
    if not keys:return None
    if time<=keys[0][0]:return keys[0][1]
    if time>=keys[-1][0]:return keys[-1][1]
    for (a,x),(b,y) in zip(keys,keys[1:]):
        if a<=time<=b:
            t=(time-a)/(b-a)
            return [u+(v-u)*t for u,v in zip(x,y)] if isinstance(x,list) else x+(y-x)*t
def close(a,b):
    if a is None or b is None:return a==b
    if isinstance(a,list):return len(a)==len(b) and all(abs(x-y)<.002 for x,y in zip(a,b))
    return abs(a-b)<.002
with NifFile(legs['model']) as nif:
    original=curve_data(nif,'FAPObjectLoop');seams=True
    for part in legs['leg_sequences']:
        data=curve_data(nif,part['name']);start,end=(part[k]/base['fps'] for k in ('start_frame','end_frame'))
        for node,channels in original.items():
            for kind,keys in channels.items():
                for at,want in ((0,start),(part['seconds'],end)):
                    if not close(interpolated(data[node][kind],at),interpolated(keys,want)):raise AssertionError((part['name'],node,kind,at))
results={'network':report,'track_edges':report['track']['edges'],'blades_checked':blades_checked,'signals_checked':signals_checked,
         'network_legacy_same_keys':same,'leg_seams_exact':seams,'leg_sequences':legs['leg_sequences']}
(out/'results.json').write_text(json.dumps(results,indent=2),encoding='utf-8')
print('NETWORK_NIF_PROOF_PASS')
