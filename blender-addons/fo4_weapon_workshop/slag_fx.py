"""Molten slag visual effects: generated DDS textures, projectile NIF and impact splash NIF.

The projectile is the base-game plasma bolt graph (glow, core, billboard and trail
particles) with slag textures and colours. The splash is the base-game molotov
explosion graph at a reduced scale.
"""
import math
import struct
import subprocess
import tempfile
from pathlib import Path

import numpy as np

from .nifpatch import NifPatch

PROJECTILE_NIF = 'meshes/effects/plasmaprojectile01.nif'
SPLASH_NIF = 'meshes/weapons/grenade/explosionmolotovcocktail.nif'


# ---------- textures ----------

def _tga(path, rgba):
    """Write an uncompressed top-left-origin RGBA TGA (texconv input)."""
    h, w, _ = rgba.shape
    header = struct.pack('<BBBHHBHHHHBB', 0, 0, 2, 0, 0, 0, 0, 0, w, h, 32, 40)
    bgra = rgba[:, :, [2, 1, 0, 3]]
    path.write_bytes(header + np.ascontiguousarray(bgra).tobytes())


def _noise(size, seed, octaves=4):
    """Smooth value noise in 0..1, tiled from random grids (deterministic per seed)."""
    rng = np.random.default_rng(seed)
    out = np.zeros((size, size))
    for o in range(octaves):
        cells = 4 * 2 ** o
        grid = rng.random((cells + 1, cells + 1))
        x = np.linspace(0, cells, size, endpoint=False)
        i = x.astype(int)
        f = x - i
        f = f * f * (3 - 2 * f)
        a = grid[i][:, i] * (1 - f)[None, :] + grid[i][:, i + 1] * f[None, :]
        b = grid[i + 1][:, i] * (1 - f)[None, :] + grid[i + 1][:, i + 1] * f[None, :]
        out += (a * (1 - f)[:, None] + b * f[:, None]) / 2 ** o
    return out / out.max()


def gradient():
    """Greyscale-to-palette lookup: black, deep red, orange, yellow, white-hot (256x4)."""
    stops = [(0.0, (0, 0, 0)), (0.25, (90, 8, 0)), (0.5, (230, 70, 5)),
             (0.75, (255, 170, 30)), (1.0, (255, 250, 220))]
    t = np.linspace(0, 1, 256)
    rgb = np.stack([np.interp(t, [s[0] for s in stops], [s[1][c] for s in stops]) for c in range(3)], -1)
    row = np.concatenate([rgb, 255 * np.ones((256, 1))], -1)
    return np.repeat(row[None], 4, 0).astype(np.uint8)


def blob(size, seed):
    """Lumpy molten blob: white-hot noisy core with a soft alpha edge."""
    y, x = np.mgrid[0:size, 0:size] / (size - 1) * 2 - 1
    n = _noise(size, seed)
    r = np.sqrt(x * x + y * y) / (0.75 + 0.25 * n)
    heat = np.clip(1.15 - r, 0, 1) * (0.6 + 0.4 * n)
    alpha = np.clip((1 - r) * 3, 0, 1)
    grey = np.clip(heat * 255, 0, 255)
    return np.stack([grey, grey, grey, alpha * 255], -1).astype(np.uint8)


def embers(tile=128, grid=4):
    """4x4 atlas of ember and droplet sprites matching the plasma trail's subtexture layout."""
    sheet = np.zeros((tile * grid, tile * grid, 4), np.uint8)
    for k in range(grid * grid):
        sprite = blob(tile, 100 + k)
        # Later tiles are smaller and dimmer: the droplet cools as it ages.
        scale = 1 - 0.5 * k / (grid * grid - 1)
        c = tile // 2
        r = int(c * scale)
        small = sprite[::max(1, round(1 / scale)), ::max(1, round(1 / scale))][:2 * r, :2 * r]
        cell = np.zeros_like(sprite)
        h, w = small.shape[:2]
        cell[c - h // 2:c - h // 2 + h, c - w // 2:c - w // 2 + w] = small
        cell[:, :, :3] = (cell[:, :, :3] * (1 - 0.4 * k / 15)).astype(np.uint8)
        yy, xx = divmod(k, grid)
        sheet[yy * tile:(yy + 1) * tile, xx * tile:(xx + 1) * tile] = cell
    return sheet


def textures(texconv, folder):
    """Return {Data-relative path: DDS bytes} for the three slag textures."""
    jobs = {'SlagGrad': (gradient(), 'R8G8B8A8_UNORM', 1),
            'SlagCore_d': (blob(256, 7), 'BC3_UNORM', 0),
            'SlagEmbers_d': (embers(), 'BC3_UNORM', 0)}
    out = {}
    with tempfile.TemporaryDirectory(prefix='fo4-slag-') as tmp:
        tmp = Path(tmp)
        for name, (rgba, fmt, mips) in jobs.items():
            src = tmp / (name + '.tga')
            _tga(src, rgba)
            run = subprocess.run([str(texconv), '-nologo', '-f', fmt, '-m', str(mips), '-o', str(tmp), str(src)],
                                 capture_output=True, timeout=120, creationflags=subprocess.CREATE_NO_WINDOW)
            if run.returncode:
                raise ValueError((run.stdout + run.stderr).decode(errors='replace')[:800])
            out[f'Textures\\{folder}\\{name}.dds'] = (tmp / (name + '.dds')).read_bytes()
    return out


# ---------- NIFs ----------

def projectile(codec, raw, folder, color, trail_gravity=2.5, trail_life=2.0):
    """Recolour and retexture the plasma bolt into a molten slag round.

    color: RGB 0..1 of the hottest visible glow. trail_gravity and trail_life
    multiply the trail particles' fall and lifetime so droplets visibly drip.
    """
    p = NifPatch(codec, raw)
    grad = f'textures\\{folder}\\SlagGrad.dds'
    dim = [c * 0.8 for c in color]
    for shader in p.blocks('BSEffectShaderProperty'):
        tex = shader.source_texture.lower()
        p.color(shader, shader.base_color, color if 'glow' in tex else dim)
        if 'plasmatile' in tex:
            p.text(shader, shader, 'source_texture', f'textures\\{folder}\\SlagCore_d.dds')
        if 'atlas' in tex:
            p.text(shader, shader, 'source_texture', f'textures\\{folder}\\SlagEmbers_d.dds')
        if shader.greyscale_texture:
            p.text(shader, shader, 'greyscale_texture', grad)
    for force in p.blocks('NiPSysGravityModifier'):
        p.float(force, force, 'strength', force.strength * trail_gravity)
    for emitter in p.blocks('NiPSysSphereEmitter'):
        p.float(emitter, emitter, 'life_span', emitter.life_span * trail_life)
    return p.save()


def splash(codec, raw, scale):
    """Shrink the molotov burst to a slag splash; the graph and its fire colours are kept."""
    p = NifPatch(codec, raw)
    root = p.doc.roots[0]
    p.float(root, root, 'scale', root.scale * scale)
    return p.save()
