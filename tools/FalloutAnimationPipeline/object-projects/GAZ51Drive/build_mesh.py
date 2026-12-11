"""Run in Blender against the civilian production .blend. All distances below are metres."""
from pathlib import Path
from collections import defaultdict
from types import SimpleNamespace
import bpy, math, sys, struct, json, os
from unittest.mock import patch
import numpy as np
from mathutils import Vector

HERE=Path(__file__).resolve().parent
GAME=HERE.parents[3]
SOURCE=Path(r'E:/000UEProjects/Meshes/GAZ51_Complete')
sys.path.append(str(Path(os.environ['APPDATA'])/'Blender Foundation/Blender/5.2/scripts/addons'))
from texture_workshop import nif_export as writer,nif_collision
writer.preflight()
lib=writer._library()
pack,unpack,U=nif_collision.preflight(lib)
bpy.ops.wm.open_mainfile(filepath=str(SOURCE/'GAZ51_Complete.blend'))
scene=bpy.context.scene
if not scene.objects:scene=next(s for s in bpy.data.scenes if s.objects)
target=HERE/'Data/Meshes/000UPT/GAZ51Drive'
target.mkdir(parents=True,exist_ok=True)
catalog=json.loads((SOURCE/'materials.json').read_text())
pivots={'Body':(0,0,0),'DoorL':(.87,-.77,1.31),'DoorR':(-.87,-.77,1.31),'Handwheel':(.43,-.28,1.555)}
for axle,y in [('Front',-1.65),('Rear',1.65)]:
    for side,x in [('L',1),('R',-1)]:
        pivots[axle+side]=(x*(.7925 if axle=='Front' else .825),y,.482)
def group(name,pts):
    x,y,z=pts.mean(axis=0)
    if any(w in name for w in ('_Tire','_Rim','_Lugs')) and ('Front_' in name or 'Rear_' in name):
        return ('Front' if 'Front_' in name else 'Rear')+('L' if x>0 else 'R')
    if 'Cab_Doors' in name or 'Door_Seals' in name or ('Cab_Glazing' in name and np.min(abs(pts[:,0]))>.70):
        return 'DoorL' if x>0 else 'DoorR'
    if 'Weather_' in name and .81<abs(x)<.90 and -.69<y<.40 and 1.0<z<1.53:
        return 'DoorL' if x>0 else 'DoorR'
    if 'Dashboard_And_Controls' in name:
        d=pts-np.array(pivots['Handwheel'])
        axis=np.array([-.06,.525,.44]);axis/=np.linalg.norm(axis)
        if max(abs(d@axis))<.035 and np.linalg.norm(d,axis=1).max()<.23:return 'Handwheel'
    return 'Body'
chunks=defaultdict(list)
tri_count=0
for ob in scene.objects:
    if ob.type!='MESH':continue
    mesh=ob.data
    mesh.calc_loop_triangles()
    uv=mesh.uv_layers.active.data
    normal=ob.matrix_world.to_3x3().inverted().transposed()
    positions=np.array([list(ob.matrix_world@v.co) for v in mesh.vertices])
    batches={}
    for tri in mesh.loop_triangles:
        points=positions[list(tri.vertices)]
        g=group(ob.name,points)
        role=mesh.materials[tri.material_index]['asset_role']
        if g=='Body' and role=='Glass' and points[:,1].mean()<0:role='Windscreen'
        key=g,role
        v,faces,uvs,norms,index=batches.setdefault(key,([],[],[],[],{}))
        face=[]
        for i in tri.loops:
            vi=mesh.loops[i].vertex_index
            n=tuple((normal@mesh.corner_normals[i].vector).normalized())
            u,t=uv[i].uv
            k=vi,u,t,n
            if k not in index:
                index[k]=len(v);v.append(tuple((positions[vi]-pivots[g])*U));norms.append(n);uvs.append((u,1-t))
            face.append(index[k])
        faces.append(tuple(face));tri_count+=1
    for key,(v,f,uvs,n,index) in batches.items():chunks[key].append((v,f,uvs,n))
def new(name):
    nif=lib.NifFile();nif.initialize('FO4',str(target/(name+'.nif')),'BSFadeNode',name);return nif
