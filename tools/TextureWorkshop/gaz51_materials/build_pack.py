"""Build GAZ-51 paint materials using Texture Workshop's DDS/BGSM writers.

Artwork is preserved. Numerical maps are restrained authored estimates, not scans.
Run with this folder's .venv/Scripts/python.exe. Builds are resumable per material.
"""
from pathlib import Path
import importlib.util, json, shutil, sys, zipfile
import numpy as np
from PIL import Image
from scipy import ndimage as ndi

ROOT = Path(__file__).resolve().parent
def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod
helpers = load_module('material_pack_helpers', ROOT.parent/'materials49'/'build_pack.py')
png, dds, validate_dds, clip, ramp = (getattr(helpers, k) for k in ('png','dds','validate_dds','clip','ramp'))
bgsm = helpers.module('fo4_material')
catalog = json.loads((ROOT/'catalog.json').read_text())
DEST = Path(catalog['destination']); SIZE = 2048

def blur(a, sigma):
    return ndi.gaussian_filter(a, sigma, mode='wrap')

def author_maps(rgb, material):
    ident = int(material['id']); family = material['family']
    r,g,b = np.moveaxis(rgb,-1,0)
    lum = .2126*r+.7152*g+.0722*b
    fine = blur(lum,.7)-blur(lum,3)
    recess = ramp(blur(lum,12)-blur(lum,1.5),.015,.12)
    rust = ramp(r-b,.025,.16)*ramp(r-g,.015,.1)
    blue = ramp(b-r,.035,.14)
    rough = np.full(lum.shape,material['roughness_base'],np.float32)
    spec = np.full(lum.shape,.2,np.float32)
    metal = np.zeros(lum.shape,np.float32)
    alpha = np.ones(lum.shape,np.float32)
    height = .15*fine-.15*recess
    emission = None
    if family == 'coated_metal':
        # Pigment is dielectric; only exposed chips reveal conductive steel.
        if ident == 2:
            exposed = (1-blue)*(1-rust)*ramp(lum,.12,.45)
            metal = .75*exposed
            height = .32*blur(blue,1.2)+.05*blur(rust,2)-.12*recess+.08*fine
            rough += .13*rust+.05*(1-blue)
        elif ident in (22,24):
            olive = ramp(g-r,-.02,.03)*ramp(g-b,.025,.10)
            exposed = (1-olive)*(1-rust)*ramp(lum,.12,.48)
            metal = .7*exposed
            height = .32*blur(olive,1.2)+.05*blur(rust,2)-.12*recess+.08*fine
            rough += .12*rust+.04*(1-olive)
        elif ident == 8:
            metal = .6*ramp(lum,.25,.5)*(1-rust)
            height = .08*fine-.08*recess
            rough += .12*rust
        else:
            height = .10*fine-.10*recess
        spec = .2+.65*metal
    elif ident == 6:
        metal = clip(.9*(1-rust))
        spec = .2+.65*metal
        rough += .3*rust+.08*recess
        height = .18*fine-.18*recess
    elif ident == 7:
        # Rust is oxide, not reflective bare metal.
        height = .7*(blur(lum,3)-blur(lum,24))-.45*recess+.12*fine
    elif family == 'wood':
        height = .6*(blur(lum,2)-blur(lum,18))-.55*recess+.15*fine
        if ident == 11: height += .08*blur(blue,1)
        rough += .05*recess
    elif family == 'textile':
        # Resolve fine yarns without treating broad dye stains as raised folds.
        height = .7*fine-.18*recess
        rough += .03*recess
    elif family == 'rubber':
        height = -.25*recess+.08*fine
        rough += .05*recess
    elif family == 'glass':
        height = .03*fine-.02*recess
        if ident == 14:
            dust = ramp(blur(lum,3),.62,.9)
            alpha = clip(.13+.15*dust+.08*recess)
            rough += .15*dust
        else:
            # Fit a shallow profile to the actual generated prismatic artwork.
            # Bright pigment does not become a thick object or a lens silhouette.
            profile = blur(lum,2)-blur(lum,16)
            height = 1.4*profile+.02*fine
            emission = rgb*np.array([1,.86,.64],np.float32) if ident == 15 else rgb.copy()
            rough += .08*recess
    elif family == 'ground':
        height = .3*(blur(lum,2)-blur(lum,10))-.2*recess+.1*fine
    elif family == 'stain':
        height = .04*fine-.03*recess
        rough += .10*recess
    height = blur(height,1.1)*material['relief_amplitude_m']
    # Periodic central derivatives keep normal direction continuous across wraps.
    spacing = material['physical_tile_size_m']/SIZE
    dx = (np.roll(height,-1,1)-np.roll(height,1,1))/(2*spacing)
    dy = (np.roll(height,-1,0)-np.roll(height,1,0))/(2*spacing)
    limiter = np.maximum(1,np.hypot(dx,dy)/1.5); dx/=limiter; dy/=limiter
    length = np.sqrt(1+dx*dx+dy*dy)
    normal = np.stack((-dx/length,-dy/length,1/length),axis=2)*.5+.5
    rough = np.clip(rough,.08,.99)
    lo,hi = float(height.min()),float(height.max())
    ao = np.clip(1-np.maximum(blur(height,10)-height,0)/max(material['relief_amplitude_m'],1e-6),.75,1)
    maps = dict(normal_dx=normal,smoothspec=np.stack((spec,1-rough,np.zeros_like(spec)),axis=2),
        roughness=rough,specular=spec,metallic=metal,ao=ao,opacity=alpha,
        height=(height-lo)/max(hi-lo,1e-8),emissive=emission)
    stats = dict(method='Material-aware artistic estimates, not measured PBR or photogrammetry.',
        normal_convention='DirectX tangent normals: X right, Y down; BC5 RG with positive reconstructed Z.',
        height_range_m=[lo,hi],normal_min_z=float((1/length).min()),
        roughness_range=[float(rough.min()),float(rough.max())],
        specular_range=[float(spec.min()),float(spec.max())],
        opacity_range=[float(alpha.min()),float(alpha.max())])
    return maps,stats

