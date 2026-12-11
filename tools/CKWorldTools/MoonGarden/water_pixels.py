"""Measure signed downstream image motion from fixed in-game river recordings."""
import argparse
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import numpy as np
from scipy import ndimage,signal
sys.path.insert(0,str(Path(__file__).resolve().parent/'landscape'))
from garden import east_x,west_x

FFMPEG=shutil.which('ffmpeg') or 'D:/PSHAnalysisTools/python/Lib/site-packages/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v7.1.exe'
W,H=720,450
# These masks exclude the vegetation, magical petal lane, horizon and HUD.
REGIONS={'West':(.10,.52,.86,.81),'East':(.05,.12,.50,.80)}

def unproject(px,py,cam):
    x,y,z,yaw,pitch=cam
    yaw,pitch=np.radians([yaw,pitch]);f=.76*W
    ray=[math.sin(yaw)*math.cos(pitch)+math.cos(yaw)*(px-W/2)/f+math.sin(yaw)*math.sin(pitch)*(H/2-py)/f,
         math.cos(yaw)*math.cos(pitch)-math.sin(yaw)*(px-W/2)/f+math.cos(yaw)*math.sin(pitch)*(H/2-py)/f,
         -math.sin(pitch)+math.cos(pitch)*(H/2-py)/f]
    return np.array([x,y,z+134.])+np.array(ray)*((-41.1-(z+134.))/ray[-1])

def screen(q,cam):
    x,y,z,yaw,pitch=cam;raw=q-[x,y,z+134.]
    yaw,pitch=np.radians([yaw,pitch]);h=raw[0]*math.sin(yaw)+raw[1]*math.cos(yaw)
    side=raw[0]*math.cos(yaw)-raw[1]*math.sin(yaw)
    return np.array([W/2,H/2])+.76*W*np.array([side,-(h*math.sin(pitch)+raw[2]*math.cos(pitch))])/(h*math.cos(pitch)-raw[2]*math.sin(pitch))

def trace(folder,role):
    stem=role+'-water';cam=json.loads((folder/(stem+'.json')).read_text())['camera']
    args=[FFMPEG,'-hide_banner','-v','error','-i',str(folder/(stem+'.mp4')),'-vf',f'fps=8,scale={W}:{H}',
          '-an','-f','rawvideo','-pix_fmt','rgb24','-']
    frames=np.frombuffer(subprocess.check_output(args),dtype='u1').reshape(-1,H,W,3)
    curve={'East':east_x,'West':west_x}[role]
    a,b,c,d=REGIONS[role];radius=9;pad=21
    samples=[];skipped=0
    for k in range(2,len(frames)-1,4):
        prev,after=frames[k:k+2].astype('f')
        # Reductions of small flickering diffraction texture leave the larger moving crests.
        first=ndimage.gaussian_filter(prev[:,:,1],.8);second=ndimage.gaussian_filter(after[:,:,1],.8)
        for y in range(int(b*H),int(d*H),22):
            for x in range(int(a*W),int(c*W),26):
                world=unproject(x,y,cam);localY=world[1]/70
                slope=(curve(localY+.05)-curve(localY-.05))/.1
                tangent=np.array([slope,1,0]);tangent/=np.linalg.norm(tangent)
                speed=screen(world+tangent*70/8,cam)-[x,y]
                block=prev[y-radius:y+radius+1,x-radius:x+radius+1]
                if (block.max(axis=2)>144).mean()>.04:continue
                pat=first[y-radius:y+radius+1,x-radius:x+radius+1];v=pat.std()
                if v<1.6:continue
                search=second[y-radius-pad:y+radius+pad+1,x-radius-pad:x+radius+pad+1]
                mean=ndimage.uniform_filter(search.astype('d'),2*radius+1)[radius:-radius,radius:-radius]
                sq=ndimage.uniform_filter(search.astype('d')**2,2*radius+1)[radius:-radius,radius:-radius]
                corr=signal.correlate(search,pat-pat.mean(),mode='valid',method='fft')/np.maximum(np.sqrt(np.maximum(0,sq-mean*mean))*v*pat.size,.001)
                iy,ix=np.unravel_index(np.argmax(corr),corr.shape);m=corr[iy,ix]
                if m<.65 or abs(iy-pad)==pad or abs(ix-pad)==pad:skipped+=1;continue
                delta=np.array([ix-pad,iy-pad]);down=float(delta@speed/np.linalg.norm(speed));rate=float(down/np.linalg.norm(speed));cross=float(abs(np.linalg.det(np.array([delta,speed])))/np.linalg.norm(speed))
                samples.append((down,rate,cross,float(m),x,y,k))
    if len(samples)<20:raise ValueError(f'Insufficient textured water in {role}: {len(samples)}')
    results=np.array(samples);down,rate,cross=results[:,:3].T
    return {'samples':len(samples),'skippedLowCoherence':skipped,'frameWidth':W,'frameLagSeconds':.125,
            'medianDownstreamPixels':round(float(np.median(down)),3),'medianDownstreamMetresPerSecondApprox':round(float(np.median(rate)),3),
            'downstreamByAtLeastOnePixelFraction':round(float(np.mean(down>.8)),3),'upstreamByAtLeastOnePixelFraction':round(float(np.mean(down<-.8)),3),
            'stationaryWithinOnePixelFraction':round(float(np.mean((np.abs(down)<=.8)&(cross<=.8))),3),
            'downstream72PercentileMetresPerSecondApprox':round(float(np.percentile(rate,72)),3),
            'normalizedCorrelationMedian':round(float(np.median(results[:,3])),3),'regionFraction':REGIONS[role]}

def run(folder):
    results={name:trace(folder,name) for name in REGIONS}
    (folder/'water-visible-flow.json').write_text(json.dumps(results,indent=2));print(json.dumps(results,indent=2))
if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('folder',type=Path);run(ap.parse_args().folder)
