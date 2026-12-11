from pathlib import Path
import base64,io,json,hashlib,html
from PIL import Image,ImageDraw,ImageFont
import build_pack as pack

root=Path(__file__).resolve().parent
catalog=json.loads((root/'catalog.json').read_text())
generation=json.loads((root/'generation.json').read_text())
review=root/'review';review.mkdir(exist_ok=True)
count=len(catalog['materials'])
sheet=Image.new('RGB',(1280,110+255*((count+4)//5)),'#172027');draw=ImageDraw.Draw(sheet)
font=ImageFont.truetype('C:/Windows/Fonts/segoeui.ttf',17)
title=ImageFont.truetype('C:/Windows/Fonts/segoeui.ttf',28)
draw.text((20,14),f'GAZ-51 | {count} PAINTING MATERIALS',font=title,fill='white')
draw.text((20,55),'Base-color swatches | 2K DDS delivery | Separate wear and surface finishes',font=font,fill='#b7c8d2')
cards=[];proof=[]
for index,m in enumerate(catalog['materials']):
    slug=m['slug'];path=pack.DEST/'Textures'/'000UPT'/'GAZ51'/slug
    meta=json.loads((path/'material.json').read_text())
    matfile=pack.DEST/'Materials'/'000UPT'/'GAZ51'/(slug+'.bgsm')
    material=matfile.read_bytes();assert material[:4]==b'BGSM'
    for rec in meta['runtime_files']:
        file=path/rec['file'];actual=pack.validate_dds(file,rec['dxgi_format'])
        assert actual['sha256']==rec['sha256']
        rel='000UPT/GAZ51/'+slug+'/'+rec['file']
        assert rel.lower().encode() in material.lower(),rel
    proof.append(dict(material=slug,map_count=len(meta['runtime_files']),bgsm_paths_valid=True))
    thumb=Image.open(generation[m['id']]['path']).convert('RGB').resize((236,220),Image.Resampling.LANCZOS)
    x=20+(index%5)*252;y=100+(index//5)*255
    sheet.paste(thumb,(x,y));draw.text((x,y+222),slug.removeprefix('GAZ51_').replace('Military_','').replace('_',' '),font=font,fill='white')
    buffer=io.BytesIO();thumb.save(buffer,format='JPEG',quality=90)
    img=base64.b64encode(buffer.getvalue()).decode()
    cards.append(f'<article><img alt="{html.escape(slug)}" src="data:image/jpeg;base64,{img}"><h2>{html.escape(slug)}</h2><p>{html.escape(m["use"])}</p><p>Suggested tile width: {m["physical_tile_size_m"]} m</p></article>')
sheet.save(review/'GAZ51_ContactSheet.jpg',quality=94)
page='<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>GAZ-51 painting materials</title><style>body{background:#172027;color:#edf1f3;font:16px system-ui;margin:30px}main{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:20px}article{background:#26343d;padding:12px;border-radius:8px}img{width:100%;aspect-ratio:1;object-fit:cover}h2{font-size:17px}p{line-height:1.5}</style><h1>GAZ-51 painting materials</h1><p>19 reference-inspired finishes. 2048x2048 DDS maps with 12 mip levels. Artwork generated at 1254x1254 and upscaled. See PAINTING_GUIDE.txt for glass, glow and export setup.</p><main>'+''.join(cards)+'</main></html>'
page=page.replace('19 reference-inspired finishes.',f'{count} reference-inspired finishes, including 10 military variations.')
page=page.replace('h2{font-size:17px}','h2{font-size:17px;overflow-wrap:anywhere}')
(pack.DEST/'Preview.html').write_text(page,encoding='utf-8')
(review/'files_validation.json').write_text(json.dumps(proof,indent=2))
print(json.dumps(dict(materials=len(proof),dds=sum(p['map_count'] for p in proof),bgsm=len(proof),preview=str(review/'GAZ51_ContactSheet.jpg'))))
