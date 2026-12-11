"""Full bake integration, isolated from the real game and live Blender scene."""
import bpy, hashlib, json, struct, sys
from pathlib import Path

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(Path.home()/'AppData/Roaming/Blender Foundation/Blender/5.2/scripts/addons'))
import texture_workshop
from texture_workshop import fo4_export,nif_export,nif_collision
from io_scene_nifly.pyn.pynifly import NifFile
texture_workshop.register()
bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)
bpy.ops.mesh.primitive_cube_add()
obj=bpy.context.object;obj.name='Collision bake target';obj.scale=(2,1,.25)
mat=bpy.data.materials.new('Glow and cutout');mat.use_nodes=True
p=mat.node_tree.nodes.get('Principled BSDF')
p.inputs['Base Color'].default_value=(.08,.3,.12,1)
p.inputs['Roughness'].default_value=.35;p.inputs['Specular IOR Level'].default_value=.42
p.inputs['Alpha'].default_value=.8;p.inputs['Emission Color'].default_value=(.03,.8,.2,1)
p.inputs['Emission Strength'].default_value=4;obj.data.materials.append(mat)
s=bpy.context.scene.tw_fo4
out=ROOT/'integration-bundles';out.mkdir(exist_ok=True)
s.output_folder=str(out);s.resolution='1024';s.alpha_mode='CLIP';s.alpha_threshold=100
s.two_sided=True;s.emittance=1.75;s.projection_keep_detail=False;s.projection_distance=.05
fo4_export.GAME_DATA=ROOT/'integration-game/Data';fo4_export.GAME_DATA.mkdir(parents=True,exist_ok=True)
bpy.context.view_layer.update()

def source_signature(objects):
    result=[]
    for ob in objects:
        mesh=ob.data
        result.append({'object':ob.as_pointer(),'mesh':mesh.as_pointer(),
                       'matrix':[list(row) for row in ob.matrix_world],
                       'vertices':[list(v.co) for v in mesh.vertices],
                       'faces':[list(p.vertices) for p in mesh.polygons],
                       'uvs':[(u.name,[list(v.uv) for v in u.data]) for u in mesh.uv_layers],
                       'materials':[m.as_pointer() for m in mesh.materials]})
    return result

def inspect(bundle):
    report=json.loads((bundle/'manifest.json').read_text())
    assert report['nif']['collision']
    assert report['nif']['triangles']==12
    path=fo4_export.GAME_DATA/Path(report['mesh']).relative_to('Data')
    nif=NifFile(str(path));collision=nif.rootNode.collision_object
    assert collision and collision.blockname=='bhkNPCollisionObject'
    assert collision.body_id==0 and collision.physics_system
    decoded=collision.physics_system.geometry
    assert len(decoded)==1 and decoded[0].shape_type=='compressed_mesh'
    # Stored triangles are degenerate quads: distinct-index triangle count is exact.
    collision_triangles=sum(len(set(f))==3 for shape in decoded for f in shape.faces)
    assert collision_triangles==12,collision_triangles
    assert len(report['installed_files'])==6
    assert all(Path(f).suffix.lower() in {'.nif','.dds','.bgsm'} for f in report['installed_files'])
    assert abs(report['emittance_multiplier']-5.6)<.01
    maps={}
    for role,relative in report['textures'].items():
        raw=(fo4_export.GAME_DATA/'Textures'/relative).read_bytes()
        info={'width':struct.unpack_from('<I',raw,16)[0],'mips':struct.unpack_from('<I',raw,28)[0],
              'fourcc':raw[84:88].decode('ascii'),
              'dxgi':struct.unpack_from('<I',raw,128)[0] if raw[84:88]==b'DX10' else None}
        assert info['width']==1024 and info['mips']==11
        assert (info['fourcc'] in {'BC5U','ATI2'} or info['dxgi']==83) if role in {'normal','smoothspec'} else info['dxgi']==99
        maps[role]=info
    return {'bundle':str(bundle),'collision_triangles':collision_triangles,
            'nif':report['nif'],'maps':maps,'geometry_projection':report.get('geometry_projection')}

results={}
s.asset_name='CollisionStack'
before=source_signature([obj])
bundle=fo4_export.export_stack(bpy.context,s,progress=lambda label,*args:print(label,flush=True))
results['full_stack']=inspect(bundle)
assert source_signature([obj])==before

high=obj.copy();high.data=obj.data.copy();high.name='Detailed source'
bpy.context.collection.objects.link(high)
sub=high.modifiers.new('More source triangles','SUBSURF');sub.subdivision_type='SIMPLE';sub.levels=2
bpy.context.view_layer.update()
s.asset_name='CollisionHighLow'
before=source_signature([obj,high])
bundle=fo4_export.export_stack(bpy.context,s,geometry_sources=[high],
                             progress=lambda label,*args:print(label,flush=True))
results['high_to_low']=inspect(bundle)
assert source_signature([obj,high])==before
assert results['high_to_low']['geometry_projection']['source_triangles']>12
assert results['high_to_low']['geometry_projection']['target_triangles']==12
results['source_mesh_uvs_materials_transforms_preserved']=True

# A collision-stage error must leave no completed bundle and no game changes.
def hashes(root):
    return {str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*') if p.is_file()}
game_before=hashes(fo4_export.GAME_DATA)
bundles_before={p.name for p in out.iterdir()}
original_add=nif_collision.add
def fail_collision(*args,**kwargs):raise RuntimeError('Injected collision packing failure')
nif_collision.add=fail_collision
s.asset_name='CollisionFailure'
try:
    fo4_export.export_stack(bpy.context,s)
except RuntimeError as error:
    assert str(error)=='Injected collision packing failure'
else:raise AssertionError('Injected collision failure was swallowed')
finally:nif_collision.add=original_add
assert hashes(fo4_export.GAME_DATA)==game_before
assert {p.name for p in out.iterdir()}==bundles_before
results['collision_failure_preserves_game_and_publishes_no_bundle']=True
results['ok']=True
(ROOT/'integration_report.json').write_text(json.dumps(results,indent=2))
print(json.dumps(results,indent=2),flush=True)
