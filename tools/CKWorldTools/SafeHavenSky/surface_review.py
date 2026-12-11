"""Verify the interior contact recordings and assemble the two in-game reels."""
import csv
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
from thunder_audio import FFMPEG

SUBJECTS={'Weather':'Precipitation court','Stone':'Rock slope','Roof':'Corrugated roof','Water':'Water’s edge'}
def review(out,contacts):
    shots=json.loads((out/'surface-shots.json').read_text())
    rows=list(csv.DictReader(contacts.open()))
    assert len(shots)==8
    results={}
    for m in ['Storm','Aurora']:
        seq=[s for s in shots if s['mode']==m]
        assert [s['view'] for s in seq]==list(SUBJECTS)
        for s in seq:
            key=s['view'];assert s['cell']['interior'] and s['cell']['name']=='Safe Haven precipitation court'
            assert s['weather']==('SafeHavenSkySquall' if m=='Storm' else 'SafeHavenSkyCycle')
            assert abs(s['hour']-(10.4 if m=='Storm' else 1.4))<.2
            if key=='Weather':continue
            base={'Stone':0x812,'Roof':0x813,'Water':0x814}[key]
            captured=[r for r in rows if r['lab']=='1' and s['start']<=float(r['time'])<=s['end'] and int(r['ref'])&0xffffff==base]
            hits=[r for r in captured if r['event'] in ('ripple','settle')]
            assert len(hits)>=2,(m,key)
            assert all((float(r['front'])>.5)==(m=='Storm') for r in hits)
            assert all(r['event']==('ripple' if key=='Water' else 'settle') for r in hits)
            z=[float(r['z']) for r in hits]
            slopes=[math.degrees(math.acos(min(1,float(r['nz'])))) for r in hits]
            if key=='Water':
                c=math.cos(.14);sn=math.sin(.14)
                for r in hits:
                    x,y=float(r['x'])-190,float(r['y'])+130
                    edge=225.28-max(abs(c*x-sn*y),abs(sn*x+c*y))
                    radius=float(r['lifeOrRadius'])
                    assert abs(float(r['z'])-9)<.02 and 0<=radius<=edge+.15,(m,r,edge)
            else:
                assert max(slopes)>10 and min(z)>-1
                poses=[r for r in captured if r['event']=='drawn']
                assert poses
                for pose in poses:
                    hits_for_fleck=[h for h in hits if h['index']==pose['index']]
                    hit=min(hits_for_fleck,key=lambda h:abs(float(h['time'])-float(pose['time'])))
                    normal_dot=sum(float(pose[k])*float(hit[k]) for k in ('nx','ny','nz'))
                    assert normal_dot>.998 and float(pose['lifeOrRadius'])<.45,(pose,hit)
            results[m+' '+key]={'impactsDuringShot':len(hits),'contactHeightRange':[round(min(z),2),round(max(z),2)],'maximumSlopeDegrees':round(max(slopes),1)}
        make_reel(out,m,seq)
    (out/'interior-acceptance.json').write_text(json.dumps(results,indent=2))
    print(json.dumps(results,indent=2))

def make_reel(out,mode,shots):
    def font(n,bold=False):return ImageFont.truetype('C:/Windows/Fonts/'+('segoeuib.ttf' if bold else 'segoeui.ttf'),n)
    with tempfile.TemporaryDirectory() as work:
        tmp=Path(work);segments=[]
        for i,s in enumerate(shots):
            img=Image.new('RGBA',(260,74),(12,19,21,213));d=ImageDraw.Draw(img)
            accent=(174,225,172) if mode=='Storm' else (172,218,237)
            d.rectangle((0,0,3,73),fill=accent)
            d.text((16,4),SUBJECTS[s['view']],font=font(24,True),fill='white')
            d.text((16,41),mode+'   /   Interior test',font=font(16),fill=accent)
            label=tmp/f'{i}.png';img.save(label)
            dest=tmp/f'{i}.mp4'
            subprocess.run([FFMPEG,'-loglevel','error','-y','-i',out/s['file'],'-i',label,'-filter_complex','[0:v][1:v]overlay=22:20[v]','-map','[v]','-map','0:a','-c:a','copy','-c:v','libx264','-preset','veryfast','-crf','16','-pix_fmt','yuv420p',dest],check=True)
            segments.append(dest)
        manifest=tmp/'edit.txt';manifest.write_text(''.join(f"file '{f.name}'\n" for f in segments))
        film=out/(mode+'-surface-landings.mp4')
        subprocess.run([FFMPEG,'-loglevel','error','-y','-f','concat','-safe','1','-i',manifest,'-c','copy','-movflags','+faststart',film],check=True)
        subprocess.run([FFMPEG,'-loglevel','error','-i',film,'-f','null','-'],check=True)

if __name__=='__main__':
    q=Path(sys.argv[1]).resolve();review(q,Path(sys.argv[2]) if len(sys.argv)>2 else q/'surface-contacts.csv')
