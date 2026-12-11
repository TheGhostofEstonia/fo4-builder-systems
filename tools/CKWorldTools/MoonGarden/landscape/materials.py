"""Layered fieldstone, iron, bronze, backlit washi, and firefly atlas for the garden."""
from pathlib import Path
import os
import subprocess
import sys
import numpy as np
from PIL import Image
from scipy import ndimage

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parent
GAME=PROJECT.parents[2]
sys.path.insert(0,str(PROJECT.parent/'mesh_paint_demo'))
from fo4_files import write_bgsm
tex=PROJECT/'stage/Data/Textures/MoonGarden'
mat=PROJECT/'stage/Data/Materials/MoonGarden'
source=HERE/'paint'
for folder in (tex,mat,source):folder.mkdir(parents=True,exist_ok=True)
reader=GAME/'Tools/BlenderAutoCollision/reference/pynifly-29.1.0/io_scene_nifly/pyn/bgsmaterial.py'
converter=GAME/'Tools/TextureWorkshop/materials49/tools/texconv.exe'
rng=np.random.default_rng(6927)
def save(name,array,compression='BC7_UNORM_SRGB'):
    path=source/(name+'.png')
    Image.fromarray(np.uint8(np.clip(array,0,255))).save(path)
    subprocess.run([str(converter),'-nologo','-y','-f',compression,'-o',str(tex),str(path)],check=True,stdout=subprocess.DEVNULL)
def octave(n,s):
    a=ndimage.gaussian_filter(rng.standard_normal((n,n)).astype('f'),s,mode='wrap')
    return (a-a.mean())/(a.std()+1.e-7)
def maps(name,color,relief,smooth,spec,normal_strength=1.,emission=None):
    h=relief;dx=(np.roll(h,-1,1)-np.roll(h,1,1))*normal_strength;dy=(np.roll(h,-1,0)-np.roll(h,1,0))*normal_strength
    mag=np.sqrt(1+dx*dx+dy*dy)
    normal=np.stack((127.5-127.5*dx/mag,127.5+127.5*dy/mag,127.5+127.5/mag),-1)
    save(name+'_d',color)
    save(name+'_n',normal,'BC5_UNORM')
    save(name+'_s',np.stack(np.broadcast_arrays(spec,smooth,np.zeros_like(h)),axis=-1),'BC5_UNORM')
    paths=['MoonGarden/'+name+suffix for suffix in ('_d.dds','_n.dds','_s.dds')]
    write_bgsm(mat/(name+'.bgsm'),reader,*paths,emissive=bool(emission),emission_color=(1,.76,.39),emission_strength=emission or 0)

def cobbles():
    n=1536;yy,xx=np.indices((n,n),dtype='f')
    x=xx/n*9+.068*octave(n,15)+.025*octave(n,3)
    y=yy/n*12+.072*octave(n,23)+.031*octave(n,5)
    # Natural quarried setts, slightly staggered, individually sized and tilted.
    row=np.floor(y).astype(int);finest=np.full(x.shape,99,dtype='f');other=finest.copy();seed=np.zeros_like(row)
    shifts=rng.uniform(-.2,.2,(12,9,2))
    for j in (-1,0,1):
        iy=row+j;xx0=x-(iy%2)*.49;col=np.floor(xx0).astype(int)
        for i in (-1,0,1):
            ix=col+i;offset=shifts[iy%12,ix%9]
            sx=np.abs(xx0-ix-.5-offset[...,0]);sy=np.abs(y-iy-.5-offset[...,1])
            distance=(sx**3.8+sy**3.8)**(1/3.8)
            better=distance<finest
            other=np.where(better,finest,np.minimum(other,distance))
            seed=np.where(better,(iy%12)*9+ix%9,seed);finest=np.minimum(finest,distance)
    seam=(other-finest)
    raised=np.clip((seam-.007)/.124,0,1);raised=raised*raised*(3-2*raised)
    grain=octave(n,.8);mineral=octave(n,3.8);cloud=octave(n,17);lichen=octave(n,30)
    wet=np.clip(.43+.2*cloud+.15*grain,0,1)
    face=rng.uniform(76,130,108)[seed]+6*mineral+6*grain+6*cloud
    fine_mica=np.clip((grain-1.6)*15,0,40)
    soft_ao=.57+.43*ndimage.gaussian_filter(raised,3,mode='wrap')
    mortar=34+4*mineral+4*grain
    c=(mortar*(1-raised)+face*raised)*soft_ao+fine_mica*raised
    moss=np.clip((lichen+.25*mineral-.8)*.5,0,.65)*(1-np.clip(seam/.17,0,1))
    colors=np.stack((c*(1.025+.027*cloud)-moss*8,c*(1.0+.018*cloud)+moss*15,c*(.996-.021*cloud)-moss*8),-1)
    relief=raised*(4.7+.51*cloud+.24*mineral)+.16*grain
    maps('RiverCobble',colors,relief,61+46*wet+27*raised,19+19*wet,1.05)

def fittings():
    n=512;y,x=np.indices((n,n),dtype='f');grain=octave(n,.7);mid=octave(n,5.5);low=octave(n,32)
    irr=grain*.9+mid*.8+low*1.6
    for name,color,spec,smooth in [('BlackenedIron',(35,38,41),76,107),('AgedBronze',(122,90,54),118,125)]:
        colored=np.array(color)[None,None,:]+irr[:,:,None]*3
        maps(name,colored,.15*grain+.23*mid, smooth+5*mid,spec+2*grain)
    fib=ndimage.gaussian_filter(grain,(.58,4.7),mode='wrap');paper=3.8*fib+2*grain+2.6*mid+2*low
    maps('LanternWashi',np.asarray([199,153,95])+paper[:,:,None],.14*grain+.22*fib,28+grain,12+mid,emission=2.1)
    # Preserve the gnat particle system's animated 8x8 UV frame table. Each
    # cell pulses independently with a soft gold halo and pale lemon core.
    u=(x%64+.5)/32-1;v=(y%64+.5)/32-1;frame=(y//64)*8+x//64
    r=np.hypot(u,v);pulse=.70+.30*np.sin(frame*np.pi/32)**2
    core=np.exp(-(r/.16)**2);glow=np.exp(-(r/.43)**2)
    save('Lampyrid',np.stack(np.broadcast_arrays(249+6*core,218+37*core,32+128*core,(230*core+110*glow)*pulse),axis=-1))

if __name__=='__main__':cobbles();fittings()
