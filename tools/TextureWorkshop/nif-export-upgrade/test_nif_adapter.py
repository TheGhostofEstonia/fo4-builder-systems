import bpy, sys, json
from pathlib import Path
from types import SimpleNamespace
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,r'C:\Users\taavi\AppData\Roaming\Blender Foundation\Blender\5.2\scripts\addons')
from texture_workshop import nif_export
reports=[]
bpy.ops.mesh.primitive_cube_add()
obj=bpy.context.object
mat=bpy.data.materials.new('Bake test');mat.use_nodes=True
obj.data.materials.append(mat)
settings=SimpleNamespace(alpha_mode='OPAQUE',alpha_threshold=128,two_sided=False,skin=False,emittance=1)
maps={k:'000UPT/test/test_'+v+'.dds' for k,v in {'diffuse':'d','normal':'n','smoothspec':'s'}.items()}
for mode in ('OPAQUE','CLIP','BLEND'):
    settings.alpha_mode=mode
    obj.scale=(-3,2,.1);obj.rotation_euler=(.1,.2,.3);obj.location=(4,5,6)
    bpy.context.view_layer.update()
    if mode=='BLEND':
        maps['glow']='000UPT/test/test_g.dds';settings.two_sided=True
        mat.node_tree.nodes.get('Principled BSDF').inputs['Emission Strength'].default_value=7.5
    reports.append(nif_export.export(bpy.context,obj,ROOT/(mode+'.nif'),'000UPT/test.bgsm',maps,settings))
    nif=nif_export._library().NifFile(str(ROOT/(mode+'.nif')))
    sh=nif.shapes[0];sh.shader._checked_for_materials=True
    assert sh.properties.vertexDesc & 16, 'Missing tangent data'
    if mode=='BLEND':
        assert sh.shader.properties.Emissive_Mult==7.5
        assert sh.shader.properties.Shader_Flags_2 & 64
        assert sh.shader.properties.Shader_Flags_2 & 16
# Prove that a mesh past the 16-bit vertex limit is split without losing triangles.
count=21846
verts=[(float(i),float(j),0.) for i in range(count) for j in (0,1,2)]
verts=[(x+(y==1)*.5,float(y==2),z) for x,y,z in verts]
mesh=bpy.data.meshes.new('Large split test');mesh.from_pydata(verts,[],[tuple(range(i*3,i*3+3)) for i in range(count)])
obj=bpy.data.objects.new('Large split test',mesh);bpy.context.scene.collection.objects.link(obj)
mesh.materials.append(mat);uv=mesh.uv_layers.new()
for i,loop in enumerate(uv.data):loop.uv=((0,0),(1,0),(0,1))[i%3]
report=nif_export.export(bpy.context,obj,ROOT/'split.nif','000UPT/test.bgsm',maps,settings)
assert report['shapes']==2 and report['triangles']==count and report['vertices']==count*3
reports.append(report)
source=Path(r'D:\SteamLibrary\steamapps\common\Fallout 4\Data\Meshes\000UPT\001\baked_mesh.blend')
bpy.ops.wm.open_mainfile(filepath=str(source))
obj=next(o for o in bpy.data.objects if o.type=='MESH')
settings.alpha_mode='OPAQUE';settings.two_sided=False
maps={k:'000UPT/001/001_'+v+'.dds' for k,v in {'diffuse':'d','normal':'n','smoothspec':'s'}.items()}
reports.append(nif_export.export(bpy.context,obj,ROOT/'existing001.nif','000UPT/001.bgsm',maps,settings))
(ROOT/'adapter_test_report.json').write_text(json.dumps(reports,indent=2))
print('NIF_ADAPTER_TEST_OK',len(reports))
