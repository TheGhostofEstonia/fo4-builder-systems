"""Refresh the 30-candidate measurement report without changing the shipped catalogue.
Run from any folder: python measure_catalogue.py --output new-measurements.json
Reads installed vanilla STAT records and native NIF geometry; never launches Blender/CK/game.
"""
from pathlib import Path
import argparse,hashlib,json,struct,sys,zlib
ROOT=Path(__file__).resolve().parents[2];GAME=ROOT.parents[1]
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT.parent/'BlenderAutoCollision/reference/pynifly-29.1.0/io_scene_nifly'))
from ba2_assets import index
from train_runtime import top_records
from pyn.pynifly import NifFile

def vertices_in_root(shape):
 """Compose local geometry and every parent; native geometry globals can be identity."""
 for vertex in shape.verts:
  point=list(vertex);node=shape
  while node:
   t=node.transform;point=[float(t.translation[i])+float(t.scale)*sum(float(t.rotation[i][j])*point[j] for j in range(3)) for i in range(3)];node=node.parent
  yield point

def measure(output):
 output=Path(output).resolve()
 if output.exists():raise ValueError('Choose a new report path so prior evidence is preserved')
 selected=json.loads((ROOT/'train_scenery_catalogue.json').read_text(encoding='utf-8'))['candidates'];names={c['editor_id'] for c in selected}
 found={r.editor_id:r for r in top_records(GAME/'Data/Fallout4.esm',b'STAT') if r.editor_id in names}
 archive=GAME/'Data/Fallout4 - Meshes.ba2';lookup=index(archive);results=[];cache=output.parent/(output.stem+'-nifs');cache.mkdir(parents=True,exist_ok=True)
 with archive.open('rb') as stream:
  for candidate in selected:
   record=found[candidate['editor_id']];fields=dict(record.subs());model=fields[b'MODL'].rstrip(b'\0').decode();key='meshes/'+model.replace('\\','/').lower();entry=lookup[key]
   loose=GAME/'Data/Meshes'/Path(model.replace('\\','/'))
   if loose.exists():raw=loose.read_bytes();source=str(loose)
   else:
    stream.seek(entry['offset']);raw=stream.read(entry['packed'] or entry['size']);source=str(archive)
    if entry['packed']:raw=zlib.decompress(raw)
   path=cache/Path(model.replace('\\','/'));path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw);nif=NifFile(str(path))
   try:
    vertices=[];pivots=[];collisions=[]
    for shape in nif.shapes:vertices.extend(vertices_in_root(shape))
    for node in nif.nodes.values():
     if node.parent is None:pivots.append({'name':node.name,'translation':list(node.transform.translation),'rotation':[list(row) for row in node.transform.rotation],'scale':float(node.transform.scale)})
     coll=node.collision_object
     if coll:collisions.append({'node':node.name,'block':coll.blockname,'flags':int(coll.properties.flags),'body_id':int(coll.properties.bodyID)})
    if not vertices:raise ValueError('No readable vertices: '+model)
    bounds=[min(v[i] for v in vertices) for i in range(3)]+[max(v[i] for v in vertices) for i in range(3)]
    results.append({**candidate,'form_id':record.form_id&0xffffff,'model':model,'bounds_units':list(struct.unpack('<6h',fields[b'OBND'])),'nif_bounds_units':bounds,
      'nif_dimensions_m':[(bounds[i+3]-bounds[i])/70 for i in range(3)],'nif_pivots':pivots,'collision_objects':collisions,'nif_vertices':len(vertices),'nif_shapes':len(nif.shapes),'nif_sha256':hashlib.sha256(raw).hexdigest(),'source_file':source})
   finally:nif.close()
 output.parent.mkdir(parents=True,exist_ok=True);output.write_text(json.dumps({'reader':'installed PyNifly 29.1 standalone; explicit geometry/parent transform composition','candidates':results},indent=2)+'\n',encoding='utf-8');return output
if __name__=='__main__':
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',required=True);args=parser.parse_args();print(measure(args.output))
