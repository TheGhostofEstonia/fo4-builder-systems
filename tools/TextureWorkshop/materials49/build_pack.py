"""Author the 49-material library from generated albedos; never modify source art.

Numerical relief and reflectance are restrained artistic estimates, not scans.
One material is processed at a time to keep memory and GPU use bounded.
"""
import argparse
import hashlib
import importlib.util
import json
import shutil
import struct
import subprocess
import time
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

ROOT = Path(__file__).resolve().parent
DEST = Path(r'E:\000EXTRACT\UPT_RetroWasteland49')
TEXCONV = ROOT.parents[1] / 'Elric' / 'texconv.exe'
ADDON = Path.home() / r'AppData\Roaming\Blender Foundation\Blender\5.2\scripts\addons\texture_workshop'
SIZE = 2048


def module(name):
    spec = importlib.util.spec_from_file_location(name, ADDON / (name + '.py'))
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def blur(a, radius):
    return ndi.gaussian_filter(a, radius, mode='reflect')


def clip(a):
    return np.clip(a, 0, 1).astype(np.float32)


def ramp(a, lo, hi):
    t = clip((a - lo) / (hi - lo))
    return t * t * (3 - 2 * t)


def png(a, path):
    Image.fromarray(np.rint(clip(a) * 255).astype(np.uint8)).save(path)


def region_relief(mask, radius=18):
    """Rounded shape within a segmented physical region, not a coverage stencil."""
    d = ndi.distance_transform_edt(mask > .5).astype(np.float32)
    return np.sin(np.minimum(d / radius, 1) * (np.pi / 2))


