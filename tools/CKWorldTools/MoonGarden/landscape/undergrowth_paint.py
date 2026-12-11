"""Moss floor and longitudinally veined groundcover maps at measured texel densities."""
import struct
from pathlib import Path
import numpy as np
from scipy import ndimage
from materials import maps,octave

here=Path(__file__).resolve().parent
project=here.parent
def paint():
    n=1024
    y,x=(np.indices((n,n),dtype='f')+.5)/n
    grain=octave(n,.7);colonies=octave(n,32);leaves=octave(n,2.1);stone=octave(n,9)
    cushion=.50+.24*np.tanh(colonies+.44*stone)
    wet=np.clip((.09+.22*stone-.13*colonies),0,.72)
    tips=np.clip(leaves*.53+.38,0,1.4)*cushion
    grit=np.clip((grain+stone-2.35)*.48,0,.7)
    color=np.stack((39+29*tips+18*grit,54+48*tips+7*colonies+14*grit,31+24*tips+14*grit),-1)
    color*=1-wet[:,:,None]*.16
    maps('MossCarpet',color,.55*leaves+.11*grain+1.35*cushion+.38*stone,
         45+18*wet+4*grain,13+7*wet+3*grit,.82)
    n=256;y,x=(np.indices((n,n),dtype='f')+.5)/n
    cross=np.abs(2*x-1);mid=np.exp(-(cross/.035)**2)
    veins=(.5+.5*np.cos((y+.22*cross**1.54)*np.pi*18))**15*(1-mid)
    gr=octave(n,.66);patch=octave(n,8)
    pigment=8*np.sin(np.pi*y)+3*patch+1.8*gr+5*cross
    hue=np.stack((54+.6*pigment+14*mid+8*veins,88+pigment+25*mid+12*veins,44+.6*pigment+10*mid+5*veins),-1)
    maps('Underleaf',hue,.9*mid+.32*veins+.07*gr,71+10*cross+patch,29+4*patch,1.1)

def bank_materials():
    # The compressed Havok buffers and vertex streams do not change. Replace a
    # single NIF string-table path, preserving every index and block offset.
    old=r'materials\landscape\ground\marshmuddygrass01.bgsm'.encode()
    new=r'materials\MoonGarden\MossCarpet.bgsm'.encode()
    for f in (project/'stage/Data/Meshes/MoonGarden').glob('GardenBank*.nif'):
        raw=f.read_bytes();search=struct.pack('<I',len(old))+old;replacement=struct.pack('<I',len(new))+new
        if replacement in raw:continue
        if search not in raw:
            raise ValueError(f'{f} has an unexpected material table')
        f.write_bytes(raw.replace(search,replacement,1))

if __name__=='__main__':paint();bank_materials()
