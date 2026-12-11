"""Find and extract photographed discharge frames from a real game recording."""
from pathlib import Path
import subprocess
import sys
import numpy as np
from PIL import Image,ImageDraw
from scipy.ndimage import minimum_filter
from collections import deque
FFMPEG=Path('D:/PSHAnalysisTools/python/Lib/site-packages/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v7.1.exe')

def extract(folder):
    movie=folder/'Lightning-front.mp4'
    proc=subprocess.Popen([FFMPEG,'-loglevel','error','-i',movie,'-vf','scale=360:224','-f','rawvideo','-pix_fmt','rgb24','-'],stdout=subprocess.PIPE)
    scored=[];history=deque(maxlen=12); i=0
    while raw:=proc.stdout.read(360*224*3):
        frame=np.frombuffer(raw,'uint8').reshape((224,360,3))
        history.append(frame)
        if len(history)==12:
            before,center,after=[history[j][:175].min(axis=2).astype('int16') for j in (0,5,11)]
            gain=center-np.maximum(before,after)
            # A bolt is much brighter than the sky on either side of the impulse.
            ridge=center-minimum_filter(center,size=(3,9))
            points=(gain>40)&(center>145)&(ridge>34)
            # Only keep stable-camera intervals, with a bright line extending over several rows.
            if points.any() and np.mean(np.abs(before-after))<8:
                score=float(points.any(axis=1).sum()*np.sqrt(points.sum()))
                scored.append((score,i-6))
        i+=1
    assert proc.wait()==0
    best=[]
    for score,idx in sorted(scored,reverse=True):
        if all(abs(idx-j)>30 for j in best):best.append(idx)
        if len(best)==6:break
    print('Frames',i,'candidate indices',best)
    if not best:return
    sheet=Image.new('RGB',(800,((len(best)+1)//2)*268));d=ImageDraw.Draw(sheet)
    # Desktop captures can contain VFR timing. Use the same decoded display
    # indices as the detector instead of seeking the compressed packet index.
    with Image.open(folder/'Sea-squall.jpg') as screenshot:ratio=screenshot.height/screenshot.width
    width,height=1440,round(1440*ratio/2)*2
    decoder=subprocess.Popen([FFMPEG,'-loglevel','error','-i',movie,'-vf',f'scale={width}:{height}','-f','rawvideo','-pix_fmt','rgb24','-'],stdout=subprocess.PIPE)
    j=0
    while raw:=decoder.stdout.read(width*height*3):
        if j in best:
            k=best.index(j)
            im=Image.frombytes('RGB',(width,height),raw)
            im.save(folder/f'Strike-{k+1}.jpg',quality=95,subsampling=0)
            im.thumbnail((400,250));x,y=(k%2)*400,(k//2)*268
            sheet.paste(im,(x,y));d.text((x+4,y+250),f'{k+1}    {j/24:.2f} s',fill='white')
        j+=1
    assert decoder.wait()==0 and j==i
    sheet.save(folder/'Strike-review.jpg')
if __name__=='__main__':extract(Path(sys.argv[1]).resolve())

