"""Decode and audit delivered artifacts; produce a self-contained visual catalog."""
from pathlib import Path
import argparse, base64, hashlib, html, io, json, shutil, struct, textwrap, zipfile
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from build_pack import ROOT,DEST,NAMESPACE,SIZE,CATALOG,module,validate_dds

def read_material(m):
    slug=m['slug']; folder=DEST/'Textures'/'000UPT'/NAMESPACE/slug
    meta=json.loads((folder/'material.json').read_text(encoding='utf-8'))
    assert meta['delivered_size']==[SIZE,SIZE]
    files=[]
    for entry in meta['runtime_files']:
        path=folder/entry['file']; proof=validate_dds(path,entry['dxgi_format'])
        assert proof['sha256']==entry['sha256']
        with Image.open(path) as im:im.load(); assert im.size==(SIZE,SIZE)
        files.append(proof)
    expected=4 if m['emittance_multiplier'] else 3
    assert len(files)==expected,(slug,len(files))
    with zipfile.ZipFile(folder/'AuthoringMaps.zip') as z:
        assert z.testzip() is None
        for name in z.namelist():
            if name.endswith(('.png','.tiff')) and name!='native_generated_albedo.png':
                with Image.open(z.open(name)) as im:assert im.size==(SIZE,SIZE),(slug,name)
        with Image.open(z.open(slug+'_height.tiff')) as im:assert im.mode in ('I;16','I')
    base=np.asarray(Image.open(folder/f'{slug}_d.dds'))/255
    alpha=base[:,:,3]
    if m['opacity_mode']=='BLEND':assert .05<float(alpha.min())<.95 and float(alpha.mean())<.98
    else:
        # Shared BC7 endpoint precision can move alpha by a few byte values.
        # The lossless source must be opaque; runtime BGSM blending is disabled.
        assert float(alpha.min())>=251/255 and float(alpha.mean())>.99,slug
        with zipfile.ZipFile(folder/'AuthoringMaps.zip') as z:
            with Image.open(z.open(slug+'_d.png')) as im:assert im.getchannel('A').getextrema()==(255,255)
    normal=np.asarray(Image.open(folder/f'{slug}_n.dds'))[:,:,:2]/127.5-1
    assert float(np.percentile((normal**2).sum(2),99.9))<1.01,slug
    bgsm=(DEST/'Materials'/'000UPT'/NAMESPACE/f'{slug}.bgsm').read_bytes()
    assert struct.unpack_from('<4sI',bgsm)==(b'BGSM',2)
    blend,src,dst=struct.unpack_from('<BII',bgsm,32)
    assert (blend,src,dst)==((1,6,7) if m['opacity_mode']=='BLEND' else (0,0,0))
    assert bool(bgsm[48])==m['two_sided']
    cursor=63; paths=[]
    for _ in range(9):
        length=struct.unpack_from('<I',bgsm,cursor)[0]; cursor+=4
        value=bgsm[cursor:cursor+length].rstrip(b'\0').decode('ascii'); cursor+=length; paths.append(value)
        if value:assert (DEST/'Textures'/value).is_file(),value
    for slot,suffix in ((0,'d'),(1,'n'),(2,'s')):
        assert paths[slot]==f'000UPT/{NAMESPACE}/{slug}/{slug}_{suffix}.dds'
    assert bool(paths[5])==bool(m['emittance_multiplier'])
    glow_coverage=None
    if paths[5]:
        glow=np.asarray(Image.open(DEST/'Textures'/paths[5]))[:,:,:3]
        glow_coverage=float((glow.max(2)>12).mean()); assert glow_coverage>.005,slug
    return dict(id=m['id'],proposal_id=m['proposal_id'],name=m['material_name'],files=files,
        source_native_size=meta['source_native_size'],basecolor_resampled=meta['basecolor_resampled'],
        alpha_range=[float(alpha.min()),float(alpha.max())],glow_coverage=glow_coverage,
        numerical_map_method=meta['numerical_map_method'])

