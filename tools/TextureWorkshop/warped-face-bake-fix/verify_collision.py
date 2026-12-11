"""Inspect collision precision for the saved failing asset without rebaking maps."""
from pathlib import Path
exec((Path(__file__).parent/'verify_layout.py').read_text().split("phase=sys.argv")[0])
from texture_workshop import nif_export,nif_collision
from mathutils.kdtree import KDTree

lib=nif_export._library()
with bake.isolated(bpy.context,obj,new_uv=True) as (_,clone,_,_):
    nif=lib.NifFile();nif.initialize('FO4',str(ROOT/'collision_probe.nif'),'BSFadeNode','probe')
    source=nif_collision.add(nif,list(nif_export._chunks(clone)),lib)
    nif.save();check=lib.NifFile(str(ROOT/'collision_probe.nif'))
    try:result=nif_collision.verify(check,source,lib)
    except Exception as error:result={'error':str(error)}
    _,unpack,scale=nif_collision.preflight(lib)
    shape=unpack.parse_bytes(check.rootNode.collision_object.physics_system.data)[0]
    actual=np.asarray(shape.verts)*scale;wanted=np.asarray(source['vertices'])
    tree=KDTree(len(wanted))
    for i,point in enumerate(wanted):tree.insert(point,i)
    tree.balance();mapped=[tree.find(p)[1] for p in actual]
    points=actual[np.asarray(shape.faces)]
    areas=np.linalg.norm(np.cross(points[:,1]-points[:,0],points[:,2]-points[:,0]),axis=1)
    result.update(source_vertices=len(wanted),decoded_vertices=len(actual),min_area=float(areas.min()),zero_areas=np.flatnonzero(areas==0).tolist(),source=source,actual=actual.tolist(),faces=shape.faces,mapped=mapped)
    (ROOT/'collision_probe.json').write_text(json.dumps(result,indent=2))
    print({k:v for k,v in result.items() if k not in {'source','actual','faces','mapped'}})
