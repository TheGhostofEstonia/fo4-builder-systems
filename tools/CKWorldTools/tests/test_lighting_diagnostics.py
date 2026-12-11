import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lighting_lab.diagnostics import coverage, inspect_point, write_diagnostics


def light(key='point', position=(0, 0, 0), radius=10, **changes):
    return {'key': key, 'radius': radius, 'transform': [*position, 0, 0, 0], **changes}


class DiagnosticsTests(unittest.TestCase):
    def test_sphere_boundary_and_height_are_three_dimensional(self):
        report = {'lights': [light()]}
        self.assertEqual(len(inspect_point(report, (6, 8, 0))['candidate_lights']), 1)
        self.assertEqual(inspect_point(report, (6, 8, .01))['candidate_lights'], [])
        self.assertTrue(all(v == 0 for row in coverage(report, height=11)['counts'] for v in row))

    def test_disabled_lights_do_not_inflate_coverage(self):
        report = {'lights': [light('active'), light('disabled', initially_disabled=True), light('off', off_by_default=True)]}
        self.assertEqual([r['reference'] for r in inspect_point(report, (0, 0, 0))['candidate_lights']], ['active'])
        self.assertEqual(max(v for row in coverage(report)['counts'] for v in row), 1)

    def test_shadow_metric_and_spotlight_uncertainty(self):
        report = {'lights': [light('plain'), light('shadow', shadow=True, spot=True)]}
        result = inspect_point(report, (0, 0, 0))
        self.assertIn('cone orientation unresolved', next(v for v in result['candidate_lights'] if v['reference'] == 'shadow')['status'])
        grid = coverage(report)
        self.assertEqual(max(v for row in grid['counts'] for v in row), 2)
        self.assertEqual(max(v for row in grid['shadow_counts'] for v in row), 1)

    def test_provenance_retains_sources_without_claiming_final_brightness(self):
        ambient = {'ambient_rgb': {'value': [20, 30, 40], 'plugin': 'Room.esm', 'subrecord': 'DATA', 'inherited': True}}
        result = inspect_point({'lights': [], 'effective_lighting': ambient}, (0, 0, 0))
        self.assertEqual(result['ambient_and_fog_provenance'], ambient)
        self.assertIn('Final per-pixel light contributions', result['unavailable'])

    def test_nonfinite_and_unbounded_work_are_rejected(self):
        for point in ((float('nan'), 0, 0), (True, 0, 0), (0, 0)):
            with self.assertRaises(ValueError):
                inspect_point({}, point)
        for resolution in (7, 129, True, 64.5):
            with self.assertRaises(ValueError):
                coverage({}, resolution=resolution)
        with self.assertRaises(ValueError):
            coverage({'lights': [light()] * 4097})

    def test_report_strings_cannot_inject_html_or_scripts(self):
        text = '</script><script>alert(1)</script>'
        report = {'cell': {'editor_id': text}, 'lights': [light(text)]}
        with tempfile.TemporaryDirectory() as tmp:
            path = write_diagnostics(report, tmp)
            page = path.read_text()
            self.assertNotIn(text, page)
            self.assertIn('\\u003c/script', page)
            self.assertEqual(json.loads((Path(tmp)/'diagnostics.json').read_text())['report'], report)


if __name__ == '__main__':
    unittest.main()
