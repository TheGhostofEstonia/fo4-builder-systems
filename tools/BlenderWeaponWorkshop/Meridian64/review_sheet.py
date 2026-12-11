"""Lay out actual studio renders and unretouched workbench crops at comparable size."""
from pathlib import Path
import sys
import json
from PIL import Image,ImageOps,ImageDraw,ImageFont
here=Path(__file__).resolve().parent
studio=here/'instrument-review';play=Path(sys.argv[1])
font=lambda size:ImageFont.truetype('C:/Windows/Fonts/segoeui.ttf',size)
bold=lambda size:ImageFont.truetype('C:/Windows/Fonts/seguisb.ttf',size)
rgb=(229,231,227)
sheet=Image.new('RGB',(1164,1104),(27,31,32))
pen=ImageDraw.Draw(sheet)
pen.text((20,11),'BLENDER',font=bold(23),fill=rgb)
pen.text((594,11),'FALLOUT 4   /   UPTAssetTest workbench',font=bold(23),fill=rgb)
source=Image.open(play/'workbench.png')
assert source.size==(1920,1200)
rows=[('Lagoon enamel','enamel',(820,254,1269,441)),('Brushed nickel','nickel',(598,272,894,416)),('Molded Bakelite','Bakelite',(1008,406,1292,668))]
for i,(label,name,box) in enumerate(rows):
    top=52+i*344
    pen.text((20,top),label,font=bold(23),fill=(191,209,204))
    left=Image.open(studio/('Blender-'+name+'.png')).convert('RGB')
    right=source.crop(box)
    # The workbench crops retain their native RGB values and aspect.
    for x,im in ((18,left),(592,right)):
        fitted=ImageOps.contain(im,(554,288),Image.Resampling.LANCZOS)
        sheet.paste(fitted,(x+(554-fitted.width)//2,top+36+(288-fitted.height)//2))
    pen.line((18,top+333,1144,top+333),fill=(70,78,78))
sheet.save(studio/'Meridian64-finishes.jpg',quality=95,subsampling=0)
# Find a captured frame that shows the colored shaft without relying on fixed capture latency.
import numpy as np
frames=sorted(play.glob('pulse-*.jpg'))
def score(path):
    im=np.asarray(Image.open(path).resize((480,300))).astype(int)
    r,g,b=im[95:240,180:370].transpose(2,0,1)
    return int(((b>130)&(b-g>56)&(r-g>30)).sum())
best=max(frames,key=score)
sheet=Image.new('RGB',(1280,302),(27,31,32));pen=ImageDraw.Draw(sheet)
for i,(frame,label) in enumerate([(best,'Violet pulse'),(play/'target-0.48.jpg','Molten impact'),(play/'target-2.4.jpg','Cooling'),(play/'target-3.8.jpg','Effect expired')]):
    im=Image.open(frame);im=ImageOps.fit(im,(312,246),centering=(.5,.51))
    sheet.paste(im,(4+i*320,4));pen.text((10+i*320,260),label,fill=rgb,font=bold(20))
sheet.save(studio/'Aurora-impact.jpg',quality=94)
if score(best)<20:raise AssertionError('Could not identify the beam in the capture')
print(best.name,score(best))
