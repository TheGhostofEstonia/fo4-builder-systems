"""Use Texture Workshop's native NIF/collision writers for the ER2 material groups."""
import bpy,bmesh,sys,json,struct,hashlib
import numpy as np
from pathlib import Path
from types import SimpleNamespace
ROOT=Path(__file__).resolve().parents[1]
sys.path.append(r'C:\Users\taavi\AppData\Roaming\Blender Foundation\Blender\5.2\scripts\addons')
from texture_workshop import nif_export as writer,nif_collision
kind=sys.argv[sys.argv.index('--')+1]
source=ROOT/('ER2_PostApocalyptic.blend' if kind=='Consist' else 'Sources/ER2_'+kind+'.blend')
bpy.ops.wm.open_mainfile(filepath=str(source))
if not bpy.context.scene.objects:
    bpy.context.window.scene=next(s for s in bpy.data.scenes if s.objects)
scene=bpy.context.scene;sources=[o for o in scene.objects if o.type=='MESH']
assert sources
writer.preflight();lib=writer._library();U=nif_collision.preflight(lib)[2]
catalog=json.loads((ROOT/'materials.json').read_text());groups={};collision_chunks=[]
for ob in sources:
    if ob.get('er2_collision',False):collision_chunks.extend(writer._chunks(ob,U))
    for mi,mat in enumerate(ob.data.materials):
        role=mat['er2_role']
        mesh=ob.data.copy();bm=bmesh.new();bm.from_mesh(mesh)
        bmesh.ops.delete(bm,geom=[f for f in bm.faces if f.material_index!=mi],context='FACES')
        bmesh.ops.delete(bm,geom=[v for v in bm.verts if not v.link_faces],context='VERTS')
        bm.to_mesh(mesh);bm.free();mesh.update()
        if not mesh.polygons:bpy.data.meshes.remove(mesh);continue
        temp=bpy.data.objects.new('ExportTemporary',mesh);temp.matrix_world=ob.matrix_world.copy()
        groups.setdefault(role,[]).extend(writer._chunks(temp,U))
        bpy.data.objects.remove(temp);bpy.data.meshes.remove(mesh)
target=ROOT/'Fallout4/Data/Meshes/000UPT/ER2'/('ER2_'+kind+'.nif');target.parent.mkdir(parents=True,exist_ok=True)
nif=lib.NifFile();nif.initialize('FO4',str(target),'BSFadeNode',target.stem)
expected=[];roles=[]
for role,parts in groups.items():
    # One shape per material unless the 16-bit vertex limit requires another.
    batches=[];v=[];f=[];uv=[];nn=[]
    for pv,pf,pu,pn in parts:
        if len(v)+len(pv)>65000 and v:batches.append((v,f,uv,nn));v=[];f=[];uv=[];nn=[]
        off=len(v);v.extend(pv);f.extend(tuple(i+off for i in face) for face in pf);uv.extend(pu);nn.extend(pn)
    if v:batches.append((v,f,uv,nn))
    info=catalog[role];settings=SimpleNamespace(alpha_mode=info['alpha_mode'],alpha_threshold=128,two_sided=role=='Glass',emittance=0)
    for index,(v,f,uv,nn) in enumerate(batches):
        props=lib.BSTriShapeBuf();props.hasFullPrecision=1;props.hasVertices=props.hasNormals=props.hasUV=1
        points=np.asarray(v);center=(points.min(axis=0)+points.max(axis=0))*.5
        props.boundingSphereCenter[:]=center;props.boundingSphereRadius=float(np.linalg.norm(points-center,axis=1).max())
        shape=nif.createShapeFromData(f'ER2_{role}_{index}',v,f,uv,nn,props=props)
        writer._shader(shape,info['shader'].replace('/','\\'),{k:('textures/'+p).replace('/','\\') for k,p in info['textures'].items()},settings,0)
        expected.append((v,f,uv,nn));roles.append(role)
# Adjacent cars share a gangway edge. Normalize sub-millimetre transform noise
# before the writer welds vertices, so one edge does not become two near edges.
collision_chunks=[([tuple(round(c,2) for c in p) for p in v],f,uv,nn) for v,f,uv,nn in collision_chunks]
collision=nif_collision.add(nif,collision_chunks,lib);nif.save()
check=lib.NifFile(str(target));payload=bytearray(target.read_bytes());repair=False
for shape,data in zip(check.shapes,expected):
    v=np.asarray(data[0]);p=shape.properties
    if np.linalg.norm(v-np.asarray(p.boundingSphereCenter),axis=1).max()<=p.boundingSphereRadius:continue
    old=struct.pack('<4f',*p.boundingSphereCenter,p.boundingSphereRadius);assert payload.count(old)==1
    center=((v.min(axis=0)+v.max(axis=0))*.5).astype(np.float32)
    radius=np.nextafter(np.float32(np.linalg.norm(v-center,axis=1).max()),np.float32(np.inf))
    off=payload.index(old);payload[off:off+16]=struct.pack('<4f',*center,radius);repair=True
if repair:target.write_bytes(payload)
check=lib.NifFile(str(target));assert check.game=='FO4' and len(check.shapes)==len(expected)
physics=nif_collision.verify(check,collision,lib)
points=[]
for shape,data,role in zip(check.shapes,expected,roles):
    shape.shader._checked_for_materials=True;shape.shader._materials=None
    assert shape.shader.name==catalog[role]['shader'].replace('/','\\')
    assert (ROOT/'Fallout4/Data'/shape.shader.name.replace('\\','/')).is_file()
    assert np.allclose(shape.verts,data[0],atol=.001,rtol=1e-6)
    assert list(map(tuple,shape.tris))==data[1]
    assert shape.properties.vertexDesc&int(lib.VertexFlags.TANGENT)
    for label,slot in [('diffuse',1),('normal',2),('smoothspec',8)]:
        path=shape.shader._readtexture(check._handle,shape._handle,slot)
        assert path==('textures/'+catalog[role]['textures'][label]).replace('/','\\')
        assert (ROOT/'Fallout4/Data'/path.replace('\\','/')).is_file()
    v=np.asarray(shape.verts);points.extend(shape.verts)
    assert np.max(np.linalg.norm(v-np.asarray(shape.properties.boundingSphereCenter),axis=1))<=shape.properties.boundingSphereRadius+.01
    assert (shape.alpha_property is not None)==(role=='Glass')
p=np.asarray(points)/U
report=dict(asset=kind,passed=True,units_per_metre=U,shapes=len(check.shapes),triangles=sum(len(d[1]) for d in expected),bounds_m=[p.min(axis=0).tolist(),p.max(axis=0).tolist()],collision=physics,collision_policy='Actual floors, walls, seats, bogies and roof; entrances and gangways remain open. Fine trim, glazing and electrical details excluded.',sha256=hashlib.sha256(target.read_bytes()).hexdigest(),gameplay_tested=False)
(ROOT/('nif_'+kind+'.json')).write_text(json.dumps(report,indent=2));print(json.dumps(report),flush=True)
