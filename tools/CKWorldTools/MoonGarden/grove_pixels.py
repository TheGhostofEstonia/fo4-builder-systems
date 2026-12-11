"""Verify optical tip movement against a projection of the native still/strong world poses."""
from pathlib import Path
import json
import math
import sys
import numpy as np
from PIL import Image
from scipy import signal
from grove_capture import CAMERAS

def project(world,camera,width,height):
    x,y,z,yaw,pitch=camera
    heading,pitch=math.radians(yaw),math.radians(pitch)
    v=np.asarray(world)-[x,y,z+134.]
    h=v[0]*math.sin(heading)+v[1]*math.cos(heading)
    side=v[0]*math.cos(heading)-v[1]*math.sin(heading)
    forward=h*math.cos(pitch)-v[2]*math.sin(pitch)
    up=h*math.sin(pitch)+v[2]*math.cos(pitch)
    return np.array([width/2,height/2])+.76*width*np.array([side,-up])/forward

def compare(out,role,result):
    ims=[np.asarray(Image.open(out/f'{role}-{m}.jpg').convert('L'),dtype='f') for m in
         ('still','still-repeat','strong','strong-repeat')]
    rest=(ims[0]+ims[1])/2;gust=(ims[2]+ims[3])/2
    height,width=rest.shape;cam=CAMERAS[role]
    tip=np.array(result['tip']['stillPosition']);origin=project(tip,cam,width,height)
    expected=project(tip+result['tip']['strongMinusStillXYZ'],cam,width,height)-origin
    # Match textured shoot/leaf patches in the immediate neighborhood. A second held-rest
    # frame rejects unstable reflections and screen particles before comparison.
    measurements=[]
    for cy in np.arange(origin[1]-65,origin[1]+66,10):
        for cx in np.arange(origin[0]-65,origin[0]+66,10):
            x,y=int(cx),int(cy);r=8
            if not (r+100<x<width-r-100 and r+80<y<height-r-80):continue
            templ=rest[y-r:y+r+1,x-r:x+r+1];center=templ-templ.mean()
            std=templ.std()
            if std<1:continue
            if abs(ims[0][y-r:y+r+1,x-r:x+r+1]-ims[1][y-r:y+r+1,x-r:x+r+1]).mean()>1.4:continue
            pad=min(95,max(10,int(np.ceil(np.max(abs(expected))))+9))
            crop=gust[y-r-pad:y+r+pad+1,x-r-pad:x+r+pad+1]
            dot=signal.correlate(crop,center,mode='valid',method='fft')
            count=templ.size;filt=np.ones(templ.shape,'f')/count
            mean=signal.correlate(crop,filt,mode='valid',method='fft')
            variance=np.maximum(0,signal.correlate(crop*crop,filt,mode='valid',method='fft')-mean*mean)
            corr=dot/np.maximum(count*std*np.sqrt(variance),1e-4)
            iy,ix=np.unravel_index(np.argmax(corr),corr.shape)
            delta=np.array([ix-pad,iy-pad]);score=float(corr[iy,ix])
            if score>.70 and np.linalg.norm(delta)>1.5 and score>corr[pad,pad]+.055:
                measurements.append((x,y,int(delta[0]),int(delta[1]),score))
    matches=[m for m in measurements if np.dot(m[2:4],expected)>0 and
             np.linalg.norm(np.array(m[2:4])-expected)<max(7.,np.linalg.norm(expected)*.40)]
    return {'nativeTipApproxImageXY':origin.round(1).tolist(),'expectedDeltaPixels':expected.round(2).tolist(),
            'coherentMatches':len(matches),'independentMovingPatches':len(measurements),
            'medianObservedDeltaPixels':np.median([m[2:4] for m in matches],axis=0).tolist() if matches else None,
            'bestMatchXYDeltaAndCorrelation':max(matches,key=lambda m:m[4]) if matches else None}

if __name__=='__main__':
    out=Path(sys.argv[1]);report=json.loads((out/'grove-wind-verification.json').read_text())
    result={role:compare(out,role,r) for role,r in report['subjects'].items()}
    (out/'grove-pixel-check.json').write_text(json.dumps(result,indent=2));print(result)
