"""Bake the woodland macro atlas and its Fallout material maps."""
import importlib.util
import os
from pathlib import Path
import subprocess

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter

HERE=Path(__file__).resolve().parent
ART=HERE/'art'
DATA=HERE.parent/'stage/Data'
NS='MoonGarden/Forest'
game=HERE.parents[3]
codec=Path(os.environ['APPDATA'])/'Blender Foundation/Blender/5.2/scripts/addons/texture_workshop/fo4_material.py'
spec=importlib.util.spec_from_file_location('fo4_material',codec)
bgsm=importlib.util.module_from_spec(spec);spec.loader.exec_module(bgsm)
T=512
macro=Image.open(ART/'Woodland-macro.png').convert('RGB')
half=macro.width//2
atlas={key:Image.new('RGB',(T*4,T*4)) for key in ('d','n','s','g')}
Y,X=(np.indices((T,T))+.5)/T
rng=np.random.default_rng(10817)
def noise(sigma):
    a=gaussian_filter(rng.normal(size=X.shape),sigma,mode='wrap')
    return (a-a.mean())/(a.std()+1.e-7)
def rgb(c,delta):
    return np.array(c)+delta[...,None]
def image(arr):
    return Image.fromarray(np.uint8(np.clip(arr,0,255)))
for tile in range(16):
    grains=noise(1.1);patch=noise(14);glow=np.zeros((*X.shape,3))
    z=.09*grains;specular=44+3*patch;gloss=78+6*grains
    if tile<4:
        x,y=(tile%2)*half,(tile//2)*half
        # Leave a gutter inside each generated quadrant.
        pic=macro.crop((x+5,y+5,x+half-5,y+half-5)).resize((T,T),Image.Resampling.LANCZOS)
        col=np.asarray(pic).astype('f')
        lum=col@np.array([.23,.61,.16])
        z+=(lum-gaussian_filter(lum,3))*.022
        if tile==0:z+=.9*np.clip((col[:,:,2]-60)/100,0,1)
        if tile==3:
            veins=np.clip((col[:,:,1]-gaussian_filter(col[:,:,1],5)-2)/34,0,1)
            glow=np.power(veins,.85)[...,None]*[52,177,142]
    elif tile in (4,5,6):
        waves=X*(52 if tile==4 else 26 if tile==5 else 22)+.38*np.sin(Y*5+X*14)+.13*np.cos(Y*9-X*6)
        ridge=(.5+.5*np.cos(waves*2*np.pi))**(2 if tile==5 else 5)
        col=rgb([(170,149,118),(167,90,25),(112,67,125)][tile-4],ridge*47+grains*3+patch*4)
        z+=1.2*ridge;gloss+=16
    elif tile in (7,8,9,14):
        fibrils=noise((6,.7))
        bases={7:(193,179,156),8:(210,139,65),9:(128,84,135),14:(56,94,61)}
        col=rgb(bases[tile],6*fibrils+9*patch+4*grains);z+=.15*fibrils
    elif tile==10:
        keel=np.exp(-((X-.5)/.055)**2)
        col=rgb((61,82,42),keel*21+noise((14,1))*5+13*(1-Y)+patch*6)
        z+=.67*keel
    elif tile in (11,12):
        veins=(.5+.5*np.cos(2*np.pi*(X*8+.36*np.sin(4*Y))))**7
        lip=(.15+.85*Y**2)*(.48+.52*veins)
        col=rgb((42,101,87) if tile==11 else (98,72,125),18*veins+8*patch+32*Y)
        glow=lip[...,None]*np.array((59,221,167) if tile==11 else (168,116,237))
        z+=.4*veins
    elif tile==13:
        col=rgb((189,170,111),5*patch+4*grains);glow=np.ones_like(col)*[156,138,65]
    else:
        col=rgb((137,120,72),8*patch+5*grains)
    dx,dy=np.gradient(z)
    n=np.stack((-dy,dx,np.ones_like(z)),axis=-1);n/=np.linalg.norm(n,axis=-1)[...,None]
    data={'d':col,'n':(n+1)*127.5,'s':np.dstack((specular,gloss,np.zeros_like(z))),'g':glow}
    for k,a in data.items():atlas[k].paste(image(a),((tile%4)*T,(tile//4)*T))
textures=DATA/'Textures'/NS;materials=DATA/'Materials'/NS
textures.mkdir(parents=True,exist_ok=True);materials.mkdir(parents=True,exist_ok=True)
for k,fmt in [('d','BC7_UNORM_SRGB'),('n','BC5_UNORM'),('s','BC5_UNORM'),('g','BC7_UNORM_SRGB')]:
    path=ART/f'ForestFloor_{k}.png';atlas[k].save(path)
    subprocess.run([str(game/'Tools/TextureWorkshop/materials49/tools/texconv.exe'),'-nologo','-y','-f',fmt,'-o',str(textures),str(path)],check=True,stdout=subprocess.DEVNULL)
maps={k:f'{NS}/ForestFloor_{s}.dds' for k,s in [('diffuse','d'),('normal','n'),('smoothspec','s')]}
for name,emission in [('ForestFloor',0),('ForestBloom',1.85)]:
    slots=dict(maps)
    if emission:slots['glow']=f'{NS}/ForestFloor_g.dds'
    (materials/(name+'.bgsm')).write_bytes(bgsm.encode(slots,alpha_mode='OPAQUE',two_sided=True,
        specular=.51,smoothness=.68,emittance=emission))
