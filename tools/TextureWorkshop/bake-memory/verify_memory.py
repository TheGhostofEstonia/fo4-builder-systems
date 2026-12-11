"""Verify the failed snapshot, DDS results, and normal UI-to-worker job path."""
from pathlib import Path
import bpy, hashlib, json, struct, sys, time
import numpy as np

ROOT=Path(__file__).parent
sys.path.insert(0,str(Path(bpy.utils.user_resource('SCRIPTS'))/'addons'))
import texture_workshop
texture_workshop.register()
from texture_workshop import bake_jobs,fo4_export

def digest(path):
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()

bpy.ops.wm.open_mainfile(filepath=str(ROOT/'retry/source.blend'),load_ui=False)
images=[im for im in bpy.data.images if len(im.packed_files)==1 and im.source=='FILE']
preserved=[]
for index,im in enumerate(images):
    packed_hash=hashlib.sha256(im.packed_file.data).hexdigest()
    unpacked=next((ROOT/'retry/textures').glob(f'{index:04d}.*'))
    assert digest(unpacked)==packed_hash,im.name
    preserved.append({'name':im.name,'sha256':packed_hash})
print('All packed textures preserved byte-for-byte',len(preserved),flush=True)
bundle=Path(json.loads((ROOT/'retry/result.json').read_text())['bundle'])
dds=[]
for path in bundle.rglob('*'):
    if path.suffix.lower()!='.dds':continue
    with path.open('rb') as stream:header=stream.read(148)
    assert header[:4]==b'DDS ',path
    height,width=struct.unpack_from('<II',header,12)
    mips=struct.unpack_from('<I',header,28)[0]
    assert (width,height,mips)==(2048,2048,12),(path,width,height,mips)
    fourcc=header[84:88]
    if path.stem.endswith('_d'):
        assert fourcc==b'DX10' and struct.unpack_from('<I',header,128)[0]==99
        format='BC7_UNORM_SRGB'
    else:
        assert fourcc in (b'ATI2',b'BC5U') or (fourcc==b'DX10' and struct.unpack_from('<I',header,128)[0]==83)
        format='BC5_UNORM'
    dds.append({'file':str(path),'width':width,'height':height,'mips':mips,'format':format})
assert len(dds)==3
(ROOT/'source-verification.json').write_text(json.dumps({'images':preserved,'dds':dds},indent=2))

# A small complete job catches snapshot/preflight changes without another 8K bake.
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_cube_add()
obj=bpy.context.active_object
mat=bpy.data.materials.new('Memory regression');mat.use_nodes=True;obj.data.materials.append(mat)
im=bpy.data.images.new('Unsaved painted image',width=32,height=32,alpha=True)
pixels=np.full((32,32,4),(.2,.5,.7,1),dtype=np.float32)
im.pixels.foreach_set(pixels.ravel());im.update();im.pack();im['tw_material_mask']=True
tex=mat.node_tree.nodes.new('ShaderNodeTexImage');tex.image=im
shader=mat.node_tree.nodes.get('Principled BSDF')
mat.node_tree.links.new(tex.outputs['Color'],shader.inputs['Base Color'])
settings=bpy.context.scene.tw_fo4
settings.output_folder=str(ROOT);settings.asset_name='JobPathCheck';settings.resolution='1024';settings.new_uv=True
fo4_export.GAME_DATA=ROOT/'smoke-Data';fo4_export.GAME_DATA.mkdir(exist_ok=True)
job=bake_jobs.BakeJob(bpy.context)
assert job.path.drive=='D:'
im.pixels[:4]=(.8,.1,.2,1);im.update()
before=list(im.pixels[:4]);start=time.monotonic()
while job.poll()=='RUNNING':
    assert time.monotonic()-start<120,'Small job timeout'
    time.sleep(.1)
assert job.state=='FINISHED',job.error
assert list(im.pixels[:4])==before
assert im.packed_file and im.filepath==''
installed=json.loads((job.result/'manifest.json').read_text())['installed_files']
assert installed and all(Path(p).is_file() and Path(p).is_relative_to(fo4_export.GAME_DATA) for p in installed)
report={'version':'2.10.2','failed_snapshot_completed':True,'source_images_byte_exact':preserved,
        'dds':dds,'job_path':str(job.path),'live_edits_preserved':True,'isolated_install_passed':True,
        'bundle':str(bundle)}
(ROOT/'verification.json').write_text(json.dumps(report,indent=2))
print('VERIFICATION PASSED',flush=True)
