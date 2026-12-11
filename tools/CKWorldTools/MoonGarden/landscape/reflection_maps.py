"""Generate tileable river slopes and crest breakup in downstream/lateral coordinates."""
from pathlib import Path
import subprocess
import tempfile
import numpy as np
from PIL import Image

here=Path(__file__).resolve().parent
staged=here.parent/'stage/Data/Textures/MoonGarden'
texconv=here.parents[3]/'Tools/TextureWorkshop/materials49/tools/texconv.exe'

def waves(size, fine):
    v,u=np.indices((size,size),dtype=float)*2*np.pi/size
    # The long axis is streamwise (U). Lateral modulation splits broad crests into
    # short, uneven mirror facets. All harmonics are periodic at both texture edges.
    warp=.42*np.sin(u+2*v)+.30*np.sin(2*u-v+.4)+.14*np.sin(4*v-u)
    envelope=.60+.21*np.sin(2*v+u+.7)+.13*np.cos(v-2*u+.3)
    z=np.zeros_like(u)
    bands=([(6,1,1.),(9,-2,.54),(13,2,.34),(17,-3,.18),(21,4,.09)] if fine else
           [(3,1,1.),(5,-1,.61),(8,2,.30),(11,-2,.17),(7,0,.24)])
    for i,(a,b,amp) in enumerate(bands):
        phase=a*u+b*v+.62*a*warp+(i+.7)*1.78
        z+=amp*np.sin(phase+.32*np.sin((i+1)*v))*(envelope+.19*np.cos((i%3+1)*u-v+i))
    slope_u=(np.roll(z,-1,1)-np.roll(z,1,1))*size/(4*np.pi)
    slope_v=(np.roll(z,-1,0)-np.roll(z,1,0))*size/(4*np.pi)
    nx=-slope_u*(.026 if fine else .052);ny=-slope_v*(.044 if fine else .092)
    nz=1/np.sqrt(1+nx*nx+ny*ny)
    normal=np.stack([127.5*(1+nx*nz),127.5*(1+ny*nz),127.5*(1+nz),np.full_like(z,255)],axis=-1)
    # Broad crests remain translucent. Small capillaries carry a broken silver lip;
    # their different speed makes the bright facets reform rather than scroll as one print.
    crest=np.clip((.65*z+.36*slope_u/np.std(slope_u)-.13)/1.55,0,1)**1.8
    if fine:
        tint=np.stack([7+59*crest,12+68*crest,16+72*crest,4+111*crest],axis=-1)
        mask=22+174*crest
    else:
        tint=np.stack([4+18*crest,8+23*crest,12+25*crest,191+57*crest],axis=-1)
        mask=150+91*np.clip(.33+crest*.69+.13*np.sin(2*u-3*v),0,1)
    return [np.rint(a).clip(0,255).astype('uint8') for a in (normal,tint,np.stack([mask,mask,mask,np.full_like(mask,255)],axis=-1))]

def build():
    with tempfile.TemporaryDirectory() as work:
        work=Path(work)
        for fine,names in ((False,('WaterRipple','MirrorBase','MirrorMask')),(True,('CapillaryNormal','CapillaryCrest','CapillaryMask'))):
            for name,pixels in zip(names,waves(512,fine)):
                src=work/(name+'.png');Image.fromarray(pixels).save(src)
                subprocess.run([str(texconv),'-nologo','-y','-f','BC3_UNORM','-o',str(staged),str(src)],check=True,stdout=subprocess.DEVNULL)
if __name__=='__main__':build()
