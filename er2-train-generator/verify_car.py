import bpy,bmesh,json,sys,math
import numpy as np
from pathlib import Path
from mathutils import Vector
from mathutils.bvhtree import BVHTree
ROOT=Path(__file__).resolve().parents[1];kind=sys.argv[sys.argv.index('--')+1]
source=ROOT/('ER2_PostApocalyptic.blend' if kind=='Consist' else 'Sources/ER2_'+kind+'.blend')
bpy.ops.wm.open_mainfile(filepath=str(source))
if not bpy.context.scene.objects:bpy.context.window.scene=next(s for s in bpy.data.scenes if s.objects)
scene=bpy.context.scene
# Convert the library-written per-car scene to a conventional directly opening blend.
if kind!='Consist':
    for s in list(bpy.data.scenes):
        if s!=scene:bpy.data.scenes.remove(s)
    for c in bpy.data.collections:c.hide_render=False;c.hide_viewport=False
    bpy.ops.wm.save_as_mainfile(filepath=str(source))
def audit(objects):
    rows=[];points=[];tri=0;bad=0
    for ob in objects:
        me=ob.data;me.calc_loop_triangles();pts=[tuple(ob.matrix_world@v.co) for v in me.vertices];points.extend(pts)
        assert np.isfinite(pts).all() and me.uv_layers.active
        assert np.isfinite([tuple(p.uv) for p in me.uv_layers.active.data]).all()
        assert all(m is not None for m in me.materials)
        bm=bmesh.new();bm.from_mesh(me);non=sum(not e.is_manifold for e in bm.edges);vol=bm.calc_volume(signed=True);bm.free()
        deg=sum(p.area<1e-12 for p in me.polygons);assert deg==0,(ob.name,deg)
        rows.append(dict(name=ob.name,vertices=len(me.vertices),triangles=len(me.loop_triangles),non_manifold_edges=non,signed_volume=vol))
        tri+=len(me.loop_triangles);bad+=non
    a=np.asarray(points)
    return dict(objects=rows,mesh_count=len(rows),triangles=tri,bounds=[a.min(axis=0).tolist(),a.max(axis=0).tolist()],non_manifold_edges=bad)
objects=[o for o in scene.objects if o.type=='MESH'];result={'asset':kind,'source':audit(objects)}
result['scene_audit']=dict(scene_objects=len(scene.objects),stored_objects=len(bpy.data.objects),hidden_objects=[o.name for o in scene.objects if o.hide_render or o.hide_viewport],unlinked_objects=[o.name for o in bpy.data.objects if o.name not in scene.objects],orphan_meshes=[m.name for m in bpy.data.meshes if m.users==0],cameras=len(bpy.data.cameras),lights=len(bpy.data.lights))
assert not result['scene_audit']['unlinked_objects'] and not result['scene_audit']['orphan_meshes']
assert all(o.type=='MESH' for o in scene.objects),'Unexpected helper objects in delivered source'
# Test clear corridors and continuous floor support against the same geometry used for collision.
verts=[];faces=[]
for ob in objects:
    if not ob.get('er2_collision',False):continue
    off=len(verts);verts.extend(ob.matrix_world@v.co for v in ob.data.vertices);faces.extend(tuple(off+i for i in p.vertices) for p in ob.data.polygons)
bvh=BVHTree.FromPolygons(verts,faces,all_triangles=False)
def clear(a,b):
    a,b=Vector(a),Vector(b);hit=bvh.ray_cast(a,(b-a).normalized(),(b-a).length)[0];return hit is None
pitch=20.30
result['passages']={}
for car in range(4 if kind=='Consist' else 1):
    y=car*pitch
    for x in (-.30,0,.30):
        for z in (1.65,2.25,2.9):
            name=f'aisle_car{car+1}_x{x}_z{z}';result['passages'][name]=clear((x,y-7.4,z),(x,y+7.4,z))
    for dy in (-6.64,6.86):
        for offset in (-.30,0,.30):
            result['passages'][f'entrance_car{car+1}_{dy}_{offset}']=clear((-2.7,y+dy+offset,2.30),(2.7,y+dy+offset,2.30))
if kind=='Consist':
    for i in range(3):
        y=10.15+i*pitch
        result['passages'][f'gangway{i+1}']=clear((0,y-1.4,2.4),(0,y+1.4,2.4))
    end=68.1
else:end=9.95
support=[]
for y in np.arange(-7.4,end,.15):
    hit=bvh.ray_cast(Vector((0,float(y),1.65)),Vector((0,0,-1)),.6)[0]
    if hit is None:support.append(round(float(y),3))
result['floor_gaps']=support
assert all(result['passages'].values()),[k for k,v in result['passages'].items() if not v]
assert not support,('Unsupported aisle positions',support)
if kind!='Consist':
    wanted=result['source'];bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=str(ROOT/'FBX'/('ER2_'+kind+'.fbx')))
    actual=audit([o for o in bpy.context.scene.objects if o.type=='MESH']);result['fbx']=actual
    assert actual['mesh_count']==wanted['mesh_count'] and actual['triangles']==wanted['triangles']
    assert np.allclose(actual['bounds'],wanted['bounds'],atol=1e-4)
    assert actual['non_manifold_edges']==wanted['non_manifold_edges']
result['passed']=True;result['runtime_walkthrough']=False
(ROOT/('verification_'+kind+'.json')).write_text(json.dumps(result,indent=2));print('VERIFIED',kind,result['source']['triangles'],'triangles; passages clear; floor supported',flush=True)
