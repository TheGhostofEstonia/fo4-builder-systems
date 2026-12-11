"""Operations analysis: headway, SPAD, signal use, crossings, platforms, dwell and the SVG diagrams (pure Python, no Blender).

Fabricated manifests carry only what train_operations reads: cars[] (offset_m, length_m, doors, doors_right) for the consist
extents and door sides, and optionally platform_settings.length_m. Everything else comes from the in-memory config."""
from pathlib import Path
import json
import math
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from object_route import Route, train_phase
import train_operations as ops

NS = "{http://www.w3.org/2000/svg}"
CAR = {"offset_m": 0.0, "length_m": 8.0, "doors": ["door"], "doors_right": []}
MANIFEST = {"cars": [CAR]}  # one 8 m car: front = rear = 4 m
L20 = math.tau * 20
LOOP = {"radius_m": 20, "station_spacing_m": 42, "speed_m_s": 8, "fps": 10}
# Two trains half a cycle (= half the loop) apart and two signals half a loop apart: each block always holds a train.
CRAMPED = {"radius_m": 20, "stations_m": [0, L20 / 2], "speed_m_s": 8, "fps": 10, "trains": 2, "signals": {"positions_m": [10, 10 + L20 / 2]}}
L40 = math.tau * 40
SANE = {"radius_m": 40, "stations_m": [i * L40 / 4 for i in range(4)], "speed_m_s": 8, "max_accel_m_s2": 1, "fps": 10, "trains": 2,
        "signals": {}, "station_names": ["North", "East", "South", "West"], "dwell_s": 8}


def codes(rep, severity=None):
    return [f["code"] for f in rep["findings"] if severity in (None, f["severity"])]


def parse(svg):
    return ET.fromstring(svg)


class ReportTests(unittest.TestCase):
    def test_sane_layout_has_no_spad(self):
        rep, ctx = ops.analyse(SANE, MANIFEST)
        self.assertEqual(len(ctx.signals), 4)
        self.assertEqual(rep["spad_count"], 0)
        self.assertNotIn("SIGNAL_ALWAYS_RED", codes(rep))
        self.assertNotIn("SIGNAL_NEVER_RED", codes(rep))
        self.assertEqual(rep["summary"]["error"], 0)

    def test_cramped_layout_passes_signals_at_danger_and_is_always_red(self):
        rep, _ = ops.analyse(CRAMPED, MANIFEST)
        self.assertGreater(rep["spad_count"], 0)
        self.assertIn("SPAD", codes(rep, "error"))
        self.assertTrue(all(s["always_red"] for s in rep["signals"]))
        self.assertEqual(codes(rep).count("SIGNAL_ALWAYS_RED"), 2)

    def test_headway_matches_route_sampling(self):
        rep, ctx = ops.analyse(SANE, MANIFEST)
        route = ctx.route
        expected = min((route.sample(train_phase(route, f, 1, 2))["distance"] - route.sample(f)["distance"]) % route.length - 8
                       for f in range(route.frames + 1))
        expected = min(expected, min((route.sample(f)["distance"] - route.sample(train_phase(route, f, 1, 2))["distance"]) % route.length - 8
                                     for f in range(route.frames + 1)))
        self.assertAlmostEqual(rep["headway"]["min_gap_m"], expected, places=6)
        self.assertIn("HEADWAY_MIN", codes(rep, "info"))
        low, _ = ops.analyse({**SANE, "min_headway_m": 1000}, MANIFEST)
        self.assertIn("HEADWAY_BELOW_LIMIT", codes(low, "error"))
        self.assertIsNone(ops.analyse(LOOP, MANIFEST)[0]["headway"])

    def test_crossing_warning_too_short_for_approach(self):
        short, _ = ops.analyse({**LOOP, "crossings": [{"at_m": 60, "warning_s": 6}]}, MANIFEST)
        self.assertIn("CROSSING_MARGIN_SHORT", codes(short, "warning"))
        (approach,) = short["crossings"][0]["approaches"]
        self.assertAlmostEqual(approach["down_before_arrival_s"], 6 - 4, delta=0.15)
        self.assertGreater(approach["approach_speed_m_s"], 0)
        long, _ = ops.analyse({**LOOP, "crossings": [{"at_m": 60, "warning_s": 15}]}, MANIFEST)
        self.assertNotIn("CROSSING_MARGIN_SHORT", codes(long))
        self.assertIn("CROSSING_APPROACH", codes(long))

    def test_crossing_at_a_stop_or_in_a_platform(self):
        rep, _ = ops.analyse({**LOOP, "platforms": {}, "crossings": [{"at_m": 43, "warning_s": 10}]}, MANIFEST)
        self.assertIn("CROSSING_BLOCKED_AT_STOP", codes(rep, "error"))
        self.assertIn("CROSSING_IN_PLATFORM", codes(rep, "error"))
        near, _ = ops.analyse({**LOOP, "crossings": [{"at_m": 52, "warning_s": 10}]}, MANIFEST)
        self.assertIn("CROSSING_NEAR_STOP", codes(near, "warning"))

    def test_dwell_margin_and_schedule_slack(self):
        rep, _ = ops.analyse(LOOP, MANIFEST)  # dwell 6 s - (1.2 + 3 + 1.2) leaves 0.6 s < 1 s
        self.assertEqual(codes(rep).count("DWELL_MARGIN_SHORT"), 3)
        ok, _ = ops.analyse({**LOOP, "dwell_s": 8}, MANIFEST)
        self.assertNotIn("DWELL_MARGIN_SHORT", codes(ok))
        sched, _ = ops.analyse({**LOOP, "schedule": {"first_departure": "06:00", "every_minutes": 60, "last_departure": "08:00"}}, MANIFEST)
        plan = sched["schedule"]
        self.assertAlmostEqual(plan["slack_s"], 180 - Route(LOOP).frames / 10)
        self.assertEqual(plan["slots"], ["06:00", "07:00", "08:00"])
        self.assertIn("SCHEDULE_SLACK", codes(sched, "info"))

    def test_platform_door_alignment(self):
        two = {"cars": [dict(CAR), {**CAR, "offset_m": 9.0}]}
        ok, _ = ops.analyse({**LOOP, "platforms": {}}, two)  # default length = consist + 4
        self.assertIn("PLATFORM_DOORS_OK", codes(ok))
        self.assertIn("PLATFORM_HEIGHT_UNVERIFIED", codes(ok))
        short, _ = ops.analyse({**LOOP, "platforms": {"length_m": 10}}, two)
        self.assertEqual(codes(short).count("PLATFORM_DOORS_OUTSIDE"), 3)
        self.assertEqual(short["platforms"][0]["cars_outside"][0]["car"], 1)