def previews(materials):
    (ROOT/'review').mkdir(exist_ok=True)
    font=ImageFont.truetype(r'C:\Windows\Fonts\arial.ttf',17)
    sheets=[]; cards=[]
    for offset in range(0,len(materials),30):
        chunk=materials[offset:offset+30]; sheet=Image.new('RGB',(6*260,((len(chunk)+5)//6)*300),'#222620')
        draw=ImageDraw.Draw(sheet)
        for j,m in enumerate(chunk):
            slug=m['slug']; relative=f'Textures/000UPT/{NAMESPACE}/{slug}'
            im=Image.open(DEST/relative/f'{slug}_d.dds').convert('RGBA'); im.thumbnail((248,248))
            check=Image.new('RGBA',im.size,'#555951'); cd=ImageDraw.Draw(check)
            for yy in range(0,im.height,16):
                for xx in range(0,im.width,16):
                    if (xx//16+yy//16)%2:cd.rectangle((xx,yy,xx+15,yy+15),fill='#32362f')
            check.alpha_composite(im)
            x=(j%6)*260+6; y=(j//6)*300+6; sheet.paste(check.convert('RGB'),(x,y))
            label=f"{m['id']} {m['material_name']}"
            draw.multiline_text((x,y+251),'\n'.join(textwrap.wrap(label,27)),font=font,fill='#eee9dc',spacing=2)
            stream=io.BytesIO(); check.convert('RGB').save(stream,format='JPEG',quality=87)
            encoded=base64.b64encode(stream.getvalue()).decode('ascii')
            extra=' · opacity' if m['opacity_mode']=='BLEND' else ''
            if m['emittance_multiplier']:extra+=f" · glow ×{m['emittance_multiplier']}"
            cards.append(f'<article data-search="{html.escape(label.lower())} {m["proposal_id"]}"><img loading="lazy" src="data:image/jpeg;base64,{encoded}" alt="{html.escape(label)}"><h2>{html.escape(label)}</h2><p>Proposal {m["proposal_id"]} · 2K · color, normal, spec/smooth{extra}</p><a href="{relative}/AuthoringMaps.zip">Editable maps</a> · <a href="{relative}/material.json">Material details</a></article>')
        out=ROOT/'review'/f'contact_sheet_{offset//30+1}.jpg'; sheet.save(out,quality=93); sheets.append(str(out))
    document='''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>UPT Retro Wasteland 50–107</title><style>body{margin:32px;background:#20241f;color:#eee9dc;font:16px system-ui}h1{font-size:29px}main{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:18px}article{background:#30362c;padding:12px;border:1px solid #565c49}img{width:100%;aspect-ratio:1;object-fit:cover}h2{font-size:18px}p{color:#c4c9b6;line-height:1.5}a{color:#d9d89a}input{padding:12px;width:min(90%,550px);margin:12px 0 24px;background:#373e30;color:white;border:1px solid #8b9479}</style><h1>UPT Retro Wasteland · Materials 50–107</h1><p>58 original materials. 2048×2048 DDS maps with full mip chains and matching BGSM materials. Source artwork is resampled from the recorded native dimensions. PBR maps are authored estimates, not measured scans. Game appearance and exact seamless tiling remain unverified.</p><p>Glass uses alpha blending. Glow appears on 102–105; brightness can be adjusted in BGSM or Texture Workshop. Height, AO and metallic maps are editable authoring data.</p><input aria-label="Find a material" placeholder="Search by new number, proposal number or name" oninput="document.querySelectorAll('article').forEach(a=>a.hidden=!a.dataset.search.includes(this.value.toLowerCase()))"><main>'''
    (DEST/'Preview.html').write_text(document+'\n'.join(cards)+'</main></html>',encoding='utf-8')
    return sheets

def finish(materials,report):
    assert len(materials)==58
    items,warnings=module('library').discover(DEST)
    assert not warnings,warnings
    assert {i['name'] for i in items}=={m['slug'] for m in materials},len(items)
    assert len({r['files'][0]['sha256'] for r in report})==58
    proof=json.loads((ROOT/'review'/'blender_validation.json').read_text(encoding='utf-8'))
    assert {p['material'] for p in proof}=={m['slug'] for m in materials}
    prompts={m['id']:json.loads((ROOT/'generation'/f"{m['id']}.json").read_text(encoding='utf-8-sig')) for m in materials}
    catalog=dict(CATALOG,materials=[dict(m,prompt=prompts[m['id']]['prompt']) for m in materials])
    (DEST/'catalog.json').write_text(json.dumps(catalog,indent=2),encoding='utf-8')
    (DEST/'generation_prompts.json').write_text(json.dumps(prompts,indent=2),encoding='utf-8')
    manifest=dict(pack=CATALOG['pack'],material_count=58,dds_count=sum(len(m['files']) for m in report),
        base_resolution=[SIZE,SIZE],generator='built-in image_gen',
        resolution_note='Generated native artwork is resampled to 2048x2048 under the approved no-API-key fallback. Numerical maps are authored on a 2048 grid; resampling adds no native photographic detail.',
        validation='All DDS decoded; dimensions/formats/mips/checksums checked; all archives CRC checked; BGSM paths and alpha modes parsed; installed library scanner finds exactly 58 materials without warnings; all sets loaded through installed Blender add-on. Not tested in Fallout 4.',
        blender_validation=proof,materials=report)
    (DEST/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    shutil.copy2(ROOT/'review'/'blender_validation.json',DEST/'blender_validation.json')
    readme='''UPT RETRO WASTELAND - 58 MATERIALS / NUMBERS 50-107

Destination: E:\\000EXTRACT\\UPT_RetroWasteland58_50-107
Refresh the Texture Workshop library scan at E:\\000EXTRACT to discover these sets.
Restart Blender once before rescanning if it was open during creation: the library
parser was corrected to preserve three-digit material IDs such as 100-107.
Preview.html is a searchable visual catalog. catalog.json preserves the original
proposal number alongside each new material number. Proposal 152 was listed twice
and is included once; the other requested ordering is preserved.

RUNTIME MAPS (2048 x 2048, full 12-level mip chain)
_d.dds: BC7 sRGB base color; linear opacity alpha where appropriate.
_n.dds: BC5 linear tangent normal, DirectX RG, reconstructed positive Z.
_s.dds: BC5 linear R=specular strength, G=smoothness (1 minus roughness).
_g.dds: BC7 sRGB glow on 102, 103, 104, 105 only.
BGSM v2 files reference these maps relative to Data/Textures.

Each set has AuthoringMaps.zip: lossless 2K color, full RGB normal, spec/smooth,
roughness, specular, 16-bit height TIFF, ambient occlusion, and metallic/opacity/
emission where appropriate. Native generated artwork and its exact prompt are
included. AO, height and metallic are authoring data, not generic BGSM slots.

GLASS AND LIGHT
75, 99 and 100 have alpha blending and matching opacity maps. Lead cames on 100
remain opaque. This is an alpha-transmission approximation, not physical
refraction or colored transmitted light. Milk glass 101 is an opaque diffuser
surface; add glow separately if modeling a powered lamp. 102-105 have selective
emission with default multipliers 1.2, 2.5, 1.5 and 2.0. Glow does not create a
light that illuminates surrounding geometry; place a CK light when needed.

INSTALLATION FOR GAME ASSETS
Merge this pack's Textures and Materials directories into Fallout 4/Data while
preserving their 000UPT/RetroWasteland58 paths. These files are currently stored
only in the requested E: library. Assign the matching BGSM to the mesh.

QUALITY AND LIMITS
Original hyperrealistic retrofuturistic material designs inspired by Fallout 1.
The built-in generator supplied the native dimensions recorded per material;
base colors were resampled to 2K using the previously approved fallback because
no API key was configured. PBR maps are material-aware authored estimates,
not measured scans or high-poly bakes. Some generated crevice shading remains.
Repeated composition was requested; mathematically seamless borders are not
guaranteed. Relief affects normals, not the silhouette, holes or collision.
Large corrugations, rope, fittings, sockets and tile overlaps need geometry for
close-up silhouettes. Fallout 4 runtime appearance has not been tested.
'''
    (DEST/'README.txt').write_text(readme,encoding='utf-8')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--complete',action='store_true');a=p.parse_args()
    available=[m for m in CATALOG['materials'] if (DEST/'Textures'/'000UPT'/NAMESPACE/m['slug']/'material.json').exists()]
    report=[read_material(m) for m in available]
    sheets=previews(available)
    (ROOT/'review'/'validation.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    if a.complete:finish(available,report)
    print(json.dumps(dict(validated=len(report),dds=sum(len(m['files']) for m in report),sheets=sheets)))
