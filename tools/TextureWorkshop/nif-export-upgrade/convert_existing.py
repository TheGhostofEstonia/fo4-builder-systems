"""Convert the current installed001 export, preserving its maps and sources."""
import bpy, json, sys, shutil, tempfile
from pathlib import Path
from types import SimpleNamespace

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(Path.home()/'AppData/Roaming/Blender Foundation/Blender/5.2/scripts/addons'))
from texture_workshop import fo4_export,nif_export
from io_scene_nifly.pyn.bgsmaterial import BGSMaterial

game=fo4_export.GAME_DATA
previous=Path(r'E:\000BACKUP\001_v001')
source=game/'Meshes/000UPT/001/baked_mesh.blend'
audit=json.loads((ROOT/'existing_asset_audit.json').read_text())
assert fo4_export.file_hash(source)==audit['source']['sha256'], 'Installed source changed since audit'
assert fo4_export.file_hash(source)==fo4_export.file_hash(previous/'baked_mesh.blend')
assert fo4_export.file_hash(game/'Meshes/000UPT/001/001.fbx')==fo4_export.file_hash(previous/'001.fbx')
report=json.loads((previous/'manifest.json').read_text())
material=BGSMaterial(str(game/'Materials/000UPT/001.bgsm'))
s=SimpleNamespace(output_folder=str(previous.parent),asset_name='001',texture_folder='000UPT',
                  alpha_mode='BLEND' if material.alphblend0 else 'CLIP' if material.alphatest else 'OPAQUE',
                  alpha_threshold=material.alphatestref,two_sided=material.twoSided,
                  emittance=material.emittanceMult,specular_multiplier=material.specularMult,
                  smoothness_multiplier=material.smoothness,skin=material.skinTint)
root,final,name=fo4_export.destination(s)
assert final.name=='001_v002', 'Unexpected next export version; inspect before converting'
map_hashes={}
for relative in [Path('Materials/000UPT/001.bgsm'),
                 *(Path('Textures')/v for v in report['textures'].values())]:
    assert fo4_export.file_hash(game/relative)==fo4_export.file_hash(previous/'Data'/relative)
    map_hashes[str(relative)]=fo4_export.file_hash(game/relative)
bpy.ops.wm.open_mainfile(filepath=str(source),load_ui=False)
scene=bpy.data.scenes[0];bpy.context.window.scene=scene
obj=scene.objects[report['mesh_object']]
bpy.context.view_layer.objects.active=obj
obj.select_set(True)
bpy.context.view_layer.update()
with tempfile.TemporaryDirectory(prefix='.tw-nif-',dir=root) as temporary:
    stage=Path(temporary)/'bundle'
    shutil.copytree(previous,stage)
    nifpath=stage/'Data/Meshes/000UPT/001/001.nif'
    result=nif_export.export(bpy.context,obj,nifpath,'000UPT/001.bgsm',report['textures'],s)
    report['nif']=result;report['mesh']='Data/Meshes/000UPT/001/001.nif'
    report['converted_from']=str(previous)
    report['notes']=[n for n in report['notes'] if not n.startswith('FBX and')]
    report['notes'].append('Converted the current baked mesh without rebaking or modifying maps; static visual NIF, no collision or rigging.')
    report.pop('installed_files',None)
    (stage/'manifest.json').write_text(json.dumps(report,indent=2))
    stage.rename(final)
fo4_export.finish_export(final,s,'Converted NIF')
for relative,sha in map_hashes.items():assert fo4_export.file_hash(game/relative)==sha
assert not source.exists() and not (source.parent/'001.fbx').exists()
assert fo4_export.file_hash(final/'PreviousGameFiles/Meshes/000UPT/001/baked_mesh.blend')==audit['source']['sha256']
receipt={'ok':True,'nif':str(game/'Meshes/000UPT/001/001.nif'),
         'sha256':fo4_export.file_hash(game/'Meshes/000UPT/001/001.nif'),
         'bundle':str(final),'maps_and_bgsm_unchanged':map_hashes,'verification':result,
         'sources_archived':str(final/'PreviousGameFiles/Meshes/000UPT/001')}
(ROOT/'migration_report.json').write_text(json.dumps(receipt,indent=2))
print(json.dumps(receipt,indent=2),flush=True)