class DiagramTests(unittest.TestCase):
    def setUp(self):
        _, self.ctx = ops.analyse({**SANE, "crossings": [{"at_m": 30, "warning_s": 12}],
                                   "schedule": {"first_departure": "06:00", "every_minutes": 30, "last_departure": "07:00"}}, MANIFEST)

    def texts(self, root):
        return [t.text for t in root.iter(NS + "text")]

    def test_route_plan(self):
        root = parse(ops.route_plan_svg(self.ctx))
        for name in SANE["station_names"]:
            self.assertIn(name, self.texts(root))
        self.assertEqual(len([g for g in root.iter(NS + "g") if g.get("class") == "signal"]), 4)
        self.assertEqual(len([g for g in root.iter(NS + "g") if g.get("class") == "crossing"]), 1)
        self.assertTrue([p for p in root.iter(NS + "polyline") if p.get("class") == "track"])

    def test_timetable_diagram(self):
        root = parse(ops.timetable_svg(self.ctx))
        trains = [g for g in root.iter(NS + "g") if g.get("class") == "train"]
        self.assertEqual(len(trains), 2)
        self.assertTrue(all(g.findall(NS + "polyline") for g in trains))
        self.assertTrue(set(SANE["station_names"]) <= set(self.texts(root)))
        rects = [r.get("class") for r in root.iter(NS + "rect")]
        self.assertIn("signal-red", rects)
        self.assertIn("crossing-band", rects)
        self.assertIn("dwell", rects)
        self.assertTrue(any(g.get("class") == "schedule" for g in root.iter(NS + "g")))

    def test_speed_profile(self):
        root = parse(ops.speed_svg(self.ctx))
        classes = [p.get("class") for p in root.iter(NS + "polyline")]
        self.assertEqual(sorted(classes), ["cap", "lateral", "speed"])
        self.assertTrue(set(SANE["station_names"]) <= set(self.texts(root)))

    def test_write_reports_shuttle(self):
        shuttle = {"route_type": "shuttle", "path_m": [[0, 0, 0], [60, 0, 0]], "stations_m": [10, 50], "speed_m_s": 8, "fps": 10,
                   "signals": {}, "crossings": [{"at_m": 30, "warning_s": 10}], "platforms": {}}
        with tempfile.TemporaryDirectory() as tmp:
            paths = ops.write_reports(shuttle, MANIFEST, tmp)
            self.assertEqual(set(paths), set(ops.FILES))
            for key, path in paths.items():
                if path.endswith(".svg"):
                    parse(Path(path).read_text(encoding="utf-8"))
            rep = json.loads(Path(paths["report_json"]).read_text(encoding="utf-8"))
            self.assertEqual(rep["spad_count"], 0)
            self.assertEqual(len(rep["crossings"][0]["approaches"]), 2)  # out and back


class CliTests(unittest.TestCase):
    def test_metro_loop(self):
        manifest = ROOT / "test-output/metro-loop/object-manifest.json"
        if not manifest.is_file():
            self.skipTest("metro-loop has not been built")
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run([sys.executable, str(ROOT / "train_operations.py"), str(ROOT / "examples/metro-loop.json"),
                                     "--manifest", str(manifest), "--out", tmp], capture_output=True, text=True, timeout=300)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("SPAD count 0", result.stdout)
            for name in ops.FILES.values():
                self.assertTrue((Path(tmp) / name).is_file(), name)
            rep = json.loads((Path(tmp) / "operations-report.json").read_text(encoding="utf-8"))
            built = json.loads(manifest.read_text())
            self.assertAlmostEqual(rep["headway"]["min_gap_m"], built["min_headway_observed_m"], places=3)
            self.assertEqual(len(rep["signals"]), len(built["signals"]["signals"]))
            self.assertNotIn("SIGNAL_MANIFEST_MISMATCH", codes(rep))
            root = parse((Path(tmp) / "timetable-diagram.svg").read_text(encoding="utf-8"))
            self.assertEqual(len([g for g in root.iter(NS + "g") if g.get("class") == "train"]), 2)
            self.assertIn("Park Street", (Path(tmp) / "route-plan.svg").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
