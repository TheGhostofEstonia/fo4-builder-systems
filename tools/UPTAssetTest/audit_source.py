import bpy,json,hashlib
from pathlib import Path
from mathutils.kdtree import KDTree
from texture_workshop import nif_export,nif_collision

HERE=Path('D:/SteamLibrary/steamapps/common/Fallout 4/Tools/UPTAssetTest')
SOURCE=Path('E:/000UEProjects/Truck_PostApocalyptic_2026-11-28/FalloutExport')
lib=nif_export._library()
_,unpack,havok_scale=nif_collision.preflight(lib)
rows=json.loads((SOURCE/'installed_assets.json').read_text())['assets']
dg=bpy.context.evaluated_depsgraph_get()
result=[]
def maximum_distance(points,reference):
    tree=KDTree(len(reference))
    for i,p in enumerate(reference):tree.insert(p,i)
    tree.balance()
    return max(tree.find(p)[2] for p in points)
for row in rows:
    obj=bpy.data.objects[row['object']].evaluated_get(dg)
    mesh=obj.to_mesh()
    expected=[tuple((obj.matrix_world@v.co)*69.99125) for v in mesh.vertices]
    nif=lib.NifFile(row['mesh'])
    actual=[v for shape in nif.shapes for v in shape.verts]
    source_error=maximum_distance(expected,actual)
    nif_error=maximum_distance(actual,expected)
    mats=[shape.shader.name for shape in nif.shapes]
    collision=nif.rootNode.collision_object
    assert collision and collision.physics_system and collision.body_id==0
    payload=collision.physics_system.data
    assert unpack.compressed_mesh_contract(payload) and unpack.material_finish_contract(payload)
    collision_shapes=unpack.parse_bytes(payload)
    assert len(collision_shapes)==1
    cs=collision_shapes[0]
    assert not cs.physics.is_dynamic and cs.physics.collision_filter_info==1
    collision_points=[tuple(v*havok_scale for v in p) for p in cs.verts]
    collision_distance=maximum_distance(collision_points,actual)
    material_path=Path(row['material'])
    assert material_path.read_bytes()[:4]==b'BGSM'
    assert all(x.replace('/', '\\').lower()=='materials\\000upt\\'+row['asset']+'.bgsm' for x in mats)
    result.append(dict(asset=row['asset'],object=row['object'],source_to_nif_error=source_error,
        nif_to_source_error=nif_error,materials=mats,shape_count=len(nif.shapes),
        geometry_matches=source_error<.01 and nif_error<.01,
        collision_structure_valid=True,collision_triangles=len(cs.faces),
        collision_to_render_vertex_distance=collision_distance,
        sha256=hashlib.sha256(Path(row['mesh']).read_bytes()).hexdigest()))
    obj.to_mesh_clear()
report={'components':len(result),'all_geometry_matches':all(x['geometry_matches'] for x in result),
    'maximum_error_game_units':max(max(x['source_to_nif_error'],x['nif_to_source_error']) for x in result),
    'results':result}
(HERE/'source_geometry_audit.json').write_text(json.dumps(report,indent=2))
print('AUDIT',json.dumps({k:v for k,v in report.items() if k!='results'}),flush=True)
