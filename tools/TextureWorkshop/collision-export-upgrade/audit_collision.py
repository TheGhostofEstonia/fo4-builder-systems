"""Independent read-back of installed001 physics and unchanged render data."""
import hashlib,json,sys
from pathlib import Path
import numpy as np

ROOT=Path(__file__).resolve().parent
ADDONS=Path.home()/'AppData/Roaming/Blender Foundation/Blender/5.2/scripts/addons'
sys.path.insert(0,str(ADDONS))
from io_scene_nifly.pyn import pynifly as lib
from io_scene_nifly.pyn import bhk_autounpack as unpack
from io_scene_nifly.pyn.nifconstants import HAVOC_SCALE_FACTOR,game_collision_sf

OLD=Path(r'E:\000BACKUP\001_v002\Data\Meshes\000UPT\001\001.nif')
TARGET=Path(sys.argv[sys.argv.index('--')+1]) if '--' in sys.argv else Path(r'D:\SteamLibrary\steamapps\common\Fallout 4\Data\Meshes\000UPT\001\001.nif')

def world(node):
    transform=node.transform
    xf=np.eye(4)
    xf[:3,:3]=np.array([list(row) for row in transform.rotation])*transform.scale
    xf[:3,3]=list(transform.translation)
    if node.parent:xf=world(node.parent)@xf
    return xf

def geometry(nif):
    parts=[];shaders=[]
    for shape in nif.shapes:
        verts=np.asarray(shape.verts,dtype=float)
        xf=world(shape)
        points=(np.c_[verts,np.ones(len(verts))]@xf.T)[:,:3]
        parts.append(points[np.asarray(shape.tris,dtype=int)])
        shader=shape.shader;shader._checked_for_materials=True;shader._materials=None
        shaders.append({'name':shader.name,
                        'textures':[shader._readtexture(nif._handle,shape._handle,k) for k in range(1,10)],
                        'flags':[shader.properties.Shader_Flags_1,shader.properties.Shader_Flags_2],
                        'type':shader.properties.Shader_Type})
    return np.concatenate(parts),shaders

def ray(triangles,x,y):
    origin=np.array((x,y,2.0));direction=np.array((0,0,-1.0))
    a=triangles[:,0];e1=triangles[:,1]-a;e2=triangles[:,2]-a
    p=np.cross(np.broadcast_to(direction,e2.shape),e2)
    det=np.sum(e1*p,axis=1)
    valid=np.abs(det)>1e-10
    inv=np.divide(1.0,det,out=np.zeros_like(det),where=valid)
    t=origin-a;u=np.sum(t*p,axis=1)*inv
    q=np.cross(t,e1);v=np.sum(direction*q,axis=1)*inv
    distance=np.sum(e2*q,axis=1)*inv
    hits=valid&(u>=-1e-8)&(v>=-1e-8)&(u+v<=1+1e-8)&(distance>0)
    return float(distance[hits].min()) if hits.any() else None

old=lib.NifFile(str(OLD));new=lib.NifFile(str(TARGET))
oldtris,oldshaders=geometry(old);newtris,newshaders=geometry(new)
assert oldtris.shape==newtris.shape and np.array_equal(oldtris,newtris),'Render positions/topology/winding changed'
assert oldshaders==newshaders,'Shader or texture references changed'
for a,b in zip(old.shapes,new.shapes):
    assert np.array_equal(np.asarray(a.uvs),np.asarray(b.uvs)),'UV changed'
    assert np.array_equal(np.asarray(a.normals),np.asarray(b.normals)),'Normal changed'
assert any(ed.blockname=='BSXFlags' and ed.flags&2 for ed in new.rootNode.extra_data()),'No BSX Havok flag'
coll=new.rootNode.collision_object
assert coll and coll.blockname=='bhkNPCollisionObject' and coll.body_id==0
assert coll.properties.targetID==new.rootNode.id and coll.properties.flags==0
assert coll.physics_system and coll.physics_system.data
payload=coll.physics_system.data
native_mesh=unpack.compressed_mesh_contract(payload)
native_material=unpack.material_finish_contract(payload)
assert native_mesh and native_material
shapes=unpack.parse_bytes(payload)
assert len(shapes)==1
scale=HAVOC_SCALE_FACTOR*game_collision_sf['FO4']
collision=[]
for shape in shapes:
    assert shape.shape_type=='compressed_mesh' and shape.physics and not shape.physics.is_dynamic
    assert shape.physics.collision_filter_info==1 and shape.convex_radius==0
    points=np.asarray(shape.verts,dtype=float)
    if shape.transform:
        points=points@np.asarray(shape.transform.rotation).T+np.asarray(shape.transform.position)
    points*=scale
    root_xf=world(new.rootNode)
    points=(np.c_[points,np.ones(len(points))]@root_xf.T)[:,:3]
    for face in shape.faces:
        for i in range(1,len(face)-1):collision.append(points[[face[0],face[i],face[i+1]]])
collision=np.asarray(collision)
area=np.linalg.norm(np.cross(collision[:,1]-collision[:,0],collision[:,2]-collision[:,0]),axis=1)
collision=collision[area>1e-12]
assert len(collision)==len(newtris),'Collision triangle count differs'
reference_bounds=np.array((newtris.min(axis=(0,1)),newtris.max(axis=(0,1))))
collision_bounds=np.array((collision.min(axis=(0,1)),collision.max(axis=(0,1))))
assert np.max(np.abs(reference_bounds-collision_bounds))<.01,'Collision bounds differ'
probes=[]
for x in np.linspace(-4.7,4.7,17):
    for y in np.linspace(-4.7,4.7,17):
        visible=ray(newtris,x,y);physical=ray(collision,x,y)
        assert (visible is None)==(physical is None),f'Ray coverage mismatch at{x,y}'
        if visible is not None:assert abs(visible-physical)<.01,'Collision depth differs'
        probes.append({'x':float(x),'y':float(y),'solid':visible is not None})
holes=[p for p in probes if not p['solid']]
solids=[p for p in probes if p['solid']]
assert holes and solids,'Expected slab and opening probes'
report={'ok':True,'path':str(TARGET),'sha256':hashlib.sha256(TARGET.read_bytes()).hexdigest(),
        'compared_with':str(OLD),'render_geometry_uv_normals_materials_unchanged':True,
        'render_triangles':len(newtris),'collision_triangles':len(collision),
        'collision_type':'hknpCompressedMeshShape','layer':1,'is_dynamic':False,
        'root_collision_flags':int(coll.properties.flags),'body_id':coll.body_id,
        'bsx_havok':True,'reference_bounds':reference_bounds.tolist(),
        'collision_bounds':collision_bounds.tolist(),
        'native_mesh_contract':native_mesh,'native_material_contract':native_material,
        'ray_probes':len(probes),'open_hole_probes':len(holes),'solid_probes':len(solids),
        'hole_example':holes[len(holes)//2],'solid_example':solids[0],
        'game_runtime_verified':False}
(ROOT/'independent_collision_report.json').write_text(json.dumps(report,indent=2))
print(json.dumps(report,indent=2),flush=True)
