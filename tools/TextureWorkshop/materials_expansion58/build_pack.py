"""Build the selected expansion using the first pack's proven DDS/BGSM helpers."""
from pathlib import Path
import argparse, importlib.util, json, hashlib, shutil, sys, zipfile
import numpy as np
from PIL import Image
from scipy import ndimage as ndi

ROOT=Path(__file__).resolve().parent
PREVIOUS=ROOT.parent/'materials49'/'build_pack.py'
spec=importlib.util.spec_from_file_location('previous_material_pack',PREVIOUS)
previous=importlib.util.module_from_spec(spec); spec.loader.exec_module(previous)
CATALOG=json.loads((ROOT/'catalog.json').read_text(encoding='utf-8'))
DEST=Path(CATALOG['destination']); NAMESPACE=CATALOG['runtime_namespace']; SIZE=2048
clip,ramp,png,dds,validate_dds,module=(getattr(previous,n) for n in ('clip','ramp','png','dds','validate_dds','module'))

def blur(a,sigma):
    return ndi.gaussian_filter(a,sigma,mode='reflect')

def author_maps(rgb, material):
    """Separate pigment from relief; each family has restrained physical scale."""
    ident=int(material['id']); family=material['family']
    r,g,b=np.moveaxis(rgb,-1,0); lum=.2126*r+.7152*g+.0722*b
    sat=rgb.max(2)-rgb.min(2)
    fine=np.clip((blur(lum,.7)-blur(lum,3))*3,-.2,.2)
    recess=ramp(blur(lum,12)-blur(lum,1.5),.018,.17)
    broad=blur(lum,4)-blur(lum,35)
    rust=ramp(r-b,.04,.22)*ramp(r-g,.015,.12)
    patina=ramp(g-r,.005,.10)*ramp(g-b,-.025,.10)
    neutral=1-ramp(sat,.07,.25)
    pale=ramp(lum,.42,.80)*neutral
    rough=np.full(lum.shape,material['roughness_base'],np.float32)
    strength=np.full(lum.shape,.20,np.float32)
    alpha=np.ones(lum.shape,np.float32); metal=None; emission=None
    height=.18*fine-.40*recess
    recipe='Restrained fine grain and locally recessed pores.'
    if family=='ribbed':
        profile=blur(lum.mean(axis=0),4)
        spectrum=np.fft.rfft(profile-profile.mean()); power=np.abs(spectrum)
        power[:2]=0; power[32:]=0
        frequency=int(np.argmax(power)); phase=np.angle(spectrum[frequency])
        ridge=np.cos(2*np.pi*frequency*np.arange(SIZE)/SIZE+phase)
        height=np.broadcast_to(.48*ridge,lum.shape).copy()+.035*fine
        recipe=f'Continuous column corrugation fitted to artwork: {frequency} cycles; shallow mineral micrograin.'
    elif family in ('ground','mineral'):
        height=1.5*broad-.55*recess+.16*fine
        rough+=.04*recess-.04*np.maximum(fine,0)
        recipe='Local stone/aggregate crowns above narrow recesses; color hue does not determine height.'
        if ident==53:
            mortar=ramp(lum,.35,.57)*(1-ramp(sat,.12,.30))
            height=-.70*blur(mortar,1.5)-.25*recess+.15*fine
            recipe='Pale mortar joints sit below dark porous cinder-block faces; block pores retain fine relief.'
    elif family=='composite':
        height=-.65*blur(recess,3)+.25*blur(rust,2)+.10*fine
        metal=clip(.6*rust*(1-ramp(r-g,.08,.20)))
        strength=.2+.50*metal
        recipe='Broken concrete cavities with shallow reinforcement ridges; no alpha holes through concrete backing.'
    elif family=='metal' or family=='coated_metal':
        oxide=clip(rust+patina+.55*pale if ident==56 else rust+patina)
        if ident in (57,58,59,66):
            # Yellow/red copper alloys are conductors too; neutral-only selection is wrong here.
            exposed=(1-patina)*(1-ramp(recess,.25,.85))*(.55+.45*ramp(lum,.12,.48))
            oxide=clip(patina+.4*recess)
        else:
            exposed=neutral*(1-oxide)*(.35+.65*ramp(lum,.10,.55))
        if family=='coated_metal':
            exposed*=.28 if ident==65 else .5
        metal=clip(exposed)
        strength=.2*(1-metal)+.85*metal
        rough=rough*(1-.38*metal)+.25*oxide+.08*recess
        height=.16*fine-.24*recess+.23*blur(oxide,1.2)
        if ident in (66,67):height=1.5*broad-.35*recess+.10*fine
        if ident==64:height=.28*blur(oxide,2)-.50*recess+.10*fine
        if ident==98:height=2*broad-.65*recess+.15*fine
        recipe='Conductive exposed regions use stronger specular; patina, rust and protective coatings are rougher dielectric layers.'
    elif family in ('wood','paper','textile','organic','rubber','plastic'):
        height=1.1*broad-.65*recess+.24*fine
        if family=='rubber':height=.65*broad-.30*recess+.10*fine
        if family=='plastic':height=.25*broad-.30*recess+.10*fine
        if ident==81:height=-.85*recess+.20*fine
        if ident==88:
            fungus=pale*(1-ramp(sat,.16,.35))
            height=.65*blur(fungus,2)-.35*recess+.12*fine
        rough+=.06*recess-.04*np.maximum(fine,0)
        recipe='Locally estimated fibers, checks and weave relief; dark stains are suppressed by local rather than absolute brightness.'
    elif family=='ceramic':
        height=-.65*recess+.10*fine
        if ident==73:height=1.5*broad-.65*recess+.15*fine
        rough+=.30*recess+.15*pale
        recipe='Smooth intact glaze, rough exposed chips and fine recessed cracks; tile relief is an approximation.'
    elif family=='road':
        tar=1-ramp(blur(lum,6),.12,.36)
        height=.3*blur(tar,2)+.25*fine-.35*recess
        rough=.90*(1-tar)+.55*tar+.05*fine
        recipe='Dark tar patches form thin raised repairs with lower roughness, not holes.'
    elif family=='coating':
        coating=ramp(sat,.06,.25) if ident==68 else pale
        height=.45*blur(coating,2)-.30*recess+.08*fine
        rough=material['roughness_base']*coating+.87*(1-coating)
        recipe='Surviving epoxy or melamine is smoother and slightly above the exposed porous backing.'
    elif family=='stain':
        height=.07*fine-.04*recess
        if ident==89:
            residue=rust; rough=.55-.20*residue; height+=.1*blur(residue,3)
        elif ident==90:
            height+=.5*blur(pale,2); rough=.83+.14*pale
        elif ident==91:
            blood=ramp(r-g,.015,.14)*ramp(r-b,.025,.15)
            rough=.91-.25*blood; height+=.10*blur(blood,2)
        elif ident==93:height+=.15*blur(patina,3)
        elif ident==94:height+=.25*blur(pale,3); rough=.75+.23*pale
        elif ident==95:
            adhesive=clip(rust+.3*pale); rough=.70-.30*adhesive
            height+=.1*blur(adhesive,2)
        recipe='Pigment remains almost flat; only thin residue and substrate microtexture affect normals.'
    elif family=='electronics':
        contacts=neutral*(1-pale)*ramp(lum,.14,.38)
        metal=clip(contacts); strength=.20+.55*metal
        rough=.50-.2*metal+.25*recess
        height=.40*blur(pale,2)-.70*recess+.07*fine
        recipe='Pale ceramic socket rims above recessed contact holes; metallic contacts have stronger specular.'
    elif family=='glass':
        height=.05*fine-.06*recess
        rough+=.18*recess+.08*fine
        if ident==75:alpha=clip(.70+.18*recess+.10*pale)
        if ident==99:alpha=clip(.38+.20*recess+.10*rust)
        if ident==100:
            # Lead is gray, including its bright rubbed rims; brightness alone
            # incorrectly makes those rims translucent alongside colored glass.
            lead=blur(ndi.binary_closing((sat<.15)&(lum<.70),iterations=2).astype(np.float32),.6)
            alpha=clip(.48+.52*lead+.10*recess)
            height=.50*blur(lead,1.5)+.06*fine
            metal=clip(.65*lead); strength=.20+.45*lead
            rough=.24+.40*lead+.10*recess
        recipe='Shallow glass imperfections; authoring opacity models transmission without claiming physical refraction. Lead cames stay opaque.'
    elif family=='display':
        height=.035*fine-.02*recess
        if ident==102:active=ramp(g-r,.015,.12)*ramp(g-b,.005,.10)*ramp(g,.12,.60)
        elif ident==103:active=ramp(r-g,.08,.40)*ramp(r-b,.06,.35)*ramp(r,.25,.75)
        elif ident==104:active=ramp(g-r,.02,.22)*ramp(b-r,.02,.20)*ramp(g,.18,.65)
        else:active=ramp(r-b,.10,.40)*ramp(g-b,.02,.22)*ramp(r,.25,.75)
        emission=rgb*active[:,:,None]
        if ident==103:height=.65*blur(active,3)+.02*fine
        recipe='Only colored active phosphor/tube/panel/segments emit; dark housing and inactive traces remain unlit. No bloom baked into glow.'
    rough=np.clip(rough+.025*recess,.08,.99)
    strength=np.clip(strength,.06,.90)
    height=blur(height,1.2)
    low,high=np.percentile(height,(.5,99.5))
    relief=material['relief_amplitude_m']
    height_m=np.clip((height-low)/max(float(high-low),1e-8),0,1)*relief
    dy,dx=np.gradient(height_m,material['physical_tile_size_m']/SIZE)
    slope=np.sqrt(dx*dx+dy*dy); limiter=np.maximum(1,slope/2)
    dx/=limiter; dy/=limiter
    length=np.sqrt(dx*dx+dy*dy+1)
    normal=np.stack((-dx/length,-dy/length,1/length),axis=2)*.5+.5
    cavity=np.maximum(blur(height_m,12)-height_m,0)
    ao=np.clip(1-cavity/max(relief*.7,1e-6),.6,1)
    maps=dict(normal_dx=normal,smoothspec=np.stack((strength,1-rough,np.zeros_like(rough)),axis=2),
        roughness=rough,specular=strength,height=height_m/max(relief,1e-8),ao=ao,metallic=metal,emissive=emission,opacity=alpha)
    stats=dict(relief_recipe=recipe,relief_range_m=relief,roughness_range=[float(rough.min()),float(rough.max())],
        specular_strength_range=[float(strength.min()),float(strength.max())],opacity_range=[float(alpha.min()),float(alpha.max())],
        normal_convention='DirectX RG: -dH/dx and -dH/d(image-row), Z reconstructed positive',
        method='Material-aware authored estimates, not measured PBR, photogrammetry or high-poly baking.')
    if emission is not None:stats['emissive_coverage']=float((emission.max(2)>.05).mean())
    return maps,stats

