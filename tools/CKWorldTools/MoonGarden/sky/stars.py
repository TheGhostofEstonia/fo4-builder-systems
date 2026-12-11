"""A deterministic catalogue of synthetic stellar points in garden sky directions."""
import numpy as np
from scipy.ndimage import maximum_filter, gaussian_filter, distance_transform_edt

def linear(x):
    return np.where(x<=.04045,x/12.92,((x+.055)/1.055)**2.4)

LUT=linear(np.arange(256,dtype=np.float32)/255)

def encoded(x):
    x=np.maximum(x,0)
    return np.uint8(np.clip(np.rint(255*np.where(x<.0031308,12.92*x,1.055*x**(1/2.4)-.055)),0,255))

def catalogue(source,width,height):
    rng=np.random.default_rng(81475)
    sh,sw=source.shape[:2]
    light=source.astype(np.float32)@[.2126,.7152,.0722]
    field=gaussian_filter(light.astype('f'),12,mode=('nearest','wrap'))
    baseline=gaussian_filter(source.astype(np.float32),(3.3,3.3,0),mode=('nearest','wrap','nearest'))
    contrast=light-baseline@[.2126,.7152,.0722]
    sy,sx=np.indices((sh,sw))
    lunar=np.hypot(2*((sx+.5)/sw-.5),(sy+.5)/sh-.490)<.055
    peaks=(light==maximum_filter(light,5,mode=('nearest','wrap')))&(light>82)&(contrast>32)&(~lunar)
    distance=distance_transform_edt(~peaks)
    # Suppress the soft baked positive residual of old points, keeping their gold filaments,
    # galactic dust, lunar disc and halo. Re-introduce narrow cores in their original directions.
    suppress=(.72*np.exp(-.5*(distance/2.65)**2))*(~lunar)
    toned=np.uint8(np.clip(source-np.maximum(source-baseline,0)*suppress[...,None],0,255))
    iy,ix=np.nonzero(peaks)
    ou=(ix+.5)/sw-.5;ov=(iy+.5)/(sh-1)-.490;r0=np.hypot(ou*2,ov)
    r=r0.copy()
    for _ in range(7):
        x=r/.066;e=.64*np.exp(-x*x)
        r-=(r*(1+e)-r0)/(1+e*(1-2*x*x))
    factor=r/np.maximum(r0,1e-8)
    lat=np.pi*(.5-(ov*factor+.490))+np.deg2rad(12.0)
    lon=ou*factor*2*np.pi
    good=(abs(lat)<np.deg2rad(87))&(lat>np.deg2rad(-8))
    ix,iy,lon,lat=ix[good],iy[good],lon[good],lat[good]
    original=source[iy,ix].astype('f')/255
    restored=linear(np.minimum(1,original*.87+.065))
    restored_width=.78+.23*np.clip(contrast[iy,ix]/140,0,1)
    n_restored=len(lat)

    # Draw independently in equal solid angle. Local density follows the large-scale
    # galactic lane in the generated image, with a lightly populated sky between its arms.
    n=68000
    lon0=rng.uniform(-np.pi,np.pi,n)
    lat0=np.arcsin(rng.uniform(np.sin(np.deg2rad(-7)),np.sin(np.deg2rad(87)),n))
    u=(lon0/(2*np.pi)+.5)%1;v=np.clip(.5-(lat0-np.deg2rad(12))/np.pi,0,1)
    diffuse=field[(v*(sh-1)).astype(int),(u*sw).astype(int)]
    density=.19+.59*np.clip((diffuse-12)/46,0,1)**1.22
    moon_angle=np.arccos(np.clip(np.sin(lat0)*np.sin(np.deg2rad(13.8))+
                                 np.cos(lat0)*np.cos(np.deg2rad(13.8))*np.cos(lon0),-1,1))
    moon_fade=np.clip((np.rad2deg(moon_angle)-4.5)/7,0,1)
    near_ground=np.clip((np.rad2deg(lat0)+7)/12,0,1)
    take=rng.random(n)<density*moon_fade*near_ground
    lon0,lat0=lon0[take],lat0[take];n=len(lat0)
    luminosity=rng.random(n)
    # More faint stars than bright ones. A small subset of cool and warm points
    # provides variation against mostly neutral, subtly blue-white stellar light.
    brightness=(66+143*luminosity**3.25)/255
    palette=np.array([[.97,.985,1],[.85,.92,1],[1,.93,.84],[1,.98,.92]],'f')
    tint=palette[rng.choice(4,n,p=[.49,.22,.11,.18])]
    core=linear(brightness[:,None]*tint)
    sigma=.46+.30*luminosity**1.5
    lon=np.concatenate((lon,lon0));lat=np.concatenate((lat,lat0))
    sigma=np.concatenate((restored_width,sigma));core=np.concatenate((restored,core)).astype('f')
    x=(lon/(2*np.pi)+.5)*width-.5;y=(.5-lat/np.pi)*height-.5
    sx=sigma/np.maximum(.05,np.cos(lat))
    stars=(x,y,sx,sigma,core)
    entry=(abs(lon0)<np.deg2rad(37))&(lat0>0)&(lat0<np.deg2rad(38))
    return toned,stars,dict(newPoints=n,restoredCores=n_restored,entryPatchNewPoints=int(entry.sum()),
                            entryPatchDegrees='azimuth -37 to 37, elevation 0 to 38',
                            newGaussianSigmaTexels=[.46,.76],seed=81475)

def apply(base,stars,row,width):
    x,y,sx,sy,colors=stars
    end=row+len(base)
    indices=np.flatnonzero((y+3.4*sy>=row)&(y-3.4*sy<end))
    values=LUT[base]
    for i in indices:
        xx=np.arange(int(np.floor(x[i]-3.4*sx[i])),int(np.ceil(x[i]+3.4*sx[i]))+1)
        yy=np.arange(max(row,int(np.floor(y[i]-3.4*sy[i]))),min(end,int(np.ceil(y[i]+3.4*sy[i]))+1))
        if not len(yy):continue
        # Angularly circular point-spread functions widen only in equirectangular longitude.
        q=(xx-x[i])**2/(2*sx[i]**2)+(yy[:,None]-y[i])**2/(2*sy[i]**2)
        values[(yy-row)[:,None],xx%width]+=np.exp(-q)[...,None]*colors[i]
    return encoded(values)

def half(image):
    """Reduce linear native radiance by pixel area; the cube's DDS format is UNORM."""
    h,w=image.shape[:2];out=np.empty((max(1,h//2),max(1,w//2),3),'u1')
    for j in range(0,len(out),32):
        n=min(32,len(out)-j)
        rows=image[2*j:2*(j+n)].astype('u2')
        out[j:j+n]=(rows[::2,::2]+rows[1::2,::2]+rows[::2,1::2]+rows[1::2,1::2]+2)//4
    return out
