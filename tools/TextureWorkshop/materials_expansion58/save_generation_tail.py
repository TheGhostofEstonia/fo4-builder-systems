from pathlib import Path
import argparse, json, shutil, hashlib
from PIL import Image

p=argparse.ArgumentParser()
p.add_argument('id');p.add_argument('source');p.add_argument('--review',default='Visually inspected for material identity, texture composition and major generation errors.')
a=p.parse_args()
root=Path(__file__).parent
e=next(x for x in json.loads((root/'catalog.json').read_text(encoding='utf-8'))['materials'] if x['id']==a.id)
src=Path(a.source); dest=root/'artwork'/f'{a.id}.png'
dest.parent.mkdir(exist_ok=True); (root/'generation').mkdir(exist_ok=True)
if dest.exists():
    assert hashlib.sha256(dest.read_bytes()).digest()==hashlib.sha256(src.read_bytes()).digest(), 'Do not overwrite a different existing artwork'
else: shutil.copy2(src,dest)
with Image.open(dest) as im:
    size=list(im.size); mode=im.mode
    alpha=im.getchannel('A').getextrema() if 'A' in im.getbands() else None
prompt=json.loads((root/'generation'/f'{a.id}.json').read_text(encoding='utf-8'))['prompt']
data={'id':a.id,'slug':e['slug'],'prompt':prompt,'source_path':str(src),'saved_path':str(dest),'native_dimensions':size,'engine':'built-in image_gen.imagegen','native_artwork_unchanged':True,'mode':mode,'alpha_range':alpha,'transparent_background_requested':False,'review':a.review,'delivery_resolution':[2048,2048],'resampling_required':size!=[2048,2048],'sha256':hashlib.sha256(dest.read_bytes()).hexdigest()}
(root/'generation'/f'{a.id}.json').write_text(json.dumps(data,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
print(json.dumps({k:data[k] for k in ('id','native_dimensions','mode','alpha_range','saved_path')}))
