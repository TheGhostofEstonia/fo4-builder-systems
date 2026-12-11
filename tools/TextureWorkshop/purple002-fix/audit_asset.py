"""Read-only asset/material/texture inspection for purple002."""
import bpy,json,sys,struct,hashlib
import numpy as np
from pathlib import Path
root=Path(r'D:\SteamLibrary\steamapps\common\Fallout 4')
out=Path(__file__).resolve().parent
sys.path.insert(0,str(Path.home()/'AppData/Roaming/Blender Foundation/Blender/5.2/scripts/addons'))
from texture_workshop import core,nif_export
from io_scene_nifly.pyn.bgsmaterial import BGSMaterial
lib=nif_export._library()
def info(path):return {'path':str(path),'size':path.stat().st_size,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
report={}
for name in ('001','002'):
    path=root/f'Data/Meshes/000UPT/{name}/{name}.nif'
    nif=lib.NifFile(str(path));shapes=[]
    for shape in nif.shapes:
        sh=shape.shader;sh._checked_for_materials=True;sh._materials=None
        raw={str(i):sh._readtexture(nif._handle,shape._handle,i) for i in range(1,10)}
        shapes.append({'shape':shape.name,'type':shape.blockname,'shader':sh.blockname,'bgsm':sh.name,
                       'bgsm_exists':(root/'Data'/sh.name).is_file(),'textures':raw,
                       'texture_exists':{k:(root/'Data'/v).is_file() for k,v in raw.items() if v},
                       'shader_type':sh.properties.Shader_Type,'flags1':sh.properties.Shader_Flags_1,
                       'flags2':sh.properties.Shader_Flags_2,'vertices':len(shape.verts),'triangles':len(shape.tris)})
    mat=BGSMaterial(str(root/f'Data/Materials/000UPT/{name}.bgsm'))
    textures=[]
    for role,relative in mat.textures.items():
        if not relative:continue
        p=root/'Data/Textures'/relative
        raw=p.read_bytes();im=core.read_image(p,data=role not in ('Diffuse','Glow'))
        a=core.pixels(im);rgb=a[:,:,:3];valid=a[:,:,3]>.1
        row={**info(p),'role':role,'width':list(im.size),'mips':struct.unpack_from('<I',raw,28)[0],
             'fourcc':raw[84:88].decode('ascii'),'dxgi':struct.unpack_from('<I',raw,128)[0] if raw[84:88]==b'DX10' else None,
             'rgb_min':rgb.min(axis=(0,1)).tolist(),'rgb_max':rgb.max(axis=(0,1)).tolist(),
             'rgb_mean':rgb.mean(axis=(0,1)).tolist(),'alpha_range':[float(a[:,:,3].min()),float(a[:,:,3].max())],
             'magenta_fraction':float(np.mean((rgb[:,:,0]>.8)&(rgb[:,:,1]<.1)&(rgb[:,:,2]>.8)))}
        textures.append(row)
    co=nif.rootNode.collision_object
    report[name]={'nif':info(path),'game':nif.game,'root':nif.rootNode.blockname,'shapes':shapes,
                  'bgsm_textures':mat.textures,'dds':textures,
                  'collision':{'type':co.blockname,'body':co.body_id,'payload_bytes':len(co.physics_system.data)} if co else None}
(out/'asset_audit.json').write_text(json.dumps(report,indent=2))
print(json.dumps(report,indent=2),flush=True)
