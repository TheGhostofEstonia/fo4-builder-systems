"""Blender fixture for tests/test_train_features.py: a small cube train with platforms, block signals, level crossings,
door collision and the parked sequence (loop, two trains, shuttle), plus a plain project built by both the current and
the pre-feature exporter. Writes results.json with manifests and decoded NIF contents."""
import importlib.util,json,sys,traceback
from pathlib import Path
import bpy
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
out=Path(sys.argv[sys.argv.index('--')+1]).resolve();out.mkdir(parents=True,exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
def cube(name,location=(0,0,0),scale=(1,1,1)):
    bpy.ops.mesh.primitive_cube_add(size=2,location=location);obj=bpy.context.object;obj.name=obj.data.name=name;obj.scale=scale;return obj
# An 8 m car body (wheel bottoms at z=-1.6 m are the lowest point) with a left door on +X and a right door on -X.
cube('Body',(0,0,0),(1.2,4,1));cube('Door',(1.25,0,0),(.05,.6,.8));cube('DoorR',(-1.25,1,0),(.05,.6,.8));cube('Wheel',(0,2.5,-1.3),(.1,.3,.3))
source=out/'FeatureSource.blend';bpy.ops.wm.save_as_mainfile(filepath=str(source))
import blender_object_export as exporter
from io_scene_nifly.pyn.pynifly import NifFile
from io_scene_nifly.pyn import bhk_autounpack as U
from io_scene_nifly.pyn.nifconstants import ShaderFlags2
BASE={'source':str(source),'radius_m':20,'station_spacing_m':42,'speed_m_s':8,'fps':10,'units_per_meter':70,
      'body':['Body'],'doors':['Door'],'doors_right':['DoorR'],'wheels':['Wheel']}
FEATURES={'platforms':{},'signals':{},'crossings':[{'at_m':60,'warning_s':6,'road_width_m':6}],'schedule':{'note':'not interpreted by the exporter'}}
results={}
def run(name,module=exporter,**extra):
    config=dict(BASE,output=str(out/name),**extra);path=out/(name+'.json');path.write_text(json.dumps(config))
    try:return module.export(path)
    except Exception as error:traceback.print_exc();return {'error':f'{type(error).__name__}: {error}'}
def sequences(model):
    with NifFile(model) as nif:
        result={}
        for name,seq in nif.rootNode.controller.sequences.items():
            blocks={}
            for b in seq.controlled_blocks:
                data=b.interpolator.data
                blocks[b.node_name]={'t':[[k.time,list(k.value)] for k in (data.translations or [])],'q':[[k.time,list(k.value)] for k in (getattr(data,'qrotations',None) or [])],
                    'x':[[k.time,k.value] for k in (getattr(data,'xrotations',None) or [])]} if data else None
            result[name]=blocks
        nodes={n:{'parent':o.parent.name if o.parent else None,'block':o.blockname,'collision':bool(o.collision_object)} for n,o in nif.nodes.items()}
        shapes={s.name:{'colors':len(s.colors) if s.colors else 0,'vertex_colors_flag':s.shader.properties.shaderflags2_test(ShaderFlags2.VERTEX_COLORS)} for s in nif.shapes}
        bsx=nif.rootNode.get_extra_data('BSXFlags')
        return {'sequences':result,'nodes':nodes,'shapes':shapes,'bsx':bsx.flags if bsx else None}
def stations(model):
    with NifFile(model) as nif:
        root=nif.rootNode;coll=root.collision_object;info=None
        if coll:
            shapes=U.parse_bytes(bytes(coll.physics_system.data))
            info={'flags':coll.flags,'body_id':coll.body_id,'dynamic':[s.physics.is_dynamic for s in shapes],'layers':[s.physics.collision_filter_info for s in shapes],
                  'types':[s.shape_type for s in shapes],'faces':sum(len(s.faces) for s in shapes),'verts':[list(v) for s in shapes for v in s.verts]}
        bsx=root.get_extra_data('BSXFlags')
        return {'root':root.blockname,'collision':info,'bsx':bsx.flags if bsx else None,'shapes':{s.name:[list(v) for v in s.verts] for s in nif.shapes}}
def structure(model):
    def xf(o):
        try:return bytes(o.transform).hex()
        except TypeError:return repr(o.transform)
    with NifFile(model) as nif:
        nodes={n:[o.blockname,o.parent.name if o.parent else None,xf(o)] for n,o in nif.nodes.items()}
        shapes={s.name:[[list(v) for v in s.verts],[list(t) for t in s.tris],[list(t) for t in s.uvs],s.shader.name,xf(s)] for s in nif.shapes}
    return {'nodes':nodes,'shapes':shapes,'size':Path(model).stat().st_size}
cases={'features':dict(FEATURES,moving_collision=True,door_collision=True,reduce_keys=True,station_doors=['left','right','both']),
       'two':dict(FEATURES,trains=2,min_headway_m=5,platforms={'height_m':.9,'width_m':3}),
       'shuttle':dict(FEATURES,route_type='shuttle',path_m=[[0,0,0],[60,0,0]],stations_m=[10,50],crossings=[{'at_m':30,'warning_s':5}],station_doors=['right','none']),
       'plain_collision':dict(moving_collision=True),
       'bad_door':dict(door_collision=True)}
for name,extra in cases.items():results[name]=run(name,**extra)
for name in ('features','two','shuttle','plain_collision'):
    if 'model' in results[name]:results[name+'_nif']=sequences(results[name]['model']);results[name+'_stations']=stations(results[name]['station_model'])
# The pre-feature exporter on a project without the new keys (trains, track, key reduction): identical decoded NIFs and manifest.
backup=ROOT/'backups/pre-claude-cktrains-20261109/blender_object_export.py'
if backup.is_file():
    spec=importlib.util.spec_from_file_location('pre_feature_export',backup);old=importlib.util.module_from_spec(spec);spec.loader.exec_module(old)
    plain=dict(trains=2,min_headway_m=5,track={},reduce_keys=True,route_type='loop',path_m=[[0,0,0],[40,0,0],[40,30,1],[0,30,0]],stations_m=[0,70])
    results['plain']=run('plain',**plain);results['plain_backup']=run('plain_backup',old,**plain)
    for k in ('plain','plain_backup'):
        if 'model' in results[k]:
            results[k+'_structure']={n:structure(results[k][p]) for n,p in (('model','model'),('stations','station_model'),('track','track_model'))}
            results[k+'_structure']['sequences']=sequences(results[k]['model'])['sequences']
(out/'results.json').write_text(json.dumps(results,indent=1))
