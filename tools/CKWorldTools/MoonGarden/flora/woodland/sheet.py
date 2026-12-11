from pathlib import Path
import json
from PIL import Image,ImageDraw,ImageFont

here=Path(__file__).resolve().parent
specimens=json.loads((here/'manifest.json').read_text())
latin=['Hyacinthoides non-scripta','Primula vulgaris','Viola odorata','Anemone nemorosa','Allium ursinum',
       'Myosotis scorpioides','Iris pseudacorus','Filipendula ulmaria','Digitalis purpurea','Dryopteris filix-mas']
width=310;stride=width+12;row=width+66
out=Image.new('RGB',(5*stride+12,2*row+12),(27,34,32))
pen=ImageDraw.Draw(out)
font=ImageFont.truetype('C:/Windows/Fonts/seguisb.ttf',19)
italic=ImageFont.truetype('C:/Windows/Fonts/segoeuii.ttf',16)
for i,((key,info),name) in enumerate(zip(specimens.items(),latin)):
    x=12+i%5*stride;y=12+i//5*row
    with Image.open(here/'previews'/(key+'.jpg')) as im:
        out.paste(im.resize((width,width),Image.Resampling.LANCZOS),(x,y))
    pen.text((x+3,y+width+4),info['common'],font=font,fill=(240,238,218))
    pen.text((x+3,y+width+30),name,font=italic,fill=(179,199,179))
out.save(here/'Woodland-specimens.jpg',quality=95,subsampling=0)
