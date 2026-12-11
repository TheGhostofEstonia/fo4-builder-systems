"""Prepare near and distant game thunder from the installed Bethesda sound archive."""
import subprocess,tempfile,wave
from pathlib import Path
import numpy as np
from weather import GAME,STAGE
from ba2_assets import read_asset
FFMPEG=Path('D:/PSHAnalysisTools/python/Lib/site-packages/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v7.1.exe')
def bake():
    from scipy.signal import butter,sosfilt
    out=STAGE/'Sound/FX/SafeHavenSky';out.mkdir(parents=True,exist_ok=True)
    for near in (True,False):
        name='Near' if near else 'Distant'
        part='radstorm_hi_02' if near else 'distant_lo_03'
        path='sound/fx/amb/lightningthunder/amb_weather_thunder_'+part+'.xwm'
        with tempfile.TemporaryDirectory() as tmp:
            src=Path(tmp)/'thunder.xwm';src.write_bytes(read_asset(GAME/'Data/Fallout4 - Sounds.ba2',path))
            raw=subprocess.check_output([FFMPEG,'-loglevel','error','-i',src,'-f','f32le','-ac','2','-ar','44100','-'])
        samples=np.frombuffer(raw,'<f4').reshape(-1,2).copy()
        energy=np.max(np.abs(samples[:len(samples)//441*441].reshape(-1,441,2)),axis=(1,2))
        onset=np.flatnonzero(energy>energy.max()*(.10 if near else .08))[0]
        samples=samples[max(0,(onset-1)*441):][:int((4.8 if near else 6.4)*44100)]
        samples=sosfilt(butter(3,5700 if near else 1600,fs=44100,output='sos'),samples,axis=0)
        samples*=.78/np.max(np.abs(samples))
        samples[:220]*=np.linspace(0,1,220)[:,None];samples[-8820:]*=np.linspace(1,0,8820)[:,None]
        with wave.open(str(out/(name+'.wav')),'wb') as wav:
            wav.setparams((2,2,44100,0,'NONE','not compressed'));wav.writeframes((samples*32767).astype('<i2').tobytes())
        print(name,len(samples)/44100)
if __name__=='__main__':bake()

