"""Make close-up contact sheets from timestamped game captures, keeping each camera crop fixed."""
import json
from pathlib import Path
import sys
from PIL import Image,ImageDraw,ImageFont
out=Path(sys.argv[1]).resolve();report=json.loads((out/'surface-tests.json').read_text())
dest=out/'close-ups';dest.mkdir(exist_ok=True)
regular=ImageFont.truetype('C:/Windows/Fonts/segoeui.ttf',18)
bold=ImageFont.truetype('C:/Windows/Fonts/seguisb.ttf',23)
width,height=390,290
sheet=Image.new('RGB',(width*3+48,3*(height+83)+24),(22,26,28));pen=ImageDraw.Draw(sheet)
for i,(kind,phase,times) in enumerate([
    ('Metal',('Hot pool','Molten droplets','Cooled scar'),(.25,1.0,7.0)),
    ('Flesh',('Contact','Rising vapor','Localized sear'),(.17,.82,1.85)),
    ('Concrete',('Contact','Dust','Spalled surface'),(.105,.36,7.0))]):
    folder=out/report['shots'][kind]['folder'];frames=sorted(folder.glob('*.jpg'),key=lambda f:float(f.stem))
    # Work in original screen pixels. Every frame in a row uses this exact crop.
    anchor={'Metal':(943,648),'Flesh':(1015,665),'Concrete':(925,610)}[kind]
    cx,cy=anchor;size={'Metal':(512,382),'Flesh':(685,510),'Concrete':(560,417)}[kind]
    box=(cx-size[0]//2,cy-size[1]//2,cx+size[0]//2,cy+size[1]//2)
    def crop(f):return Image.open(f).convert('RGB').crop(box).resize((width,height),Image.Resampling.LANCZOS)
    ypos=12+i*(height+83)
    pen.text((12,ypos),kind,font=bold,fill=(229,232,230))
    for j,(label,at) in enumerate(zip(phase,times)):
        frame=min(frames,key=lambda f:abs(float(f.stem)-at));x=12+j*(width+12)
        sheet.paste(crop(frame),(x,ypos+36));pen.text((x,ypos+height+40),f'{label}   {float(frame.stem):.2f} s',font=regular,fill=(203,212,212))
    if kind=='Metal':
        images=[crop(folder/'before.png')]+[crop(f) for f in frames]
        pts=[float(f.stem) for f in frames]
        ms=[450]+[max(40,round(1000*(b-a))) for a,b in zip(pts,pts[1:])]+[1200]
        images[0].save(dest/'Metal-drip.gif',save_all=True,append_images=images[1:],duration=ms,loop=0,disposal=2)
sheet.save(dest/'Meridian-impact-closeups.jpg',quality=96,subsampling=0)