truck=new('GAZ51Drive')
nodes={'Body':truck.rootNode}
for name,pos in pivots.items():
    if name=='Body':continue
    tr=lib.TransformBuf();tr.translation[:]=[c*U for c in pos]
    hub=truck.add_node(name,tr,truck.rootNode)
    nodes[name]=truck.add_node(name+'Spin',lib.TransformBuf(),hub) if name.startswith(('Front','Rear')) else hub
def shape(nif,parent,name,role,v,f,uv,n):
    spec=catalog['Glass' if role=='Windscreen' else role]
    props=lib.BSTriShapeBuf();props.hasFullPrecision=1;props.hasVertices=props.hasNormals=props.hasUV=1
    coord=np.asarray(v);center=(coord.min(axis=0)+coord.max(axis=0))*.5
    props.boundingSphereCenter[:]=center;props.boundingSphereRadius=float(np.linalg.norm(coord-center,axis=1).max())
    sh=nif.createShapeFromData(name,v,f,uv,n,props=props,parent=parent)
    shader=spec['shader'] if role!='Windscreen' else 'materials/000UPT/GAZ51Drive/Windscreen.bgsm'
    writer._shader(sh,shader.replace('/','\\'),{k:('textures/'+p).replace('/','\\') for k,p in spec['textures'].items()},
                   SimpleNamespace(alpha_mode=spec['alpha_mode'],alpha_threshold=128,two_sided=role in ('Windscreen','Glass'),emittance=0),0)
for (g,role),parts in chunks.items():
    v=[];f=[];uv=[];n=[];i=0
    for pv,pf,pu,pn in parts:
        if len(v)+len(pv)>65000 and v:
            shape(truck,nodes[g],f'{g}_{role}_{i}',role,v,f,uv,n);i+=1;v=[];f=[];uv=[];n=[]
        off=len(v);v.extend(pv);f.extend(tuple(off+k for k in face) for face in pf);uv.extend(pu);n.extend(pn)
    shape(truck,nodes[g],f'{g}_{role}_{i}',role,v,f,uv,n)
# A single convex, sprung chassis. Wheels cast outside its sides.
def box(nif,lo,hi,dynamic,layer=None):
    x,y,z=lo;X,Y,Z=hi
    v=[(x,y,z),(X,y,z),(X,Y,z),(x,Y,z),(x,y,Z),(X,y,Z),(X,Y,Z),(x,Y,Z)]
    f=[(3,2,1,0),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)]
    if dynamic:
        # Extrude the bumper, hood, cab roof and cargo sides into one convex body.
        profile=[(-2.78,.34),(3.18,.34),(3.18,1.69),(.46,2.10),(-.69,2.10),(-2.78,1.40)]
        count=len(profile)
        v=[(side,y,z) for side in (-.85,.85) for y,z in profile]
        f=[tuple(reversed(range(count))),tuple(range(count,2*count))]
        for i in range(count):
            j=(i+1)%count
            f.append((i,j,count+j,count+i))
    phys=unpack.PhysicsProps(is_dynamic=dynamic,collision_filter_info=4 if dynamic else 1,mass=2400 if dynamic else 0,
        density=320,inertia=(6800,1500,7000),friction=.65,restitution=.03)
    if dynamic:
        # FO4 hknpMotionCinfo is 0x70. The generic packer emits only its first
        # 0x40 bytes and labels the inverse-inertia and mass-factor fields differently.
        motion=bytearray(pack._build_dyn_inertia(phys))+bytearray(0x30)
        struct.pack_into('<f',motion,8,1.0)
        struct.pack_into('<4f',motion,0x20,*(1/i for i in phys.inertia),0)
        struct.pack_into('<4f',motion,0x30,0,.2,.65,0)
        struct.pack_into('<4f',motion,0x40,0,0,0,1)
        with patch.object(pack,'_build_dyn_inertia',return_value=bytes(motion)):
            data=pack.pack_convex_polytope(v,f,physics=phys)
    else:data=pack.pack_convex_polytope(v,f,physics=phys)
    # Give the interactive seat a pickable layer which cannot collide with the chassis or the rider.
    old=pack._BODY_CINFO
    assert data.count(old)==1 and len(old)==0x60
    info=bytearray(old)
    if dynamic:struct.pack_into('<I',info,0x0C,0)
    struct.pack_into('<I',info,0x14,layer if layer is not None else (29 if dynamic else 15))
    data=data.replace(old,bytes(info),1)
    co=nif.rootNode.add_collision(None,flags=1 if dynamic else 0,collision_type=lib.PynBufferTypes.bhkNPCollisionObjectBufType,body_id=0)
    lib.bhkPhysicsSystem.New(nif,data=data,parent=co)
    lib.BSXFlags.New(nif,flags=2,parent=nif.rootNode)
