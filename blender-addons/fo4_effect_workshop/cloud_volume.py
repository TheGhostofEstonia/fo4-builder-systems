"""Light a curved shelf cloud in three dimensions, then integrate sky rays off-line.
The two RGBA products can be used as horizon/hemisphere layers in the Effect Workshop.
Distances in the density model are kilometres. X is east, Y is north, Z is height.
"""
from functools import lru_cache
import numpy as np
from scipy.ndimage import map_coordinates, gaussian_filter, shift
from PIL import Image

@lru_cache(maxsize=2)
def bake(warm=False, seed=None):
    rng=np.random.default_rng((907 if warm else 3107) if seed is None else seed)
    n,m=192,88
    # The camera sits at the centre of a 36 km square. Cloud can reach 9 km.
    z,y,x=np.ogrid[0:m,0:n,0:n]
    z=z.astype('float32')*9/(m-1)
    y=(y.astype('float32')/(n-1)-.5)*36
    x=(x.astype('float32')/(n-1)-.5)*36
    turbulence=np.zeros((m,n,n),'float32')
    for radius,weight in [(10,.56),(5,.29),(2.3,.16),(.95,.075),(.48,.025)]:
        a=gaussian_filter(rng.standard_normal(turbulence.shape,dtype='float32'),(radius*1.35,radius,radius),mode='reflect')
        turbulence+=a*(weight/a.std())
    # Long, curved leading edge with undulations along it and a turbulent underside.
    boundary=2.8+.022*x*x+1.25*np.sin(.39*x)+.38*np.sin(.91*x)
    depth=y-boundary
    bottom=1.03+.25*np.sin(.6*x+.20*y)+.18*np.cos(.87*y-.42*x)+.56*np.exp(-((depth-.30)/1.44)**2)
    top=bottom+1.1+3.9/(1+np.exp(-.60*(depth-2)))+.74*np.cos(.41*x-.23*y)
    deck=np.minimum.reduce(np.broadcast_arrays((depth+.17)*.90,(z-bottom)*1.8,(top-z)*1.12))
    roll=1-((depth+.72)/1.55)**2-((z-bottom-.12)/.64)**2
    # Secondary flanking rolls and a ragged lower lip break the wall into shelves.
    upper=1-((depth+.56)/1.70)**2-((z-bottom-1.20)/.68)**2
    toe=.68-((depth+1.23)/.94)**2-((z-bottom+.30)/.44)**2
    density=np.clip((np.maximum.reduce(np.broadcast_arrays(deck,roll*.88,upper*.94,toe))+turbulence*.97)*1.35,0,2.4).astype('float32')
    # Six probes along the sun ray approximate how much cloud shadows each voxel.
    shade=np.zeros_like(density)
    for distance,weight in ((.18,.27),(.40,.44),(.82,.66),(1.6,.98),(3,1.3),(5.5,1.8)):
        offset=(-distance*.48*(m-1)/9, distance*.36*(n-1)/36,-distance*.79*(n-1)/36)
        shade+=weight*shift(density,offset,order=1,mode='constant',prefilter=False)
    direct=np.exp(-1.25*shade)
    # Sky fill from the front and ground bounce from below also illuminate the
    # underside. Without them the self-shadowed part becomes uniformly black.
    side=shift(density,(1.8,4.0,-2.8),order=1,mode='constant',prefilter=False)
    under=shift(density,(3.2,-1.7,.3),order=1,mode='constant',prefilter=False)
    fill=np.exp(-1.85*(side+.70*under))
    light=np.clip(.085+.55*direct+.31*fill+.08*np.clip((z-1)/4,0,1),0,1)
    # Store scattering per unit opacity; no light or lightning is painted into the game sky.
    w,h=1536,448
    heading=np.arange(w,dtype='float32')[None,:]*(2*np.pi/w)
    altitude=(1-(np.arange(h,dtype='float32')[:,None]+.5)/h)*(np.pi/2)
    dx=np.cos(altitude)*np.sin(heading); dy=np.cos(altitude)*np.cos(heading); dz=np.sin(altitude)*np.ones_like(dx)
    trans=np.ones_like(dx); scattered=np.zeros_like(dx)
    for d in np.arange(.18,22,.20):
        coords=[dz*(d*(m-1)/9), dy*(d*(n-1)/36)+(n-1)/2, dx*(d*(n-1)/36)+(n-1)/2]
        rho=map_coordinates(density,coords,order=1,prefilter=False,mode='constant')
        lit=map_coordinates(light,coords,order=1,prefilter=False,mode='constant')
        scatter=trans*(-np.expm1(-rho*.43))
        scattered+=scatter*lit
        trans-=scatter
    a=1-trans
    l=np.clip(scattered/np.maximum(a,1e-5),0,1)**1.20
    # Render fine boundary billows below the 3D grid spacing. They modulate
    # the cloud surface, in the same angular coordinates as the coarse volume.
    detail=np.zeros_like(l)
    for sy,sx,amplitude in [(18,24,.46),(6,9,.29),(2.3,3.8,.16),(.9,1.3,.065)]:
        grain=gaussian_filter(rng.standard_normal(l.shape,dtype='float32'),(sy,sx),mode=('reflect','wrap'))
        detail+=amplitude*grain/max(grain.std(),.0001)
    relief=np.roll(detail,-3,axis=1)-np.roll(detail,3,axis=1)
    l=np.clip(l+.115*detail+.12*relief,0,1)
    shadow=np.array([40,33,51]) if warm else np.array([21,31,45])
    silver=np.array([247,193,141]) if warm else np.array([191,208,210])
    rgb=shadow+(silver-shadow)*l[:,:,None]
    return Image.fromarray(np.uint8(np.clip(np.dstack((rgb,255*a)),0,255)))


def export(path,warm,seed,texconv):
    from pathlib import Path
    from tempfile import TemporaryDirectory
    import subprocess
    path=Path(path).resolve()
    if path.suffix.lower() not in ('.png','.dds'):
        raise ValueError('Choose a PNG or DDS output')
    path.parent.mkdir(parents=True,exist_ok=True)
    cloud=bake(warm,seed).resize((2048,512),Image.Resampling.LANCZOS)
    with TemporaryDirectory(dir=path.parent) as temp:
        image=Path(temp)/'Shelf.png'
        cloud.save(image)
        if path.suffix.lower()=='.dds':
            if not texconv:raise ValueError('A texconv executable is required for DDS')
            subprocess.run([texconv,'-nologo','-y','-m','0','-f','BC7_UNORM','-o',temp,image],check=True)
            image=image.with_suffix('.dds')
        image.replace(path)

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output')
    parser.add_argument('--seed',type=int)
    parser.add_argument('--warm',action='store_true')
    parser.add_argument('--texconv')
    args=parser.parse_args()
    export(args.output,args.warm,args.seed,args.texconv)
