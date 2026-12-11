from pathlib import Path
from PIL import Image,ImageDraw
import numpy as np
H=Path(__file__).resolve().parent; G=H.parents[1]
files=list((G/'Data/Textures/RailwayTrackKit').glob('*_d.dds'))
sheet=Image.new('RGB',(1000,480))
for i,f in enumerate(files):
 d=Image.open(f).convert('RGB'); p=Image.open(H/'converted-source'/(f.stem+'.png')).convert('RGB')
 a=np.array(p.resize(d.size));b=np.array(d)
 print(f.name,'png',np.mean(a,axis=(0,1)).round(1).tolist(),'dds',np.mean(b,axis=(0,1)).round(1).tolist(),'maxerr',int(abs(a.astype(float)-b).max()))
 x=(i%5)*200;y=(i//5)*240
 sheet.paste(d.resize((200,200)),(x,y));ImageDraw.Draw(sheet).text((x+4,y+202),f.stem,fill='white')
sheet.save(H/'dds-diffuse-audit.png')
