"""Follow individual flakes from stationary clusters to the lab pool and cut real-time excerpts."""
import csv
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path
from gust_pixels import calibration, recorded_spots
from surface_review import Image, ImageDraw, ImageFont, FFMPEG

def position(r):
    return [float(r[k]) for k in ('x','y','z')]

def form(r):
    return int(r['ref']) & 0xffffff

def traces(rows):
    resting, moving, completed = {}, {}, []
    for r in rows:
        event, i = r['event'], r['index']
        t = float(r['time'])
        if event == 'settle':
            resting[i] = r
            moving.pop(i, None)
        elif event == 'release':
            landing = resting.pop(i, None)
            if not landing or form(landing) != form(r) or math.dist(position(landing), position(r)) > .8:
                moving.pop(i, None)
                continue
            seconds = float(r['lifeOrRadius'])
            if seconds < 2.35 or not seconds-.2 <= t-float(landing['time']) <= seconds+2:
                moving.pop(i, None)
                continue
            # Deposits whose independently measured hold interval includes this release.
            moving[i] = dict(landing=landing, release=r, hold=seconds, path=[])
        elif event in ('slide', 'ledge', 'touchdown') and i in moving:
            moving[i]['path'].append(r)
        elif event in ('sweptRipple','ripple'):
            a = moving.pop(i, None)
            resting.pop(i, None)
            if event == 'sweptRipple' and a and form(r)==0x814 and abs(position(r)[2]-9)<.02 and float(r['lifeOrRadius'])>1:
                if t-float(a['release']['time'])<15 and any(e['event']=='slide' for e in a['path']):
                    completed.append(dict(**a, water=r))
    return completed

def hold_clusters(rows):
    # Reconstruct each hold backwards from its release. This excludes recycled and expired sprites.
    intervals = []
    landed = {}
    for r in rows:
        i = r['index']
        if r['event']=='settle':
            landed[i]=r
        elif r['event']=='release':
            s=landed.pop(i,None)
            if s and form(s)==form(r) and abs(float(r['time'])-float(s['time'])-float(r['lifeOrRadius']))<2:
                intervals.append((float(s['time']),float(r['time']),s))
        elif r['event'] in ('sweptRipple','ripple'):
            landed.pop(i,None)
    return intervals

def cut(out, mode, shots):
    with tempfile.TemporaryDirectory() as work:
        temp=Path(work)
        for i,s in enumerate(shots):
            badge=Image.new('RGBA',(330,65),(11,19,21,213))
            d=ImageDraw.Draw(badge)
            d.rectangle((0,0,3,65),fill='#b0e599')
            d.text((14,1),s['caption'],font=ImageFont.truetype('C:/Windows/Fonts/segoeuib.ttf',23),fill='white')
            d.text((14,36),f'{mode}   /   SafeHavenFallLab',font=ImageFont.truetype('C:/Windows/Fonts/segoeui.ttf',16),fill='#bed6bd')
            label=temp/f'{i}.png';badge.save(label)
            # Mark only the stationary deposit, then remove the mark before release.
            corners=Image.new('RGBA',(1440,900));pen=ImageDraw.Draw(corners)
            x,y=[int(v*2) for v in s['visiblePoint720']];r=17
            for sx in (-1,1):
                for sy in (-1,1):
                    edge=(x+sx*r,y+sy*r)
                    pen.line([(edge[0]-sx*7,edge[1]),edge,(edge[0],edge[1]-sy*7)],fill=(220,247,218,225),width=2)
            guide=temp/f'mark{i}.png';corners.save(guide)
            graph=f"[0:v][1:v]overlay=24:20[title];[title][2:v]overlay=0:0:enable='lt(t,{s['markerSeconds']})'[v]"
            subprocess.run([FFMPEG,'-loglevel','error','-y','-ss',str(s['inPoint']),'-i',out/s['source'],'-i',label,'-i',guide,
                            '-t',str(s['duration']),'-filter_complex',graph,'-map','[v]','-map','0:a',
                            '-c:a','aac','-b:a','192k','-c:v','libx264','-preset','veryfast','-crf','16','-pix_fmt','yuv420p',temp/f'{i}.mp4'],check=True)
        edit=temp/'edit.txt';edit.write_text("file '0.mp4'\nfile '1.mp4'\n")
        dest=out/(mode+'-gust-runoff.mp4')
        subprocess.run([FFMPEG,'-loglevel','error','-y','-f','concat','-safe','1','-i',edit,'-c','copy','-movflags','+faststart',dest],check=True)
        subprocess.run([FFMPEG,'-v','error','-i',dest,'-f','null','-'],check=True)

