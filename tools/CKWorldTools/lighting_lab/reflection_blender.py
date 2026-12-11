"""Offline reprojection/GGX filtering of retained linear EXRs in isolated Blender."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys
import time

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lighting_lab.reflection_cube import CONTRACT, SIZE, MIPS, validate_probe, write_cube


def cube_rays(face, size):
    u, v = np.meshgrid(2*(np.arange(size)+.5)/size-1, 1-2*(np.arange(size)+.5)/size)
    one = np.ones_like(u)
    values = ((one, v, -u), (-one, v, u), (u, one, -v), (u, -one, v), (u, v, one), (-u, v, -one))
    rays = np.stack(values[face], axis=-1)
    return rays/np.linalg.norm(rays, axis=-1, keepdims=True)


def sample_faces(images, rotations, directions):
    shape = directions.shape
    rays = directions.reshape(-1, 3)
    major = np.argmax(np.abs(rays), axis=1)
    faces = major*2+(rays[np.arange(len(rays)), major] < 0)
    result = np.empty((len(rays), 3), dtype=np.float64)
    for face in range(6):
        selected = np.flatnonzero(faces == face)
        if not len(selected):
            continue
        local = rays[selected] @ rotations[face]
        xy = local[:, :2]/-local[:, 2:3]
        # Retained Blender EXR pixels run bottom to top. Use actual camera roll,
        # never a guessed face-specific flip or the diffuse SH -ray convention.
        xy = np.clip((xy+1)*(SIZE/2)-.5, 0, SIZE-1)
        low = np.floor(xy).astype(np.int32)
        high = np.minimum(low+1, SIZE-1)
        fraction = xy-low
        x, y = fraction[:, 0:1], fraction[:, 1:2]
        image = images[face]
        result[selected] = (image[low[:, 1], low[:, 0]]*(1-x)*(1-y)+image[low[:, 1], high[:, 0]]*x*(1-y)+
                            image[high[:, 1], low[:, 0]]*(1-x)*y+image[high[:, 1], high[:, 0]]*x*y)
    return result.reshape(shape)


def ggx_samples(roughness, count):
    values = np.arange(count, dtype=np.uint32)
    reverse = np.zeros(count, dtype=np.uint32)
    for _ in range(32):
        reverse = (reverse << np.uint32(1)) | (values & np.uint32(1))
        values >>= np.uint32(1)
    phi = (2*math.pi/4294967296)*reverse.astype(np.float64)
    uniform = (np.arange(count)+.5)/count
    alpha = roughness*roughness
    cosine = np.sqrt((1-uniform)/(1+(alpha*alpha-1)*uniform))
    sine = np.sqrt(1-cosine*cosine)
    return np.stack((np.cos(phi)*sine, np.sin(phi)*sine, cosine), axis=1)


def filtered(images, rotations, normals, roughness, count):
    half = ggx_samples(roughness, count)
    flat = normals.reshape(-1, 3)
    result = np.empty_like(flat)
    for start in range(0, len(flat), 256):
        normal = flat[start:start+256]
        up = np.tile((0., 0., 1.), (len(normal), 1))
        up[np.abs(normal[:, 2]) > .999] = (1., 0., 0.)
        tangent = np.cross(up, normal)
        tangent /= np.linalg.norm(tangent, axis=1, keepdims=True)
        bitangent = np.cross(normal, tangent)
        h = (tangent[:, None, :]*half[None, :, 0:1]+bitangent[:, None, :]*half[None, :, 1:2]+
             normal[:, None, :]*half[None, :, 2:3])
        light = 2*np.sum(normal[:, None, :]*h, axis=2, keepdims=True)*h-normal[:, None, :]
        weights = np.maximum(0, np.sum(normal[:, None, :]*light, axis=2))
        radiance = sample_faces(images, rotations, light)
        result[start:start+len(normal)] = np.sum(radiance*weights[:, :, None], axis=1)/np.sum(weights, axis=1, keepdims=True)
    return result.reshape(normals.shape)


def encode_bgra(linear):
    if not np.all(np.isfinite(linear)) or float(linear.min()) < -1e-12 or float(linear.max()) > 1+1e-12:
        raise ValueError('Mapped reflection radiance is outside [0,1]; choose exposure explicitly, no HDR clipping is performed')
    linear = np.minimum(1, np.maximum(0, linear))  # only <=1e-12 arithmetic roundoff, after physical-range refusal
    encoded = np.where(linear <= .0031308, linear*12.92, 1.055*np.power(linear, 1/2.4)-.055)
    bgra = np.full((*linear.shape[:-1], 4), 255, dtype=np.uint8)
    bgra[..., :3] = np.floor(encoded[..., (2, 1, 0)]*255+.5).astype(np.uint8)
    return bgra.tobytes()


def build(job_path):
    started = time.perf_counter()
    job = json.loads(Path(job_path).read_text())
    source = validate_probe(job['probe'])
    exposure, count = job['exposure_ev'], job['prefilter_samples']
    if isinstance(exposure, bool) or not isinstance(exposure, (int, float)) or not math.isfinite(exposure) or not -32 <= exposure <= 32:
        raise ValueError('Reflection exposure must be finite and from -32 to 32 EV')
    if type(count) is not int or not 32 <= count <= 2048:
        raise ValueError('Explicit GGX samples must be 32..2048')
    rotations, images = [], []
    for face in source['faces']:
        image = bpy.data.images.load(face['path'], check_existing=False)
        if tuple(image.size) != (SIZE, SIZE) or image.channels < 3 or not image.is_float:
            raise ValueError('Retained faces must be 128x128 floating-point HDR images')
        pixels = np.asarray(image.pixels[:], dtype=np.float64).reshape(SIZE, SIZE, image.channels)[..., :3].copy()
        bpy.data.images.remove(image)
        if not np.all(np.isfinite(pixels)) or float(pixels.min()) < 0:
            raise ValueError('Source EXRs contain negative or nonfinite radiance')
        images.append(pixels)
        rotations.append(np.asarray(face['camera_rotation_rows'], dtype=np.float64))
    peak = max(float(image.max()) for image in images)
    gain = 2.0**exposure
    if peak*gain > 1:
        maximum_ev = -math.log2(peak) if peak else 32
        raise ValueError(f'Native BGRA8 cube would clip HDR radiance ({peak*gain:.6g}). Choose exposure_ev <= {maximum_ev:.6g} explicitly; HDR EXRs are retained unchanged.')
    levels = [[] for _ in range(6)]
    for face in range(6):
        for mip in range(MIPS):
            rays = cube_rays(face, max(1, SIZE >> mip))
            values = sample_faces(images, rotations, rays) if mip == 0 else filtered(images, rotations, rays, min(mip/6, 1), count)
            levels[face].append(encode_bgra(values*gain))
    output = Path(job['output']).resolve()
    cube = write_cube(output, levels)
    for path, expected in source['dependencies'].items():
        if hashlib.sha256(Path(path).read_bytes()).hexdigest() != expected:
            raise ValueError('Reflection source changed during filtering: '+path)
    result = {'contract': CONTRACT, 'cube': cube, 'source': source['probe']['source'],
              'exposure_ev': exposure, 'source_peak_radiance': peak, 'mapped_peak_radiance': peak*gain,
              'hdr_clipping': False, 'blender_version': bpy.app.version_string,
              'filter': {'name': 'GGX normalized NdotL importance prefilter; view=N', 'samples': count,
                         'roughness_by_mip': [min(mip/6, 1) for mip in range(MIPS)],
                         'note': 'Authored roughness convention follows observed native LOD=(1-gloss)*6 plus distance bias; not a claim of matching Bethesda\'s original offline filter.'},
              'coordinate_contract': 'D3D +X,-X,+Y,-Y,+Z,-Z; top-down face rows. Reproject actual camera rotations, no SH negation.',
              'energy_calibration': 'Relative authored radiance after explicit exposure; native material/ambient/exposure equivalence remains a runtime calibration task.',
              'elapsed_seconds': time.perf_counter()-started, 'dependencies': source['dependencies']}
    output.with_suffix('.json').write_text(json.dumps(result, indent=2, allow_nan=False))
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--job', required=True)
    args = parser.parse_args(sys.argv[sys.argv.index('--')+1:])
    print(json.dumps(build(args.job), indent=2))
