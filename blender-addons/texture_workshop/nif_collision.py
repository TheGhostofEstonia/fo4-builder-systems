"""Native Fallout static triangle collision for the evaluated export mesh."""
import importlib
import numpy as np


def preflight(lib):
    """Require the installed writer's native traversal and material fixes."""
    try:
        pack=importlib.import_module('io_scene_nifly.pyn.bhk_autopack')
        unpack=importlib.import_module('io_scene_nifly.pyn.bhk_autounpack')
        constants=importlib.import_module('io_scene_nifly.pyn.nifconstants')
        for module,names in ((pack,('pack_compressed_mesh',)),
                             (unpack,('PhysicsProps','parse_bytes','compressed_mesh_contract','material_finish_contract')),
                             (lib,('bhkPhysicsSystem','BSXFlags','PynBufferTypes'))):
            for name in names:
                if not hasattr(module,name):raise AttributeError(name)
        scale=constants.HAVOC_SCALE_FACTOR*constants.game_collision_sf['FO4']
    except (ImportError,AttributeError,KeyError) as error:
        raise RuntimeError('Automatic collision needs the installed PyNifly native Fallout collision writer '
                           'with compressed-mesh and material validation support.') from error
    return pack,unpack,scale


def add(nif,chunks,lib):
    """Attach one static body, preserving concavity and openings in the mesh."""
    pack,unpack,scale=preflight(lib)
    if nif.rootNode.collision_object:
        raise ValueError('Automatic collision expects a new export without existing collision.')
    vertices,triangles,skipped=_weld(chunks)
    if not triangles:raise ValueError('No non-degenerate triangles remain for automatic collision.')
    havok=list(map(tuple,(np.asarray(vertices)/scale).tolist()))
    payload=pack.pack_compressed_mesh(havok,triangles,
        physics=unpack.PhysicsProps(is_dynamic=False,collision_filter_info=1))
    # These check native traversal arrays and material finisher references,
    # which merely decoding the collision vertices cannot validate.
    if not unpack.compressed_mesh_contract(payload) or not unpack.material_finish_contract(payload):
        raise RuntimeError('Collision writer did not produce valid native mesh/material structures.')
    collision=nif.rootNode.add_collision(None,flags=0,
        collision_type=lib.PynBufferTypes.bhkNPCollisionObjectBufType,body_id=0)
    lib.bhkPhysicsSystem.New(nif,data=payload,parent=collision)
    flags=next((e for e in nif.rootNode.extra_data() if e.blockname=='BSXFlags'),None)
    if flags:flags.flags=int(flags.flags)|2
    else:lib.BSXFlags.New(nif,flags=2,parent=nif.rootNode)
    return {'vertices':vertices,'triangles':triangles,'skipped':skipped}


def _first_order(keys):
    """Ids numbered by first appearance, plus the row of each id's first appearance."""
    _,first,inverse=np.unique(keys,return_index=True,return_inverse=True)
    order=np.argsort(first,kind='stable')
    rank=np.empty_like(order);rank[order]=np.arange(len(order))
    return rank[inverse.ravel()],first[order]


def _rows(array):
    array=np.ascontiguousarray(array)
    return array.view(np.dtype((np.void,array.dtype.itemsize*array.shape[1]))).ravel()


def _canonical(ids):
    """Each triangle rotated to start at its smallest vertex id (same winding)."""
    start=np.argmin(ids,axis=1)
    return ids[np.arange(len(ids))[:,None],(start[:,None]+np.arange(3))%3]


def _weld(chunks):
    """Shared collision vertices; drops degenerate and repeated triangles, keeping first-seen order.

    UV/hard-normal splits do not need duplicate collision vertices. Equal floats
    (0.0 and -0.0) are one vertex, as with tuple keys.
    """
    corners=[np.asarray(points,np.float64)[np.asarray(faces,np.int64).reshape(-1,3)]
             for points,faces in (chunk[:2] for chunk in chunks) if len(faces)]
    if not corners:return [],[],0
    corners=np.concatenate(corners)                         # triangles x 3 corners x xyz
    a,b,c=corners[:,0],corners[:,1],corners[:,2]
    distinct=~((a==b).all(1)|(b==c).all(1)|(a==c).all(1))
    keep=distinct&np.cross(b-a,c-a).any(1)
    corners=corners[keep]
    if not len(corners):return [],[],len(keep)
    ids,first=_first_order(_rows(corners.reshape(-1,3)+0.))
    vertices=corners.reshape(-1,3)[first]
    ids=ids.reshape(-1,3)
    _,unique_first=np.unique(_rows(_canonical(ids)),return_index=True)
    kept=np.zeros(len(ids),bool);kept[unique_first]=True
    skipped=int((~keep).sum()+(~kept).sum())
    return list(map(tuple,vertices.tolist())),list(map(tuple,ids[kept].tolist())),skipped


