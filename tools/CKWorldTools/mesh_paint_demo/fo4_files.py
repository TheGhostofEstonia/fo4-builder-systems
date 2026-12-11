"""Small BGSM v2 writer. DDS compression is delegated to existing DirectXTex."""
import hashlib
import importlib.util
import io
import math
import struct
from pathlib import Path


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_bgsm(path, reader_path, diffuse, normal, specular, *, emissive=False, alpha_test=False,
               emission_color=(1, 1, 1), emission_strength=1):
    # Use the installed reader's field definitions instead of maintaining a
    # second, potentially divergent BGSM structure. Write fields without padding.
    spec = importlib.util.spec_from_file_location('ckmp_bgsm_reader', reader_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if len(emission_color) != 3 or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0 for v in emission_color):
        raise ValueError('Emission colour must contain three finite nonnegative linear values')
    if isinstance(emission_strength, bool) or not isinstance(emission_strength, (int, float)) or not math.isfinite(emission_strength) or not 0 <= emission_strength <= 100000:
        raise ValueError('Emission strength must be finite and from 0 to 100000')
    material = module.BGSMaterial()
    material.specularEnabled = True
    material.specularColor = (1, 1, 1)
    material.specularMult = 1
    material.receiveShadows = True
    material.castShadows = True
    material.emitEnabled = emissive
    material.emittanceColor = tuple(emission_color)
    material.emittanceMult = emission_strength
    material.alphatest = alpha_test
    material.twoSided = alpha_test
    fields = iter(material._fields_)
    raw = bytearray()

    def through(last):
        for name, kind in fields:
            value = getattr(material, name)
            if hasattr(kind, '_length_'):
                fmt = '<' + (str(kind._length_) + 's' if kind._type_._type_ == 'c'
                             else kind._type_._type_ * kind._length_)
                raw.extend(struct.pack(fmt, value) if fmt.endswith('s') else struct.pack(fmt, *value))
            else:
                raw.extend(struct.pack('<' + kind._type_, value))
            if name == last:
                return

    def skip(last):
        for name, _ in fields:
            if name == last:
                return

    def text(value):
        data = value.replace('/', '\\').encode('utf-8') + b'\0' if value else b''
        raw.extend(struct.pack('<I', len(data)) + data)

    through('environmentMappingMaskScale')
    skip('depthBias')
    through('grayscaleToPaletteColor')
    skip('maskWrites')
    for value in (diffuse, normal, specular, '', '', '', '', '', ''):
        text(value)
    through('enableEditorAlphaRef')
    skip('translucencyTurbulence')
    through('wetnessMetalness')
    skip('porosityValue')
    text('')  # RootMaterialPath
    through('emitEnabled')
    if emissive:
        through('emittanceColor')
    else:
        skip('emittanceColor')
    through('externalEmittance')
    skip('adaptativeEmissive_FinalExposureMax')
    through('grayscaleToPaletteScale')
    through('skewSpecularAlpha')
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    check = module.BGSMaterial(str(path))
    stream = io.BytesIO(raw)
    check._read(stream)
    if stream.tell() != len(raw):
        raise ValueError('BGSM readback did not consume the complete file')
    expected = {'Diffuse': diffuse, 'Normal': normal, 'Specular': specular}
    for key, value in expected.items():
        if check.textures.get(key, '').replace('\\', '/').lower() != value.replace('\\', '/').lower():
            raise ValueError('BGSM texture readback mismatch: ' + key)
    return expected