def review(out, probe):
    with probe.open() as stream:
        rows=[r for r in csv.DictReader(stream) if r.get('lifeOrRadius') and r.get('lab')=='1']
    completed=traces(rows)
    holds=hold_clusters(rows)
    assert not any(form(r)==0x14 for r in rows if r['event']=='settle'), 'Player capsule collected deposits'
    shots=json.loads((out/'gust-shots.json').read_text())
    def timing(shot):
        return json.loads((out/(Path(shot['file']).stem+'-capture.json')).read_text())
    fits=[calibration(out,s,timing(s),holds) for s in shots if s['view']=='Bank']
    fit=max((f for f in fits if f),key=lambda f:f['validationMatches'])
    results={}
    for mode in ('Storm','Aurora'):
        parts=[]
        for shot in [s for s in shots if s['mode']==mode]:
            assert shot['cell']['interior'] and shot['cell']['name']=='Safe Haven precipitation court'
            assert shot['weather']==('SafeHavenSkySquall' if mode=='Storm' else 'SafeHavenSkyCycle')
            assert abs(shot['hour']-(10.4 if mode=='Storm' else 1.4))<.2
            stem=Path(shot['file']).stem
            meta=json.loads((out/(stem+'-capture.json')).read_text())
            begin=meta['startQpc'];end=begin+meta['seconds']
            assert meta['repeatedFrames']<meta['seconds']*meta['fps']*.05
            roof=shot['view']=='Eave'
            target=0x813 if roof else 0x815
            locate=recorded_spots(out,shot,fit)
            paths=[]
            for a in completed:
                r,w=a['release'],a['water']
                if form(r)!=target or not begin+2<float(r['time'])<float(w['time'])<end-1:continue
                if (abs(float(r['front']))>.3)!=(mode=='Storm'):continue
                if roof and not any(e['event']=='ledge' for e in a['path']):continue
                p,q=position(r),position(w)
                if p[2]-q[2]<(35 if roof else 2) or math.dist(p,q)<(55 if roof else 7):continue
                cluster_time=float(r['time'])-.45
                cluster=sum(1 for lo,hi,h in holds if lo<=cluster_time<=hi and form(h)==target and math.dist(position(h),p)<42)
                pixel=locate(p,float(r['time'])-begin)
                if pixel is None or pixel[2]<17:continue
                aim=(118,92,139) if roof else (11,-161,30)
                score=min(cluster,8)*2 - math.dist(p,aim)*(.08 if roof else .24)
                paths.append((score+.035*pixel[2],cluster,a,pixel))
            assert paths, (mode,shot['view'],'No continuous recorded runoff from this surface')
            _,cluster,a,pixel=max(paths,key=lambda v:v[0]);r,w=a['release'],a['water']
            hold=float(r['time'])-max(begin,float(a['landing']['time']))
            start=max(0,float(r['time'])-begin-min(hold,4.0))
            stop=min(end-begin,max(start+10.,float(w['time'])-begin+1.6))
            parts.append(dict(caption='Across the roof and eave' if roof else 'Stone bank into water',source=shot['file'],
                              inPoint=round(start,3),duration=round(stop-start,3),flake=int(r['index']),
                              markerSeconds=round(min(3.,float(r['time'])-begin-start-.25),2),
                              visiblePoint720=list(pixel[:2]),measuredGreenContrast=pixel[2],initialSurface=hex(target),waterSurface=hex(form(w)),releasePosition=position(r),waterPosition=position(w),
                              holdSeconds=round(a['hold'],2),travelSeconds=round(float(w['time'])-float(r['time']),2),
                              neighboringDepositsWithin42Units=cluster,visibleRunoffsCheckedDuringTake=len(paths),
                              ledgeEvents=sum(e['event']=='ledge' for e in a['path']),
                              slopeDegrees=round(math.degrees(math.acos(min(1,float(r['nz'])))),1),
                              rippleRadius=round(float(w['lifeOrRadius']),2)))
        assert len(parts)==2 and max(s['neighboringDepositsWithin42Units'] for s in parts)>=3,(mode,parts)
        results[mode]=parts
        cut(out,mode,parts)
    (out/'gust-acceptance.json').write_text(json.dumps(results,indent=2))
    print(json.dumps(results,indent=2))

if __name__=='__main__':
    out=Path(sys.argv[1]).resolve()
    review(out,Path(sys.argv[2]) if len(sys.argv)>2 else out/'surface-contacts.csv')
