"""Cut the witnessed natural-wind recordings together without changing playback speed."""
import shutil
import subprocess
import sys
from pathlib import Path

FFMPEG=shutil.which('ffmpeg') or 'D:/PSHAnalysisTools/python/Lib/site-packages/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v7.1.exe'
SHOTS=(
    ('Northern-grove-natural',1.0,2.0,(1280,720,80,40)),
    ('Spruce-spire-natural',.25,4.0,(800,450,322,270)),
    ('Yellow-iris-natural',1.0,2.5,(880,495,120,235)),
    ('Moonbells-natural',1.75,7.75,(1008,566,229,224)),
)

def main(folder):
    dest=folder/'closeups';dest.mkdir(exist_ok=True)
    args=[FFMPEG,'-hide_banner','-loglevel','error','-y']
    chains=[]
    for i,(name,start,length,crop) in enumerate(SHOTS):
        args+=['-ss',str(start),'-t',str(length),'-i',str(folder/(name+'.mp4'))]
        cut=':'.join(str(k) for k in crop)
        chains.append(f'[{i}:v]crop={cut},scale=1280:720:flags=lanczos,setsar=1,fps=24,setpts=PTS-STARTPTS[v{i}]')
    weave=''.join(f'[v{i}]' for i in range(len(SHOTS)))+f'concat=n={len(SHOTS)}:v=1:a=0,fps=24[v]'
    subprocess.run(args+['-filter_complex',';'.join(chains+[weave]),'-map','[v]','-an','-c:v','libx264','-preset','medium',
                         '-crf','16','-pix_fmt','yuv420p','-r','24','-fps_mode','cfr','-video_track_timescale','24000',
                         '-movflags','+faststart',str(dest/'Grove-wind.mp4')],check=True)
    subprocess.run([FFMPEG,'-v','error','-y','-ss','6.65','-i',str(folder/'Moonbells-natural.mp4'),
                    '-vf','crop=1008:566:229:224,scale=1280:720:flags=lanczos,setsar=1','-frames:v','1',
                    '-q:v','2',str(dest/'Moonbells-in-the-wind.jpg')],check=True)

if __name__=='__main__':main(Path(sys.argv[1]))
