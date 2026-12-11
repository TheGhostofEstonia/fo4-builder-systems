"""Build the Pond Botanicals library. All pigment and relief fields are procedural."""
import json
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT=Path(__file__).resolve().parent
TILES=['LilyPadJade','LilyPadBronze','LilyPadSpeckled','LilyPadOlive',
       'PetalPorcelain','PetalAmethyst','PetalCarmine','HyacinthEye',
       'MosaicLeaf','FrogbitLeaf','HyacinthBlade','CopperLeaf',
       'StamenGold','SpongyPetiole','SepalBlush','RootFiber']
PALETTE=[(52,106,47),(92,95,48),(70,101,49),(102,119,53),
         (240,234,216),(179,139,220),(192,60,117),(185,158,218),
         (121,151,66),(117,156,62),(68,119,48),(157,81,73),
         (234,166,43),(119,149,67),(116,117,63),(86,68,46)]
N=512
Y,X=np.mgrid[0:N,0:N]/(N-1)
def field(rng,size):
    cloud=Image.fromarray(rng.integers(0,256,(size,size),dtype='uint8'))
    return np.asarray(cloud.resize((N,N),Image.Resampling.BICUBIC)).astype(float)/127.5-1

def pad_veins(rng):
    canvas=Image.new('L',(N,N));draw=ImageDraw.Draw(canvas)
    for a in np.linspace(0,2*np.pi,27,endpoint=False)+rng.uniform(-.04,.04,27):
        bend=rng.uniform(-.19,.19)
        def point(r,offset=0):
            t=a+bend*r+offset
            return ((.5+.49*r*np.cos(t))*N,(.5+.49*r*np.sin(t))*N)
        draw.line([point(r) for r in np.linspace(.015,1,25)],fill=230,width=2)
        for r in np.arange(.19,.89,.085):
            for side in (-1,1):
                draw.line([point(r+.12*s,.10*s*side) for s in np.linspace(0,1,6)],fill=129,width=1)
    return np.asarray(canvas.filter(ImageFilter.GaussianBlur(.72)))/255

def generate():
    maskdir=ROOT/'stencils';maskdir.mkdir(exist_ok=True)
    for i,name in enumerate(TILES):
        rng=np.random.default_rng(2160+i)
        coarse=field(rng,7); medium=field(rng,41); fine=field(rng,148)
        grain=rng.normal(0,1,(N,N))
        color=np.broadcast_to(PALETTE[i],(N,N,3)).astype(float).copy()
        rib=np.exp(-((X-.5)/.013)**2)
        side=.38*abs(X-.5)+.22*(X-.5)**2
        minor=np.exp(-(np.sin((Y+side+.012*coarse)*np.pi*13)/.16)**2)
        radius=np.hypot(X-.5,Y-.5)
        if i<4:
            vein=pad_veins(rng)
            wear=np.clip((radius-.431)*16+coarse*.46,0,1)
            fleck=np.clip((medium+.35*coarse-.64)*4,0,1)
            color+=vein[:,:,None]*[46,46,16]+wear[:,:,None]*[27,-9,-6]+fleck[:,:,None]*([76,23,6] if i in (1,2) else [22,6,-6])
            relief=.28*vein+.055*medium+.018*fine;rough=.33+.09*medium+.2*wear
            mask=vein*np.clip((.49-radius)*40,0,1)
        elif i in (4,5,6,7,14):
            fiber_x=X+.13*(X-.5)*np.sin(np.pi*Y)+.024*np.sin(4*Y+X)+.007*coarse
            filament=.66*np.cos(fiber_x*np.pi*34)+.34*np.cos(fiber_x*np.pi*57+.8*medium)
            tint=(1-Y)**1.4
            color+=tint[:,:,None]*([20,-30,3] if i in (5,6) else [9,-9,-22])
            color+=np.expand_dims(5*filament+16*Y+8*coarse,2)
            if i==7:
                eye=np.exp(-((X-.5)/.16)**2-((Y-.36)/.17)**2)
                color+=eye[:,:,None]*[-104,-112,-35]+np.exp(-((X-.50)/.056)**2-((Y-.36)/.07)**2)[:,:,None]*[155,118,-118]
            relief=.068*filament+.09*rib;rough=.48+.04*medium
            mask=(1+filament)*.5*np.clip((.48-abs(X-.5))*18,0,1)*np.sin(np.pi*Y)**.4
        else:
            edge=np.clip((abs(X-.5)-.28)*4+Y*.23,0,1)
            color+=rib[:,:,None]*[32,32,14]+minor[:,:,None]*[16,19,7]
            if i in (8,11):color+=edge[:,:,None]*[47,-47,-15]
            if i==12:color+=medium[:,:,None]*[48,41,14]
            relief=.34*rib+.14*minor+.035*fine;rough=(.39 if i in (9,10,13) else .52)+.05*medium
            mask=(rib+minor*.65)*np.sin(np.pi*X)*np.sin(np.pi*Y)
        color+=(coarse*12+medium*6+fine*2+grain)[:,:,None]
        gy,gx=np.gradient(relief);normal=np.stack((-gx*2,gy*2,np.ones_like(X)),axis=2)
        normal/=np.linalg.norm(normal,axis=2,keepdims=True)
        folder=ROOT/'materials'/name;folder.mkdir(parents=True,exist_ok=True)
        def save(role,values):
            Image.fromarray(np.uint8(np.clip(values,0,255))).save(folder/f'{name}_{role}.png')
        save('basecolor',color);save('normalgl',(normal+1)*127.5);save('roughness',rough*255)
        if i in (0,5,8):
            title={0:'RadialPadVeins',5:'PetalSilk',8:'PinnateLeafVeins'}[i]
            Image.fromarray(np.uint8(np.clip(mask,0,1)*255)).save(maskdir/(title+'.png'))
if __name__=='__main__':generate()
