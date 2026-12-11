"""Curve/zone speed profiles, corner rounding and timetables on Route (pure Python, no Blender)."""
from pathlib import Path
import csv
import importlib.util
import json
import math
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from object_route import G, Route

BACKUP = ROOT / "backups/pre-claude-trains-20261108/object_route.py"
SHUTTLE = {"route_type": "shuttle", "path_m": [[0, 0, 0], [100, 0, 0], [100, 100, 5]], "stations_m": [10, 100, 190],
           "max_accel_m_s2": 1.0, "speed_m_s": 12, "follow_grade": True, "bank_max_deg": 6, "heading_window_m": 2,
           "station_doors": ["left", "both", "right"]}
RECTANGLE = [[0, 0, 0], [200, 0, 0], [200, 100, 0], [0, 100, 0]]
CURVY = {"path_m": RECTANGLE, "corner_radius_m": 20, "max_accel_m_s2": 1, "max_lateral_m_s2": .8, "speed_m_s": 15, "stations_m": [0, 300]}
ZONED = {"route_type": "shuttle", "path_m": [[0, 0, 0], [100, 0, 0], [100, 100, 5]], "corner_radius_m": 15, "max_accel_m_s2": 1.1,
         "max_decel_m_s2": .6, "max_lateral_m_s2": .6, "heading_window_m": 2, "bank_max_deg": 5, "speed_m_s": 14,
         "speed_limits": [{"from_m": 30, "to_m": 50, "speed_m_s": 3}], "station_doors": None}


def samples(route):
    return [route.sample(f) for f in range(route.frames + 1)]


