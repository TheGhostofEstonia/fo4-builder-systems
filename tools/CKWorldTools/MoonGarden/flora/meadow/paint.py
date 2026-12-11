"""Paint high/low frequency detail once for twenty one-drawcall patches; compile FO4 DDS."""
from pathlib import Path
import subprocess
import numpy as np
from PIL import Image
from scipy import ndimage
from palette import SWATCHES

root=Path(__file__).resolve().parent
source=root/'paint';source.mkdir(exist_ok=True)
out=root.parents[1]/'stage/Data/Textures/MoonGarden/Flora'
out.mkdir(parents=True,exist_ok=True)
texconv=root.parents[3]/'TextureWorkshop/materials49/tools/texconv.exe'
n=256
rng=np.random.default_rng(954)
color=np.zeros((n*4,n*8,3),dtype='uint8')
normals=color.copy();specular=color.copy()
y,x=np.indices((n,n),dtype=float)/(n-1)
t=1-y;u=x*2-1
for i,(name,base,edge) in enumerate(SWATCHES):
    leafy=name in {'rosette','blade','fern','clover','primula','leaflet','summer','sage'}
    noise=rng.normal(size=(n,n))
    coarse=ndimage.gaussian_filter(noise,6);coarse/=max(.001,coarse.std())
    gradient=np.clip(.22+.60*t+.16*abs(u)+.045*coarse,0,1)
    if name=='poppy':gradient=np.clip(.6+.42*t-.67*np.exp(-(u/.64)**4-(t/.25)**4),0,1)
    rgb=np.array(base)+(np.array(edge)-base)*gradient[:,:,None]
    lateral=np.abs(((t*6.5-.72*abs(u)+.12*np.sin(12*t))%1)-.5)
    mid=np.exp(-((u+.014*np.sin(9*t))/.038)**2)
    tiny=.9*np.cos(62*u/(.40+.6*t)+8*t+coarse*.10)
    if leafy:
        detail=19*mid+8*np.exp(-(lateral/.046)**2)+coarse*2.7+noise*1.35
        if name=='clover':
            detail+=39*np.exp(-((t-.52-.27*abs(u))/.052)**2)
        if name=='primula':
            detail+=4*np.cos(22*t+7*abs(u))*np.cos(21*u+15*t)
    elif name in ('pollen','honey','ochreanther'):
        pips=(np.cos(2*np.pi*(x*25+y*14+coarse*.07))+np.cos(2*np.pi*(x*26-y*14+coarse*.07)))
        detail=9*pips+3*noise
    elif name in ('stem','bract','buds','scales','capsule'):
        detail=5*np.sin(32*u+np.sin(2*t)) + 2.5*coarse +2*noise
        if name=='scales':
            teeth=np.maximum(0,np.cos(40*t+15*abs(u)))
            detail+=18*teeth-25*(abs(u)>.66)*(1-teeth)
    else:
        detail=3.1*tiny+4.0*np.cos(17*u/(.19+t)+2*t)*(.3+.7*t)+2*coarse+noise
    rgb+=detail[:,:,None]
    h=ndimage.gaussian_filter(detail,1.35)
    dy,dx=np.gradient(h)
    normal=np.stack([-dx*.058,dy*.058,np.ones_like(dy)],axis=-1)
    normal/=np.linalg.norm(normal,axis=-1)[...,None]
    rough=(.68 if name in ('wax','honey','capsule') else .31)+detail*.001
    area=np.s_[i//8*n:(i//8+1)*n,i%8*n:(i%8+1)*n]
    color[area]=np.uint8(np.clip(rgb,0,255))
    normals[area]=np.uint8((normal*.5+.5)*255)
    specular[area]=np.uint8(255*np.stack((rough,np.full_like(t,.21),np.zeros_like(t)),axis=-1))
for kind,array,fmt in [('d',color,'BC7_UNORM_SRGB'),('n',normals,'BC5_UNORM'),('s',specular,'BC5_UNORM')]:
    path=source/f'MeadowBotanicals_{kind}.png'
    Image.fromarray(array).save(path)
    subprocess.run([texconv,'-nologo','-y','-m','0','-f',fmt,'-o',out,path],check=True)
