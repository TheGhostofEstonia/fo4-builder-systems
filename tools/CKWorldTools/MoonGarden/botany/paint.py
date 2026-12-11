"""Prepare tileable bark and a bleed-padded two-sprig texture atlas for Verdant Wrap."""
from pathlib import Path
import subprocess

import numpy as np
from PIL import Image, ImageFilter
from scipy import ndimage

HERE = Path(__file__).resolve().parent
ART = HERE / 'art'
STAGE = HERE.parent / 'stage/Data/Textures/MoonGarden'
STAGE.mkdir(exist_ok=True, parents=True)
TEXCONV = HERE.parents[2] / 'TextureWorkshop/materials49/tools/texconv.exe'


def save_maps(name, rgba, strength, foliage=False):
    color = np.asarray(rgba).copy()
    if foliage:
        alpha = color[:,:,3].astype(float)
        # Generator's very faint optical halo is outside the actual leaf/petal.
        alpha = np.clip((alpha-76)/146,0,1)
        color[:,:,3] = np.rint(255*alpha)
        outside = alpha < 0.1
        indices = ndimage.distance_transform_edt(outside, return_distances=False, return_indices=True)
        color[outside,:3] = color[tuple(indices[:,outside])][:,:3]
    rgb = color[:,:,:3].astype(float)/255
    luminance = rgb @ [0.26,0.65,0.09]
    height = ndimage.gaussian_filter(luminance, 1.35, mode='wrap')
    dy, dx = np.gradient(height)
    normal = np.stack([-strength*dx,strength*dy,np.ones_like(dy)],axis=-1)
    normal /= np.linalg.norm(normal,axis=-1)[...,None]
    smooth = np.uint8(255*np.clip((.19 if foliage else .22)+.38*luminance,0,1))
    spec = np.uint8(255*np.clip((.1 if foliage else .12)+.19*luminance,0,1))
    for kind, array, fmt in [
            ('d',color,'BC7_UNORM_SRGB'), ('n',np.uint8((normal*.5+.5)*255),'BC5_UNORM'),
            ('s',np.stack([smooth,spec,np.zeros_like(spec)],axis=-1),'BC5_UNORM')]:
        path = ART / f'{name}_{kind}.png'
        Image.fromarray(array).save(path)
        opts = ['-keepcoverage','.5'] if foliage and kind=='d' else []
        subprocess.run([TEXCONV,'-nologo','-y','-m','0','-f',fmt,*opts,'-o',STAGE,path],check=True)


def tile(image, axis):
    # Crossfade half the scan into its opposite edge, preserving the center.
    arr=np.asarray(image).astype(float)
    length=arr.shape[axis]
    weight=np.clip((np.abs(np.arange(length)-length/2)/(length/2)-.76)/.24,0,1)
    weight=weight.reshape((length,1,1) if axis==0 else (1,length,1))
    return Image.fromarray(np.uint8(arr*(1-weight)+np.roll(arr,length//2,axis=axis)*weight))


bark=Image.open(ART/'CherryBark.png').convert('RGB').resize((1024,1024),Image.Resampling.LANCZOS)
save_maps('CherryBark',tile(tile(bark,0),1),9)
atlas=Image.new('RGBA',(2048,1024))
for i,src in enumerate(['CherrySprig.png','CherryLeaves.png']):
    sprite=Image.open(ART/src).convert('RGBA').resize((1008,1008),Image.Resampling.LANCZOS)
    atlas.paste(sprite,(1024*i+8,8))
save_maps('CherryCrown',atlas,2.4,True)
