"""Paint tileable shrine surface maps and convert them to the formats expected by Fallout 4."""
from pathlib import Path
import importlib.util
import subprocess
import os
import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / 'stage/Data'
GAME = HERE.parents[3]
NS = 'MoonGarden/Shrine'
SOURCES = HERE / 'surfaces'
SOURCES.mkdir(exist_ok=True)
TEX = DATA / 'Textures' / NS
MAT = DATA / 'Materials' / NS
TEX.mkdir(parents=True, exist_ok=True)
MAT.mkdir(parents=True, exist_ok=True)
module = Path(os.environ['APPDATA'])/'Blender Foundation/Blender/5.2/scripts/addons/texture_workshop/fo4_material.py'
spec = importlib.util.spec_from_file_location('fo4_material',module)
bgsm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bgsm)

# Albedo in display space, reflectance and smoothness in the native linear packed map.
surfaces = {
    'Granite': ((102,105,107), .15,.36),
    'Basalt': ((34,49,54),.22,.55),
    'Gold': ((202,152,65),.74,.81),
    'Bronze': ((71,65,41),.61,.64),
    'Fur': ((102,61,126),.11,.25),
    'Velour': ((154,101,151),.14,.36),
    'Onyx': ((21,16,24),.32,.90),
    'Garnet': ((112,12,30),.12,.28),
    'Foliage': ((33,74,45),.23,.59),
    'Crystal': ((124,208,210),.31,.84),
    'Water': ((39,72,76),.35,.90),
}
n = 512
Y,X = np.indices((n,n))
rng = np.random.default_rng(10802)
def cloud(s):
    a = gaussian_filter(rng.normal(size=(n,n)),s,mode='wrap')
    return (a-a.mean())/max(a.std(),1e-8)
def diffuse(name):
    fine,coarse,medium = cloud(.6),cloud(19),cloud(3.2)
    if name in ('Granite','Basalt'):
        # Lighter feldspar, vitreous quartz, and mica inclusions break the broad aggregate.
        feldspar = np.clip((medium-.83)*.85,0,1)
        dark = np.clip((-cloud(1.6)-.96)*.80,0,1)
        quartz = np.clip((fine-1.6)*.77,0,1)
        luma = 1+.067*coarse+.072*medium+.065*fine+.27*feldspar-.31*dark
        rgb = luma[...,None]*surfaces[name][0]+quartz[...,None]*[46,46,41]+feldspar[...,None]*[13,6,0]
        height = .20*fine+.26*medium+.12*feldspar-.27*dark
    elif name in ('Fur','Velour'):
        # Individual strands are aperiodic; the two directional naps cross at the seams.
        fibers=.62*cloud((2.3,.55))+.38*cloud((.6,1.3))
        rgb=(.97+.16*fibers+.065*medium+.045*coarse+.035*fine)[...,None]*surfaces[name][0]
        height = .18*fibers+.08*medium
    elif name == 'Garnet':
        # UV V runs from the pale claw to the rolling outside of each corolla petal.
        height=.20*np.sin(2*np.pi*X/7+.68*medium)+.08*fine+.12*medium
        veins=(.5+.5*np.cos(X*.37+3*np.sin(Y*.023)+.38*medium))**6
        light=.79+.26*(1-Y/n)+.07*coarse+.04*fine+.14*veins
        rgb=light[...,None]*surfaces[name][0]+(1-Y/n)[...,None]*[18,3,7]
    elif name=='Foliage':
        v,u=Y/n,X/n-.5
        rib=np.exp(-(u/.012)**2)
        veins=np.exp(-(np.sin((v+.7*abs(u))*np.pi*9)/.18)**2)*np.exp(-abs(u)*3)
        height=.55*rib+.24*veins+.12*fine
        rgb=(.78+.15*coarse+.12*medium+.03*fine)[...,None]*surfaces[name][0]+(rib*.8+veins*.46)[...,None]*[36,48,20]
    elif name in ('Gold','Bronze'):
        striae=cloud((.55,7)); pits=np.clip((-medium-1.12)*.48,0,.8)
        rgb=(.98+.06*striae+.04*medium+.05*coarse-.20*pits)[...,None]*surfaces[name][0]
        height=.065*striae-.22*pits+.035*fine
    elif name=='Water':
        wave=np.sin(2*np.pi*(X/n*4+Y/n*2)+.32*coarse)+.5*np.cos(2*np.pi*(X/n*7-Y/n*4)+.30*medium)
        height=.97*wave
        rgb=(.90+.06*coarse+.035*wave)[...,None]*surfaces[name][0]
    else:
        height=.05*fine;rgb=(.98+.055*coarse+.025*medium)[...,None]*surfaces[name][0]
    return rgb,height,medium

def save(name, role, pixels, fmt):
    target=SOURCES/(name+'_'+role+'.png')
    Image.fromarray(np.uint8(np.clip(pixels,0,255))).save(target)
    subprocess.run([str(GAME/'Tools/TextureWorkshop/materials49/tools/texconv.exe'),'-nologo','-y','-m','0','-f',fmt,'-o',str(TEX),str(target)],check=True,stdout=subprocess.DEVNULL)
    return NS+'/'+target.with_suffix('.dds').name
for name,(color,reflect,smooth) in surfaces.items():
    rgb,height,medium=diffuse(name)
    nx=(np.roll(height,1,1)-np.roll(height,-1,1))*.75
    ny=(np.roll(height,-1,0)-np.roll(height,1,0))*.75
    norm=np.stack([nx,ny,np.ones_like(nx)],-1)
    norm/=np.linalg.norm(norm,axis=-1)[...,None]
    specmap=np.stack([reflect+.016*medium,smooth+.035*medium,np.zeros_like(nx)],-1)*255
    maps=dict(diffuse=save(name,'d',rgb,'BC7_UNORM_SRGB'),normal=save(name,'n',(norm*.5+.5)*255,'BC5_UNORM'),
              smoothspec=save(name,'s',specmap,'BC5_UNORM'))
    if name=='Crystal': maps['glow']=maps['diffuse']
    (MAT/(name+'.bgsm')).write_bytes(bgsm.encode(maps,two_sided=name in {'Garnet','Foliage'},emittance=2.3 if name=='Crystal' else 1))
