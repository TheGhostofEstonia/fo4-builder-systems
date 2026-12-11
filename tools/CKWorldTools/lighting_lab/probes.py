"""Scene-linear radiance projection matching FO4's existing RGB x SH2 contract."""
import json
import math
from pathlib import Path

Y00 = 0.2820947917738781
Y1 = 0.4886025119029199
BASIS = 'FO4_IBL_RADIANCE_SH2_NEGATED_CUBE_RAY_V1'


def solid_angle(x0, y0, x1, y1):
    def area(x, y):
        return math.atan2(x*y, math.sqrt(x*x+y*y+1))
    return area(x1, y1)-area(x0, y1)-area(x1, y0)+area(x0, y0)


class RadianceProjection:
    def __init__(self):
        self.coefficients = [[0.0]*4 for _ in range(3)]
        self.compensation = [[0.0]*4 for _ in range(3)]
        self.weight, self.samples = 0.0, 0

    def add(self, ray, rgb, weight):
        if len(ray) != 3 or len(rgb) != 3 or not all(math.isfinite(v) for v in (*ray, *rgb, weight)) or weight <= 0:
            raise ValueError('Projection samples need finite rays/RGB and positive solid angle')
        length = math.sqrt(sum(v*v for v in ray))
        if length < 1e-12:
            raise ValueError('Projection ray cannot be zero')
        x, y, z = (-v/length for v in ray)
        basis = (Y00, -Y1*y, Y1*z, -Y1*x)
        for channel in range(3):
            for i in range(4):
                term = rgb[channel]*basis[i]*weight-self.compensation[channel][i]
                new_sum = self.coefficients[channel][i]+term
                self.compensation[channel][i] = (new_sum-self.coefficients[channel][i])-term
                self.coefficients[channel][i] = new_sum
        self.weight += weight
        self.samples += 1

    def result(self):
        if abs(self.weight-4*math.pi) > .001:
            raise ValueError('Probe must cover a complete sphere of solid angle 4*pi')
        if any(abs(v) > 65504 for channel in self.coefficients for v in channel):
            raise ValueError('Baked SH coefficients exceed the renderer half-float range; adjust authored exposure')
        return {'basis': BASIS, 'units': 'scene_linear_radiance', 'coefficients_rgb': self.coefficients,
                'solid_angle': self.weight, 'samples': self.samples,
                'convolution': 'None. Native IBL convolves and evaluates its SH model at shading time.'}


def write_projection(path, projection, provenance):
    result = {**projection.result(), 'source': provenance,
              'scope': 'One uniform ambient probe for one closed interior cell; no spatial visibility interpolation.'}
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(result, indent=2, allow_nan=False), encoding='utf-8')
    return result


def bake_scene(source, origin, resolution=64, samples=64, log=print):
    """Use the configured pipeline Blender in a separate, unsaved process."""
    from . import ROOT
    from pipeline import CONFIG, read_json, run
    import time
    import uuid
    source = Path(source).resolve()
    if source.suffix.lower() != '.blend' or not source.is_file():
        raise ValueError('Choose a saved Blender scene')
    if len(origin) != 3 or not all(math.isfinite(v) for v in origin):
        raise ValueError('Enter three finite Blender world coordinates')
    if type(resolution) is not int or not 16 <= resolution <= 256 or type(samples) is not int or not 1 <= samples <= 1024:
        raise ValueError('Resolution must be 16..256; samples must be 1..1024')
    blender = Path(read_json(CONFIG)['blender'])
    if not blender.is_file():
        raise ValueError('Configure Blender in FalloutAnimationPipeline/config.json')
    job = ROOT/'probes'/'bakes'/(time.strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:6])
    job.mkdir(parents=True)
    output = job/'probe.json'
    run([blender, '--background', '--factory-startup', '--disable-autoexec', '--python-exit-code', '1',
         '--python', ROOT/'blender_probe.py', '--', '--source', source, '--output', output,
         '--origin', *map(str, origin), '--resolution', str(resolution), '--samples', str(samples)],
        job, 'bake-probe', log, timeout=3600)
    value = json.loads(output.read_text(encoding='utf-8'))
    if value.get('basis') != BASIS or value.get('units') != 'scene_linear_radiance':
        raise ValueError('Blender did not produce the expected radiance bake')
    log('Radiance bake: '+str(output))
    return output
