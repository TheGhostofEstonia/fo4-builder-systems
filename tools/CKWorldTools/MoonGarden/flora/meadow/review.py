"""Pair editable-scene renders at two scales for each species."""
import json
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont

here=Path(__file__).resolve().parent
rows=json.loads((here/'references.json').read_text())['species']
font=ImageFont.truetype('C:/Windows/Fonts/segoeui.ttf',19)
italic=ImageFont.truetype('C:/Windows/Fonts/segoeuii.ttf',17)
names=['Common daisy','Oxeye daisy','Field poppy','Cornflower','Red clover','Meadow buttercup','Yarrow',"Bird’s-foot trefoil",'Common knapweed','Cowslip']
for page in range(2):
    sheet=Image.new('RGB',(1256,1390),(30,36,36));pen=ImageDraw.Draw(sheet)
    for q in range(5):
        i=page*5+q
        x=(q%2)*620+8;y=(q//2)*460+7
        species=rows[i]['species'];stem=''.join(t.title() for t in species.split())
        pen.text((x+4,y),names[i],font=font,fill=(245,244,235))
        pen.text((x+4,y+29),species,font=italic,fill=(181,193,179))
        for col,what in enumerate(('Habit','Flower')):
            im=Image.open(here/'views'/(stem+what+'.jpg'))
            im=im.resize((302,283),Image.Resampling.LANCZOS)
            sheet.paste(im,(x+col*306,y+66))
    # Crop unused vertical and right border while respecting page alignment.
    sheet.crop((0,0,1245,1280)).save(here/f'Meadow-{page+1}.jpg',quality=95,subsampling=0)
