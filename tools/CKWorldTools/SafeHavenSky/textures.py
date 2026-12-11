"""Bake periodic hemispheric panoramas and the two weather FX masks."""
from pathlib import Path
import tempfile
import subprocess
import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
TEX = HERE / 'stage/Data/Textures/SafeHavenSky'
CONVERT = HERE.parents[1] / 'TextureWorkshop/materials49/tools/texconv.exe'


from sky_photography import photograph
from cloud_volume import bake as shelf_cloud


def weather_mask(fog):
    w, h = (1024, 256) if fog else (2048, 512)
    x = 2*np.pi*np.arange(w)[None,:]/w
    v = np.linspace(0,1,h)[:,None]
    if fog:
        # Multi-scale periodic Fourier field makes ragged banks with clear gaps.
        body = .28+.1*np.sin(x*3+.4)+.065*np.sin(x*7-1.6)+.025*np.sin(17*x+v*5)
        grain = np.clip(.36+.24*np.sin(4*x-2*v)+.21*np.sin(7*x+4*v)+.13*np.cos(21*x-11*v)+.08*np.sin(38*x+17*v),0,1)
        a = np.exp(-((v-body)/(.14+.035*np.cos(5*x)))**2)*grain
        rgb = np.broadcast_to(np.array([157,182,174]),(h,w,3))
    else:
        bend=.12+.05*np.sin(3*x)+.025*np.cos(7*x)
        altitude=np.maximum(v-bend,0)
        ray=.52+.19*np.sin(43*x+.8*np.sin(7*x)+1.4*v)+.13*np.cos(103*x+2*np.sin(9*x)-v)+.10*np.sin(163*x+12*np.cos(3*x))+.06*np.cos(313*x+2*v)
        veil=(.62+.23*np.cos(2*x-.7)+.13*np.sin(5*x)) * np.exp(-altitude/(.15+.09*(.5+.5*np.cos(9*x))))
        a=ray*veil*np.clip((v-bend+.034)/.034,0,1)*np.clip((1-v)/.15,0,1)
        p=np.clip((v-.14)/.42,0,1)
        rgb=(1-p[...,None])*np.array([105,255,158])+p[...,None]*np.array([152,124,226])
        rgb=np.broadcast_to(rgb,(h,w,3))
    a*=np.clip(v/.035,0,1)*np.clip((1-v)/.08,0,1)
    return Image.fromarray(np.uint8(np.clip(np.dstack((rgb,255*a)),0,255)))


def scud():
    from scipy.ndimage import gaussian_filter
    rng=np.random.default_rng(1974)
    y,x=np.mgrid[0:256,0:1024]
    field=np.zeros_like(x,dtype=float)
    for sy,sx,amp in [(22,56,.50),(9,20,.26),(4,9,.14),(1.6,3,.07)]:
        noise=gaussian_filter(rng.normal(size=x.shape),(sy,sx),mode='wrap')
        field+=amp*(noise-noise.mean())/noise.std()
    edge=np.sin(np.pi*y/255)**1.4
    opacity=edge*np.clip((field+.17)*.9,0,1)
    body=np.clip(.45+.19*field-.13*y/255,0,1)
    rgb=np.dstack((40+79*body,48+84*body,63+90*body))
    return Image.fromarray(np.uint8(np.dstack((rgb,255*opacity))))


def discharge():
    x=np.linspace(-1,1,128)[None,:]
    alpha=.85*np.exp(-15*np.abs(x))+.15*np.exp(-4*x*x)
    pixels=np.full((16,128,4),255,dtype='uint8')
    pixels[:,:,3]=np.uint8(255*alpha*np.clip((1-np.abs(x))*8,0,1))
    return Image.fromarray(pixels)


def suspended_masks():
    from scipy.ndimage import gaussian_filter
    rng=np.random.default_rng(413)
    y,x=np.mgrid[-1:1:512j,-1:1:512j]
    grain=np.zeros_like(x)
    for radius,weight in ((44,.44),(17,.24),(7,.16),(2.5,.075)):
        a=gaussian_filter(rng.normal(size=x.shape),radius)
        grain+=weight*(a-a.mean())/a.std()
    def rgba(alpha):
        pix=np.full((*x.shape,4),255,dtype='uint8')
        pix[:,:,3]=np.uint8(255*np.clip(alpha,0,1))
        return Image.fromarray(pix)
    edge=np.clip(1-x*x-y*y,0,1)
    cloud=rgba(edge**1.7*np.clip(.37+.25*grain,0,1))
    mist=rgba(np.clip(1-x*x,0,1)**2*np.exp(-((y-.18*np.sin(4*x)-.12*grain)/.39)**2)*np.clip(.46+.40*grain,0,1)*edge)
    core=np.exp(-(x*x/.052+y*y/.14)*4)
    flake=rgba((core+.46*np.exp(-(x*x+y*y)*13))*edge).resize((64,64),Image.Resampling.LANCZOS)
    return dict(CloudCharge=cloud,MistBank=mist,Flake=flake)


if __name__ == '__main__':
    TEX.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        imgs = {name:photograph(name) for name in ('Night','Dawn','Day','Dusk','Squall','Afterglow')}
        imgs.update(Curtain=weather_mask(False), Mist=weather_mask(True),Scud=scud(),Shelf=shelf_cloud(),Discharge=discharge())
        imgs.update(suspended_masks())
        for name, image in imgs.items():
            file=Path(tmp)/f'{name}.png'
            image.save(file)
            subprocess.run([CONVERT,'-nologo','-y','-m','0','-f','BC7_UNORM','-o',TEX,file],check=True)

