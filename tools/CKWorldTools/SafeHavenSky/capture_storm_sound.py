"""Capture actual game pixels and the matching Fallout-only WASAPI stream on one QPC timeline."""
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import re
import subprocess
import sys
import time
from PIL import Image,ImageGrab
from observe import capture,HERE
from thunder_audio import FFMPEG

LOG=Path.home()/'Documents/My Games/Fallout4/Logs/Script/Papyrus.0.log'
ARM=re.compile(r'SafeHavenSky front approaching bearing=([\d.]+) color=(\d+) radius=([\d.]+)')
def record(t,stem,seconds,track=False):
    c=t.client;out=t.out
    xy=wintypes.POINT();rect=wintypes.RECT();t.user.GetClientRect(t.window,ctypes.byref(rect));t.user.ClientToScreen(t.window,ctypes.byref(xy))
    box=(xy.x,xy.y,xy.x+rect.right,xy.y+rect.bottom)
    fps=24;w=1440;h=round(w*rect.bottom/rect.right/2)*2
    rawvideo=out/(stem+'-picture.mp4');sound=out/(stem+'-game.wav')
    start=time.perf_counter()+1.3
    picture=subprocess.Popen([HERE/'build/game_frames.exe',str(t.window),c.instance.split('-')[0],str(start),str(seconds),str(fps),str(w),str(h)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW)
    proc=subprocess.Popen([str(FFMPEG),'-loglevel','error','-y','-f','rawvideo','-pix_fmt','bgr0','-s',f'{w}x{h}','-r',str(fps),'-i','-','-an','-c:v','libx264','-preset','veryfast','-crf','16','-pix_fmt','yuv420p',str(rawvideo)],stdin=picture.stdout,creationflags=subprocess.CREATE_NO_WINDOW)
    picture.stdout.close()
    audio=subprocess.Popen([HERE/'build/game_audio.exe',c.instance.split('-')[0],str(start),str(seconds),sound],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
    last=None;nextLog=0;observed=[]
    try:
        while picture.poll() is None:
            if track and time.perf_counter()>=nextLog:
                nextLog=time.perf_counter()+.35
                with LOG.open('rb') as f:
                    f.seek(max(0,f.seek(0,2)-80000))
                    lines=f.read().decode('utf-8','replace')
                events=list(ARM.finditer(lines))
                if events and events[-1][0]!=last:
                    last=events[-1][0];yaw,_,radius=map(float,events[-1].groups())
                    c.console(f'player.setangle z {yaw}');c.console(f'player.setangle x {-7 if radius<3100 else -8}')
                    observed.append(dict(t=round(time.perf_counter()-start,3),bearing=yaw,radius=radius))
            time.sleep(.10)
        stats=picture.stderr.read().decode().strip()
        if picture.returncode:raise RuntimeError('Frame sampler exited '+str(picture.returncode)+': '+stats)
        repeats=int(stats.split('duplicates=')[-1])
        if proc.wait(timeout=20):raise RuntimeError('Video encoding failed')
        output=audio.communicate(timeout=10)[0].decode()
        print(output,flush=True)
        if audio.returncode:raise RuntimeError('Game audio capture failed: '+output)
        subprocess.run([FFMPEG,'-loglevel','error','-y','-i',rawvideo,'-i',sound,'-c:v','copy','-c:a','aac','-b:a','224k','-movflags','+faststart',out/(stem+'.mp4')],check=True)
        (out/(stem+'-capture.json')).write_text(json.dumps(dict(process=c.instance,startQpc=start,seconds=seconds,fps=fps,repeatedFrames=repeats,observations=observed,wasapi=output.strip()),indent=2))
    finally:
        if picture.poll() is None:picture.kill();picture.wait()
        if proc.poll() is None:proc.kill();proc.wait()
        if audio.poll() is None:audio.kill();audio.wait()

def run(out):
    t=capture.Capture(out);c=t.client
    assert (c.call('inspect',kind='scene').get('worldspace') or {}).get('editorId')=='000UPT'
    c.console('set gamehour to 10.4');c.console('set timescale to 1');c.console('fov 91')
    t.face(2048,2048,12,0,-12);c.console('tm')
    try:
        time.sleep(2);record(t,'Radioactive-storm',94,True)
        c.console('set gamehour to 1.4');c.console('player.setangle z 2');c.console('player.setangle x 3')
        time.sleep(8);t.frame('Auroral-groundfall');record(t,'Auroral-groundfall',9)
    finally:
        c.console('tm');c.console('set timescale to 20')
if __name__=='__main__':run(Path(sys.argv[1]).resolve())