def author_maps(rgb, alpha, material):
    ident = int(material['id'])
    family = material['family']
    r, g, b = np.moveaxis(rgb, -1, 0)
    lum = .2126 * r + .7152 * g + .0722 * b
    saturation = rgb.max(2) - rgb.min(2)
    local = blur(lum, 9)
    fine = np.clip((blur(lum, .65) - blur(lum, 3)) * 3, -.2, .2)
    dark = ramp(local - blur(lum, 1.5), .015, .18)
    rust = ramp(r - b, .035, .22) * ramp(r - g, .012, .13)
    green = ramp(g - r, -.015, .09) * ramp(g - b, .006, .10)
    pale = ramp(lum, .45, .78) * (1 - ramp(saturation, .08, .28))
    rough = np.full(lum.shape, material['roughness_base'], np.float32)
    spec = np.full(lum.shape, material['specular_base'], np.float32)
    metallic = None
    height = .10 * fine - .28 * dark
    recipe = 'Fine aggregate relief and locally detected recessed pores; restrained depth.'

    # Pigment regions are treated differently from relief. Black paint, soot,
    # oil and warning symbols must not become deep holes merely by being dark.
    if ident == 4:
        mortar = ramp(lum, .27, .53) * (1 - ramp(r - g, .035, .14))
        height = -.8 * blur(mortar, 2) + .12 * fine - .08 * dark
        rough += .07 * mortar
        recipe = 'Desaturated pale mortar is recessed below red brick faces.'
    elif ident in (3, 13):
        paint = clip(green + ramp(saturation, .11, .25) * (1 - rust))
        height = .65 * blur(paint, 1.5) + .12 * rust + .06 * fine
        rough += .16 * rust - .07 * paint
        recipe = 'Colored enamel/plaster sits above exposed chips; oxide has fine crust.'
    elif ident in (8, 9, 15, 16, 17):
        height = -.7 * dark + .20 * fine
        rough += .06 * dark - .10 * np.maximum(fine, 0)
        recipe = 'Aligned fine fibers or pores with locally detected narrow checks/creases.'
    elif ident in (10, 30):
        height = .3 * blur(rust, 2) - .5 * dark + .23 * fine
        rough += .10 * rust
        recipe = 'Raised oxide crust and local pits, with fine granular flakes.'
    elif ident in (11, 14):
        height = -.8 * dark + .08 * fine
        rough += .17 * dark
        recipe = 'Narrow scratches/craze lines are recessed; intact surface stays smooth.'
    elif ident == 12:
        height = (blur(lum, 7) - blur(lum, 42)) * 2 + .08 * fine
        recipe = 'Low-frequency hammered relief estimate with restrained microtexture.'
    elif ident in (18, 39, 40, 48):
        cavities = ramp(blur(lum, 22) - blur(lum, 2), .018, .14)
        height = -.75 * blur(cavities, 2) + .18 * fine
        rough -= .08 * cavities if ident == 39 else 0
        recipe = 'Joint or impression recesses selected by local contrast; granular surface detail.'
    elif ident == 19:
        moss = clip(green + ramp(g - b, .04, .15) * ramp(r - b, .04, .18))
        height = .7 * blur(moss, 2) + .30 * fine * moss - .08 * dark
        rough += .05 * moss
        recipe = 'Green/ochre moss colonies rise above their concrete substrate.'
    elif ident in (20, 21):
        crater = ramp(blur(lum, 22) - blur(lum, 2), .035, .19)
        rim = clip(blur(crater, 7) - blur(crater, 2)) * 3
        height = -.85 * region_relief(crater, 16) + .25 * rim + .04 * fine
        recipe = 'Dark impact interiors form concave bowls with restrained compressed rims.'
    elif ident == 22:
        bare = ramp(lum, .35, .65) * (1 - ramp(saturation, .10, .24))
        height = -.7 * blur(bare, 2) + .15 * rust + .08 * fine
        recipe = 'Desaturated exposed-metal gouges are recessed; corrosion remains shallow.'
    elif ident in (23, 24, 25, 26, 28):
        height = .12 * fine - .08 * dark + .12 * rust
        rough += .07 * rust
        if ident == 28:
            damp = (1 - ramp(lum, .25, .58))
            rough -= .20 * damp
        recipe = 'Stain pigment remains nearly flat; only substrate pores and thin residue contribute.'
    elif ident == 27:
        oil = 1 - ramp(lum, .16, .48)
        height = .08 * fine * (1 - oil) + .12 * blur(oil, 4)
        rough = .89 * (1 - oil) + .13 * oil + .04 * fine
        spec = .04 + .015 * oil
        recipe = 'Dark oil forms a thin smooth film; dry concrete remains rough, not a deep hole.'
    elif ident in (29, 45):
        deposit = ramp(lum, .35, .72) * (1 - ramp(saturation, .10, .30))
        height = .72 * blur(deposit, 1.2) + .14 * fine
        rough += .04 * deposit
        recipe = 'Light salt/chalk deposits are raised thin pigment or crystalline layers.'
    elif ident == 31:
        distance = ndi.distance_transform_edt(alpha > .5).astype(np.float32)
        lip = np.exp(-distance / 12) * (alpha > .5)
        height = .5 * lip + .1 * fine + .15 * rust
        recipe = 'True alpha tear with shallow lifted metal lip around the opening.'
    elif ident in (32, 33, 34, 46):
        crown = ramp(lum - blur(lum, 30), .015, .11) * (1 - rust)
        if ident == 32:
            crown = np.maximum(crown, .6 * green)
        height = .65 * blur(crown, 3) + .18 * region_relief(crown, 12) + .05 * fine
        recipe = 'Raised patch/weld/fastener/tread regions estimated from local exposed-metal regions.'
    elif ident == 35:
        height = region_relief(alpha, 9) + .035 * fine
        recipe = 'Wire cross-sections rounded using distance inside true alpha coverage.'
    elif ident == 36:
        cable = ramp(lum - blur(lum, (2, 35)), -.04, .09)
        height = .65 * blur(cable, 3) + .15 * fine
        recipe = 'Vertical cable ridges follow broad cross-fiber color structure.'
    elif ident == 37:
        profile = blur(lum.mean(axis=0), 4)
        spectrum = np.abs(np.fft.rfft(profile - profile.mean()))
        spectrum[:3] = 0
        spectrum[40:] = 0
        frequency = int(np.argmax(spectrum))
        phase = np.angle(np.fft.rfft(profile - profile.mean())[frequency])
        ridge = np.cos(2 * np.pi * frequency * np.arange(SIZE) / SIZE + phase)
        height = np.broadcast_to(.43 * ridge, lum.shape).astype(np.float32) + .04 * fine
        recipe = 'Continuous corrugation geometry fitted to the artwork column frequency and phase.'
    elif ident == 38:
        height = (blur(lum, 5) - blur(lum, 40)) * 2 + .2 * fine
        recipe = 'Broad sand ripple relief follows local bands, with fine granular variation.'
    elif ident in (41, 42, 43, 44):
        height = .07 * fine - .07 * dark + .08 * rust
        rough += .14 * rust
        recipe = 'Printed warning/wayfinding pigments stay almost flat; scratches and corrosion are shallow.'
    elif ident == 47:
        tape = ramp(lum, .18, .48) * (1 - ramp(saturation, .16, .36))
        height = .65 * blur(tape, 2) + .17 * fine * tape
        rough += .06 * tape
        recipe = 'Cloth tape sits above its darker steel backing, with fine scrim relief.'
    elif ident == 49:
        root = ramp(r - b, .04, .17) * ramp(r - g, .012, .11)
        height = .75 * region_relief(root, 9) - .17 * dark + .12 * fine
        recipe = 'Brown root branches are rounded above concrete; surrounding cracks remain recessed.'

    metal_ids = {10,11,12,13,20,21,22,25,30,31,32,33,34,35,36,37,41,42,43,44,46,47}
    if ident in metal_ids:
        exposed = (1 - ramp(saturation, .055, .20)) * (1 - rust)
        # Most coated surfaces are dielectric; neutral worn patches may expose metal.
        if ident not in (10,11,12,30,34,35,37,46):
            exposed *= ramp(lum, .22, .53) * (1 - green)
            if ident in (21,42):
                exposed *= 1 - ramp(lum, .48, .73)  # cream enamel is not bare steel
            if ident == 44:
                exposed *= 1 - ramp(lum, .32, .58)  # pale phosphor arrows are dielectric pigment
            if ident == 47:
                exposed = (1 - ramp(lum, .18, .48)) * (1 - rust) * .65  # cloth is not metal
        if ident in (10,30):
            exposed *= .5
        metallic = clip(exposed)
        spec = .04 * (1 - metallic) + .57 * metallic
        rough = rough * (1 - .25 * metallic) + .12 * rust

    rough = clip(rough + .035 * dark - .025 * fine)
    rough = np.clip(rough, .08, .99)
    # The Fallout viewer's R channel scales a lobe whose Fresnel F0 is fixed
    # at .2. Do not store dielectric F0=.04 directly as its strength mask.
    spec = np.clip(spec / .2, .06, .9)
    height = blur(height.astype(np.float32), 1.1)
    # Limit physical slopes; extreme single-pixel relief does not survive BC5 well.
    relief = float(material['relief_amplitude_m'])
    span = float(material['physical_tile_size_m'])
    height_m = height * relief
    dy, dx = np.gradient(height_m, span / SIZE)
    slope = np.sqrt(dx * dx + dy * dy)
    scale = min(1., 1.8 / max(float(np.percentile(slope[alpha > .5], 99.5)), .001))
    height_m *= scale
    dx *= scale
    dy *= scale
    length = np.sqrt(1 + dx * dx + dy * dy)
    # Rows increase downwards: DirectX tangent-Y is down, so its slope is -dy.
    normal = np.stack((-dx / length, -dy / length, 1 / length), axis=2)
    normal[alpha < .01] = (0, 0, 1)
    smoothspec = np.stack((spec, 1 - rough, np.zeros_like(spec)), axis=2)
    cavity = np.maximum(blur(height_m, 12) - height_m, 0)
    ao = np.clip(1 - cavity / max(relief * .6, 1e-6), .55, 1)
    low, high = float(height_m.min()), float(height_m.max())
    height_norm = (height_m - low) / max(high - low, 1e-8)
    emission = None
    if ident == 44:
        # The generated pigment is warm mint, with less blue than red. Select
        # its bright green component rather than assuming a cyan paint hue.
        phosphor = ramp(lum, .34, .62) * ramp(g - r, .005, .055) * ramp(g - b, .025, .12)
        emission = rgb * phosphor[:, :, None]
    stats = {
        'relief_recipe': recipe, 'height_min_m': low, 'height_max_m': high,
        'slope_scale': scale, 'normal_min_z': float(normal[:, :, 2].min()),
        'roughness_range': [float(rough.min()), float(rough.max())],
        'specular_range': [float(spec.min()), float(spec.max())],
        'specular_policy': 'Scalar lobe strength, not raw F0; dielectric baseline .2, exposed metal capped .9.',
        'alpha_coverage_at_128': float((alpha >= .5).mean()),
        'interpretation': 'Material-aware artistic estimates from albedo, not measured scans or geometry bakes.'
    }
    return dict(normal_dx=(normal + 1) / 2, smoothspec=smoothspec,
                height=height_norm, roughness=rough, specular=spec,
                ao=ao, metallic=metallic, emissive=emission), stats