class LegacyTests(unittest.TestCase):
    def test_routes_without_new_keys_are_unchanged(self):
        spec = importlib.util.spec_from_file_location("object_route_backup", BACKUP)
        old = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(old)
        configs = ({}, SHUTTLE, {"radius_m": 30, "station_spacing_m": 60, "speed_m_s": 8, "max_accel_m_s2": 1, "bank_max_deg": 4},
                   {"path_m": RECTANGLE, "stations_m": [0, 300], "max_accel_m_s2": .8, "speed_m_s": 15},
                   {"path_m": RECTANGLE, "speed_m_s": 10, "station_dwell_s": [8] * 12, "station_doors": ["right"] * 12})
        for config in configs:
            with self.subTest(config=config):
                new, ref = Route(config), old.Route(config)
                self.assertEqual((new.frames, new.travel, new.starts, new.stations), (ref.frames, ref.travel, ref.starts, ref.stations))
                for f in range(0, new.frames + 1, max(1, new.frames // 97)):
                    self.assertEqual(new.sample(f), ref.sample(f))
                self.assertEqual(new.report(), ref.report())


class SpeedProfileTests(unittest.TestCase):
    def check_limits(self, config):
        route = Route(config)
        rows = samples(route)
        speeds = [abs(s["velocity"]) for s in rows]
        for s in rows:
            pose = route.pose(s["distance"])
            # pose() reads polyline curvature to about 1% (heading steps counted over 1 m).
            self.assertLessEqual(s["velocity"] ** 2 * abs(pose["curvature"]) - G * math.tan(abs(pose["bank"])), config["max_lateral_m_s2"] * 1.02)
        change = [(b - a) * route.fps for a, b in zip(speeds, speeds[1:])]
        self.assertLessEqual(max(change), config["max_accel_m_s2"] + 1e-6)
        self.assertGreaterEqual(min(change), -config.get("max_decel_m_s2", config["max_accel_m_s2"]) - 1e-6)
        self.assertLessEqual(max(speeds), config["speed_m_s"] + 1e-6)
        return route, rows

    def test_curves_cap_lateral_acceleration_and_slow_the_train(self):
        route, rows = self.check_limits(CURVY)
        curve = [abs(s["velocity"]) for s in rows if abs(route.pose(s["distance"])["curvature"]) > .045]
        straight = [abs(s["velocity"]) for s in rows if abs(route.pose(s["distance"])["curvature"]) < 1e-6]
        self.assertLess(max(curve), math.sqrt(.8 * 20) * 1.02)
        self.assertGreater(max(straight), 2 * max(curve))
        report = route.report()
        self.assertTrue(all("curve" in leg["binding"] for leg in report["speed_profile"]))
        self.assertLess(report["max_uncompensated_lateral_m_s2"], .8 * 1.02)

    def test_circle_with_bank_and_separate_braking(self):
        config = {"radius_m": 40, "station_spacing_m": 120, "max_accel_m_s2": 1, "max_decel_m_s2": .5, "max_lateral_m_s2": .5,
                  "bank_max_deg": 3, "speed_m_s": 15}
        route, _ = self.check_limits(config)
        cap = math.sqrt((.5 + G * math.tan(math.radians(3))) * 40)
        self.assertAlmostEqual(max(p["peak_m_s"] for p in route.profiles), cap, places=6)
        # Braking at half the acceleration takes longer than the symmetric trapezoid.
        self.assertGreater(route.frames, Route({**config, "max_decel_m_s2": 1}).frames)

    def test_zones_hold_in_both_directions(self):
        route, rows = self.check_limits(ZONED)
        inside = [s for s in rows if 30 <= s["distance"] <= 50 and s["moving"]]
        self.assertTrue(any(s["velocity"] > 0 for s in inside) and any(s["velocity"] < 0 for s in inside))
        self.assertLessEqual(max(abs(s["velocity"]) for s in inside), 3 + .05)
        self.assertIn("zone", route.report()["speed_profile"][0]["binding"])

    def test_loop_leg_across_the_wrap_point(self):
        config = {"path_m": RECTANGLE, "stations_m": [100, 500], "max_accel_m_s2": 1, "speed_m_s": 12,
                  "speed_limits": [{"from_m": 0, "to_m": 10, "speed_m_s": 2}, {"from_m": 580, "to_m": 600, "speed_m_s": 2}]}
        route = Route(config)
        near = [abs(s["velocity"]) for s in samples(route) if s["moving"] and (s["distance"] % 600 <= 10 or s["distance"] % 600 >= 580)]
        self.assertTrue(near)
        self.assertLessEqual(max(near), 2 + .05)

    def test_profile_keys_need_acceleration_and_valid_zones(self):
        for key, value in (("max_lateral_m_s2", .8), ("speed_limits", [{"from_m": 1, "to_m": 2, "speed_m_s": 3}]), ("max_decel_m_s2", 1)):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "max_accel_m_s2"):
                Route({key: value})
        bad = ([{"from_m": 5, "to_m": 2, "speed_m_s": 3}], [{"from_m": 0, "to_m": 1e6, "speed_m_s": 3}], [{"from_m": 0, "to_m": 5, "speed_m_s": 0}],
               [{"from_m": 0, "to_m": 5}], [{"from_m": float("nan"), "to_m": 5, "speed_m_s": 2}])
        for zones in bad:
            with self.subTest(zones=zones), self.assertRaisesRegex(ValueError, "speed_limits"):
                Route({"max_accel_m_s2": 1, "speed_limits": zones})
        with self.assertRaises(ValueError):
            Route({"max_accel_m_s2": 1, "max_lateral_m_s2": -1})


class CornerTests(unittest.TestCase):
    def assert_smooth(self, route, limit_deg):
        steps = int(route.length / .5)
        yaws = [route.point(i * .5)[1] for i in range(steps + 1)]
        self.assertLess(max(abs(math.remainder(b - a, math.tau)) for a, b in zip(yaws, yaws[1:])), math.radians(limit_deg))

    def test_loop_corners_become_arcs(self):
        square = [[0, 0, 0], [100, 0, 0], [100, 100, 0], [0, 100, 0]]
        route = Route({"path_m": square, "corner_radius_m": 10})
        self.assert_smooth(route, 3)
        self.assertEqual(len(route.corners), 4)
        self.assertTrue(all(c["radius_m"] >= 10 - 1e-9 and not c["shrunk"] for c in route.corners))
        self.assertAlmostEqual(route.length, 400 - 4 * (20 - 5 * math.pi), places=2)
        self.assertAlmostEqual(min(1 / abs(route.pose(d)["curvature"]) for d in range(0, 380, 1) if route.pose(d)["curvature"]), 10, delta=.2)
        # Distance 0 sits at the middle of the wrap arc, beside the first authored point.
        self.assertAlmostEqual(math.hypot(*route.point(0)[0][:2]), 10 * (math.sqrt(2) - 1), places=3)
        report = route.report()["corner_rounding"]
        self.assertEqual((report["original_length_m"], report["rounded_length_m"]), (400, route.length))
        unrounded = Route({"path_m": square})
        with self.assertRaises(AssertionError):
            self.assert_smooth(unrounded, 3)

    def test_tight_corners_shrink_and_are_recorded(self):
        route = Route({"path_m": [[0, 0, 0], [100, 0, 0], [100, 6, 0], [0, 6, 0]], "corner_radius_m": 10})
        self.assertTrue(all(c["shrunk"] and abs(c["radius_m"] - 3) < 1e-9 for c in route.corners))
        self.assertTrue(any("corner_radius_m" in w for w in route.report()["warnings"]))

    def test_shuttle_ends_stay_and_grade_follows_the_arc(self):
        route = Route({"route_type": "shuttle", "path_m": [[0, 0, 0], [50, 0, 0], [50, 50, 10]], "corner_radius_m": 15})
        self.assertEqual([c["vertex"] for c in route.corners], [1])
        self.assertEqual(route.point(0)[0], (0, 0, 0))
        self.assertEqual(route.point(route.length)[0], (50, 50, 10))
        self.assert_smooth(route, 3)
        heights = [route.point(i * .5)[0][2] for i in range(int(route.length / .5) + 1)]
        self.assertTrue(all(0 <= b - a < .2 for a, b in zip(heights, heights[1:])))

    def test_stations_refer_to_the_rounded_path(self):
        config = {"path_m": [[0, 0, 0], [100, 0, 0], [100, 100, 0], [0, 100, 0]], "corner_radius_m": 10}
        Route({**config, "stations_m": [0, 382]})
        with self.assertRaisesRegex(ValueError, "after corner rounding"):
            Route({**config, "stations_m": [0, 395]})
        with self.assertRaises(ValueError):
            Route({"corner_radius_m": 10})


class TimetableTests(unittest.TestCase):
    def check_agrees(self, route):
        table = route.timetable()
        stops = table["stops"]
        self.assertEqual([s["station"] for s in stops], route.stops)
        for i, stop in enumerate(stops):
            arrive, depart = round(stop["arrive_s"] * route.fps), round(stop["depart_s"] * route.fps)
            first, last, gone = route.sample(arrive), route.sample(depart - 1), route.sample(depart)
            self.assertFalse(first["moving"] or last["moving"])
            self.assertTrue(gone["moving"])
            self.assertAlmostEqual(first["distance"], stop["distance_m"], places=9)
            self.assertAlmostEqual(depart - arrive, stop["dwell_s"] * route.fps, places=6)
            doors = [route.sample(f) for f in range(arrive, depart)]
            self.assertEqual(max(abs(s["door"]) for s in doors) > 0, stop["doors"] in ("left", "both"))
            self.assertEqual(max(abs(s["door_right"]) for s in doors) > 0, stop["doors"] in ("right", "both"))
            following = stops[i + 1]["arrive_s"] if i + 1 < len(stops) else table["cycle_seconds"]
            self.assertAlmostEqual(stop["depart_s"] + stop["next_leg_s"], following, places=9)
        self.assertAlmostEqual(route.sample(round(table["cycle_seconds"] * route.fps))["distance"] % route.length,
                               stops[0]["distance_m"] % route.length, places=6)
        return table

    def test_timetable_matches_sample(self):
        for config in (SHUTTLE, CURVY, {}, {**ZONED, "station_doors": None, "station_dwell_s": None}):
            with self.subTest(config=config):
                self.check_agrees(Route(config))

    def test_timetable_files(self):
        from object_project import TIMETABLE_COLUMNS, write_timetable
        route = Route(SHUTTLE)
        with tempfile.TemporaryDirectory() as folder:
            paths = write_timetable(route, folder)
            self.assertEqual([Path(p).name for p in paths], ["timetable.json", "timetable.csv"])
            data = json.loads(Path(paths[0]).read_text())
            self.assertEqual(data, json.loads(json.dumps(route.timetable())))
            with open(paths[1], newline="") as handle:
                rows = list(csv.reader(handle))
            self.assertEqual(rows[0], list(TIMETABLE_COLUMNS))
            self.assertEqual(rows[0], ["order", "station", "distance_m", "arrive_s", "depart_s", "dwell_s", "doors", "next_leg_s"])
            self.assertEqual(len(rows), len(route.stops) + 1)
            self.assertEqual(rows[2][6], "both")
            self.assertAlmostEqual(float(rows[-1][4]) + float(rows[-1][7]), data["cycle_seconds"], places=6)


class MetroExampleTests(unittest.TestCase):
    """examples/metro-loop.json stays a clean showcase of the route options (route checks only; no Blender)."""

    def test_example_route_is_clean_and_uses_curve_and_zone_limits(self):
        from object_project import project_config
        config = project_config(ROOT / "examples/metro-loop.json")
        route = Route(config)
        car_m = 12.0  # UserTrain body length
        consist = config["car_count"] * car_m + (config["car_count"] - 1) * config["coupler_gap_m"]
        report = route.report(consist, car_m / 2)
        self.assertEqual(report["warnings"], [])
        self.assertLessEqual(report["max_uncompensated_lateral_m_s2"], config["max_lateral_m_s2"] * 1.02)
        binding = {cap for leg in report["speed_profile"] for cap in leg["binding"]}
        self.assertTrue({"curve", "zone"} <= binding, binding)
        # Stations sit on straight track; the two trains run half a cycle apart with room to spare.
        for distance in route.stations:
            self.assertLess(abs(route.pose(distance)["curvature"]), 1e-6)
        self.assertEqual(len(route.timetable()["stops"]), 2)
        self.assertGreater(route.length / config["trains"] - consist, config["min_headway_m"])


if __name__ == "__main__":
    unittest.main()
