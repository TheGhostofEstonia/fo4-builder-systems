"""Bake original spruce photographs into bark and two leaf-cutout material sets."""
from pathlib import Path
import subprocess
import numpy as np
from PIL import Image
from scipy import ndimage

HERE = Path(__file__).resolve().parent
ART = HERE / 'art'
STAGE = HERE.parents[1] / 'stage/Data/Textures/MoonGarden/Forest'
CONVERTER = HERE.parents[3] / 'TextureWorkshop/materials49/tools/texconv.exe'


def periodic(image, axis):
    a = np.asarray(image, dtype='f')
    n = a.shape[axis]
    distance = np.minimum(np.arange(n), np.arange(n)[::-1]) / (n * .105)
    weight = (1 - np.clip(distance, 0, 1))**2
    weight = weight.reshape((n, 1, 1) if axis == 0 else (1, n, 1))
    return Image.fromarray(np.uint8(a * (1 - weight) + np.roll(a, n // 2, axis) * weight))


def spray(filename, mult):
    img = Image.open(ART / filename).convert('RGBA')
    bbox = img.getchannel('A').point(lambda x: 255 if x > 110 else 0).getbbox()
    # Crop lateral unused space. The geometry scales the width to each specimen.
    img = img.crop(bbox).resize((990, 990), Image.Resampling.LANCZOS)
    data = np.asarray(img).copy()
    rgb = data[..., :3].astype('f')
    # The internal shoot wood keeps its photographed warm orange hue.
    green = np.clip((rgb[..., 1] - rgb[..., 0] + 8) / 22, 0, 1)[..., None]
    data[..., :3] = np.uint8(np.clip(rgb * (1 + green * (np.array(mult) - 1)), 0, 255))
    data[..., 3] = np.uint8(255 * np.clip((data[..., 3].astype('f') - 25) / 205, 0, 1))
    return Image.fromarray(data)


def bake(name, source, needle=False):
    a = np.array(source)
    if needle:
        fringe = a[..., 3] < 80
        indices = ndimage.distance_transform_edt(fringe, return_indices=True, return_distances=False)
        a[fringe, :3] = a[tuple(indices[:, fringe])][:, :3]
    lum = a[..., :3].astype('f') @ np.array([.2126, .7152, .0722], 'f') / 255
    height = ndimage.gaussian_filter(lum, .75, mode='wrap')
    grad = np.gradient(height)
    amplitude = 2.8 if needle else 7
    normal = np.stack([-grad[1]*amplitude, grad[0]*amplitude, np.ones_like(lum)], -1)
    normal /= np.linalg.norm(normal, axis=-1)[..., None]
    spec = np.stack((.17 + .25*lum, .18 + (.34 if needle else .2)*lum, lum*0), -1)
    for kind, array, fmt in [('d', a, 'BC7_UNORM_SRGB'), ('n', (normal*.5+.5)*255, 'BC5_UNORM'),
                             ('s', spec*255, 'BC5_UNORM')]:
        f = ART / f'{name}_{kind}.png'
        Image.fromarray(np.uint8(array)).save(f)
        args = ['-keepcoverage', '.5'] if needle and kind == 'd' else []
        subprocess.run([CONVERTER, '-nologo','-y','-f', fmt,*args,'-o', STAGE, f],
                       check=True, stdout=subprocess.DEVNULL)


if __name__ == '__main__':
    STAGE.mkdir(parents=True, exist_ok=True)
    bark = Image.open(ART / 'Bark.png').convert('RGB').resize((1024, 1024), Image.Resampling.LANCZOS)
    bake('PiceaBark', periodic(periodic(bark, 0), 1))
    atlas = Image.new('RGBA', (2048, 1024))
    atlas.paste(spray('Spray.png', (.73, .85, 1.17)), (17, 17))
    atlas.paste(spray('Hanging.png', (.89, .95, 1.04)), (1041, 17))
    bake('PiceaNeedles', atlas, needle=True)