box(truck,(-.69,-2.74,.34),(.69,3.18,1.03),True)
truck.save()
seat=new('GAZ51Seat')
# The seat faces the nose. Cover the driver's door from the step to the
# window frame so aiming at the visible panel, handle, or glass picks the seat.
door_min=(-.64,-.51,-.08)
door_max=(-.34,1.19,1.48)
box(seat,door_min,door_max,False)
marker=lib.FurnitureMarkerDataBuf();marker.animation_type=1;marker.entry_points=4|8
marker.offset[:]=[0,0,0];marker.heading=0
lib.BSFurnitureMarkerNode.New(seat,name='FRN',furniture_markers=[marker],parent=seat.rootNode)
seat.save()
saved_seat=lib.NifFile(str(target/'GAZ51Seat.nif'))
door_shape,=unpack.parse_bytes(saved_seat.rootNode.collision_object.physics_system.data)
corners=np.asarray(door_shape.verts)
assert np.allclose(corners.min(axis=0),door_min,atol=.002)
assert np.allclose(corners.max(axis=0),door_max,atol=.002)
assert door_shape.physics.collision_filter_info==15 and not door_shape.physics.is_dynamic
glass=bytearray((GAME/'Data'/catalog['Glass']['shader']).read_bytes())
assert glass[:4]==b'BGSM' and glass[32]==1
struct.pack_into('<f',glass,28,.18)
material=HERE/'Data/materials/000UPT/GAZ51Drive/Windscreen.bgsm';material.parent.mkdir(parents=True,exist_ok=True);material.write_bytes(glass)
check=lib.NifFile(str(target/'GAZ51Drive.nif'))
assert sum(len(s.tris) for s in check.shapes)==tri_count and all(k in check.nodes for k in pivots if k!='Body')
assert all(any(k[0]==g for k in chunks) for g in pivots)
assert any(role=='Windscreen' for _,role in chunks)
print('Verified',tri_count,'triangles,',len(check.shapes),'shapes, pivots',list(pivots),flush=True)

# Disposable test fixture. It is never included in the release manifest.
if '--qa-course' in sys.argv:
    qa=HERE/'qa-assets'
    qa.mkdir(exist_ok=True)
    for name,lo,hi,role in [('Track',(-7,-12,-.50),(7,12,0),'Chassis'),('Wall',(-7,-.40,0),(7,.40,4),'WeatheredBlue')]:
        nif=lib.NifFile()
        nif.initialize('FO4',str(qa/(name+'.nif')),'BSFadeNode',name)
        x,y,z=lo;X,Y,Z=hi
        corners=[(x,y,z),(X,y,z),(X,Y,z),(x,Y,z),(x,y,Z),(X,y,Z),(X,Y,Z),(x,Y,Z)]
        faces=[(3,2,1,0),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)]
        verts=[];normals=[];tri=[];uv=[]
        for face in faces:
            pts=[Vector(corners[i])*U for i in face]
            normal=tuple((pts[1]-pts[0]).cross(pts[2]-pts[0]).normalized())
            i=len(verts);verts.extend(tuple(pt) for pt in pts);normals.extend([normal]*4)
            tri.extend([(i,i+1,i+2),(i,i+2,i+3)]);uv.extend([(0,0),(1,0),(1,1),(0,1)])
        shape(nif,nif.rootNode,name+'Mesh',role,verts,tri,uv,normals)
        box(nif,lo,hi,False,layer=1)
        nif.save()
