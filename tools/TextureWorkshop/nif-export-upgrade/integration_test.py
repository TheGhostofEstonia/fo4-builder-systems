"""Exercise the real bake-to-NIF path without touching the installed game assets."""
import bpy, json, sys, hashlib, struct
from pathlib import Path

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(Path.home()/'AppData/Roaming/Blender Foundation/Blender/5.2/scripts/addons'))
import texture_workshop
from texture_workshop import fo4_export, bake_jobs
texture_workshop.register()
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete(use_global=False)
bpy.ops.mesh.primitive_cube_add()
obj=bpy.context.object
obj.name='Neon validation source'
obj.scale=(2.0,1.0,.25)
mat=bpy.data.materials.new('Emissive cutout test')
mat.use_nodes=True
p=mat.node_tree.nodes.get('Principled BSDF')
p.inputs['Base Color'].default_value=(.08,.3,.12,1)
p.inputs['Roughness'].default_value=.35
p.inputs['Specular IOR Level'].default_value=.42
p.inputs['Alpha'].default_value=.8
p.inputs['Emission Color'].default_value=(.03,.8,.2,1)
p.inputs['Emission Strength'].default_value=4
obj.data.materials.append(mat)
s=bpy.context.scene.tw_fo4
out=ROOT/'integration-bundles';out.mkdir(exist_ok=True)
s.output_folder=str(out);s.asset_name='RegressionNeon';s.resolution='1024'
s.alpha_mode='CLIP';s.alpha_threshold=100;s.two_sided=True;s.emittance=1.75
bpy.context.view_layer.update()
before={'mesh':obj.data.as_pointer(),'uvs':len(obj.data.uv_layers),
        'matrix':[list(row) for row in obj.matrix_world],
        'material':mat.as_pointer(),'nodes':len(mat.node_tree.nodes)}
fo4_export.GAME_DATA=ROOT/'integration-game'/'Data';fo4_export.GAME_DATA.mkdir(parents=True,exist_ok=True)
bundle=fo4_export.export_stack(bpy.context,s,progress=lambda text,*args:print(text,flush=True))
report=json.loads((bundle/'manifest.json').read_text())
assert all(Path(f).suffix.lower() in {'.nif','.dds','.bgsm'} for f in report['installed_files'])
assert len(report['installed_files'])==6
assert (bundle/'baked_mesh.blend').is_file() and (bundle/'RegressionNeon.fbx').is_file()
assert obj.data.as_pointer()==before['mesh'] and mat.as_pointer()==before['material']
assert len(obj.data.uv_layers)==before['uvs'] and len(mat.node_tree.nodes)==before['nodes']
assert [list(row) for row in obj.matrix_world]==before['matrix']
assert report['glow_normalization']>3 and abs(report['emittance_multiplier']-5.6)<.01
maps={}
for role,relative in report['textures'].items():
    path=fo4_export.GAME_DATA/'Textures'/relative
    raw=path.read_bytes()
    maps[role]={'width':struct.unpack_from('<I',raw,16)[0],
                'mips':struct.unpack_from('<I',raw,28)[0],
                'fourcc':raw[84:88].decode('ascii'),
                'dxgi':struct.unpack_from('<I',raw,128)[0] if raw[84:88]==b'DX10' else None}
    assert maps[role]['width']==1024 and maps[role]['mips']==11
    if role in {'normal','smoothspec'}:
        assert maps[role]['fourcc'] in {'BC5U','ATI2'} or maps[role]['dxgi']==83
    else:assert maps[role]['dxgi']==99
result={'ok':True,'bundle':str(bundle),'maps':maps,'nif':report['nif'],
        'source_mesh_material_uvs_transform_preserved':True,
        'glow_normalization':report['glow_normalization'],
        'emittance_multiplier':report['emittance_multiplier']}
(ROOT/'integration_report.json').write_text(json.dumps(result,indent=2))
print(json.dumps(result,indent=2),flush=True)
