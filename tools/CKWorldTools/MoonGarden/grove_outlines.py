"""Use leave-one-reference-out images to identify and track the visible needle and reed silhouettes."""
import json
import sys
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
from scipy import ndimage

def meanframe(folder,role,mode):
    pair=[np.asarray(Image.open(folder/f'{role}-outline-{mode}{s}.jpg'),dtype='f') for s in ('','-repeat')]
    return (pair[0]+pair[1])*.5

def outline(folder,role,mode,region):
    x,y,X,Y=region
    rgb=meanframe(folder,role,mode)[y:Y,x:X]
    empty=meanframe(folder,role,'empty')[y:Y,x:X]
    r,g,b=rgb.transpose(2,0,1)
    if role=='Spruce':
        mask=(g>b+1)&(g>r+2)&(r<53)&(np.abs(empty-rgb).max(axis=2)>8)
    else:
        mask=(g>b*.79)&(g>r+2)&(r<39)&(np.abs(empty-rgb).max(axis=2)>11)
    # Keep one connected shoot. This excludes passing petals, spray and exposed water.
    mask=ndimage.binary_closing(mask,iterations=1)
    labels,n=ndimage.label(mask)
    counts=np.bincount(labels.flatten());counts[0]=0
    return labels==counts.argmax()

def analyze(folder,role,region,band):
    masks=[outline(folder,role,mode,region) for mode in ('still','strong')]
    curves=[]
    for mask in masks:
        edge={}
        for y in range(band[0],band[1]+1):
            xs=np.flatnonzero(mask[y-region[1]])
            if len(xs)>2:edge[y]=(xs[0]+region[0],xs[-1]+region[0])
        curves.append(edge)
    rows=sorted(curves[0].keys() & curves[1].keys())
    deltas=np.asarray([np.subtract(curves[1][y],curves[0][y]) for y in rows])
    if len(deltas)<6:raise RuntimeError(f'{role}: insufficient silhouette: {len(deltas)}')
    return {'nativeReference':{'Spruce':'5902','Grass':'681C'}[role],
            'imageRegion':region,'rowBand':band,'validRows':len(rows),
            'medianLeftRightEdgeShiftPixels':np.median(deltas,axis=0).round(2).tolist(),
            'rightwardEdgeFraction':round(float((deltas>0).mean()),3),
            'foregroundPixelCounts':[int(s.sum()) for s in masks]}

if __name__=='__main__':
    folder=Path(sys.argv[1])
    values={'Spruce':analyze(folder,'Spruce',(795,445,1170,680),(500,577)),
            'Grass':analyze(folder,'Grass',(490,510,1035,710),(535,665))}
    (folder/'grove-silhouette-check.json').write_text(json.dumps(values,indent=2))
    print(values)