def dds(source, target, fmt, cutout=False):
    encoder = ROOT / 'tools' / 'texconv.exe' if cutout else TEXCONV
    command = [str(encoder), '-nologo', '-f', fmt, '-m', '0', '-dx10', '-o', str(target)]
    # Default alpha-weighted filtering avoids colored transparent fringes.
    # Native coverage preservation prevents thin wire from disappearing in mips.
    if cutout:
        command += ['--keep-coverage', '0.5']
    if fmt.endswith('_SRGB'):
        command += ['-srgb']
    command.append(str(source))
    result = subprocess.run(command, capture_output=True, text=True, timeout=240,
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if result.returncode:
        raise RuntimeError(result.stdout + result.stderr)
    path = next(p for p in target.iterdir() if p.suffix.lower() == '.dds' and p.stem == source.stem)
    return path


def validate_dds(path, expected):
    raw = path.read_bytes()
    assert raw[:4] == b'DDS ' and raw[84:88] == b'DX10', path
    height, width = struct.unpack_from('<II', raw, 12)
    mips = struct.unpack_from('<I', raw, 28)[0]
    fmt, dimension, misc, count, _ = struct.unpack_from('<5I', raw, 128)
    assert (width, height, mips, fmt, dimension, count) == (SIZE, SIZE, 12, expected, 3, 1), path
    expected_bytes = 148 + sum(max(1, (SIZE >> level) // 4) ** 2 * 16 for level in range(12))
    assert len(raw) == expected_bytes, (path, len(raw), expected_bytes)
    return {'file': path.name.lower(), 'dimensions': [width, height], 'mips': mips,
            'dxgi_format': fmt, 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}


def build(material, refresh=False):
    ident, slug = material['id'], material['slug']
    source = ROOT / 'artwork' / (ident + '.png')
    target = DEST / 'Textures' / '000UPT' / 'RetroWasteland49' / slug
    if (target / 'material.json').exists() and not refresh:
        print(f'{ident} already packaged', flush=True)
        return
    work = ROOT / 'processing' / slug
    work.mkdir(parents=True, exist_ok=True)
    native = Image.open(source)
    source_size = native.size
    base = native.convert('RGBA').resize((SIZE, SIZE), Image.Resampling.LANCZOS)
    pixels = np.asarray(base).astype(np.float32) / 255
    rgb, alpha = pixels[:, :, :3], pixels[:, :, 3]
    if material['opacity_mode'] == 'CUTOUT':
        assert 0.01 < (alpha < .5).mean() < .95, f'{ident}: missing meaningful transparency'
    else:
        assert np.all(alpha == 1), f'{ident}: unexpected transparency'
    maps, stats = author_maps(rgb, alpha, material)
    base.save(work / (slug + '_d.png'))
    for role, suffix in [('normal_dx', 'n'), ('smoothspec', 's'), ('emissive', 'g')]:
        if maps[role] is not None:
            assert np.isfinite(maps[role]).all()
            png(maps[role], work / f'{slug}_{suffix}.png')
    runtime = []
    for suffix, fmt, code in [('d','BC7_UNORM_SRGB',99), ('n','BC5_UNORM',83), ('s','BC5_UNORM',83), ('g','BC7_UNORM_SRGB',99)]:
        path = work / f'{slug}_{suffix}.png'
        if path.exists():
            previous = work / f'{slug}_{suffix}.DDS'
            # Source artwork and final library remain intact until conversion
            # succeeds. Only this helper's precisely named intermediates change.
            if previous.exists():
                previous.unlink()
            output = dds(path, work, fmt, cutout=suffix == 'd' and material['opacity_mode']=='CUTOUT')
            runtime.append(validate_dds(output, code))
    for role in ('roughness','specular','ao','metallic'):
        if maps[role] is not None:
            png(maps[role], work / f'{slug}_{role}.png')
    Image.fromarray(np.rint(clip(maps['height']) * 65535).astype(np.uint16)).save(work / f'{slug}_height.tiff')
    if material['opacity_mode'] == 'CUTOUT':
        png(alpha, work / f'{slug}_opacity.png')
    metadata = dict(material)
    metadata.update(source_native_size=list(source_size), delivered_size=[SIZE,SIZE],
                    basecolor_resampled=source_size != (SIZE,SIZE), generator='built-in image_gen',
                    numerical_map_method=stats, runtime_files=runtime,
                    source_sha256=hashlib.sha256(source.read_bytes()).hexdigest())
    (work / 'material.json').write_text(json.dumps(metadata, indent=2), encoding='utf-8')
    with zipfile.ZipFile(work / 'AuthoringMaps.zip', 'w', zipfile.ZIP_DEFLATED, compresslevel=4) as archive:
        for path in work.iterdir():
            if path.suffix in ('.png','.tiff') or path.name == 'material.json':
                archive.write(path, path.name)
        archive.write(source, 'native_generated_albedo.png')
        archive.write(ROOT / 'generation' / f'{ident}.json', 'generation.json')
    target.mkdir(parents=True, exist_ok=True)
    for record in runtime:
        shutil.copy2(work / record['file'], target / record['file'].lower())
    shutil.copy2(work / 'AuthoringMaps.zip', target / 'AuthoringMaps.zip')
    bgsm_folder = DEST / 'Materials' / '000UPT' / 'RetroWasteland49'
    bgsm_folder.mkdir(parents=True, exist_ok=True)
    paths = {role: f'000UPT/RetroWasteland49/{slug}/{slug}_{suffix}.dds'
             for role,suffix in [('diffuse','d'),('normal','n'),('smoothspec','s'),('glow','g')]
             if (work / f'{slug}_{suffix}.png').exists()}
    bgsm = module('fo4_material').encode(paths, alpha_mode='CLIP' if material['opacity_mode']=='CUTOUT' else 'OPAQUE',
        threshold=128, two_sided=material['two_sided'], emittance=material['emittance_multiplier'])
    (bgsm_folder / (slug + '.bgsm')).write_bytes(bgsm)
    shutil.copy2(work / 'material.json', target / 'material.json')
    print(f'{ident} {slug}: {len(runtime)} DDS maps, 2K, 12 mips; source {source_size}', flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--ids', nargs='*')
    parser.add_argument('--refresh', action='store_true')
    parser.add_argument('--watch', action='store_true')
    args = parser.parse_args()
    materials = json.loads((ROOT / 'catalog.json').read_text(encoding='utf-8'))['materials']
    pending = [m for m in materials if not args.ids or m['id'] in args.ids]
    deadline = time.monotonic() + 3600
    while pending:
        for material in pending[:]:
            source = ROOT / 'artwork' / (material['id'] + '.png')
            record = ROOT / 'generation' / (material['id'] + '.json')
            if source.exists() and record.exists() and time.time() - source.stat().st_mtime > 3:
                build(material, args.refresh)
                pending.remove(material)
        if not args.watch or not pending:
            break
        if time.monotonic() > deadline:
            raise TimeoutError('Still waiting for artwork: ' + ','.join(m['id'] for m in pending))
        time.sleep(5)


if __name__ == '__main__':
    main()
