"""GIMP 3.2 batch export of a visible XCF composite; never saves the XCF."""
import hashlib
import json
from pathlib import Path


def export(job_path):
    from gi.repository import Gimp, Gio
    job = json.loads(Path(job_path).read_text())
    source, output = Path(job['source']), Path(job['output'])
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    if before != job['source_sha256'] or len(job['images']) != 1:
        raise ValueError('GIMP export needs one unchanged source/composite per job')
    image = Gimp.file_load(Gimp.RunMode.NONINTERACTIVE, Gio.File.new_for_path(str(source)))
    if image is None:
        raise ValueError('GIMP could not open the authoring image')
    try:
        spec = job['images'][0]
        if spec['color_space'] == 'srgb' and not image.get_effective_color_profile().is_equal(Gimp.ColorProfile.new_rgb_srgb()):
            raise ValueError('Convert this color image to the sRGB profile explicitly in GIMP before exporting; no automatic profile conversion is performed')
        if spec.get('swizzle', ['r', 'g', 'b', 'a']) != ['r', 'g', 'b', 'a']:
            raise ValueError('Edit channels in GIMP explicitly; composite export does not repack channels')
        target = output/spec['name']
        procedure = Gimp.get_pdb().lookup_procedure('file-png-export')
        config = procedure.create_config()
        for key, value in {'run-mode': Gimp.RunMode.NONINTERACTIVE, 'image': image,
                           'file': Gio.File.new_for_path(str(target)), 'interlaced': False,
                           'save-transparent': True, 'include-color-profile': True}.items():
            config.set_property(key, value)
        returned = procedure.run(config)
        if returned.index(0) != Gimp.PDBStatusType.SUCCESS or not target.is_file():
            raise ValueError('GIMP PNG export failed')
        result = {'version': Gimp.version(), 'files': {str(target): {
            'sha256': hashlib.sha256(target.read_bytes()).hexdigest(), 'color_space': spec['color_space'],
            'swizzle': ['r', 'g', 'b', 'a'], 'width': image.get_width(), 'height': image.get_height(),
            'precision': str(image.get_precision()), 'scope': 'visible layer composite; XCF layers preserved in source'}}}
        if hashlib.sha256(source.read_bytes()).hexdigest() != before:
            raise ValueError('GIMP authoring source changed during export')
        (output/'application-result.json').write_text(json.dumps(result, indent=2))
    finally:
        image.delete()
