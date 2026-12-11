"""Read selected paint images from a .blend; write new PNGs without saving it."""
import hashlib
import json
from pathlib import Path
import sys


def export(job_path):
    import bpy
    job_path = Path(job_path).resolve()
    job = json.loads(job_path.read_text())
    source, output = Path(job['source']), Path(job['output'])
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    if before != job['source_sha256']:
        raise ValueError('Blender source changed before export')
    names = [item['image'] for item in job['images']]
    with bpy.data.libraries.load(str(source), link=False) as (available, loaded):
        if any(name not in available.images for name in names):
            raise ValueError('Choose existing named paint images from the Blender file')
        loaded.images = names
    result, dependencies = {}, {}
    for spec, image in zip(job['images'], loaded.images):
        if image is None or image.is_float or image.source not in ('FILE', 'GENERATED'):
            raise ValueError('Use 8-bit file/generated paint images; float, render, movie and tiled images remain untouched')
        expected = 'sRGB' if spec['color_space'] == 'srgb' else 'Non-Color'
        if image.colorspace_settings.name != expected:
            raise ValueError('Blender image color space must explicitly be '+expected+': '+image.name)
        if image.source == 'FILE' and not image.packed_file:
            dependency = Path(bpy.path.abspath(image.filepath, start=str(source.parent))).resolve()
            if not dependency.is_file():
                raise ValueError('Blender image dependency is missing: '+str(dependency))
            dependencies[str(dependency)] = hashlib.sha256(dependency.read_bytes()).hexdigest()
        width, height = image.size
        if not width or not height or image.channels not in (3, 4):
            raise ValueError('Blender paint image must have RGB/RGBA pixels')
        swizzle = spec.get('swizzle', ['r', 'g', 'b', 'a'])
        if swizzle != ['r', 'g', 'b', 'a']:
            if not spec.get('allow_channel_changes', False):
                raise ValueError('Channel changes require explicit allow_channel_changes')
            import array
            original = array.array('f', [0])*(width*height*4)
            image.pixels.foreach_get(original)
            pixels = array.array('f', original)
            for index in range(0, len(pixels), 4):
                for channel, mapping in enumerate(swizzle):
                    invert = mapping.startswith('1-')
                    mapping = mapping[2:] if invert else mapping
                    value = float(mapping) if mapping in ('0', '1') else original[index+'rgba'.index(mapping)]
                    pixels[index+channel] = 1-value if invert else value
            # Only the explicitly selected channel edit uses a new in-memory image.
            changed = bpy.data.images.new(image.name+'_Roundtrip', width=width, height=height, alpha=True, float_buffer=False)
            changed.colorspace_settings.name = expected
            changed.pixels.foreach_set(pixels)
            image = changed
        image.file_format = 'PNG'
        target = output/spec['name']
        image.save(filepath=str(target), save_copy=True)
        result[str(target)] = {'sha256': hashlib.sha256(target.read_bytes()).hexdigest(),
                               'color_space': spec['color_space'], 'swizzle': swizzle,
                               'width': width, 'height': height}
    if hashlib.sha256(source.read_bytes()).hexdigest() != before:
        raise ValueError('Blender authoring source changed during export')
    if any(hashlib.sha256(Path(path).read_bytes()).hexdigest() != expected for path, expected in dependencies.items()):
        raise ValueError('An external Blender paint image changed during export')
    (output/'application-result.json').write_text(json.dumps({'version': bpy.app.version_string, 'files': result, 'dependencies': dependencies}, indent=2))


if __name__ == '__main__':
    export(sys.argv[sys.argv.index('--')+1])