def build(m, generation):
    slug = m['slug']; target = DEST/'Textures'/'000UPT'/'GAZ51'/slug
    if (target/'material.json').exists(): return
    source = ROOT/'artwork'/f"{m['id']}.png"
    source.parent.mkdir(exist_ok=True)
    if not source.exists(): shutil.copy2(generation['path'],source)
    native = Image.open(source); native.load()
    rgb = np.asarray(native.convert('RGB').resize((SIZE,SIZE),Image.Resampling.LANCZOS),dtype=np.float32)/255
    maps,stats = author_maps(rgb,m)
    work = ROOT/'processing'/slug; work.mkdir(parents=True,exist_ok=True)
    png(np.dstack((rgb,maps['opacity'])),work/f'{slug}_d.png')
    for role,suffix in [('normal_dx','n'),('smoothspec','s'),('emissive','g')]:
        if maps[role] is not None:
            assert np.isfinite(maps[role]).all()
            png(maps[role],work/f'{slug}_{suffix}.png')
    records=[]
    for suffix,fmt,code in [('d','BC7_UNORM_SRGB',99),('n','BC5_UNORM',83),('s','BC5_UNORM',83),('g','BC7_UNORM_SRGB',99)]:
        source_png = work/f'{slug}_{suffix}.png'
        if not source_png.exists(): continue
        encoded = work/f'{slug}_{suffix}.dds'
        if not encoded.exists(): encoded = dds(source_png,work,fmt)
        records.append(validate_dds(encoded,code))
    for role in ('roughness','specular','metallic','ao','opacity'):
        png(maps[role],work/f'{slug}_{role}.png')
    Image.fromarray(np.rint(clip(maps['height'])*65535).astype(np.uint16)).save(work/f'{slug}_height.tiff')
    meta=dict(m,native_dimensions=list(native.size),delivered_dimensions=[SIZE,SIZE],
        basecolor_resampled=native.size!=(SIZE,SIZE),generator='built-in image_gen',
        prompt=generation['prompt'],map_method=stats,runtime_files=records)
    (work/'material.json').write_text(json.dumps(meta,indent=2))
    target.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(target/'AuthoringMaps.zip','w',zipfile.ZIP_DEFLATED,compresslevel=4) as archive:
        for file in work.iterdir():
            if file.suffix in ('.png','.tiff','.json'): archive.write(file,file.name)
        archive.write(source,'native_generated_albedo.png')
    for record in records: shutil.copy2(work/record['file'],target/record['file'])
    matdir=DEST/'Materials'/'000UPT'/'GAZ51'; matdir.mkdir(parents=True,exist_ok=True)
    paths={role:f'000UPT/GAZ51/{slug}/{slug}_{suffix}.dds' for role,suffix in
        [('diffuse','d'),('normal','n'),('smoothspec','s'),('glow','g')] if (work/f'{slug}_{suffix}.png').exists()}
    (matdir/f'{slug}.bgsm').write_bytes(bgsm.encode(paths,alpha_mode=m['opacity_mode'],two_sided=m['two_sided'],emittance=m['emittance_multiplier']))
    # Completion marker comes last; interrupted builds can be resumed.
    shutil.copy2(work/'material.json',target/'material.json')
    print(f'BUILT {slug}: {len(records)} DDS maps; native {native.size}',flush=True)

if __name__=='__main__':
    generation=json.loads((ROOT/'generation.json').read_text())
    for material in catalog['materials']:
        if material['id'] in generation: build(material,generation[material['id']])
    DEST.mkdir(exist_ok=True)
    shutil.copy2(ROOT/'catalog.json',DEST/'catalog.json')
    shutil.copy2(ROOT/'generation.json',DEST/'prompts.json')
