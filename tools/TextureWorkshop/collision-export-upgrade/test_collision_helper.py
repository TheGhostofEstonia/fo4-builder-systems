import bpy,sys,json
from pathlib import Path
from types import SimpleNamespace
from mathutils import Vector
from mathutils.bvhtree import BVHTree
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,r'C:\Users\taavi\AppData\Roaming\Blender Foundation\Blender\5.2\scripts\addons')
from texture_workshop import nif_export,nif_collision
settings=SimpleNamespace(alpha_mode='OPAQUE',alpha_threshold=128,two_sided=False,skin=False,emittance=1)
maps={k:'000UPT/001/001_'+v+'.dds' for k,v in {'diffuse':'d','normal':'n','smoothspec':'s'}.items()}
reports=[]
bpy.ops.wm.open_mainfile(filepath=r'E:\000BACKUP\001_v002\baked_mesh.blend',load_ui=False)
obj=next(o for o in bpy.data.objects if o.type=='MESH')
bpy.context.window.scene=next(s for s in bpy.data.scenes if obj.name in s.objects)
bpy.context.view_layer.update()
report=nif_export.export(bpy.context,obj,ROOT/'001_collision.nif','000UPT/001.bgsm',maps,settings)
reports.append(report)
lib=nif_export._library();nif=lib.NifFile(str(ROOT/'001_collision.nif'))
shape=nif.rootNode.collision_object.physics_system.geometry[0]
nif_collision.preflight(lib)
metres_per_blender_unit=bpy.context.scene.unit_settings.scale_length  # Havok verts are metres; rays below are Blender units
tree=BVHTree.FromPolygons([Vector(v)/metres_per_blender_unit for v in shape.verts],shape.faces,all_triangles=True)
assert tree.ray_cast(Vector((0,0,1)),Vector((0,0,-1)),2)[0] is None,'Collision sealed the opening'
assert tree.ray_cast(Vector((4,0,1)),Vector((0,0,-1)),2)[0] is not None,'Collision missed slab surface'
assert report['collision']['triangles']==84
bpy.ops.mesh.primitive_cube_add()
obj=bpy.context.object;obj.scale=(-3,2,.1);obj.location=(4,5,6);obj.rotation_euler=(.1,.2,.3)
mat=bpy.data.materials.new('Collision test material');mat.use_nodes=True
obj.data.materials.append(mat);bpy.context.view_layer.update()
reports.append(nif_export.export(bpy.context,obj,ROOT/'mirrored_collision.nif','000UPT/001.bgsm',maps,settings))
bpy.ops.mesh.primitive_grid_add(x_subdivisions=32,y_subdivisions=32,size=8)
obj=bpy.context.object;obj.data.materials.append(mat);bpy.context.view_layer.update()
report=nif_export.export(bpy.context,obj,ROOT/'sectioned_collision.nif','000UPT/001.bgsm',maps,settings)
assert report['collision']['sections']>1
reports.append(report)
(ROOT/'collision_helper_report.json').write_text(json.dumps({'ok':True,'hole_ray_clear':True,'slab_ray_hit':True,'exports':reports},indent=2))
print('PASS001 concave opening; mirrored transform; multiple compressed sections',flush=True)
