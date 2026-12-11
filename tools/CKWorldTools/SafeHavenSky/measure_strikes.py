"""Match played thunder to its installed samples and measure the flash in the recorded picture."""
import json,re,subprocess,sys
from pathlib import Path
import numpy as np
from scipy import signal
from scipy.io import wavfile
from thunder_audio import FFMPEG,STAGE

def audio_matches(out,stem):
    fs,stereo=wavfile.read(out/(stem+'-game.wav'));dst=8000
    def band(samples,rate):
        m=np.mean(samples.astype('float32'),axis=1)
        from math import gcd
        g=gcd(dst,rate);m=signal.resample_poly(m,dst//g,rate//g)
        return signal.sosfilt(signal.butter(3,(65,2550),btype='bandpass',fs=dst,output='sos'),m)
    recorded=band(stereo,fs)
    matches=[]
    for name in ('Near','Distant'):
        sr,orig=wavfile.read(STAGE/'Sound/FX/SafeHavenSky'/(name+'.wav'));ref=band(orig,sr)[:int(1.40*dst)]
        energy=np.r_[0,np.cumsum(recorded**2)]
        rms=np.sqrt(np.maximum(energy[len(ref):]-energy[:-len(ref)],1)*np.sum(ref**2))
        corr=signal.correlate(recorded,ref,mode='valid',method='fft')/rms
        peaks,_=signal.find_peaks(corr,height=.14,distance=dst*4)
        print(name,'peak',round(float(np.max(corr)),3),'at',round(np.argmax(corr)/dst,3))
        matches.extend(dict(kind=name,audio=float(p/dst),similarity=round(float(corr[p]),3)) for p in peaks)
    return sorted(matches,key=lambda m:m['audio'])

def video_frames(out,stem):
    proc=subprocess.Popen([FFMPEG,'-loglevel','error','-i',out/(stem+'.mp4'),'-an','-vf','scale=240:150','-pix_fmt','rgb24','-f','rawvideo','-'],stdout=subprocess.PIPE)
    frames=[]
    while raw:=proc.stdout.read(240*150*3):
        frames.append(np.frombuffer(raw,'uint8').reshape((150,240,3)).mean(axis=2,dtype='float32'))
    assert proc.wait()==0
    return np.array(frames)

def measure(out,stem='Radioactive-storm'):
    audio=audio_matches(out,stem);v=video_frames(out,stem);fps=24
    log=out/'strike-timing.log'
    if not log.exists():
        pap=Path.home()/'Documents/My Games/Fallout4/Logs/Script/Papyrus.0.log'
        log.write_text('\n'.join(l for l in pap.read_text(encoding='utf-8-sig',errors='replace').splitlines() if 'SafeHavenSky flash t=' in l or 'SafeHavenSky thunder t=' in l))
    strikes=[]
    pending=None
    for line in log.read_text().splitlines():
        m=re.search(r'flash t=([\d.]+) d=([\d.]+) delay=([\d.]+)',line)
        if m:
            pending=tuple(map(float,m.groups()))
            continue
        m=re.search(r'thunder t=([\d.]+) id=\d+ d=([\d.]+)',line)
        if m and pending and abs(float(m[2])-pending[1])<.1:
            strikes.append((*pending,float(m[1])))
            pending=None
    # Align the actual engine playback calls to the WAV. The distance law gives
    # a scheduled arrival, but the VM and the audio mixer add variable latency.
    def candidates(e):
        return [s for s in strikes if (s[1]>5700)==(e['kind']=='Distant')]
    offsets=[s[3]-e['audio'] for e in audio for s in candidates(e)]
    if offsets:
        def loss(off):
            return sum(min([3,*[abs(e['audio']+off-s[3]) for s in candidates(e)]]) for e in audio)
        off=min(offsets,key=loss)
    for e in audio:
        end=int(e['audio']*fps)
        start=max(13,end-65)
        if offsets and candidates(e):
            t,d,delay,played=min(candidates(e),key=lambda s:abs(e['audio']+off-s[3]))
            if abs(e['audio']+off-played)<.35:
                e.update(distance=round(d,1),scheduledDelay=round(delay,3))
                # Search for a visible flash around its emission. This excludes
                # an unrelated change of camera bearing earlier in the recording.
                estimate=e['audio']-(played-t)
                start=max(start,int((estimate-.25)*fps))
                end=min(end,int((estimate+.40)*fps))
        if start>=end:continue
        samples=[]
        for i in range(start,min(end+2,len(v))):
            ref=np.median(v[i-10:i-4:2],axis=0);change=v[i]-ref
            # Camera cuts alter texture and brightness in both directions. A flash
            # brightens both terrain and sky together, then goes back to baseline.
            if i+14>=len(v):continue
            post=np.median(v[i+10:i+15:2],axis=0)
            gain=np.minimum(change,v[i]-post)
            ground=float(np.mean(np.maximum(0,gain[118:,35:205])))
            sky=float(np.mean(np.maximum(0,gain[13:95,25:215])))
            score=ground+.58*sky
            samples.append((score,i,ground,sky))
        if not samples:continue
        top=max(samples)
        # Report first distinct illuminated frame, not the plateau's brightest frame.
        onset=top[1]
        while onset>start:
            prev=samples[onset-start-1]
            if prev[0]<max(2,top[0]*.37):break
            onset-=1
        e.update(flash=round(onset/fps,3),peakFrame=top[1],delay=round(e['audio']-onset/fps,3),groundGain=round(top[2],2),skyGain=round(top[3],2))
    (out/(stem+'-measurements.json')).write_text(json.dumps(audio,indent=2))
    print(json.dumps(audio,indent=1))
if __name__=='__main__':measure(Path(sys.argv[1]).resolve())

