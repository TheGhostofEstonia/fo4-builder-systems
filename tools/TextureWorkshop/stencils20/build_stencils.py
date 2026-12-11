"""Extend the installed scalar-stencil library without changing existing assets."""
from pathlib import Path
import argparse, copy, hashlib, importlib.util, json, shutil, textwrap, zipfile
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from patterns_a import FUNCTIONS as A
from patterns_b import FUNCTIONS as B

ROOT=Path(__file__).resolve().parent
ADDON=Path.home()/r'AppData\Roaming\Blender Foundation\Blender\5.2\scripts\addons\texture_workshop'
TARGET=ADDON/'assets'/'stencils'
SOURCE=ROOT.parent/'history'/'stencil-expansion'/'generate_stencils.py'
SIZE=2048
# key | label | related delivered material IDs | category | scale | signed relief | directional
ROWS='''rebar_rib_lattice|Ribbed rebar lattice|52|Concrete and structure|0.25-1 m|.003|1
galvanized_spangles|Galvanized zinc spangles|56,60,63|Metal surfaces|0.05-0.3 m|0|0
verdigris_edge_bloom|Verdigris edge bloom|57,59,66|Metal surfaces|0.05-0.5 m|.0002|1
contact_polish_arcs|Contact polish arcs|58,59,63,65|Metal surfaces|0.05-0.4 m|-.00003|1
plating_blisters|Plating blister rims|60,64|Metal surfaces|0.02-0.25 m|.0004|0
brazed_joint_fillet|Brazed joint fillet|66,67|Metal surfaces|0.03-0.3 m|.001|1
laminate_fiber_tears|Laminate fiber tears|55,80,84,106|Layered surfaces|0.1-0.7 m|-.001|1
parquet_joint_pattern|Herringbone parquet joints|69|Floor patterns|0.3-1.2 m|-.002|1
tar_patch_perimeter|Tar patch perimeter|71|Floor patterns|0.3-1.5 m|.002|0
fiber_cement_edge_fray|Fiber-cement edge fray|72,76|Layered surfaces|0.03-0.35 m|.0003|1
conveyor_abrasion_lanes|Conveyor abrasion lanes|77,78|Rubber and plastic|0.1-0.8 m|-.0003|1
plastic_stress_whitening|Plastic stress whitening|75,79|Rubber and plastic|0.03-0.4 m|0|1
burlap_weave_snags|Burlap weave snags|83,97|Fibers and fabric|0.03-0.3 m|.0004|1
cardboard_flute_exposure|Cardboard flute exposure|84,87|Layered surfaces|0.08-0.5 m|-.001|1
mycelium_branch_colonies|Mycelium branch colonies|82,88|Organic deposits|0.05-0.5 m|.0002|0
calcium_drip_deposits|Calcium drip deposits|86,90|Mineral deposits|0.1-0.8 m|.0005|1
glass_bubble_inclusions|Glass bubble inclusions|54,75,99,100,101|Glass and ceramic|0.03-0.3 m|-.0001|0
crt_scanline_fragments|CRT scanline fragments|102,104|Luminous patterns|0.1-0.6 m|0|1
neon_tube_u_bend|Neon tube U-bend|103|Luminous patterns|0.1-1 m|0|1
seven_segment_bars|Seven-segment display bars|105|Luminous patterns|0.03-0.4 m|0|1'''
DESCRIPTIONS=[
 'Crossed reinforcing bars with short diagonal grip ribs and small corrosion breaks.',
 'Unequal polygonal zinc crystals with fine directional facets; primarily color and roughness variation.',
 'Granular copper patina grows outward from narrow meandering edges and joints.',
 'Overlapping curved contact-wear bands reveal polished metal; shallow directional scuffs interrupt the arcs.',
 'Raised plating bubbles break into irregular cap rims and nearby detached flakes.',
 'A T-shaped capillary fillet with broad wetting shoulders and small solder or braze droplets.',
 'Long brittle veneer or laminate tears end in fine directional paper and wood fibers.',
 'Interlocking perpendicular parquet strips form a coherent herringbone joint pattern.',
 'A broken irregular asphalt-repair perimeter with scattered aggregate at its edge.',
 'Fine reinforcing fibers hang from an uneven fractured sheet edge.',
 'Parallel conveyor contact lanes and small directional scuffs reveal worn rubber.',
 'Fine branched stress-crazing follows a curved strain band; use color or roughness, not deep displacement.',
 'Over-under woven strands include broken thread ends and loose projecting fibers.',
 'Parallel cardboard core flutes are revealed within an irregular torn facing-paper window.',
 'Thin branching fungal hyphae spread from several local colonies over damp wood.',
 'Gravity-aligned mineral trails taper between uneven calcium beads and accumulated drip tips.',
 'Small dispersed bubble rings and shallow scratches interrupt otherwise intact glass.',
 'Horizontal phosphor scanline fragments include localized gaps and dead-pixel wear.',
 'A clean rounded U-shaped tube track with limited phosphor wear; paint an emissive material for glow.',
 'Seven beveled display bars form a single figure-eight module; use an emissive material and erase unwanted bars.'
]

