"""Original UV-mapped botanical surface paintings for the woodland collection."""
from pathlib import Path
import os
import subprocess
import importlib.util
import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter

here=Path(__file__).resolve().parent
game=here.parents[4]
data=here.parents[1]/'stage/Data'
ns='MoonGarden/Flora/Woodland'
tex=data/'Textures'/ns
mat=data/'Materials'/ns
mat.mkdir(parents=True,exist_ok=True);tex.mkdir(parents=True,exist_ok=True)
surface=here/'surfaces';surface.mkdir(exist_ok=True)
N=512
Y,X=(np.indices((N,N))+.5)/N
U=(X-.5)*2
V=1-Y
rng=np.random.default_rng(8156)
names=['Broad','Strap','Fern','Rugose','VioletLeaf','Stem','Ivory','Primrose','Violet',
       'Bluebell','ForgetMeNot','Iris','Foxglove','Cream','Pollen','Sepal']
base=[(64,106,48),(70,113,62),(52,99,42),(79,122,56),(55,100,54),(92,122,61),(232,229,217),
      (247,230,152),(98,54,151),(91,83,168),(117,180,224),(246,204,49),(176,65,136),
      (234,222,174),(223,166,63),(68,95,46)]
def cloud(s):
    a=gaussian_filter(rng.normal(size=(N,N)),s,mode='wrap')
    return (a-a.mean())/max(a.std(),1e-8)
def peak(x,s):return np.exp(-np.square(x/s))
maps={k:Image.new('RGB',(N*4,N*4)) for k in ('d','n','s')}
for i,name in enumerate(names):
    broad=cloud(17);fine=cloud(.7);mottled=cloud(3.2)
    if i<6 or i==15:
        mid=peak(U+.025*np.sin(8*V),.028 if name!='Strap' else .023)
        if name in ('Strap','Stem'):
            veins=peak(np.sin(U*29+V*1.6),.21)*.51
            retic=peak(np.sin(U*73-V*1.1),.19)*.40
        else:
            courses=V-(.19*abs(U)+.13*abs(U)**2)+.014*np.cos(U*7+V*6)
            veins=peak(np.sin(courses*np.pi*(6.5 if name=='VioletLeaf' else 9.5)),.15)*(.85-.5*abs(U))
            retic=peak(np.sin((courses+U*.16)*np.pi*36+.28*mottled),.18)*.50
            if name=='VioletLeaf':veins+=.7*peak(np.sin((U/(.12+V))*3.6),.10)
        wrinkle=(.7 if name=='Rugose' else .16)*(.5+.5*np.cos(V*70+12*abs(U)+mottled))**2
        height=.77*mid+.32*veins+.18*retic+.13*fine+.52*wrinkle
        rgb=np.array(base[i])*(.91+.095*broad+.045*fine+.10*(1-abs(U)))[...,None]
        rgb+=(mid*.85+veins*.74+retic*.40)[...,None]*[30,32,14]+wrinkle[...,None]*[5,7,3]
        spec=.21;gloss=.45 if name not in ('Rugose','Fern') else .31
    elif name=='Pollen':
        height=.35*fine+.20*mottled
        rgb=np.array(base[i])*(.97+.16*fine+.065*broad)[...,None];spec=.13;gloss=.23
    else:
        vein=peak(np.sin((U*(7+8*V)+.20*np.sin(13*V)) * np.pi),.18)*(.95-.60*V)
        rays=peak(np.sin(U*(8.1+4*V)+.28*np.cos(V*11)),.22)
        height=.08*fine+.12*mottled+.15*vein
        rgb=np.array(base[i])*(.88+.12*V+.040*broad+.027*fine)[...,None]
        rgb+=vein[...,None]*[9,6,6]
        if name in ('Primrose','ForgetMeNot'):
            eye=np.clip(1-V*3.1,0,1)**.79
            rgb=rgb*(1-eye[...,None])+eye[...,None]*[231,158,43]
        if name=='Violet':
            eye=np.exp(-V*4.5)*(1-.4*abs(U))
            rgb=rgb*(1-eye[...,None])+eye[...,None]*[217,201,181]
            rgb-=rays[...,None]*eye[...,None]*[90,75,25]
        if name=='Iris':
            veins=rays*np.clip(1.45-2*V,0,1)
            rgb-=veins[...,None]*[75,83,9]
        if name=='Bluebell':
            rgb+=peak(abs(U)-.64,.15)[...,None]*[12,11,26]
        if name=='Foxglove':
            # UVs wrap around the tube. Its lower throat has pale fields around dark freckles.
            inner=np.clip((V-.28)*1.6,0,1)*(.5+.5*np.cos(2*np.pi*X))**1.4
            pink=np.zeros_like(V);halo=np.zeros_like(V)
            for _ in range(52):
                cx=rng.uniform(-.26,.26)%1;cy=rng.uniform(.25,.91)
                ru=rng.uniform(.009,.021);rv=rng.uniform(.017,.041)
                dist=(np.minimum(abs(X-cx),1-abs(X-cx))/ru)**2+((V-cy)/rv)**2
                pink=np.maximum(pink,np.clip(1.70-dist,0,1));halo=np.maximum(halo,np.exp(-dist*.37))
            pale=np.clip(inner*.8+.6*halo,0,1)
            rgb=rgb*(1-pale[...,None])+pale[...,None]*[239,204,207]
            rgb=rgb*(1-pink[...,None])+pink[...,None]*[99,32,68]
        spec=.17;gloss=.36
    nx=np.roll(height,1,1)-np.roll(height,-1,1);ny=np.roll(height,-1,0)-np.roll(height,1,0)
    normal=np.stack([nx,ny,np.ones_like(nx)],-1);normal/=np.linalg.norm(normal,axis=-1)[...,None]
    packed=np.stack([spec+.012*mottled,gloss+.039*broad,np.zeros_like(U)],-1)
    for role,arr in [('d',rgb),('n',(normal*.5+.5)*255),('s',packed*255)]:
        tile=Image.fromarray(np.uint8(np.clip(arr,0,255)))
        maps[role].paste(tile,((i%4)*N,(i//4)*N))
for role,image in maps.items():
    png=surface/('Woodland_'+role+'.png');image.save(png)
    subprocess.run([str(game/'Tools/TextureWorkshop/materials49/tools/texconv.exe'),'-nologo','-y','-m','0','-f','BC7_UNORM_SRGB' if role=='d' else 'BC5_UNORM','-o',str(tex),str(png)],check=True,stdout=subprocess.DEVNULL)
module=Path(os.environ['APPDATA'])/'Blender Foundation/Blender/5.2/scripts/addons/texture_workshop/fo4_material.py'
sp=importlib.util.spec_from_file_location('woodland_bgsm',module);bgsm=importlib.util.module_from_spec(sp);sp.loader.exec_module(bgsm)
(mat/'Woodland.bgsm').write_bytes(bgsm.encode({name:ns+'/Woodland_'+role+'.dds' for role,name in [('d','diffuse'),('n','normal'),('s','smoothspec')]},two_sided=True))
