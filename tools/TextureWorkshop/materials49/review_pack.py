"""Read exported DDS files back, validate the library and create a review sheet."""
import argparse
import base64
import hashlib
import html
import io
import json
import math
import shutil
import struct
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from build_pack import ROOT, DEST, SIZE, module, validate_dds


def read_material(material):
    slug = material['slug']
    folder = DEST / 'Textures' / '000UPT' / 'RetroWasteland49' / slug
    meta = json.loads((folder / 'material.json').read_text(encoding='utf-8'))
    assert meta['delivered_size'] == [SIZE,SIZE]
    files = []
    for entry in meta['runtime_files']:
        path = folder / entry['file']
        proof = validate_dds(path, entry['dxgi_format'])
        assert proof['sha256'] == entry['sha256']
        image = Image.open(path)
        assert image.size == (SIZE,SIZE)
        image.load()
        files.append(proof)
    with zipfile.ZipFile(folder / 'AuthoringMaps.zip') as archive:
        assert archive.testzip() is None
        for name in archive.namelist():
            if name.endswith(('.png','.tiff')) and name != 'native_generated_albedo.png':
                image = Image.open(archive.open(name))
                assert image.size == (SIZE,SIZE), name
        height = Image.open(archive.open(slug + '_height.tiff'))
        assert height.mode in ('I;16','I'), (slug,height.mode)
    base = np.asarray(Image.open(folder / f'{slug}_d.dds')).astype(np.float32) / 255
    normal = np.asarray(Image.open(folder / f'{slug}_n.dds')).astype(np.float32)[:, :, :2] / 127.5 - 1
    smoothspec = np.asarray(Image.open(folder / f'{slug}_s.dds')).astype(np.float32) / 255
    assert np.isfinite(normal).all() and np.isfinite(smoothspec).all()
    assert float(np.percentile((normal ** 2).sum(2), 99.9)) < 1.01
    coverage = float((base[:, :, 3] >= .5).mean())
    if material['opacity_mode'] == 'CUTOUT':
        assert .05 < coverage < .99
    else:
        assert coverage == 1
    if material['emittance_multiplier']:
        glow = np.asarray(Image.open(folder / f'{slug}_g.dds'))[:, :, :3]
        lit_fraction = float((glow.max(2) > 12).mean())
        assert .05 < lit_fraction < .6, (slug, 'Glow must cover surviving arrows', lit_fraction)
    bgsm = (DEST / 'Materials' / '000UPT' / 'RetroWasteland49' / f'{slug}.bgsm').read_bytes()
    assert struct.unpack_from('<4sI', bgsm) == (b'BGSM', 2)
    for suffix in ('d','n','s'):
        relative = f'000UPT/RetroWasteland49/{slug}/{slug}_{suffix}.dds'
        assert relative.encode('ascii') in bgsm
        assert (DEST / 'Textures' / relative).is_file()
    return {'id': material['id'], 'name':material['material_name'], 'files':files,
            'source_native_size':meta['source_native_size'], 'basecolor_resampled':meta['basecolor_resampled'],
            'alpha_coverage':coverage, 'numerical_map_method':meta['numerical_map_method']}


