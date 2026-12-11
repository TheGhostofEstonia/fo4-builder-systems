import math
import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lighting_lab.probes import RadianceProjection, solid_angle
from lighting_lab.probe_profiles import cell_key, encode, validate
import tomllib


def rays(resolution):
    for face in range(6):
        for row in range(resolution):
            y0, y1 = 2*row/resolution-1, 2*(row+1)/resolution-1
            v = (y0+y1)/2
            for col in range(resolution):
                x0, x1 = 2*col/resolution-1, 2*(col+1)/resolution-1
                u = (x0+x1)/2
                ray = ((1, v, -u), (-1, v, u), (u, 1, -v), (u, -1, v), (u, v, 1), (-u, v, -1))[face]
                length = math.sqrt(sum(v*v for v in ray))
                yield tuple(v/length for v in ray), solid_angle(x0, y0, x1, y1)


class ProbeTests(unittest.TestCase):
    def profile(self):
        return {'version': 1, 'basis': 'FO4_IBL_RADIANCE_SH2_NEGATED_CUBE_RAY_V1',
                'units': 'scene_linear_radiance', 'probes': [{
                    'cell': '0x800~Example.esp', 'shR': [1, 0, 0, 0],
                    'shG': [2, 0, 0, 0], 'shB': [3, 0, 0, 0], 'scale': 1}]}

    def test_native_profile_roundtrip_retains_radiance_without_preconvolution(self):
        value = self.profile()
        self.assertEqual(tomllib.loads(encode(value).decode()), value)

    def test_profile_rejects_duplicate_cells_unknown_fields_and_nonfinite_radiance(self):
        value = self.profile()
        value['probes'].append(copy.deepcopy(value['probes'][0]))
        value['probes'][1]['cell'] = '0x0800~EXAMPLE.esp'
        with self.assertRaises(ValueError):
            validate(value)
        for field, invalid in [('shR', [-1, 0, 0, 0]), ('shG', [1, float('nan'), 0, 0]),
                               ('shB', [1, 0, 0]), ('scale', True), ('radius', 100)]:
            value = self.profile()
            value['probes'][0][field] = invalid
            with self.assertRaises(ValueError):
                validate(value)

    def test_cell_keys_cannot_escape_data_or_use_runtime_load_slots(self):
        self.assertEqual(cell_key('0x000abc~Example.esp'), '0xABC~Example.esp')
        for value in ('0x01000800~Example.esp', '0x0~Example.esp', '0x800~../Example.esp',
                      '0x800~C:\\Example.esp', '0x800~Example.esp\n'):
            with self.assertRaises(ValueError):
                cell_key(value)

    def test_six_cube_faces_cover_exactly_four_pi(self):
        self.assertAlmostEqual(sum(weight for _, weight in rays(16)), 4*math.pi, places=10)

    def test_uniform_radiance_has_native_dc_and_zero_directional_terms(self):
        projection = RadianceProjection()
        color = (.1, .2, .3)
        for ray, weight in rays(16):
            projection.add(ray, color, weight)
        result = projection.result()
        for channel in range(3):
            self.assertAlmostEqual(result['coefficients_rgb'][channel][0], color[channel]*math.sqrt(4*math.pi), places=10)
            for value in result['coefficients_rgb'][channel][1:]:
                self.assertAlmostEqual(value, 0, places=10)

    def test_directional_gradient_uses_native_negated_ray_signs(self):
        projection = RadianceProjection()
        for ray, weight in rays(32):
            projection.add(ray, (1+.5*ray[0], 1+.5*ray[1], 1+.5*ray[2]), weight)
        rgb = projection.result()['coefficients_rgb']
        expected = .5*math.sqrt(4*math.pi/3)
        self.assertAlmostEqual(rgb[0][3], expected, places=8)
        self.assertAlmostEqual(rgb[1][1], expected, places=8)
        self.assertAlmostEqual(rgb[2][2], -expected, places=8)

    def test_incomplete_sphere_and_invalid_samples_are_rejected(self):
        projection = RadianceProjection()
        projection.add((1, 0, 0), (1, 1, 1), 1)
        with self.assertRaises(ValueError):
            projection.result()
        for ray, rgb, weight in (((0, 0, 0), (1, 1, 1), 1), ((1, 0, 0), (float('nan'), 1, 1), 1), ((1, 0, 0), (1, 1, 1), -1)):
            with self.assertRaises(ValueError):
                projection.add(ray, rgb, weight)


if __name__ == '__main__':
    unittest.main()
