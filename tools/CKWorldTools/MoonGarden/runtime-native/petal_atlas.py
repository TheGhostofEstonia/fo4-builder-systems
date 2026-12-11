"""Embedded RGBA atlas. Sixteen pre-rotated views keep each display sprite a single draw."""
from pathlib import Path
from math import cos,sin,pi
from PIL import Image,ImageDraw,ImageFilter
import numpy as np

root=Path(__file__).resolve().parent
size=64
sup=4
large=size*sup
def cubic(a,b,c,d):
    p=[]
    for t in np.linspace(0,1,25):
        x,y=(1-t)**3*np.array(a)+3*(1-t)**2*t*np.array(b)+3*(1-t)*t*t*np.array(c)+t**3*np.array(d)
        p.append(((x*.79+.5)*large,(y*.79+.52)*large))
    return p
segments=[
    # A narrow, curved claw tapers into the spent flower's torn point. The
    # shallow incision sits off-centre between two unequal shoulders.
    ((-.20,.47),(-.19,.30),(-.36,.06),(-.325,-.18)),
    ((-.325,-.18),(-.30,-.34),(-.18,-.46),(-.095,-.435)),
    ((-.095,-.435),(-.061,-.426),(-.059,-.382),(-.045,-.363)),
    ((-.045,-.363),(-.020,-.399),(.028,-.487),(.110,-.468)),
    ((.110,-.468),(.248,-.458),(.350,-.300),(.321,-.145)),
    ((.321,-.145),(.295,.041),(.166,.200),(.035,.282)),
    ((.035,.282),(-.074,.357),(-.139,.394),(-.20,.47)),
]
mask=Image.new('L',(large,large));d=ImageDraw.Draw(mask)
d.polygon([pt for seg in segments for pt in cubic(*seg)],fill=255)
alpha=np.asarray(mask)/255
inner=np.asarray(mask.filter(ImageFilter.MinFilter(9)))/255
halo=np.asarray(mask.filter(ImageFilter.GaussianBlur(6)))/255
Y,X=np.indices((large,large));u=(X/large-.5)/.79;v=(Y/large-.52)/.79
rim=np.clip(alpha-inner,0,1)
mid=-.145-.26*v+.074*np.cos((v+.04)*5.5)
rib=u-mid
veins=np.exp(-(rib/.020)**2)
branch=np.exp(-(np.sin((v+.55*abs(rib))*21)/.15)**2)*np.exp(-abs(rib)*4)
curl=np.exp(-((rib-.115+.058*np.cos(v*10))/.080)**2)
shade=np.exp(-((rib+.075)/.062)**2)
scan=.55+.45*np.cos(Y*pi/(2.2*sup))
band=np.exp(-((v+.18+.58*u+.20*u*u)/.078)**2)*(.72+.28*scan)
red=211+29*curl-22*shade+15*rim-55*band
green=119+38*curl-30*shade+15*rim+82*band+14*veins+8*branch
blue=188+29*curl-5*shade+22*rim+48*band
opacity=(.50+.13*curl+.15*rim+.10*band+.07*veins+.055*scan)*alpha+.075*halo
img=np.stack([red,green,blue,np.clip(opacity,0,1)*255],-1)
img=np.clip(img,0,255)
source=Image.fromarray(np.uint8(img))
atlas=Image.new('RGBA',(size*4,size*4))
for i in range(16):
    rot=source.rotate(i*22.5,resample=Image.Resampling.BICUBIC)
    atlas.paste(rot.resize((size,size),Image.Resampling.LANCZOS),(i%4*size,i//4*size))
(root/'petals.rgba').write_bytes(atlas.tobytes())
atlas.save(root/'petals.png')
