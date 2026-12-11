from pathlib import Path
import sys,bpy,json,struct
root=Path(__file__).parent
sys.path.insert(0,str(Path(bpy.utils.user_resource('SCRIPTS'))/'addons'))
import texture_workshop
texture_workshop.register()
from texture_workshop import fo4_export
bpy.ops.wm.open_mainfile(filepath=str(root/'verified-user-case.blend'))
obj=bpy.data.objects['001'];bpy.context.view_layer.objects.active=obj
settings=bpy.context.scene.tw_fo4
settings.output_folder=str(root/'export');settings.asset_name='UVRepair';settings.resolution='1024';settings.new_uv=True
fo4_export.GAME_DATA=root/'test-Data';fo4_export.GAME_DATA.mkdir(exist_ok=True)
bundle=fo4_export.export_stack(bpy.context,settings)
manifest=json.loads((bundle/'manifest.json').read_text())
files=[Path(p) for p in manifest['installed_files']]
assert any('/Textures/000UPT/' in p.as_posix() for p in files)
assert any('/Meshes/000UPT/' in p.as_posix() for p in files)
normal=next(p for p in files if p.name.lower().endswith('_n.dds')).read_bytes()
assert normal[:4]==b'DDS ' and (normal[84:88] in {b'ATI2',b'BC5U'} or (normal[84:88]==b'DX10' and struct.unpack_from('<I',normal,128)[0]==83))
assert struct.unpack_from('<I',normal,28)[0]==11
(root/'export-verification.json').write_text(json.dumps({'exported':True,'bc5_normal_mipmaps':11,'paths_under_000UPT':True,'bundle':str(bundle)},indent=2))
print('FALLOUT EXPORT VERIFIED')
