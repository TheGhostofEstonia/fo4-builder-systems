"""Stage and fit the existing TrainCar rest-pose exterior candidate. No install/launch."""
from pathlib import Path
import collections,hashlib,json,struct,sys,zipfile
ROOT=Path(__file__).resolve().parents[2];GAME=ROOT.parents[1]
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT.parent/'BlenderAutoCollision/reference/pynifly-29.1.0/io_scene_nifly'))
from pyn.pynifly import NifFile
from installation import digest
from game_test.plugin_records import records
import exterior_line,asset_package

def build(output):
 output=Path(output).resolve();model=ROOT.parent/'FAPTrainDemo/assets/TrainCar.nif';source_hash=digest(model)
 n=NifFile(str(model))
 try:
  if n.game!='FO4':raise ValueError('Expected an FO4 NIF')
  points=[];slots=[];collisions=[];per_shape=[]
  for shape in n.shapes:
   slots.append({'shape':shape.name,'material':shape.shader.name,'textures':shape.textures})
   vertices=[]
   for vertex in shape.verts:
    value=list(vertex);node=shape
    # getNodeTransformToGlobal does not compose these geometry blocks correctly.
    while node:
     t=node.transform;value=[float(t.translation[i])+float(t.scale)*sum(float(t.rotation[i][j])*value[j] for j in range(3)) for i in range(3)];node=node.parent
    points.append(value);vertices.append(value)
   surfaces=[]
   for triangle in shape.tris:
    tri=[vertices[i] for i in triangle]
    if max(p[2] for p in tri)-min(p[2] for p in tri)>1e-4:continue
    normal=(tri[1][0]-tri[0][0])*(tri[2][1]-tri[0][1])-(tri[1][1]-tri[0][1])*(tri[2][0]-tri[0][0])
    signs=[(tri[(i+1)%3][0]-tri[i][0])*(-tri[i][1])-(tri[(i+1)%3][1]-tri[i][1])*(-tri[i][0]) for i in range(3)]
    if abs(normal)>1e-5 and (min(signs)>=-1e-4 or max(signs)<=1e-4):surfaces.append({'z_units':tri[0][2],'upward':normal>0,'triangle':list(triangle)})
   per_shape.append({'shape':shape.name,'bounds_units':[min(v[i] for v in vertices) for i in range(3)]+[max(v[i] for v in vertices) for i in range(3)],'horizontal_center_surfaces':surfaces})
  if not points:raise ValueError('The NIF has no readable geometry')
  for node in n.nodes.values():
   c=node.collision_object
   if c:collisions.append({'node':node.name,'type':c.blockname,'body_id':int(c.properties.bodyID)})
  bounds=[min(v[i] for v in points) for i in range(3)]+[max(v[i] for v in points) for i in range(3)]
  root=n.rootNode;t=root.transform;manager=root.controller
  sequences=list(manager.sequences) if manager and hasattr(manager,'sequences') else []
  floor=min(s['z_units'] for item in per_shape if item['shape']=='trainbody_Geometry' for s in item['horizontal_center_surfaces'] if s['upward'])
  inspection={'source':str(model),'source_sha256':source_hash,'reader':'installed PyNifly 29.1; explicit local-to-parent composition','game':n.game,
   'geometry_bounds_units':bounds,'dimensions_m':[(bounds[i+3]-bounds[i])/70 for i in range(3)],'root_translation':list(t.translation),'root_scale':float(t.scale),
   'root_rotation':[list(row) for row in t.rotation],'root_type':root.blockname,'controller_type':manager.blockname if manager else None,'sequences':sequences,
   'collision_objects':collisions,'materials_and_textures':slots,'binary_dependencies':sorted(asset_package.references(model)),'shapes':len(n.shapes),'vertices':len(points),'per_shape':per_shape,
   'interior_floor':{'center_xy':[0,0],'upward_geometry_z_units':floor,'suggested_five_unit_clearance_offset':floor+5,'origin_plus_20_below_floor_units':floor-20,
     'collision_basis':'Tools/FAPTrainDemo/build_assets.py lines175-180 builds collision from identical trainbody vertices+pivot+TRAIN_LIFT. Native physics contact and carrying remain unverified.'},
   'suitability':'Reference-driven rest-pose experiment only. Existing door/wheel sequences remain; this controller never requests them. Not a stripped static NIF, baked root animation or carrying proof.'}
 finally:n.close()
 # This candidate has no external texture/material dependencies. Never declare
 # a missing material satisfied merely to make the packaging scan pass.
 dependencies=inspection['binary_dependencies']
 slot_refs=[v for s in slots for v in [s['material'],*s['textures'].values()] if v]
 if dependencies or slot_refs:raise ValueError('Review/copy real material dependencies before staging: '+str(dependencies or slot_refs))
 report=exterior_line.stage(model,output,'FAPExteriorDemo20261111',game=GAME)
 data=output/'Data';plugin=Path(report['plugin']);source=Path(report['script']);pex=data/'Scripts'/(source.stem+'.pex')
 obnd=report['model_obnd_units'];z=report['model_height_units'];package=json.loads(Path(report['package']).read_text(encoding='utf-8'))
 report['model_fit']={'geometry_bounds_units':bounds,'obnd_units':obnd,'reference_z_units':z,'land_height_units':0,
  'geometry_bottom_clearance_units':z+bounds[2],'geometry_ground_contact_only':True,'collision_ground_contact_verified':False,
  'note':'Normal staging uses shared composed mesh_bounds. Padded OBND bottom rests on LAND; lowest wheel geometry is 1.5 units above it. Collision and rendering remain unverified.'}
 report['warnings'].append('Input NIF retains its door/wheel controller manager but this reference experiment requests no animation sequences. Empty texture slots are intentional in the source model.')
 exterior_line._worldspace().validate_world_cells(records(plugin))
 readback=list(records(plugin));counts=dict(collections.Counter(r.signature.decode() for r in readback))
 assert counts['WRLD']==1 and counts['LAND']==3 and counts['CELL']==4 and counts['ACTI']==2 and counts['REFR']==2
 assert all(dict(r.subs())[b'VHGT'][:4]==bytes(4) for r in readback if r.signature==b'LAND')
 assert all(struct.unpack('<6h',dict(r.subs())[b'OBND'])==tuple(obnd) for r in readback if r.signature==b'ACTI')
 assert all(abs(struct.unpack('<6f',dict(r.subs())[b'DATA'])[2]-z)<.001 for r in readback if r.signature==b'REFR')
 assert digest(model)==source_hash==digest(data/'Meshes/FAPExterior/FAPExteriorDemo20261111/Car.nif')
 assert pex.read_bytes()[:4]==bytes.fromhex('dec057fa')
 with zipfile.ZipFile(package['archive']) as archive:
  assert archive.testzip() is None
  for item in package['files']:assert hashlib.sha256(archive.read('Data/'+item['relative'])).hexdigest()==item['sha256']
 verification={'record_counts':counts,'three_native_land_cells':True,'persistent_reference_count':sum(r.signature==b'REFR' and bool(r.flags&0x400) for r in readback),
  'compiled_pex':True,'source_nif_unchanged':True,'package_files_hash_verified':len(package['files']),'dependency_scan_unresolved':[],
  'plugin_sha256':digest(plugin),'script_sha256':digest(source),'pex_sha256':digest(pex),'package_sha256':package['archive_sha256'],
  'creation_kit_checked':False,'gameplay_verified':False,'rendered_nif_streaming_verified':False,'passenger_carrying_verified':False}
 for name,value in [('model-inspection.json',inspection),('exterior-report.json',report),('verification.json',verification)]:
  (output/name).write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')
 return verification

if __name__=='__main__':
 print(json.dumps(build(sys.argv[1] if len(sys.argv)>1 else ROOT/'object-projects/exterior-demo-20261111-bounds'),indent=2))
