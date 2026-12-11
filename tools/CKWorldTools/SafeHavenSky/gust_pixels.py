"""Locate physically tracked deposits in video frames using their green emission and camera projection."""
import math
import subprocess

import numpy as np
from scipy import ndimage, optimize, spatial


def calibration(out,shot,meta,holds):
    from thunder_audio import FFMPEG
    width,height=720,450
    period=3
    raw=subprocess.check_output([FFMPEG,'-loglevel','error','-i',out/shot['file'],'-vf',
                                'select=not(mod(n\\,72)),scale=720:450','-fps_mode','passthrough',
                                '-f','rawvideo','-pix_fmt','rgb24','-an','-'])
    frames=np.frombuffer(raw,np.uint8).reshape((-1,height,width,3))
    basis,project=projection(shot)
    data=[]
    for j,f in enumerate(frames):
        t=meta['startQpc']+period*j
        p=[[float(r[k]) for k in ("x","y","z")] for lo,hi,r in holds if lo+.15<t<hi-.15]
        if not p:continue
        r,g,b=f.astype('float32').transpose(2,0,1)
        contrast=g-ndimage.minimum_filter(g,5)
        score=np.minimum.reduce([g-r,g-b,contrast])
        blobs,_=ndimage.label((score>20)&(g>75)&(score==ndimage.maximum_filter(score,5)))
        pts=ndimage.center_of_mass(score,blobs,np.arange(1,blobs.max()+1))
        if pts:data.append((basis(p),spatial.cKDTree(np.array(pts)[:,::-1])))
    def matches(params, samples, spread):
        total=0.
        for points,tree in samples:
            a,d=project(points,*params)
            visible=(d>10)&(a[:,0]>5)&(a[:,0]<width-5)&(a[:,1]>5)&(a[:,1]<height-5)
            if np.any(visible):
                dist,_=tree.query(a[visible])
                total+=np.exp(-.5*(dist/spread)**2).sum()
        return total
    if len(data)<5:return None
    training=data[::2];check=data[1::2]
    fit=optimize.differential_evolution(lambda v:-matches(v,training,3),[(59,148),(380,790)],seed=22,popsize=10,tol=.001)
    if matches(fit.x,check,2)<5:return None
    return dict(eye=float(fit.x[0]),focal=float(fit.x[1]),validationMatches=round(float(matches(fit.x,check,2)),1))

def projection(shot):
    width,height=720,450
    x,y,z,yaw,pitch=shot['camera']
    yaw,pitch=map(math.radians,(yaw,pitch))
    def basis(points):
        v=np.asarray(points)-[x,y,z]
        return np.stack((v[:,0]*math.cos(yaw)-v[:,1]*math.sin(yaw),
                         v[:,0]*math.sin(yaw)+v[:,1]*math.cos(yaw),v[:,2]),axis=1)
    def project(points,eye,focal):
        side,heading,up=points.T
        up=up-eye
        ahead=heading*math.cos(pitch)-up*math.sin(pitch)
        scale=focal/np.maximum(ahead,1)
        return np.stack((width*.5+scale*side,height*.5-scale*(heading*math.sin(pitch)+up*math.cos(pitch))),axis=1),ahead
    return basis,project

def recorded_spots(out,shot,fit):
    from thunder_audio import FFMPEG
    width,height=720,450
    basis,project=projection(shot)
    # Sample the original video every half second. Check that the selected static
    # particles have a bright green core at the same place in successive frames.
    raw=subprocess.check_output([FFMPEG,'-loglevel','error','-i',out/shot['file'],'-vf',
                                'select=not(mod(n\\,12)),scale=720:450','-fps_mode','passthrough',
                                '-f','rawvideo','-pix_fmt','rgb24','-an','-'])
    frames=np.frombuffer(raw,np.uint8).reshape((-1,height,width,3))
    def spot(p,release):
        a,d=project(basis([p]),fit['eye'],fit['focal'])
        u,v=np.rint(a[0]).astype(int)
        if not (d[0]>8 and 6<u<width-6 and 6<v<height-6):return None
        strengths=[]
        for j in (int((release-.6)*2),int((release-1.1)*2)):
            if not 0<=j<len(frames):return None
            patch=frames[j,v-5:v+6,u-5:u+6].astype(float)
            r,g,b=patch.transpose(2,0,1)
            green=np.minimum(g-r,g-b)
            strengths.append(float(green.max()-np.median(green)))
        return (int(u),int(v),round(min(strengths),1))
    return spot