def verify(nif,source,lib):
    """Read back body links, native traversal structures and quantized geometry."""
    _,unpack,scale=preflight(lib)
    collision=nif.rootNode.collision_object
    if (not collision or collision.blockname!='bhkNPCollisionObject' or collision.body_id!=0
            or collision.properties.flags!=0
            or collision.properties.targetID!=nif.rootNode.id or not collision.physics_system):
        raise RuntimeError('NIF collision read-back has invalid root/body links.')
    if not any(e.blockname=='BSXFlags' and int(e.flags)&2 for e in nif.rootNode.extra_data()):
        raise RuntimeError('NIF collision read-back is missing the Havok BSX flag.')
    payload=collision.physics_system.data
    traversal=unpack.compressed_mesh_contract(payload)
    materials=unpack.material_finish_contract(payload)
    shapes=unpack.parse_bytes(payload)
    if len(shapes)!=1 or not traversal or not materials:
        raise RuntimeError('NIF collision read-back requires one validated compressed mesh body.')
    shape=shapes[0]
    if (shape.shape_type!='compressed_mesh' or shape.physics is None
            or shape.physics.is_dynamic or shape.physics.collision_filter_info!=1):
        raise RuntimeError('NIF collision read-back is not a static mesh on layer 1.')
    if shape.transform and (not np.allclose(shape.transform.position,0,atol=1e-7)
            or not np.allclose(shape.transform.rotation,np.eye(3),atol=1e-7)):
        raise RuntimeError('NIF collision read-back applied an unexpected body transform.')
    if len(shape.faces)!=len(source['triangles']) or any(len(f)!=3 for f in shape.faces):
        raise RuntimeError('NIF collision read-back changed the triangle count.')
    actual=np.asarray(shape.verts)*scale;wanted=np.asarray(source['vertices'])
    if not np.isfinite(actual).all():raise RuntimeError('NIF collision has non-finite vertices.')
    # The compressed format stores 11/11/10-bit vertices per spatial section.
    # The whole-mesh bound gives a conservative quantization error limit.
    tolerance=np.ptp(wanted,axis=0)/np.array((2047,2047,1023))+np.maximum(np.abs(wanted).max(axis=0)*2e-6,1e-5)
    bounds=np.array((actual.min(axis=0),actual.max(axis=0)))
    if np.any(np.abs(bounds-np.array((wanted.min(axis=0),wanted.max(axis=0))))>tolerance):
        raise RuntimeError('NIF collision bounds do not match the exported mesh.')
    # Check each decoded vertex against the source vertices, independently of
    # the packer's spatial partition order, without quadratic comparisons.
    from mathutils.kdtree import KDTree
    tree=KDTree(len(wanted))
    for i,point in enumerate(wanted.tolist()):tree.insert(point,i)
    tree.balance()
    found=[tree.find(point) for point in actual.tolist()]
    vertex_ids=np.fromiter((hit[1] for hit in found),np.int64,len(found))
    if np.any(np.abs(actual-wanted[vertex_ids])>tolerance):
        raise RuntimeError('NIF collision vertices differ from the exported mesh.')
    max_error=max((hit[2] for hit in found),default=0.)
    def multiset(faces):
        rows=_rows(_canonical(np.asarray(faces,np.int64).reshape(-1,3)))
        return np.sort(rows)
    if not np.array_equal(multiset(vertex_ids[np.asarray(shape.faces,np.int64)]),multiset(source['triangles'])):
        raise ValueError('Collision compression changed triangle connectivity or winding. '
                         'Clean up tiny/closely spaced faces before exporting.')
    points=actual[np.asarray(shape.faces)]
    areas=np.linalg.norm(np.cross(points[:,1]-points[:,0],points[:,2]-points[:,0]),axis=1)
    if np.any(areas==0):
        raise ValueError('Collision compression collapsed a very small triangle. Clean up tiny/sliver faces before exporting.')
    return {'enabled':True,'type':'hknpCompressedMeshShape','layer':'STATIC','layer_id':1,
            'body_id':0,'dynamic':False,'source_vertices':len(wanted),'triangles':len(shape.faces),
            'skipped_degenerate_or_duplicate_triangles':source['skipped'],
            'bounds':bounds.tolist(),'havok_scale':scale,'max_vertex_error':max_error,
            'sections':traversal[0]['sections'],'verified':True,
            'geometry':'Evaluated export triangles; concavity and mesh openings retained',
            'runtime_verified':False}
