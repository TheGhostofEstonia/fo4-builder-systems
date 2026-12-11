"""Blender fixture: a source .blend with UVs, a material, a mirrored part, an untextured part and an
off-origin hinge; exports it with the object or mechanism exporter, then forces a failing re-export."""
import json,sys
from pathlib import Path
import bpy
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
mode,out=sys.argv[sys.argv.index('--')+1:];out=Path(out).resolve();out.mkdir(parents=True,exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
def cube(name,location=(0,0,0),scale=(1,1,1)):
    bpy.ops.mesh.primitive_cube_add(size=2,location=location);obj=bpy.context.object;obj.name=obj.data.name=name;obj.scale=scale;return obj
def material(name,shader):
    mat=bpy.data.materials.new(name)
    if mat.node_tree is None or 'Material Output' not in mat.node_tree.nodes:mat.use_nodes=True
    mat['BSLSP_Shader_Name']=shader;return mat
body=cube('Body');body.data.materials.append(material('FAPTestPaint','Materials\\FAPTest\\Paint.bgsm'));body.data.materials.append(material('FAPTestUnused','Materials\\FAPTest\\Unused.bgsm'))
for p in body.data.polygons:p.use_smooth=True
door=cube('Door',(0,3,0),(-1,1,1))
wheel=cube('Wheel',(0,-3,0));wheel.data.uv_layers.remove(wheel.data.uv_layers[0])
cube('Hinge',(1,0,0));cube('Mirror',(0,3,0),(-1,1,1))
source=out/'MeshSource.blend';bpy.ops.wm.save_as_mainfile(filepath=str(source))
def snapshot(folder,names):return {n:(folder/n).read_bytes() for n in names}
uv=body.data.uv_layers.active.data
results={'source':str(source),'body_corners':[[*(body.data.vertices[l.vertex_index].co*70),*uv[l.index].uv] for l in body.data.loops]}
if mode=='object':
    import blender_object_export as exporter
    config=out/'object.json';folder=out/'object'
    config.write_text(json.dumps({'source':str(source),'output':str(folder),'radius_m':5,'station_spacing_m':40,'speed_m_s':8,
        'units_per_meter':70,'body':['Body'],'doors':['Door'],'wheels':['Wheel'],'collision':['Body','Door'],'moving_collision':True}))
    results['manifest']=exporter.export(config);names=['AnimatedObject.nif','Stations.nif','object-manifest.json','route-report.json']
    before=snapshot(folder,names)
    def failing(*args):raise RuntimeError('Forced collision verification failure')
    exporter.verify_collision=failing
    try:exporter.export(config);results['failure']=None
    except RuntimeError as error:results['failure']=str(error)
    results['unchanged']=snapshot(folder,names)==before;results['staging_left']=[p.name for p in folder.glob('.fap-staging-*')]
else:
    import blender_mechanism as mechanism
    folder=out/'mechanism';config=out/'mechanism.json';swing={'rotation':[0,0,90]}
    config.write_text(json.dumps({'id':'FAPFixtureHinge','source':str(source),'output':str(folder),
        'states':{'Closed':{'sequence':'Closed','duration':0},'Opening':{'sequence':'Opening','from':'Closed','duration':.5},
                  'Open':{'sequence':'Open','duration':0},'Closing':{'sequence':'Closing','from':'Open','duration':.5}},
        'parts':[{'name':'Hinge','poses':{'Open':swing,'Opening':swing}},{'name':'Mirror','poses':{}}]}))
    results['report']=mechanism.build(config);names=['Mechanism.nif','Mechanism.blend','mechanism-model.json']
    before=snapshot(folder,names);import uuid
    mechanism.digest=lambda path:uuid.uuid4().hex
    try:mechanism.build(config);results['failure']=None
    except ValueError as error:results['failure']=str(error)
    results['unchanged']=snapshot(folder,names)==before;results['staging_left']=[p.name for p in folder.glob('.fap-staging-*')]
(out/'results.json').write_text(json.dumps(results,indent=2))
