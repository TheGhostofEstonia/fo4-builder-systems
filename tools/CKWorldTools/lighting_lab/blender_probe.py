"""Run in isolated background Blender to bake six linear-HDR probe views."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys
import time

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lighting_lab.probes import RadianceProjection, solid_angle, write_projection


def bake(source, destination, origin, resolution=64, samples=64):
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if not source.is_file() or source.suffix.lower() != '.blend':
        raise ValueError('Choose a saved Blender source scene')
    if destination == source or destination.is_relative_to(source):
        raise ValueError('Probe output must be separate from the source scene')
    if not 16 <= resolution <= 256 or not 1 <= samples <= 1024:
        raise ValueError('Probe resolution must be 16..256 and samples 1..1024')
    if len(origin) != 3 or not all(math.isfinite(v) for v in origin):
        raise ValueError('Probe origin requires three finite Blender world coordinates')
    source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    started = time.perf_counter()
    bpy.ops.wm.open_mainfile(filepath=str(source), use_scripts=False)
    if bpy.app.autoexec_fail:
        raise ValueError('The source needs embedded script execution; bake a prepared scene with those results applied. '+bpy.app.autoexec_fail_message)
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = samples
    scene.cycles.use_denoising = False
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.seed = 3517
    scene.cycles.device = 'CPU'
    device = 'CPU'
    preferences = bpy.context.preferences.addons['cycles'].preferences
    for backend in ('OPTIX', 'CUDA'):
        try:
            preferences.compute_device_type = backend
            preferences.get_devices()
            available = [v for v in preferences.devices if v.type == backend]
            if available:
                for candidate in preferences.devices:
                    candidate.use = candidate.type == backend
                scene.cycles.device = 'GPU'
                device = backend+': '+', '.join(v.name for v in available)
                break
        except (TypeError, RuntimeError):
            continue
    scene.render.resolution_x = scene.render.resolution_y = resolution
    scene.render.resolution_percentage = 100
    scene.render.pixel_aspect_x = scene.render.pixel_aspect_y = 1
    scene.render.film_transparent = False
    scene.render.use_border = False
    scene.render.use_crop_to_border = False
    scene.render.use_compositing = False
    scene.render.use_sequencer = False
    scene.render.use_motion_blur = False
    scene.render.image_settings.file_format = 'OPEN_EXR'
    scene.render.image_settings.color_depth = '32'
    scene.render.image_settings.color_mode = 'RGB'
    scene.render.image_settings.exr_codec = 'ZIP'
    camera_data = bpy.data.cameras.new('CKW_ProbeBakeCamera')
    camera_data.type = 'PERSP'
    camera_data.angle = math.pi/2
    camera_data.clip_start, camera_data.clip_end = .001, 1000000
    camera = bpy.data.objects.new('CKW_ProbeBakeCamera', camera_data)
    scene.collection.objects.link(camera)
    camera.location = origin
    scene.camera = camera
    faces = destination.parent/(destination.stem+'-faces')
    faces.mkdir(parents=True, exist_ok=True)
    projection, outputs = RadianceProjection(), []
    for face, direction in enumerate(((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))):
        camera.rotation_euler = Vector(direction).to_track_quat('-Z', 'Y').to_euler()
        bpy.context.view_layer.update()
        rotation = camera.matrix_world.to_3x3()
        path = faces/(str(face)+'.exr')
        scene.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        image = bpy.data.images.load(str(path), check_existing=False)
        pixels = list(image.pixels[:])
        channels = image.channels
        if image.size[:] != (resolution, resolution) or channels < 3:
            raise ValueError('Unexpected baked face dimensions or channels')
        # Blender image rows start at the bottom. Integrate each actual world ray;
        # EXR face roll is therefore independent of Direct3D cube storage order.
        for row in range(resolution):
            y0, y1 = 2*row/resolution-1, 2*(row+1)/resolution-1
            for col in range(resolution):
                x0, x1 = 2*col/resolution-1, 2*(col+1)/resolution-1
                ray = rotation @ Vector(((x0+x1)/2, (y0+y1)/2, -1))
                offset = (row*resolution+col)*channels
                projection.add(tuple(ray), pixels[offset:offset+3], solid_angle(x0, y0, x1, y1))
        outputs.append({'path': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                        'camera_rotation_rows': [list(v) for v in rotation],
                        'color_space': image.colorspace_settings.name})
        bpy.data.images.remove(image)
    if hashlib.sha256(source.read_bytes()).hexdigest() != source_hash:
        raise ValueError('Source scene changed during the bake')
    return write_projection(destination, projection, {
        'blend': str(source), 'sha256': source_hash, 'origin_source_units': origin,
        'resolution': resolution, 'cycles_samples': samples, 'device': device,
        'elapsed_seconds': time.perf_counter()-started, 'faces': outputs,
        'coordinate_contract': 'Source Blender world XYZ must match exported FO4 world XYZ.',
        'energy_calibration': 'Uses the authored Blender scene radiance. Native FO4 lamp energy equivalence requires calibration.',
        'source_file_saved': False})


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--source', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--origin', nargs=3, type=float, required=True)
    parser.add_argument('--resolution', type=int, default=64)
    parser.add_argument('--samples', type=int, default=64)
    args = parser.parse_args(sys.argv[sys.argv.index('--')+1:])
    print(json.dumps(bake(args.source, args.output, args.origin, args.resolution, args.samples), indent=2))
