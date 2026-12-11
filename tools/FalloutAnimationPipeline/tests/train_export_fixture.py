"""Blender fixture for tests/test_train_export.py: a small cube train exported as legacy (with the
pre-trains backup exporter when present), trains=1, trains=2, rejected configs and a generated track."""
import importlib.util,json,sys,traceback
from pathlib import Path
import bpy
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
out=Path(sys.argv[sys.argv.index('--')+1]).resolve();out.mkdir(parents=True,exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
def cube(name,location=(0,0,0),scale=(1,1,1)):
    bpy.ops.mesh.primitive_cube_add(size=2,location=location);obj=bpy.context.object;obj.name=obj.data.name=name;obj.scale=scale;return obj
# An 8 m car body whose wheel bottoms (z=-1.6 m) are the lowest point.
cube('Body',(0,0,0),(1.2,4,1));cube('Door',(1.25,0,0),(.05,.6,.8));cube('Wheel',(0,2.5,-1.3),(.1,.3,.3))
source=out/'TrainSource.blend';bpy.ops.wm.save_as_mainfile(filepath=str(source))
import blender_object_export as exporter
from io_scene_nifly.pyn.pynifly import NifFile
BASE={'source':str(source),'radius_m':20,'station_spacing_m':42,'speed_m_s':8,'fps':10,'units_per_meter':70,
      'body':['Body'],'doors':['Door'],'wheels':['Wheel'],'moving_collision':True}
results={'source_low_m':-1.6}
def run(name,module=exporter,**extra):
    config=dict(BASE,output=str(out/name),**extra);path=out/(name+'.json');path.write_text(json.dumps(config))
    try:return module.export(path)
    except ValueError as error:return {'error':str(error)}
def keys(model):
    with NifFile(model) as nif:
        blocks=nif.rootNode.controller.sequences['FAPObjectLoop'].controlled_blocks;result={}
        for b in blocks:
            data=b.interpolator.data
            result[b.node_name]={'translations':[list(k.value) for k in (data.translations or [])],
                'rotations':[list(k.value) for k in (getattr(data,'qrotations',None) or [])]} if data else None
        return result
def structure(model):
    """Decoded NIF content: nodes, hierarchy, transforms, shapes and keys (the header string table order is not stable between runs)."""
    def xf(o):
        try:return bytes(o.transform).hex()
        except TypeError:return repr(o.transform)
    with NifFile(model) as nif:
        nodes={n:[o.blockname,o.parent.name if o.parent else None,xf(o)] for n,o in nif.nodes.items()}
        shapes={s.name:[[list(v) for v in s.verts],[list(t) for t in s.tris],[list(t) for t in s.uvs],s.shader.name,xf(s),s.parent.name if s.parent else None] for s in nif.shapes}
    return {'nodes':nodes,'shapes':shapes,'keys':keys(model),'size':Path(model).stat().st_size}
legacy_backup=ROOT/'backups/pre-claude-trains-20261108/blender_object_export.py'
if legacy_backup.is_file():
    spec=importlib.util.spec_from_file_location('legacy_object_export',legacy_backup);legacy=importlib.util.module_from_spec(spec);spec.loader.exec_module(legacy)
    results['backup']=run('backup',legacy);results['plain_backup']=run('plain_backup',legacy,moving_collision=False)
results['legacy']=run('legacy');results['one']=run('one',trains=1)
# Also compare collision-free builds, so the Havok blob (repacked each run) cannot hide a difference.
results['plain']=run('plain',moving_collision=False);results['plain_one']=run('plain_one',moving_collision=False,trains=1)
results['two']=run('two',trains=2)
results['headway']=run('headway',trains=2,min_headway_m=1000)
results['shuttle']=run('shuttle',trains=2,route_type='shuttle',path_m=[[0,0,0],[50,0,0]])
results['shuttle_track']=run('shuttle_track',route_type='shuttle',path_m=[[0,0,0],[50,0,0]],moving_collision=False,track={'sleeper_spacing_m':.7})
results['track']=run('track',route_type='loop',path_m=[[0,0,0],[40,0,2],[40,30,2],[0,30,0]],heading_window_m=2,follow_grade=True,
    ground_offset_m=.2,station_spacing_m=70,moving_collision=False,track={'gauge_m':1.435,'sleeper_spacing_m':.6})
plain=structure(results['plain']['model'])
results['nif_equal']={k:structure(results[k]['model'])==plain for k in ('plain_backup','plain_one') if 'model' in results.get(k,{})}
results['nif_equal']['collision_one']=structure(results['one']['model'])==structure(results['legacy']['model'])
results['keys']={k:keys(results[k]['model']) for k in ('legacy','one','two','track') if 'model' in results.get(k,{})}
if 'backup' in results:results['keys']['backup']=keys(results['backup']['model'])
if 'track_model' in results['track']:
    with NifFile(results['track']['track_model']) as nif:
        results['track_nif']={'root':nif.rootNode.blockname,'shapes':{s.name:{'tris':len(s.tris),'verts':[list(v) for v in s.verts]} for s in nif.shapes}}
(out/'results.json').write_text(json.dumps(results,indent=1))
