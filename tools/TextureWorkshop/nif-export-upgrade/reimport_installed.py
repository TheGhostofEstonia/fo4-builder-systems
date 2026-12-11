"""Independent Blender importer check of the installed runtime NIF."""
import bpy, sys, json, hashlib, math
from pathlib import Path
import numpy as np
from mathutils import Vector
ROOT=Path(__file__).resolve().parent
DATA=Path(r'D:\SteamLibrary\steamapps\common\Fallout 4\Data')
SOURCE=Path(r'E:\000BACKUP\001_v002\baked_mesh.blend')
NIF=DATA/'Meshes/000UPT/001/001.nif'
sys.path.insert(0,r'C:\Users\taavi\AppData\Roaming\Blender Foundation\Blender\5.2\scripts\addons')

def snapshot(obj):
    mesh=obj.data;mesh.calc_loop_triangles()
    transform=obj.matrix_world.copy();nm=transform.to_3x3().inverted().transposed()
    coords=[tuple(transform@v.co) for v in mesh.vertices]
    uv=mesh.uv_layers.active
    tris=[]
    for tri in mesh.loop_triangles:
        corners=[]
        for li in tri.loops:
            corners.append({'position':coords[mesh.loops[li].vertex_index],
                            'uv':tuple(uv.data[li].uv),
                            'normal':tuple((nm@mesh.corner_normals[li].vector).normalized())})
        tris.append(corners)
    xyz=np.asarray(coords)
    return {'triangles':tris,'bounds':[xyz.min(axis=0).tolist(),xyz.max(axis=0).tolist()],
            'vertex_count':len(coords),'uv_name':uv.name,'world_matrix':[list(row) for row in transform]}

bpy.ops.wm.open_mainfile(filepath=str(SOURCE))
obj=next(o for o in bpy.data.objects if o.type=='MESH')
source=snapshot(obj)
bpy.ops.wm.read_factory_settings(use_empty=True)
import addon_utils
addon_utils.enable('io_scene_nifly',default_set=True,persistent=False)
result=bpy.ops.import_scene.pynifly(filepath=str(NIF),blender_xf=False,
    import_animations=False,import_collisions=True,import_tris=False,import_shapekeys=False)
assert 'FINISHED' in result, result
bpy.context.view_layer.update()
meshes=[o for o in bpy.context.scene.objects if o.type=='MESH']
assert len(meshes)==1,[o.name for o in meshes]
obj=meshes[0];actual=snapshot(obj)
assert len(source['triangles'])==len(actual['triangles'])==84
assert np.allclose(source['bounds'],actual['bounds'],rtol=1e-7,atol=1e-6)

def vertexkey(c):return tuple(round(v,5) for v in c['position'])
def trikey(tri):return tuple(sorted(vertexkey(c) for c in tri))
source_tris={trikey(t):t for t in source['triangles']}
assert len(source_tris)==84
errors={'position':0.,'uv':0.,'normal':0.}
for tri in actual['triangles']:
    wanted=source_tris.pop(trikey(tri))
    expected={vertexkey(c):c for c in wanted}
    for corner in tri:
        before=expected[vertexkey(corner)]
        for role in errors:
            errors[role]=max(errors[role],float(np.abs(np.asarray(corner[role])-before[role]).max()))
    a=[Vector(c['position']) for c in tri];b=[Vector(c['position']) for c in wanted]
    assert (a[1]-a[0]).cross(a[2]-a[0]).normalized().dot((b[1]-b[0]).cross(b[2]-b[0]).normalized())>.999
assert not source_tris
assert errors['position']<1e-6 and errors['uv']<.001 and errors['normal']<.016

from io_scene_nifly.pyn.pynifly import NifFile
nif=NifFile(str(NIF));shape=nif.shapes[0]
mat=shape.shader.materials
assert mat is not None,'Installed BGSM did not resolve'
refs={k:v for k,v in mat.textures.items() if v}
expected={'Diffuse':'000UPT/001/001_d.dds','Normal':'000UPT/001/001_n.dds','Specular':'000UPT/001/001_s.dds'}
for key,path in expected.items():
    assert refs[key].replace('\\','/').lower()==path.lower(),refs
    assert (DATA/'Textures'/path).is_file()
points=np.asarray(shape.verts);center=np.asarray(shape.properties.boundingSphereCenter)
radius=float(shape.properties.boundingSphereRadius)
assert np.linalg.norm(points-center,axis=1).max()<=radius*(1+1e-6)+1e-5
images=[]
for material in obj.data.materials:
    for node in material.node_tree.nodes:
        if node.type=='TEX_IMAGE' and node.image:
            image=node.image
            images.append({'name':image.name,'filepath':image.filepath,'size':list(image.size),'has_data':image.has_data})
report={'ok':True,'installed_nif':str(NIF),'nif_sha256':hashlib.sha256(NIF.read_bytes()).hexdigest(),
        'source':str(SOURCE),'method':'Independent PyNifly Blender import followed by world-space triangle/corner comparison',
        'triangles':len(actual['triangles']),'source_vertices':source['vertex_count'],'nif_vertices':actual['vertex_count'],
        'source_bounds':source['bounds'],'imported_bounds':actual['bounds'],'max_corner_errors':errors,
        'import_hierarchy':[{'name':o.name,'type':o.type,'parent':o.parent.name if o.parent else None} for o in bpy.context.scene.objects],
        'bgsm_reference':shape.shader.name,'resolved_bgsm':bool(mat),'texture_paths':refs,
        'sphere_center':center.tolist(),'sphere_radius':radius,'bounding_sphere_encloses_geometry':True,
        'imported_images':images,'collision':shape.collision_object is not None if hasattr(shape,'collision_object') else False,
        'runtime_tested':False}
(ROOT/'installed_nif_reimport_report.json').write_text(json.dumps(report,indent=2))
print('INDEPENDENT_NIF_REIMPORT_OK',json.dumps(report))