def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def generate():
    old=json.loads((TARGET/'manifest.json').read_text(encoding='utf-8'))
    # Reruns use the saved baseline, never append a second copy of the new IDs.
    baseline=ROOT/'baseline_manifest.json'
    if baseline.exists():old=json.loads(baseline.read_text(encoding='utf-8'))
    else:
        assert len(old['stencils'])==49 and old['count']==49
        baseline.write_text(json.dumps(old,indent=2),encoding='utf-8')
    for record in old['stencils']:assert digest(TARGET/record['file'])==record['sha256']
    spec=importlib.util.spec_from_file_location('stencil_primitives',SOURCE)
    p=importlib.util.module_from_spec(spec);spec.loader.exec_module(p)
    p.N=SIZE;p.Y,p.X=np.mgrid[0:SIZE,0:SIZE].astype(np.float32)
    radius=np.sqrt(((p.X-1023.5)/974)**2+((p.Y-1023.5)/974)**2)
    footprint=1-p.smooth((radius-.73)/.25)
    output=ROOT/'stencils';output.mkdir(parents=True,exist_ok=True)
    functions=A|B;records=[];hashes={r['sha256'] for r in old['stencils']}
    for ident,row in enumerate(ROWS.splitlines(),50):
        key,name,related,category,scale,depth,directional=row.split('|')
        p.rng=np.random.default_rng(20261121+ident*1009)
        raw=functions[ident](p);assert raw.shape==(SIZE,SIZE) and np.isfinite(raw).all()
        pixels=np.rint(np.clip(raw*footprint,0,1)*255).astype(np.uint8)
        pixels[:64]=0;pixels[-64:]=0;pixels[:,:64]=0;pixels[:,-64:]=0
        coverage=float(np.count_nonzero(pixels)/pixels.size)
        assert .005<coverage<.75,(ident,coverage)
        assert int(pixels.max())>=220 and np.count_nonzero((pixels>0)&(pixels<255))>1000,ident
        filename=f'{ident}_{key}.png';path=output/filename;Image.fromarray(pixels).save(path)
        sha=digest(path);assert sha not in hashes;hashes.add(sha)
        direction=bool(int(directional));geometry=DESCRIPTIONS[ident-50]
        orientation='Keep aligned with the grain, joint, gravity or display; adjust Mask angle.' if direction else 'Free rotation; build coverage with separate stamps.'
        records.append(dict(id=str(ident),file=filename,name=name,geometry=geometry,
            footprint_m=scale,suggested_relief_m=float(depth),orientation=orientation,
            seed=20261121+ident*1009,resolution=[SIZE,SIZE],
            encoding='8-bit grayscale PNG; opaque scalar coverage; black=protected, white=paint',
            sha256=sha,qa=dict(active_pixels=int(np.count_nonzero(pixels)),coverage_fraction=coverage,
                soft_pixels=int(np.count_nonzero((pixels>0)&(pixels<255))),maximum=int(pixels.max()),black_border_px=64,unique=True),
            material=key,use=geometry,scale_hint=scale,directional=direction,suggested_depth_m=float(depth),spacing=18,
            category=category+' / materials '+related,matching_material_ids=related.split(',')))
        print(f'{ident} {name}: 2K, coverage {coverage:.1%}',flush=True)
    assert len(records)==20
    merged=copy.deepcopy(old);merged.update(version=3,count=69,stencils=old['stencils']+records)
    (ROOT/'manifest.json').write_text(json.dumps(merged,indent=2)+'\n',encoding='utf-8')
    (ROOT/'new_stencils.json').write_text(json.dumps(records,indent=2)+'\n',encoding='utf-8')
    preview(records)
    guide=['20 material stencils: new stencil IDs 50-69; total installed library 69.','',
        'Texture Lab > Material detail stencils. Activate Paint selected material first,',
        'select a thumbnail, then Use selected stencil. Use recommended stroke enables',
        'anchored stamps; click and drag out a stamp. Directional masks keep their orientation.',
        'White reveals the selected material; black protects the surface. These are coverage',
        'masks, not measured height maps. They do not replace the selected material color/maps.',
        'Use an emissive material for CRT, neon and display masks. The stencil does not',
        'change glow intensity. Relief suggestions are artistic starting points only.',
        'All new masks are native 2048x2048, with soft stamp falloff and a black 64px border.','']
    for r in records:guide.append(f"{r['id']}: {r['name']} | materials {','.join(r['matching_material_ids'])}\n  {r['geometry']}")
    (ROOT/'STENCIL_GUIDE.txt').write_text('\n'.join(guide)+'\n',encoding='utf-8')

