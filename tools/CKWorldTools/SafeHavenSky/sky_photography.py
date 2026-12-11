"""Fetch the credited photographs once. Bake sky-only hemispheres for the FX Workshop."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import md5, sha256
from pathlib import Path
from urllib.request import Request, urlopen
import json
import sys
import numpy as np
from PIL import Image
from scipy.ndimage import map_coordinates

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]/'BlenderEffectWorkshop'/'fo4_effect_workshop'))
SOURCES = HERE/'art'/'photography'
# Discard land by starting above each panorama's horizon. Angles are in degrees.
CAPTURES = {
    'Dawn': ('kloppenheim_01_puresky', 0, 94, (1.07, .98, .93)),
    'Day': ('kloppenheim_03_puresky', 0, 164, (.94, 1.0, 1.04)),
    'Dusk': ('belfast_sunset_puresky', 0, 280, (1.05, .96, 1.01)),
    'Squall': ('approaching_storm', 14, 205, (.74, .91, .99)),
    'Afterglow': ('quarry_cloudy', 16, 25, (1.03, .86, .83)),
}

def get(url):
    with urlopen(Request(url,headers={'User-Agent':'SafeHavenSky/1.1 Fallout 4 environment authoring'}),timeout=80) as stream:
        return stream.read()

def fetch(name):
    if name == 'Night':
        dest = SOURCES/'eso0932a.tif'
        expected = '10f209ab83e1fd89e7fa1ed70277ffc6ed19c43549f04ec637c6806d98aff035'
        algorithm = sha256
        url = 'https://cdn.eso.org/images/original/eso0932a.tif'
    else:
        asset = CAPTURES[name][0]
        dest = SOURCES/(asset+'.jpg')
        meta = json.loads(get('https://api.polyhaven.com/files/'+asset))['tonemapped']
        expected, url, algorithm = meta['md5'], meta['url'], md5
    if not dest.exists() or algorithm(dest.read_bytes()).hexdigest() != expected:
        raw = get(url)
        if algorithm(raw).hexdigest() != expected: raise ValueError(f'Checksum failed for {dest.name}')
        dest.with_suffix('.download').write_bytes(raw)
        dest.with_suffix('.download').replace(dest)
    print(dest.name,flush=True)

def photograph(name):
    night = name=='Night'
    w,h = (8192,2048) if night else (4096,1024)
    if night:
        path = SOURCES/'eso0932a.tif'
    else:
        asset, horizon, yaw, balance = CAPTURES[name]
        path = SOURCES/(asset+'.jpg')
    with Image.open(path) as im: src=np.array(im.convert('RGB'))
    sh,sw=src.shape[:2]
    output=np.empty((h,w,3),dtype='uint8')
    # Pixel centres on a hemisphere. Sample the source sphere without duplicating
    # either meridian, so the panorama also works as a rotating game texture.
    az=2*np.pi*(np.arange(w,dtype='float32')[None,:]+.5)/w
    for top in range(0,h,64):
        alt=(1-(np.arange(top,min(top+64,h),dtype='float32')[:,None]+.5)/h)*np.pi/2
        if night:
            direction=az-np.radians(116)
            x=np.cos(alt)*np.cos(direction); y=np.cos(alt)*np.sin(direction); z=np.sin(alt)
            tilt=np.radians(47)
            longitude=np.arctan2(y,x*np.cos(tilt)+z*np.sin(tilt))
            latitude=np.arcsin(np.clip(z*np.cos(tilt)-x*np.sin(tilt),-1,1))
        else:
            longitude=az+np.radians(yaw)
            latitude=alt+(1-alt/(np.pi/2))*np.radians(horizon)
        px,py=np.broadcast_arrays(((longitude/(2*np.pi)+.5)*sw-.5)%sw,np.clip((.5-latitude/np.pi)*sh-.5,0,sh-1))
        rgb=np.stack([map_coordinates(src[:,:,i],[py,px],order=1,mode='grid-wrap',output=np.float32) for i in range(3)],axis=2)
        if night:
            # Remove the gray detection floor, retain the warm dust and blue stars.
            rgb=np.maximum(rgb-12,0)*np.array([.88,1.00,1.06])
            edge=np.exp(-alt/.17)*(.87+.13*np.cos(2*az-.5))
            air=np.array([2.0,8.5,8.0])+edge[:,:,None]*np.array([11.,62.,30.])
            rgb=rgb*(1-.18*edge[:,:,None])+air
        else:
            rgb=rgb*np.array(balance)
            if name in ('Squall','Afterglow'):
                lum=rgb@np.array([.22,.67,.11])
                rgb=(.63*rgb+.37*lum[:,:,None])*.82
                rgb=97+(rgb-97)*1.12
                # Slanting rain streaks under the distant convective cell take
                # on the ambient light. The engine provides raindrops near the eye.
                bearing=(2*np.pi/3 if name=='Afterglow' else 0)
                shaft=(.5+.5*np.cos(az-bearing))**4
                shear=az-bearing+.65*alt
                streak=.68+.13*np.sin(19*shear)+.105*np.sin(37*shear+.8)+.055*np.cos(71*shear)
                veil=(np.exp(-alt/.14)*shaft*streak*.85)[:,:,None]
                base=np.array([123,110,117] if name=='Afterglow' else [73,85,96])
                rgb=rgb*(1-veil)+base*veil
                if name=='Afterglow':
                    opening=np.exp(-alt/.31)*(.5+.5*np.cos(az-1.6))**4
                    rgb+=opening[:,:,None]*np.array([38.,12.,-8.])
        output[top:top+len(alt)]=np.uint8(np.clip(rgb,0,255))
    sky=Image.fromarray(output)
    if name in ('Squall','Afterglow'):
        from cloud_volume import bake
        warm=name=='Afterglow'
        bank=bake(warm).resize((w,h),Image.Resampling.BICUBIC)
        # Opposing storm bearings leave different clearings after each front.
        if warm:
            from PIL import ImageChops
            bank=ImageChops.offset(bank,w//3,0)
        sky.paste(bank,(0,0),bank.getchannel('A'))
        # Sulfur light collects beneath the deck; brighter breaks retain copper or teal.
        pixels=np.array(sky,dtype=np.float32)
        lum=pixels@np.array([.22,.68,.10])
        alt=np.linspace(1,0,h,dtype=np.float32)[:,None]
        low=(1-alt)**1.7
        stain=(.37+.63*low)*np.clip(1.16-lum/300,.32,1)
        cast=np.array([20,53,-28] if warm else [5,51,-23])
        pixels=pixels*(np.array([.95,.99,.87]) if warm else np.array([.84,.96,.83]))+stain[:,:,None]*cast
        sky=Image.fromarray(np.uint8(np.clip(pixels,0,255)))
    return sky

if __name__=='__main__':
    SOURCES.mkdir(parents=True,exist_ok=True)
    with ThreadPoolExecutor(4) as pool:list(pool.map(fetch,['Night',*CAPTURES]))