def build(material,refresh=False):
    ident,slug=material['id'],material['slug']
    source=ROOT/'artwork'/f'{ident}.png'; provenance=ROOT/'generation'/f'{ident}.json'
    target=DEST/'Textures'/'000UPT'/NAMESPACE/slug
    if (target/'material.json').exists() and not refresh:return False
    generation=json.loads(provenance.read_text(encoding='utf-8-sig'))
    native=Image.open(source); native.load()
    base=native.convert('RGB').resize((SIZE,SIZE),Image.Resampling.LANCZOS)
    rgb=np.asarray(base).astype(np.float32)/255
    maps,stats=author_maps(rgb,material)
    work=ROOT/'processing'/slug; work.mkdir(parents=True,exist_ok=True)
    png(np.dstack((rgb,maps['opacity'])),work/f'{slug}_d.png')
    for role,suffix in [('normal_dx','n'),('smoothspec','s'),('emissive','g')]:
        if maps[role] is not None:
            assert np.isfinite(maps[role]).all()
            png(maps[role],work/f'{slug}_{suffix}.png')
    runtime=[]
    for suffix,fmt,code in [('d','BC7_UNORM_SRGB',99),('n','BC5_UNORM',83),('s','BC5_UNORM',83),('g','BC7_UNORM_SRGB',99)]:
        path=work/f'{slug}_{suffix}.png'
        if not path.exists():continue
        old=work/f'{slug}_{suffix}.DDS'
        if old.exists():old.unlink() # Only this build's exact disposable intermediate.
        runtime.append(validate_dds(dds(path,work,fmt),code))
    for role in ('roughness','specular','ao','metallic'):
        if maps[role] is not None:png(maps[role],work/f'{slug}_{role}.png')
    if material['opacity_mode']=='BLEND':png(maps['opacity'],work/f'{slug}_opacity.png')
    Image.fromarray(np.rint(clip(maps['height'])*65535).astype(np.uint16)).save(work/f'{slug}_height.tiff')
    meta=dict(material,source_native_size=list(native.size),delivered_size=[SIZE,SIZE],
        basecolor_resampled=native.size!=(SIZE,SIZE),generator='built-in image_gen',
        numerical_map_method=stats,runtime_files=runtime,source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
        prompt=generation['prompt'])
    (work/'material.json').write_text(json.dumps(meta,indent=2),encoding='utf-8')
    with zipfile.ZipFile(work/'AuthoringMaps.zip','w',zipfile.ZIP_DEFLATED,compresslevel=4) as z:
        for path in work.iterdir():
            if path.suffix in ('.png','.tiff') or path.name=='material.json':z.write(path,path.name)
        z.write(source,'native_generated_albedo.png'); z.write(provenance,'generation.json')
    bgsm_folder=DEST/'Materials'/'000UPT'/NAMESPACE; bgsm_folder.mkdir(parents=True,exist_ok=True)
    paths={role:f'000UPT/{NAMESPACE}/{slug}/{slug}_{suffix}.dds' for role,suffix in
        [('diffuse','d'),('normal','n'),('smoothspec','s'),('glow','g')] if (work/f'{slug}_{suffix}.png').exists()}
    bgsm=module('fo4_material').encode(paths,alpha_mode=material['opacity_mode'],
        two_sided=material['two_sided'],emittance=material['emittance_multiplier'])
    target.mkdir(parents=True,exist_ok=True)
    for record in runtime:shutil.copy2(work/record['file'],target/record['file'])
    shutil.copy2(work/'AuthoringMaps.zip',target/'AuthoringMaps.zip')
    (bgsm_folder/f'{slug}.bgsm').write_bytes(bgsm)
    # Completion marker is written last, so interrupted builds are safe to retry.
    shutil.copy2(work/'material.json',target/'material.json')
    print(f'{slug}: {len(runtime)} DDS maps, 2K, 12 mips; native {native.size}',flush=True)
    return True

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--ids',nargs='*'); p.add_argument('--refresh',action='store_true'); a=p.parse_args()
    count=0; pending=[]
    for m in CATALOG['materials']:
        if a.ids and m['id'] not in a.ids:continue
        if not (ROOT/'artwork'/f"{m['id']}.png").exists() or not (ROOT/'generation'/f"{m['id']}.json").exists():
            pending.append(m['id']); continue
        count+=build(m,a.refresh)
    print(json.dumps(dict(built=count,pending=pending)))