def make_sheet(materials, filename, details=False):
    # A contact sheet is a presentation of exact files, not newly generated art.
    font_path = Path(r'C:\Windows\Fonts\segoeui.ttf')
    font = ImageFont.truetype(str(font_path), 14)
    title_font = ImageFont.truetype(str(font_path), 24)
    columns = 4 if details else 7
    width, height = (256, 292) if not details else (340, 400)
    sheet = Image.new('RGB', (columns * width, math.ceil(len(materials)/columns) * height + 72), '#181b1a')
    draw = ImageDraw.Draw(sheet)
    draw.text((15,10), 'RETRO WASTELAND / 49 MATERIALS', font=title_font, fill='#e9e4d8')
    draw.text((15,43), 'Generated artwork | 2048px DDS delivery | artistic map estimates | native artwork sizes recorded in manifest', font=font, fill='#adafa6')
    for index, material in enumerate(materials):
        slug = material['slug']
        base_path = DEST / 'Textures' / '000UPT' / 'RetroWasteland49' / slug / f'{slug}_d.dds'
        if not base_path.exists():
            continue
        x, y = index % columns * width, index // columns * height + 72
        im = Image.open(base_path).convert('RGBA').resize((width - 12,width - 12), Image.Resampling.LANCZOS)
        check = Image.new('RGBA', im.size, '#696b66')
        cd = ImageDraw.Draw(check)
        for cy in range(0,im.height,16):
            for cx in range(0,im.width,16):
                if (cx//16 + cy//16) % 2:
                    cd.rectangle((cx,cy,cx+15,cy+15), fill='#444942')
        check.alpha_composite(im)
        sheet.paste(check.convert('RGB'), (x+6,y+6))
        draw.text((x+7,y+width), material['id'] + ' ' + material['stencil_name'], font=font, fill='#ece7da')
    out = ROOT / 'review' / filename
    out.parent.mkdir(exist_ok=True)
    sheet.save(out)
    return out


def finish(materials, report):
    library, warnings = module('library').discover(DEST)
    assert len(library) == 49, len(library)
    assert not warnings, warnings
    assert len({f['sha256'] for m in report for f in m['files'] if '_d.' in f['file'].lower()}) == 49
    blender_proof = json.loads((ROOT/'review'/'blender_validation.json').read_text(encoding='utf-8'))
    assert {m['material'] for m in blender_proof} == {m['slug'] for m in materials}
    manifest = {
        'pack':'UPT Retro Wasteland 49', 'version':1, 'material_count':49,
        'base_resolution':[2048,2048], 'generator':'built-in image_gen',
        'resolution_note':'Native generated albedos were resampled to 2048x2048 at user-approved fallback. Each source dimension is recorded below. Technical maps were computed on a 2048 grid; they do not add native photographic detail.',
        'map_note':'Material-aware authored estimates; not photogrammetry, measured BRDFs, or high-poly bakes.',
        'validation':'All DDS files decoded, dimensions/formats/mips/checksums verified; archives checked; BGSM paths resolved; installed Texture Workshop scanner returns exactly49 materials with no warnings. Not tested in Fallout4.',
        'blender_validation':{'version':'5.2.4','loaded_materials':49,'rendered_materials':[m['material'] for m in blender_proof if m['rendered']]},
        'materials':report
    }
    (DEST / 'manifest.json').write_text(json.dumps(manifest,indent=2), encoding='utf-8')
    prompts = {m['id']:json.loads((ROOT/'generation'/f"{m['id']}.json").read_text(encoding='utf-8-sig')) for m in materials}
    (DEST / 'generation_prompts.json').write_text(json.dumps(prompts,indent=2),encoding='utf-8')
    shutil.copy2(ROOT/'catalog.json', DEST/'catalog.json')
    shutil.copy2(ROOT/'technicalnotes.txt', DEST/'technicalnotes.txt')
    shutil.copy2(ROOT/'review'/'blender_validation.json', DEST/'blender_validation.json')
    shutil.copy2(ROOT/'review'/'alpha_mip_validation.json', DEST/'alpha_mip_validation.json')
    shutil.copy2(ROOT/'tools'/'texconv_provenance.json', DEST/'texconv_provenance.json')
    readme = '''UPT RETRO WASTELAND 49
49 original material sets matched one-for-one to Texture Workshop stencil IDs.

USE IN TEXTURE WORKSHOP
Scan E:\\000EXTRACT\\UPT_RetroWasteland49 (recursive). Exactly 49 entries are
expected. Existing E:\\000EXTRACT can remain your library root; its recursive scan
will find this pack. Each material has diffuse, DirectX normal and packed
specular/smoothness DDS. Select a set and paint it with the corresponding stencil.
Stencil coverage controls where paint is applied; it is not a displacement map.

RESOLUTION AND PROVENANCE
All delivered runtime maps and editable authoring maps are 2048 x 2048 pixels.
The built-in generator supplied lower-resolution albedo artwork. It was resampled
with Lanczos under your approved fallback because no API key was configured.
Native dimensions, original artwork and exact prompts are retained. Numerical
maps are authored at 2K using material-specific region and detail estimates.
These are artistic assets, not measured scans or geometry-baked materials.

FALLOUT 4 FILES
Textures/000UPT/RetroWasteland49 contains DDS sets with complete 12-level mip chains:
  _d : BC7 sRGB diffuse; linear alpha on the two cutout materials.
  _n : BC5 linear tangent normal, DirectX green convention.
  _s : BC5 linear R=specular, G=smoothness (1-roughness).
  _g : BC7 sRGB glow, only for 44 wayfinding arrows.
Materials/000UPT/RetroWasteland49 contains 49 matching BGSM version-2 files.
These folders are already in a Data-compatible layout. If installing manually,
merge Textures and Materials into your Fallout 4 Data folder. The mesh must point
to the appropriate Materials/000UPT/RetroWasteland49 BGSM. No mesh is supplied.
This task delivers the library to E:; it does not replace live game assets.

EDITABLE MAPS
Each material contains AuthoringMaps.zip with 2K lossless color, RGB DirectX
normal, packed smoothspec, roughness, scalar specular, 16-bit TIFF height and
cavity-AO. Metallic is included for applicable coated/bare metal surfaces.
Opacity is included for 31 torn sheet and 35 chain mesh. Glow is included for44.
The archive also retains the native generated albedo and generation metadata.
Keep archives zipped in the scanned library to avoid duplicate map entries.
Height/AO/metallic are authoring aids, not extra generic BGSM runtime slots.
Height min/max in meters are recorded in material.json. Do not automatically
stack this height bump on top of its derived normal at full strength.

SPECIAL MATERIALS
31 and35 use alpha clipping at128 with two-sided rendering. Close shots may need
actual edge/thickness geometry.44 has mint phosphor glow with BGSM emittance1.5;
change Emittance Multiplier in Material Editor for intensity. Glow does not cast
light onto nearby objects; add a Creation Kit light when needed. Warning symbols,
soot and fire scars intentionally do not glow.

QUALITY BOUNDARY
Offline validation covers dimensions, DDS decoding/compression/mips, checksum,
archive integrity, BGSM paths, meaningful cutout coverage and scanner grouping.
All albedos were visually reviewed. Relief and reflectance need final artistic
tuning on the intended mesh. Not all motifs are seamless tiles; stamps, signs,
damage and repairs are intentionally localized. No in-game appearance or
performance claim is made until checked on your mesh in Fallout4.

catalog.json maps each stencil ID to its material design. generation_prompts.json
contains the exact image-generation requests. manifest.json records validation.
'''
    (DEST/'README.txt').write_text(readme,encoding='utf-8')
    cards = []
    for material in materials:
        slug = material['slug']
        relative = 'Textures/000UPT/RetroWasteland49/' + slug
        im = Image.open(DEST / relative / f'{slug}_d.dds').convert('RGBA')
        im.thumbnail((320,320),Image.Resampling.LANCZOS)
        buffer = io.BytesIO()
        im.save(buffer,format='PNG')
        encoded = base64.b64encode(buffer.getvalue()).decode('ascii')
        extra = ' + opacity' if material['opacity_mode']=='CUTOUT' else ''
        if material['emittance_multiplier']:
            extra += ' + glow'
        cards.append(f'''<article><img loading="lazy" src="data:image/png;base64,{encoded}" alt="{html.escape(material['material_name'])}">
<h2>{material['id']} / {html.escape(material['stencil_name'])}</h2>
<p>{html.escape(material['material_name'])}</p><p class="maps">2K · Color · Normal · Spec/smooth{extra}</p>
<a href="{relative}/AuthoringMaps.zip">Editable maps ZIP</a> · <a href="{relative}/material.json">Details</a></article>''')
    document = '''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>UPT Retro Wasteland 49</title><style>
*{box-sizing:border-box}body{margin:0;background:#181c19;color:#e6e3d4;font:15px/1.5 system-ui,sans-serif}
header{max-width:1280px;margin:auto;padding:36px 24px 20px}h1{font-size:32px;letter-spacing:.04em;margin:0 0 8px}
header p{max-width:980px;color:#b5bcac}main{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:18px;padding:24px;max-width:1600px;margin:auto}
article{background:#252c25;padding:10px;border:1px solid #434e3e;border-radius:5px}img{width:100%;aspect-ratio:1;object-fit:contain;background:repeating-conic-gradient(#50554e 0% 25%,#383e36 0% 50%) 0 0/24px 24px}
h2{font-size:16px;margin:10px 0 3px}p{margin:4px 0}.maps{color:#aeb59e;font-size:12px}a{color:#d0ddab}a:focus{outline:2px solid #f0cf78}
</style><header><h1>UPT / RETRO WASTELAND 49</h1><p>Original post-apocalyptic materials matched to the 49 Texture Workshop stencils.
Delivered at 2048 × 2048 with Fallout 4 DDS maps and matching BGSM files.</p><p>Base-color artwork was generated below 2K and upscaled under the approved fallback. Height and reflectance maps are artistic estimates, not measured scans.
Not all motifs tile seamlessly. <a href="README.txt">Read usage notes</a> · <a href="manifest.json">Validation manifest</a></p></header><main>'''
    (DEST/'Preview.html').write_text(document + '\n'.join(cards) + '</main></html>',encoding='utf-8')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--complete',action='store_true')
    args = parser.parse_args()
    materials = json.loads((ROOT/'catalog.json').read_text(encoding='utf-8'))['materials']
    available = [m for m in materials if (DEST/'Textures'/'000UPT'/'RetroWasteland49'/m['slug']/'material.json').exists()]
    report = [read_material(m) for m in available]
    sheet = make_sheet(available,'material_contact_sheet.jpg')
    (ROOT/'review'/'validation.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    if args.complete:
        assert len(available) == 49, len(available)
        finish(materials,report)
    print(json.dumps({'validated':len(report),'dds':sum(len(m['files']) for m in report),'preview':str(sheet)}))


if __name__ == '__main__':
    main()
