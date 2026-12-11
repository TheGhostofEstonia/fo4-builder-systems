"""Generate static collision for the current001 export and retain the prior NIF."""
import bpy,json,sys,shutil,tempfile
from pathlib import Path
from types import SimpleNamespace

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(Path.home()/'AppData/Roaming/Blender Foundation/Blender/5.2/scripts/addons'))
from texture_workshop import fo4_export,nif_export
from io_scene_nifly.pyn.bgsmaterial import BGSMaterial

previous=Path(r'E:\000BACKUP\001_v002')
game=fo4_export.GAME_DATA
installed=game/'Meshes/000UPT/001/001.nif'
expected=json.loads((ROOT.parent/'nif-export-upgrade/migration_report.json').read_text())['sha256']
assert fo4_export.file_hash(installed)==expected, 'Installed NIF changed; inspect before upgrading'
report=json.loads((previous/'manifest.json').read_text())
bgsm=BGSMaterial(str(game/'Materials/000UPT/001.bgsm'))
s=SimpleNamespace(output_folder=str(previous.parent),asset_name='001',texture_folder='000UPT',
                  alpha_mode='BLEND' if bgsm.alphblend0 else 'CLIP' if bgsm.alphatest else 'OPAQUE',
                  alpha_threshold=bgsm.alphatestref,two_sided=bgsm.twoSided,
                  emittance=bgsm.emittanceMult,specular_multiplier=bgsm.specularMult,
                  smoothness_multiplier=bgsm.smoothness,skin=bgsm.skinTint)
root,final,name=fo4_export.destination(s)
assert final.name=='001_v003', 'Unexpected next bundle version; inspect before upgrading'
assert final.resolve().parent==root.resolve()
map_hashes={}
for relative in [Path('Materials/000UPT/001.bgsm'),
                 *(Path('Textures')/v for v in report['textures'].values())]:
    assert fo4_export.file_hash(game/relative)==fo4_export.file_hash(previous/'Data'/relative)
    map_hashes[str(relative)]=fo4_export.file_hash(game/relative)
bpy.ops.wm.open_mainfile(filepath=str(previous/'baked_mesh.blend'),load_ui=False)
bpy.context.window.scene=bpy.data.scenes[0]
obj=bpy.context.scene.objects[report['mesh_object']]
bpy.context.view_layer.objects.active=obj;obj.select_set(True)
bpy.context.view_layer.update()
with tempfile.TemporaryDirectory(prefix='.tw-collision-',dir=root) as temporary:
    stage=Path(temporary)/'bundle'
    assert stage.resolve().is_relative_to(root.resolve())
    shutil.copytree(previous,stage,ignore=shutil.ignore_patterns('PreviousGameFiles'))
    nifpath=stage/'Data/Meshes/000UPT/001/001.nif'
    result=nif_export.export(bpy.context,obj,nifpath,'000UPT/001.bgsm',report['textures'],s)
    assert result['collision'], 'Collision was not generated'
    report['nif']=result;report['converted_from']=str(previous)
    report['notes']=[n for n in report['notes'] if 'no collision' not in n]
    report['notes'].append('Static triangle collision follows the evaluated baked mesh, including its opening. Texture maps and BGSM retained unchanged.')
    report.pop('installed_files',None);report.pop('archived_authoring_files',None)
    (stage/'manifest.json').write_text(json.dumps(report,indent=2))
    stage.rename(final)
# Installation remains transactional and backs up the old visual-only NIF.
fo4_export.finish_export(final,s,'Added static collision')
for relative,sha in map_hashes.items():assert fo4_export.file_hash(game/relative)==sha
assert fo4_export.file_hash(final/'PreviousGameFiles/Meshes/000UPT/001/001.nif')==expected
receipt={'ok':True,'nif':str(installed),'sha256':fo4_export.file_hash(installed),
         'previous_nif_sha256':expected,'bundle':str(final),
         'maps_and_bgsm_unchanged':map_hashes,'verification':result}
(ROOT/'migration_report.json').write_text(json.dumps(receipt,indent=2))
print(json.dumps(receipt,indent=2),flush=True)
