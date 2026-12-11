from pathlib import Path
from PIL import Image
import json,shutil,importlib.util
ROOT=Path(__file__).resolve().parents[1]
ADDON=Path(r'C:\Users\taavi\AppData\Roaming\Blender Foundation\Blender\5.2\scripts\addons\texture_workshop')
spec=importlib.util.spec_from_file_location('bgsm',ADDON/'fo4_material.py');bgsm=importlib.util.module_from_spec(spec);spec.loader.exec_module(bgsm)
LIB=Path('E:/000EXTRACT/UPT_GAZ51/Textures/000UPT/GAZ51')
choices={'Green':24,'FadedGreen':22,'Red':29,'Cream':4,'Roof':7,'Steel':6,'Rust':7,'Black':8,'Wood':9,'Rubber':13,'Glass':14,'Lamp':15,'Dust':18}
out={}
for name,i in choices.items():
    folder=next(LIB.glob(f'GAZ51_{i:02d}_*'));tex=ROOT/'Fallout4/Data/Textures/000UPT/ER2';tex.mkdir(parents=True,exist_ok=True)
    pngdir=ROOT/'Textures';pngdir.mkdir(exist_ok=True)
    paths={};preview={}
    for role,suffix in [('diffuse','d'),('normal','n'),('smoothspec','s')]:
        src=next(folder.glob('*_'+suffix+'.dds'));filename='ER2_'+name+'_'+suffix
        shutil.copy2(src,tex/(filename+'.dds'));paths[role]='000UPT/ER2/'+filename+'.dds'
        im=Image.open(src);im.save(pngdir/(filename+'.png'));preview[role]=str(pngdir/(filename+'.png'))
    md=ROOT/'Fallout4/Data/Materials/000UPT/ER2';md.mkdir(parents=True,exist_ok=True)
    mode='BLEND' if name=='Glass' else 'OPAQUE'
    (md/('ER2_'+name+'.bgsm')).write_bytes(bgsm.encode(paths,alpha_mode=mode,two_sided=name=='Glass',emittance=0))
    out[name]=dict(textures=paths,preview=preview,shader='materials/000UPT/ER2/ER2_'+name+'.bgsm',alpha_mode=mode,source=str(folder))
(ROOT/'materials.json').write_text(json.dumps(out,indent=2))
print('Prepared',len(out),'material sets')
