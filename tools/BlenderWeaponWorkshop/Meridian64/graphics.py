"""Plot original Meridian screen-print, inspection stripe and enamel-loss stencils."""
from pathlib import Path
import math
import random
import sys
from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageFilter

def build(directory):
    directory.mkdir(parents=True,exist_ok=True)
    rng=random.Random(196412)
    size=1024
    masks={key:Image.new('L',(size,size)) for key in ('Recess','Buff','Legend','Vermilion','Primer','Alloy')}
    for panel in range(4):
        # The four long shell faces each have a separate horizontal strip in UV.
        x0,x1=25,999
        y1=round((.975-panel*.205)*size)
        y0=y1-round(.185*size)
        pen={key:ImageDraw.Draw(im) for key,im in masks.items()}
        def line(key,coords,w=2):
            pen[key].line([(x0+x,y0+y) for x,y in coords],fill=255,width=w)
        def type_at(key,x,y,s,pt,bold=False):
            font=ImageFont.truetype('C:/Windows/Fonts/'+('consolab.ttf' if bold else 'bahnschrift.ttf'),pt)
            pen[key].text((x0+x,y0+y),s,font=font,fill=255,stroke_width=0)
        if panel<2:
            # Printed below the raised speedlines and clear of the mechanical dial.
            left=590 if panel==0 else 95
            type_at('Legend',left,121,'MERIDIAN',26,True)
            type_at('Legend',left+154,126,'INSTRUMENT CO.',14)
            line('Legend',[(left,154),(left+270,154)],2)
            line('Vermilion',[(left-24,131),(left-12,142),(left-24,153),(left-35,142),(left-24,131)],4)
            line('Legend',[(left-41,143),(left-8,139)],2)
            type_at('Legend',left+2,158,'SURVEY DIVISION   /   1964',10)
        if panel==2:
            type_at('Legend',62,77,'SERIES 64',23,True)
            type_at('Legend',64,109,'AURORA',13)
            for i in range(11):
                x=820+8*i
                line('Legend',[(x,50),(x,50+(16 if i%5==0 else 7))])
            line('Vermilion',[(863,77),(857,89),(869,89),(863,77)],2)
        if panel==3:type_at('Legend',320,100,'M.I.C.    SURVEY LOT  /  064 - 11',17,True)
        if panel<2:
            cx=x0+(590 if panel==0 else 384)
            cy=y0+86
            pen['Recess'].ellipse((cx-98,cy-81,cx+98,cy+81),fill=160)
            # A narrow deposit runs under the raised trim; it breaks before the badge.
            for h in (47,68,88):
                xb=x0+(94 if panel==0 else 590)
                pen['Recess'].line((xb,y0+h,xb+290,y0+h),fill=115,width=6)
            bx=x0+(800 if panel==0 else 170)
            pen['Buff'].ellipse((bx-90,y0+42,bx+85,y0+158),fill=195)
        # Clusters of chipped enamel expose a darker primer around intermittent
        # islands of metal. Most of the broad protected field stays intact.
        for _ in range(23):
            cx=rng.uniform(30,940);cy=rng.choice((17,169))+rng.uniform(-8,8)
            for j in range(rng.randint(9,43)):
                x=x0+cx+rng.gauss(0,12);y=y0+cy+rng.gauss(0,3.8)
                rx=rng.uniform(1,6);ry=rng.uniform(.8,2.8)
                pen['Primer'].ellipse((x-rx-1.6,y-ry-1,x+rx+1.6,y+ry+1),fill=rng.randint(160,245))
                if rng.random()<.54:pen['Alloy'].ellipse((x-rx,y-ry,x+rx,y+ry),fill=rng.randint(175,255))
        # Intermittent abrasion follows the rolled die-cast edges and corner radii.
        for _ in range(390):
            x=rng.uniform(32,942);edge=rng.choice([1,-1]);y=15+rng.expovariate(.13)
            if edge<0:y=189-y
            density=.35+.33*math.sin(x*.038+panel)+.26*math.sin(x*.08)
            if rng.random()>density:continue
            length=rng.uniform(2,14)
            pen['Alloy'].line((x0+x,y0+y,x0+x+length,y0+y+rng.uniform(-1.5,1.5)),
                              fill=rng.randint(95,245),width=rng.choice((1,1,2,3)))
    for key,im in masks.items():
        if key in ('Legend','Vermilion'):im=ImageChops.subtract(im,masks['Primer'])
        im.filter(ImageFilter.GaussianBlur({'Recess':6,'Buff':22}.get(key,.32))).save(directory/(key+'.png'))
    # Low-coverage contact marks preserve the underlying molded and brushed finishes.
    import numpy as np
    y,x=(np.indices((size,size))+.5)/size
    rng2=np.random.default_rng(64)
    thumb=np.exp(-((x-.58)/.24)**2-((y-.60)/.31)**2)
    diamonds=np.minimum(abs(2*((x*11+y*22)%1)-1),abs(2*((x*11-y*22)%1)-1))
    band=np.minimum(y,1-y)
    lines=(.5+.5*np.cos(2*np.pi*x*32))**3
    for name,coverage in [('Thumb polish',.45*thumb*diamonds),('Grip recess',.27*(1-thumb)*(1-diamonds)**4),
                            ('Nickel patina',.37*lines*(.5+.5*np.cos(y*11+x*19))+.17*np.exp(-band/.05)),
                            ('Bright lands',.48*(1-lines)**5*np.exp(-band/.12))]:
        a=np.clip(coverage*(.92+.08*rng2.normal(size=x.shape)),0,1)
        Image.fromarray((a*255).astype('uint8')).save(directory/(name+'.png'))
    face=Image.new('RGB',(512,512),(31,39,39))
    draw=ImageDraw.Draw(face)
    def radial(deg,r):
        a=math.radians(deg);return (256+r*math.sin(a),256-r*math.cos(a))
    ink=(224,216,174)
    draw.ellipse((25,25,487,487),outline=(99,107,94),width=3)
    for i in range(41):
        a=-135+i*6.75
        draw.line([radial(a,194 if i%5==0 else 205),radial(a,217)],fill=ink if i<33 else (234,104,57),width=3)
        if i%10==0:
            draw.text(radial(a,149),str(i//5),font=ImageFont.truetype('C:/Windows/Fonts/bahnschrift.ttf',42),fill=ink,anchor='mm')
    draw.arc((80,80,432,432),start=0,end=45,fill=(229,89,48),width=5)
    draw.text((256,345),'INDEX',font=ImageFont.truetype('C:/Windows/Fonts/consolab.ttf',30),fill=ink,anchor='mm')
    draw.text((256,375),'M.I.C.',font=ImageFont.truetype('C:/Windows/Fonts/consolab.ttf',16),fill=(156,170,155),anchor='mm')
    face.save(directory/'IndexFace.png')

if __name__=='__main__':build(Path(sys.argv[1]))