def preview(records):
    sheet=Image.new('RGB',(5*310,4*355),'#252923');draw=ImageDraw.Draw(sheet)
    font=ImageFont.truetype(r'C:\Windows\Fonts\arial.ttf',18)
    for i,r in enumerate(records):
        im=Image.open(ROOT/'stencils'/r['file']).convert('RGB');im.thumbnail((298,298))
        x=(i%5)*310+6;y=(i//5)*355+6;sheet.paste(im,(x,y))
        draw.multiline_text((x,y+301),'\n'.join(textwrap.wrap(r['id']+' '+r['name'],27)),font=font,fill='#eee9dc',spacing=2)
    sheet.save(ROOT/'Stencil_Preview.jpg',quality=95)

def install():
    baseline=json.loads((ROOT/'baseline_manifest.json').read_text(encoding='utf-8'))
    merged=json.loads((ROOT/'manifest.json').read_text(encoding='utf-8'))
    current=json.loads((TARGET/'manifest.json').read_text(encoding='utf-8'))
    assert current in (baseline,merged),'Installed manifest changed; preserve concurrent edits.'
    for r in baseline['stencils']:assert digest(TARGET/r['file'])==r['sha256']
    backup=ROOT/'before_2.12.0';backup.mkdir(exist_ok=True)
    for source in (TARGET/'manifest.json',ADDON/'__init__.py'):
        dest=backup/source.name
        if not dest.exists():shutil.copy2(source,dest)
    for r in merged['stencils'][49:]:
        source=ROOT/'stencils'/r['file'];dest=TARGET/r['file']
        assert digest(source)==r['sha256']
        if dest.exists():assert digest(dest)==r['sha256'],dest
        else:shutil.copy2(source,dest)
    pending=TARGET/'manifest.json.new';shutil.copy2(ROOT/'manifest.json',pending);pending.replace(TARGET/'manifest.json')
    init=ADDON/'__init__.py';text=init.read_text(encoding='utf-8')
    assert "'version': (2, 11, 2)" in text or "'version': (2, 12, 0)" in text
    init.write_text(text.replace("'version': (2, 11, 2)","'version': (2, 12, 0)"),encoding='utf-8')
    shutil.copy2(ROOT/'STENCIL_GUIDE.txt',ADDON/'STENCIL_EXPANSION_GUIDE.txt')
    installed=json.loads((TARGET/'manifest.json').read_text(encoding='utf-8'))
    assert installed==merged and installed['stencils'][:49]==baseline['stencils']
    for r in installed['stencils']:assert digest(TARGET/r['file'])==r['sha256']
    with zipfile.ZipFile(ROOT/'texture_workshop-2.12.0.zip','w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for path in ADDON.rglob('*'):
            if path.is_file() and '__pycache__' not in path.parts and path.suffix!='.pyc':
                z.write(path,Path('texture_workshop')/path.relative_to(ADDON))
    with zipfile.ZipFile(ROOT/'stencils50-69.zip','w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for path in (ROOT/'stencils').glob('*.png'):z.write(path,'stencils/'+path.name)
        for name in ('new_stencils.json','STENCIL_GUIDE.txt','Stencil_Preview.jpg'):z.write(ROOT/name,name)
    (ROOT/'installation.json').write_text(json.dumps(dict(version='2.12.0',added=20,total=69,
        old_assets_unchanged=True,installed_folder=str(TARGET),installer_sha256=digest(ROOT/'texture_workshop-2.12.0.zip')),indent=2),encoding='utf-8')
    print('Installed 20 stencils; total 69. Existing 49 preserved. Add-on 2.12.0.',flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--install',action='store_true');args=parser.parse_args()
    if args.install:install()
    else:generate()
