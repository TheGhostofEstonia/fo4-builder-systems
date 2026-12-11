"""Tests for the visual route planner window (route_planner.py).

Editing and window tests use small fakes of the route_plan / train_setup contracts (v1 and v2);
the editing and v2 tests run again against the real modules when they exist. Nothing here
launches the game, Blender or the Creation Kit, and nothing writes outside a temporary folder
(window settings go to a temporary settings file too).
"""
import copy
import importlib.util
import json
import math
import re
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import route_planner as rp  # noqa: E402


# ---------------------------------------------------------------------------
# Fake contract
# ---------------------------------------------------------------------------

class FakeModel:
    """Implements the route_plan v1 contract on the raw control polygon (no corner rounding)."""

    def new_plan(self, name="MyLine"):
        return {
            "version": 1, "name": name, "closed": True,
            "points": [[0, -40, 0], [100, -40, 0], [100, 40, 0], [-100, 40, 0], [-100, -40, 0]],
            "corner_radius_m": 25,
            "stations": [{"at_m": 0.0, "name": "Park Street", "doors": "left", "dwell_s": 20},
                         {"at_m": 280.0, "name": "Fens", "doors": "left", "dwell_s": 20}],
            "crossings": [], "signals": "auto",
            "train": {"source": "C:/trains/train.blend", "body": ["trainbody"], "doors": ["door"], "wheels": ["wheel1"],
                      "cars": 2, "trains": 1, "coupler_gap_m": 1.0},
            "speed_m_s": 12, "max_accel_m_s2": 1.0, "max_lateral_m_s2": 0.8, "schedule": None,
            "options": {"track": True, "platforms": True, "lights": True, "flashers": True, "sounds": True,
                        "commuters": 0, "moving_collision": False, "ground": True},
            "placement": {"source_plugin": "FAPAnimationLab.esp", "cell": "FAPtraintest",
                          "identifier": name, "center": [0, 0, 0]},
        }

    def load(self, path):
        return json.loads(Path(path).read_text(encoding="utf-8"))

    def save(self, plan, path):
        Path(path).write_text(json.dumps(plan, indent=2), encoding="utf-8")

    def _segments(self, plan):
        pts = [tuple(p[:2]) for p in plan.get("points", [])]
        if len(pts) < 2:
            raise ValueError("need two points")
        pairs = list(zip(pts, pts[1:]))
        if plan.get("closed") and len(pts) > 2:
            pairs.append((pts[-1], pts[0]))
        return pairs

    def validate(self, plan):
        problems = []
        if len(plan.get("points", [])) < 2:
            problems.append({"severity": "error", "message": "Too few points"})
        if not plan.get("stations"):
            problems.append({"severity": "warning", "message": "No stations"})
        return problems

    def length(self, plan):
        try:
            return sum(math.dist(a, b) for a, b in self._segments(plan))
        except ValueError:
            return 0.0

    def polyline(self, plan, step_m=1.0):
        out = []
        for a, b in self._segments(plan):
            n = max(1, int(math.dist(a, b) / step_m))
            out += [(a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n, 0.0) for k in range(n)]
        last = self._segments(plan)[-1][1]
        out.append((last[0], last[1], 0.0))
        return out

    def nearest(self, plan, x, y):
        best, start = None, 0.0
        for a, b in self._segments(plan):
            d, t = rp.segment_distance(x, y, a[0], a[1], b[0], b[1])
            seg = math.dist(a, b)
            if best is None or d < best[1]:
                best = (start + t * seg, d)
            start += seg
        return best

    def point_at(self, plan, at_m):
        total = self.length(plan)
        if plan.get("closed"):
            at_m %= total
        start = 0.0
        for a, b in self._segments(plan):
            seg = math.dist(a, b)
            if at_m <= start + seg or (a, b) == self._segments(plan)[-1]:
                t = (at_m - start) / seg if seg else 0
                dx, dy = b[0] - a[0], b[1] - a[1]
                return a[0] + t * dx, a[1] + t * dy, 0.0, math.atan2(-dx, dy)
            start += seg

    def insert_index(self, plan, x, y):
        segs = self._segments(plan)
        k = min(range(len(segs)), key=lambda i: rp.segment_distance(x, y, *segs[i][0], *segs[i][1])[0])
        return k + 1

    def rescale_marks(self, old_plan, new_plan):
        new_plan = copy.deepcopy(new_plan)
        try:
            self._segments(new_plan)
        except ValueError:
            return new_plan
        for key in ("stations", "crossings"):
            for item in new_plan.get(key, []):
                x, y, _z, _yaw = self.point_at(old_plan, item["at_m"])
                item["at_m"] = self.nearest(new_plan, x, y)[0]
        if isinstance(new_plan.get("signals"), list):
            new_plan["signals"] = [self.nearest(new_plan, *self.point_at(old_plan, d)[:2])[0] for d in new_plan["signals"]]
        return new_plan

    def to_project(self, plan, plan_path):
        return {"source": plan["train"]["source"], "output": str(Path(plan_path).parent / (plan["name"] + "-build"))}

    def write_project(self, plan, plan_path):
        raise AssertionError("the window must not write projects itself")

    def summary(self, plan):
        cars = plan["train"]["cars"]
        return {"length_m": self.length(plan), "cycle_s": 123.0,
                "consist_length_m": cars * 10 + (cars - 1) * plan["train"]["coupler_gap_m"],
                "stations": len(plan.get("stations", [])), "crossings": len(plan.get("crossings", [])),
                "signals": [10.0, 200.0] if plan.get("signals") == "auto" else plan.get("signals"),
                "problems": self.validate(plan)}


class FakeModelV2(FakeModel):
    """Adds the route-plan contract v2 functions."""

    TEMPLATES = [{"id": "oval", "name": "Oval", "description": "A simple oval loop."},
                 {"id": "shuttle", "name": "Shuttle line", "description": "A straight line, out and back."}]

    def templates(self):
        return copy.deepcopy(self.TEMPLATES)

    def from_template(self, template_id, name="MyLine", cars=2, stations=2, trains=1):
        if template_id not in {t["id"] for t in self.TEMPLATES}:
            raise ValueError("unknown shape")
        plan = self.new_plan(name)
        if template_id == "shuttle":
            plan["closed"] = False
            plan["points"] = [[-150, 0, 0], [150, 0, 0]]
            trains = 1
        plan["train"]["cars"], plan["train"]["trains"] = cars, trains
        length = self.length(plan)
        plan["stations"] = [{"at_m": round(10 + (length - 20) * k / max(stations - 1, 1), 2), "name": "Station %d" % (k + 1),
                             "doors": "left", "dwell_s": 20} for k in range(stations)]
        return plan

    def import_project(self, path_or_config):
        config = path_or_config if isinstance(path_or_config, dict) else json.loads(Path(path_or_config).read_text(encoding="utf-8"))
        if not isinstance(config, dict) or "route" not in config:
            raise ValueError("This is not an object project (it has no route).")
        return self.new_plan(config.get("name", "Imported"))

    def signal_positions(self, plan):
        signals = plan.get("signals", "auto")
        if signals == "auto":
            return [{"at_m": 10.0, "auto": True, "station": None}, {"at_m": 200.0, "auto": True, "station": 1}]
        if isinstance(signals, list):
            return [{"at_m": float(a), "auto": False, "station": None} for a in signals]
        return []

    def straight_spans(self, plan, min_length_m=None):
        return [(0.0, 100.0)]

    def auto_stations(self, plan, count):
        if count > 5:
            raise ValueError("Only 5 stations fit on the straight track.")
        plan = copy.deepcopy(plan)
        length = self.length(plan)
        old = plan.get("stations") or []
        plan["stations"] = [{"at_m": round(length * k / count, 2), "name": old[k]["name"] if k < len(old) else "Station %d" % (k + 1),
                             "doors": "left", "dwell_s": 20} for k in range(count)]
        return plan

    def validate(self, plan):
        problems = super().validate(plan)
        for i, station in enumerate(plan.get("stations") or []):
            if station.get("dwell_s", 20) < 5:
                problems.append({"severity": "warning", "message": "Dwell at %s is too short" % station.get("name"),
                                 "where": "stations[%d]" % i})
        if plan.get("train", {}).get("trains", 1) > 3:
            problems.append({"severity": "error", "message": "Too many trains for this line", "where": "train.trains"})
        return problems

    def suggest_fix(self, plan, problem):
        message = problem.get("message", "")
        new = copy.deepcopy(plan)
        if message.startswith("Dwell"):
            index = int(re.search(r"\d+", problem["where"]).group())
            new["stations"][index]["dwell_s"] = 10
            return "Wait 10 s", new
        if message == "Too many trains for this line":
            new["train"]["trains"] = 3
            return "Run 3 trains", new
        if message == "No stations":
            return "Add 2 stations", self.auto_stations(plan, 2)
        return None

    def grades(self, plan, step_m=5.0):
        points = plan.get("points") or []
        if not any(len(p) > 2 and p[2] for p in points):
            return []
        pairs = list(zip(points, points[1:])) + ([(points[-1], points[0])] if plan.get("closed") else [])
        out, start = [], 0.0
        for a, b in pairs:
            seg = math.dist(a[:2], b[:2])
            out.append((start, (b[2] - a[2]) / seg * 100 if seg else 0.0))
            start += seg
        return out

    def depot_polyline(self, plan):
        depot = plan.get("depot")
        if not isinstance(depot, dict) or not depot.get("points") or not plan.get("closed"):
            return []
        station = plan["stations"][depot.get("from_station", 0)]
        x, y, _z, _yaw = self.point_at(plan, station["at_m"])
        return [(x, y, 0.0)] + [tuple(p) for p in depot["points"]]

    def scan_blend(self, path, emit=None):
        if emit:
            emit("Scanning %s" % Path(path).name)
        return {"meshes": [{"name": "Body", "size_m": [3, 12, 4], "center_m": [0, 0, 2]},
                           {"name": "DoorL", "size_m": [0.1, 1.2, 2], "center_m": [1.5, 0, 1]},
                           {"name": "Wheel1", "size_m": [0.2, 0.9, 0.9], "center_m": [1, 4, 0.4]},
                           {"name": "Lamp", "size_m": [0.2, 0.2, 0.2], "center_m": [0, 6, 3]}],
                "roles": {"body": ["Body"], "doors": ["DoorL"], "wheels": ["Wheel1"]}, "car_length_m": 12.5}

    def placement_conflicts(self, plan, game=None):
        center = plan.get("placement", {}).get("center")
        return [{"plugin": "FAPObj_Other.esp", "reason": "its track overlaps here"}] if list(center) == [0, 0, 0] else []

    def free_center(self, plan, game=None):
        conflicts = self.placement_conflicts(plan)
        if conflicts:
            return {"center": [14000.0, 0.0, 0.0], "moved": True, "conflicts": conflicts}
        return {"center": list(plan["placement"]["center"]), "moved": False, "conflicts": []}


class EndlessFixModel(FakeModelV2):
    """A model whose fix never makes the problem go away (Fix all must stop)."""

    def validate(self, plan):
        return [{"severity": "warning", "message": "Always", "where": "speed_m_s"}]

    def suggest_fix(self, plan, problem):
        new = copy.deepcopy(plan)
        new["speed_m_s"] = plan["speed_m_s"] + 1
        return "Faster", new


class FakeSetupError(Exception):
    pass


def fake_setup_module(behaviour="ok", calls=None):
    """train_setup v1 (no status, no playtest= argument)."""
    calls = calls if calls is not None else []

    def setup(plan_path, emit=print, install=False, stop=None):
        calls.append(("setup", plan_path, install, stop))
        emit("Writing project")
        emit("Building")
        if behaviour == "fail":
            raise FakeSetupError("The source .blend file was not found.")
        if behaviour == "crash":
            raise RuntimeError("disk on fire")
        if behaviour == "wait":
            stop.wait(5)
            if stop.is_set():
                raise FakeSetupError("Cancelled.")
        return {"project": "p.project.json", "manifest": str(Path(plan_path).parent / "build" / "manifest.json"),
                "plan": plan_path, "plugin": "FAPMyLine.esp", "operations": {"report": "r.html", "plan_svg": "route-plan.svg"},
                "errors": [], "warnings": ["Check the platform heights"], "installed": install, "receipt": None,
                "teleport": {"cell": "FAPtraintest", "x": 0, "y": 0, "z": 0, "bat": "MyLine"}}

    def playtest(plan_path, emit=print, stop=None):
        calls.append(("playtest", plan_path))
        return {"cell": "FAPtraintest"}

    def uninstall(plan_path, emit=print):
        calls.append(("uninstall", plan_path))
        emit("Rolled back")

    return types.SimpleNamespace(setup=setup, playtest=playtest, uninstall=uninstall, SetupError=FakeSetupError), calls


GOOD_REPORT = {"seconds": 200.0, "departures": 14, "arrivals": 13, "parked": 0, "errors": [], "crashed": False, "lines": []}


def fake_setup_v2(state=None, report=None):
    """train_setup v2: status(), setup(..., playtest=True) and a playtest report."""
    module, calls = fake_setup_module()
    state = state if state is not None else {}
    for key in ("saved", "built", "staged", "installed", "stale", "game_running"):
        state.setdefault(key, False)
    report = GOOD_REPORT if report is None else report

    def status(plan_path):
        calls.append(("status", plan_path))
        return dict(state)

    def setup(plan_path, emit=print, install=False, stop=None, playtest=False):
        calls.append(("setup", plan_path, install, stop, playtest))
        emit("Building")
        state.update(saved=True, built=True, staged=True, stale=False)
        if install:
            state["installed"] = True
        result = {"project": "p.project.json", "manifest": None, "plan": plan_path, "plugin": "FAPMyLine.esp",
                  "operations": {}, "errors": [], "warnings": [], "installed": install, "receipt": None,
                  "teleport": {"cell": "FAPtraintest", "x": 0, "y": 0, "z": 0, "bat": "MyLine"}}
        if playtest:
            result["playtest"] = {"cell": "FAPtraintest", "report": report}
        return result

    def playtest(plan_path, emit=print, stop=None):
        calls.append(("playtest", plan_path))
        return {"cell": "FAPtraintest", "report": report}

    module.status, module.setup, module.playtest = status, setup, playtest
    return module, calls, state


class FakeDialogs:
    def __init__(self, save_path=None):
        self.errors, self.infos, self.texts = [], [], []
        self.save_target = save_path
        self.open_target = None
        self.project_target = None
        self.confirm_answer = True
        self.save_changes_answer = False
        self.quick_start_choice = None
        self.quick_start_calls = 0
        self.mesh_choice = None
        self.integer_answer = None

    def error(self, title, message):
        self.errors.append((title, message))

    def info(self, title, message):
        self.infos.append((title, message))

    def confirm(self, title, message):
        return self.confirm_answer

    def ask_save_changes(self):
        return self.save_changes_answer

    def ask_integer(self, title, prompt, initial=2, low=1, high=20):
        return self.integer_answer

    def open_path(self, initial):
        return self.open_target

    def project_path(self, initial):
        return self.project_target

    def save_path(self, initial, name):
        return self.save_target

    def blend_path(self, initial):
        return None

    def plugin_path(self, initial):
        return None

    def quick_start(self, model):
        self.quick_start_calls += 1
        return self.quick_start_choice

    def pick_meshes(self, result):
        return self.mesh_choice

    def show_text(self, title, text):
        self.texts.append((title, text))


# ---------------------------------------------------------------------------
# Pure view maths
# ---------------------------------------------------------------------------

class ViewTests(unittest.TestCase):
    def test_round_trip(self):
        view = rp.View(scale=3.7, ox=120, oy=-40)
        for x, y in ((0, 0), (12.5, -7.25), (-300, 450)):
            cx, cy = view.to_canvas(x, y)
            wx, wy = view.to_world(cx, cy)
            self.assertAlmostEqual(wx, x)
            self.assertAlmostEqual(wy, y)

    def test_north_is_up(self):
        view = rp.View(scale=2, ox=0, oy=0)
        self.assertLess(view.to_canvas(0, 10)[1], view.to_canvas(0, 0)[1])
        self.assertGreater(view.to_canvas(10, 0)[0], view.to_canvas(0, 0)[0])

    def test_zoom_keeps_cursor_world_point(self):
        view = rp.View(scale=2, ox=300, oy=200)
        before = view.to_world(410, 95)
        view.zoom_at(410, 95, 1.7)
        after = view.to_world(410, 95)
        self.assertAlmostEqual(before[0], after[0])
        self.assertAlmostEqual(before[1], after[1])
        self.assertAlmostEqual(view.scale, 3.4)

    def test_zoom_is_clamped(self):
        view = rp.View(scale=1)
        for _ in range(100):
            view.zoom_at(0, 0, 2)
        self.assertEqual(view.scale, rp.View.MAX_SCALE)

    def test_fit_centres_and_contains(self):
        view = rp.View()
        view.fit((-100, -40, 100, 40), 800, 600, margin=50)
        self.assertAlmostEqual(view.scale, 3.5)  # 700 px / 200 m
        cx, cy = view.to_canvas(0, 0)
        self.assertAlmostEqual(cx, 400)
        self.assertAlmostEqual(cy, 300)
        for x, y in ((-100, -40), (100, 40)):
            px, py = view.to_canvas(x, y)
            self.assertTrue(50 - 1e-6 <= px <= 750 + 1e-6 and 0 <= py <= 600)

    def test_fit_degenerate_bounds(self):
        view = rp.View()
        view.fit(None, 400, 400)
        view.fit((5, 5, 5, 5), 400, 400)
        self.assertTrue(math.isfinite(view.scale) and view.scale > 0)

    def test_pan(self):
        view = rp.View(scale=2)
        world = view.to_world(100, 100)
        view.pan(30, -10)
        self.assertEqual(view.to_canvas(*world), (130, 90))

    def test_grid_lines(self):
        view = rp.View(scale=4, ox=0, oy=400)
        lines = rp.grid_lines(view, 400, 400)
        xs = [v for axis, v, major in lines if axis == "x"]
        self.assertIn(0.0, xs)
        self.assertIn(50.0, xs)
        self.assertTrue(any(major for axis, v, major in lines if v == 50.0))
        self.assertFalse(any(major for axis, v, major in lines if v == 10.0))
        far = rp.grid_lines(rp.View(scale=0.1), 1000, 1000)
        self.assertLess(len(far), 500)

    def test_nice_length(self):
        self.assertEqual(rp.nice_length(37), 20)
        self.assertEqual(rp.nice_length(120), 100)
        self.assertEqual(rp.nice_length(6), 5)


class HelperTests(unittest.TestCase):
    def test_parse_value(self):
        self.assertEqual(rp.parse_value("12,5", "float"), 12.5)
        self.assertEqual(rp.parse_value("3", "int", 1, 12), 3)
        self.assertEqual(rp.parse_value("6:05", "time"), "06:05")
        self.assertEqual(rp.parse_value(" a, b ,,c", "names"), ["a", "b", "c"])
        for text, kind in (("abc", "float"), ("2.5", "int"), ("13", "int"), ("nan", "float"), ("25:00", "time"), ("", "text")):
            with self.assertRaises(ValueError):
                rp.parse_value(text, kind, 1, 12)

    def test_paths(self):
        plan = {"train": {"cars": 2}}
        rp.set_path(plan, ("placement", "center", 2), 5.0)
        self.assertEqual(plan["placement"]["center"], [0.0, 0.0, 5.0])
        self.assertEqual(rp.get_path(plan, ("train", "cars")), 2)
        self.assertEqual(rp.get_path(plan, ("nope", 3), "d"), "d")

    def test_sampler_and_sides(self):
        sampler = rp.PathSampler([(0, 0, 0), (0, 100, 0)], 100.0, False)
        x, y, dx, dy = sampler.pose(25)
        self.assertAlmostEqual(y, 25)
        self.assertAlmostEqual(dy, 1)
        lx, ly = sampler.offset(25, 3)
        self.assertAlmostEqual(lx, -3)  # travelling north, left is west
        self.assertEqual(rp.yaw_direction(0), (-0.0, 1.0))
        at_m, distance = sampler.nearest(4, 30)
        self.assertAlmostEqual(at_m, 30)
        self.assertAlmostEqual(distance, 4)

    def test_pick_path_and_misc(self):
        ops = {"report": "a/operations-report.json", "report_html": "a/operations-report.html", "plan": "a/route-plan.svg"}
        self.assertTrue(rp.pick_path(ops, ("report",), (".html",)).endswith(".html"))
        self.assertTrue(rp.pick_path(ops, ("route-plan",), (".svg",)).endswith(".svg"))
        self.assertIsNone(rp.pick_path(ops, ("timetable",)))
        self.assertEqual(rp.sanitize_identifier("Red Line #2"), "RedLine2")
        self.assertEqual(rp.sanitize_identifier("9 Elms"), "Line9Elms")
        self.assertEqual(rp.summary_signal_positions({"signals": 3}), None)
        self.assertEqual(rp.summary_signal_positions({"signals": [1, {"at_m": 2}]}), [1.0, 2.0])
        self.assertEqual(rp.format_duration(125), "2:05 (125 s)")
        self.assertEqual(rp.format_minutes(200), "3 min 20 s")

    def test_snapping_maths(self):
        self.assertEqual(rp.snap_point(12.4, -7.6, 5), (10, -10))
        self.assertEqual(rp.snap_point(12.4, -7.6, 0), (12.4, -7.6))
        self.assertEqual(rp.snap_point(2.5001, 0, 5), (5, 0))
        x, y = rp.constrain_angle(0, 0, 30, 81)          # ~70 deg -> straight north
        self.assertAlmostEqual(x, 0, places=6)
        self.assertAlmostEqual(y, 81)
        x, y = rp.constrain_angle(10, 10, 20, 21)         # ~48 deg -> exactly 45 deg
        self.assertAlmostEqual(x - 10, y - 10)
        self.assertAlmostEqual(math.hypot(x - 10, y - 10), (10 + 11) / math.sqrt(2))
        self.assertEqual(rp.constrain_angle(5, 5, 5, 5), (5, 5))

    def test_guide_step(self):
        model = FakeModelV2()
        plan = model.new_plan()
        summary = model.summary(plan)
        self.assertEqual(rp.guide_step(plan, summary), 6)
        self.assertEqual(rp.guide_step(plan, {}), 1)                       # nothing measured yet
        self.assertEqual(rp.guide_step({**plan, "points": plan["points"][:2]}, summary), 1)
        no_source = copy.deepcopy(plan)
        no_source["train"]["source"] = ""
        self.assertEqual(rp.guide_step(no_source, summary), 2)
        no_stations = {**plan, "stations": []}
        self.assertEqual(rp.guide_step(no_stations, model.summary(no_stations)), 3)
        broken = copy.deepcopy(plan)
        broken["train"]["trains"] = 5
        self.assertEqual(rp.guide_step(broken, model.summary(broken)), 5)
        self.assertEqual(rp.guide_step(None, None), 1)

    def test_primary_action_labels(self):
        self.assertEqual(rp.primary_action(None), ("setup", "Set everything up"))
        self.assertEqual(rp.primary_action({"saved": True}), ("setup", "Set everything up"))
        built = {"saved": True, "built": True, "staged": True}
        self.assertEqual(rp.primary_action(built), ("install_test", "Install and test in game"))
        self.assertEqual(rp.primary_action(built, dirty=True)[0], "setup")
        self.assertEqual(rp.primary_action({**built, "stale": True})[0], "setup")
        installed = {**built, "installed": True}
        self.assertEqual(rp.primary_action(installed), ("playtest", "Test in game again"))
        self.assertEqual(rp.primary_action({**installed, "stale": True})[0], "install_test")
        self.assertEqual(rp.primary_action(installed, dirty=True)[0], "install_test")
        self.assertEqual(rp.status_badges(installed), [("Saved", True), ("Built", True), ("Staged", True), ("Installed", True)])
        self.assertEqual(rp.status_badges(installed, dirty=True)[0], ("Saved", False))

    def test_parse_where(self):
        self.assertEqual(rp.parse_where("stations[1]"), ("select", ("station", 1)))
        self.assertEqual(rp.parse_where("points[0]"), ("select", ("point", 0)))
        self.assertEqual(rp.parse_where("speed_zones[2].to_m"), ("select", ("zone", 2)))
        self.assertEqual(rp.parse_where("depot.points[3]"), ("select", ("depot", 3)))
        self.assertEqual(rp.parse_where("train.source"), ("field", ("train", "source")))
        self.assertEqual(rp.parse_where("placement.center"), ("field", ("placement", "center")))
        self.assertIsNone(rp.parse_where(None))
        self.assertIsNone(rp.parse_where(""))

    def test_grade_colours_and_reports(self):
        self.assertIsNone(rp.grade_colour(0.1))
        self.assertEqual(rp.grade_colour(7), "#d0021b")
        self.assertEqual(rp.grade_colour(-6.5), "#d0021b")
        self.assertNotEqual(rp.grade_colour(2), rp.grade_colour(-2))
        text = "\n".join(rp.playtest_summary(GOOD_REPORT))
        self.assertIn("3 min 20 s", text)
        self.assertIn("left a station 14 times and arrived 13 times", text)
        self.assertIn("did not crash", text)
        bad = rp.playtest_summary({**GOOD_REPORT, "departures": 0, "errors": ["door stuck"], "crashed": True})
        self.assertTrue(any("No train left" in line for line in bad))
        self.assertIn("  - door stuck", bad)
        self.assertIn("The game crashed.", bad)
        self.assertIn("no train report", rp.playtest_summary(None)[0])
        self.assertIn("free", rp.conflicts_text([]))
        self.assertIn("FAPObj_X.esp", rp.conflicts_text([{"plugin": "FAPObj_X.esp", "reason": "overlaps"}]))

    def test_templates_quick_start_plan_and_preview(self):
        model = FakeModelV2()
        plan = rp.quick_start_plan(model, {"template": "oval", "name": "Harbour", "cars": 4, "stations": 3, "trains": 2})
        self.assertEqual((plan["name"], plan["train"]["cars"], plan["train"]["trains"], len(plan["stations"])), ("Harbour", 4, 2, 3))
        self.assertGreater(len(rp.template_preview(model, "oval")), 10)
        self.assertEqual(rp.template_preview(model, "nope"), [])
        self.assertTrue(rp.help_document().is_file())


class SettingsTests(unittest.TestCase):
    def test_round_trip_and_recent(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cache" / "settings.json"
            settings = rp.Settings(path)
            self.assertEqual(settings.get("recent"), [])
            plans = [Path(tmp) / ("p%d.routeplan.json" % i) for i in range(rp.RECENT_LIMIT + 2)]
            for plan in plans:
                settings.add_recent(plan)
            settings.add_recent(plans[3])  # re-opening moves it to the top without duplicating
            settings.set("snap", True)
            settings.set("geometry", "1400x900+10+20")
            again = rp.Settings(path)
            self.assertEqual(again.get("recent")[0], str(plans[3].resolve()))
            self.assertEqual(len(again.get("recent")), rp.RECENT_LIMIT)
            self.assertEqual(len(set(again.get("recent"))), rp.RECENT_LIMIT)
            self.assertTrue(again.get("snap"))
            self.assertEqual(again.get("geometry"), "1400x900+10+20")
            self.assertEqual(again.get("last_folder"), str(Path(tmp).resolve()))
            again.remove_recent(plans[3].resolve())
            self.assertNotIn(str(plans[3].resolve()), rp.Settings(path).get("recent"))

    def test_corrupt_file_gives_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            path.write_text("{not json", encoding="utf-8")
            self.assertEqual(rp.Settings(path).data, rp.Settings.DEFAULTS)
            path.write_text(json.dumps({"recent": "oops", "snap": "yes"}), encoding="utf-8")
            self.assertEqual(rp.Settings(path).get("recent"), [])
            self.assertFalse(rp.Settings(path).get("snap"))

    def test_default_location_is_pipeline_cache(self):
        self.assertEqual(rp.SETTINGS_PATH.parent, ROOT / "cache")
        self.assertFalse(rp.Planner.inside_data_folder(rp.SETTINGS_PATH))


# ---------------------------------------------------------------------------
# Editing commands (run against the fake, and against the real model when present)
# ---------------------------------------------------------------------------

class EditingTestsMixin:
    model = None

    def setUp(self):
        self.editor = rp.PlanEditor(self.model)

    def world_of(self, at_m):
        x, y, _z, _yaw = self.model.point_at(self.editor.plan, at_m)
        return x, y

    def test_default_plan_is_clean(self):
        self.assertFalse(self.editor.dirty)
        self.assertGreaterEqual(len(self.editor.points()), 3)

    def test_insert_point_near_segment(self):
        count = len(self.editor.points())
        index = self.editor.add_point(50, -40.5)
        self.assertEqual(index, 1)
        self.assertEqual(len(self.editor.points()), count + 1)
        self.assertEqual(self.editor.points()[1][:2], [50, -40.5])
        self.assertTrue(self.editor.dirty)

    def test_append_point_on_open_line(self):
        self.editor.set_closed(False)
        count = len(self.editor.points())
        index = self.editor.add_point(-160, -90)
        self.assertEqual(index, count)
        self.assertEqual(self.editor.points()[-1][:2], [-160, -90])

    def test_move_point_keeps_height(self):
        self.editor.set_value(("points", 2, 2), 4.0)
        self.editor.move_point(2, 110, 50)
        self.assertEqual(self.editor.points()[2], [110, 50, 4.0])

    def test_delete_point_and_minimum(self):
        count = len(self.editor.points())
        self.editor.delete_point(3)
        self.assertEqual(len(self.editor.points()), count - 1)
        while len(self.editor.points()) > 3:
            self.editor.delete_point(0)
        with self.assertRaises(rp.EditRejected):
            self.editor.delete_point(0)

    def test_split_segment(self):
        count = len(self.editor.points())
        index = self.editor.split_segment(0)
        self.assertEqual(index, 1)
        self.assertEqual(len(self.editor.points()), count + 1)
        self.assertEqual(self.editor.points()[1][:2], [50, -40])
        last = self.editor.split_segment(len(self.editor.points()) - 1)   # loop: wraps to the first point
        self.assertEqual(self.editor.points()[last][:2], [-50, -40])
        self.editor.set_closed(False)
        with self.assertRaises(rp.EditRejected):
            self.editor.split_segment(len(self.editor.points()) - 1)

    def test_change_height_is_undoable(self):
        self.assertEqual(self.editor.change_height(1, 0.5), 0.5)
        self.assertEqual(self.editor.change_height(1, 0.5), 1.0)
        self.assertEqual(self.editor.points()[1][2], 1.0)
        self.editor.undo()
        self.assertEqual(self.editor.points()[1][2], 0.5)
        with self.assertRaises(rp.EditRejected):
            self.editor.change_height(99, 0.5)

    def test_place_slide_delete_station(self):
        count = len(self.editor.mark_list("station"))
        index = self.editor.add_mark("station", 50, -41)
        stations = self.editor.mark_list("station")
        self.assertEqual(len(stations), count + 1)
        expected = self.model.nearest(self.editor.plan, 50, -41)[0]
        self.assertAlmostEqual(stations[index]["at_m"], expected, places=1)
        self.assertEqual(stations[index]["doors"], "left")
        before = stations[index]["at_m"]
        self.editor.slide_mark("station", index, 70, -39)
        after = self.editor.mark_list("station")[index]["at_m"]
        self.assertAlmostEqual(after - before, 20, delta=1.0)
        self.editor.delete_mark("station", index)
        self.assertEqual(len(self.editor.mark_list("station")), count)

    def test_station_rejects_far_click(self):
        undo = len(self.editor.undo_stack)
        with self.assertRaises(rp.EditRejected):
            self.editor.add_mark("station", 0, 0)
        self.assertEqual(len(self.editor.undo_stack), undo)
        self.assertFalse(self.editor.dirty)

    def test_place_slide_delete_crossing(self):
        count = len(self.editor.mark_list("crossing"))
        index = self.editor.add_mark("crossing", 100.5, 0)
        crossing = self.editor.mark_list("crossing")[index]
        self.assertEqual((crossing["warning_s"], crossing["road_width_m"]), (15, 6))
        before = crossing["at_m"]
        self.editor.slide_mark("crossing", index, 100, 10)
        moved = self.editor.mark_list("crossing")[index]["at_m"]
        self.assertAlmostEqual(moved - before, 10, delta=1.0)
        self.editor.delete(("crossing", index))
        self.assertEqual(len(self.editor.mark_list("crossing")), count)

    def test_signal_switches_to_manual(self):
        self.editor.add_mark("signal", 50, -40)
        self.assertIsInstance(self.editor.plan["signals"], list)
        self.assertEqual(len(self.editor.plan["signals"]), 1)

    def test_geometry_edit_keeps_marks_in_place(self):
        index = self.editor.add_mark("crossing", 50, -40)
        before = self.world_of(self.editor.mark_list("crossing")[index]["at_m"])
        self.editor.move_point(3, -120, 60)  # reshape the far side; the crossing segment is unchanged
        after = self.world_of(self.editor.mark_list("crossing")[index]["at_m"])
        self.assertLess(math.dist(before, after), 1.0)

    def test_car_count_marks_dirty_and_updates_plan(self):
        self.editor.set_cars(5)
        self.assertEqual(self.editor.plan["train"]["cars"], 5)
        self.assertTrue(self.editor.dirty)
        self.editor.set_cars(40)
        self.assertEqual(self.editor.plan["train"]["cars"], 12)

    def test_undo_redo(self):
        original = copy.deepcopy(self.editor.plan)
        self.editor.add_point(50, -40)
        self.editor.set_cars(4)
        changed = copy.deepcopy(self.editor.plan)
        self.assertTrue(self.editor.undo())
        self.assertTrue(self.editor.undo())
        self.assertEqual(self.editor.plan, original)
        self.assertFalse(self.editor.undo())
        self.editor.redo()
        self.editor.redo()
        self.assertEqual(self.editor.plan, changed)
        self.assertFalse(self.editor.redo())

    def test_loop_to_shuttle_forces_single_train(self):
        self.editor.set_trains(3)
        self.editor.set_closed(False)
        self.assertFalse(self.editor.plan["closed"])
        self.assertEqual(self.editor.plan["train"]["trains"], 1)
        with self.assertRaises(rp.EditRejected):
            self.editor.set_trains(2)
        self.editor.set_closed(True)
        self.editor.set_trains(2)
        self.assertEqual(self.editor.plan["train"]["trains"], 2)

    def test_renaming_updates_default_identifier(self):
        self.editor.set_value(("name",), "Red Line")
        self.assertEqual(self.editor.plan["placement"]["identifier"], "RedLine")
        self.editor.set_value(("placement", "identifier"), "Custom")
        self.editor.set_value(("name",), "Blue")
        self.assertEqual(self.editor.plan["placement"]["identifier"], "Custom")

    def test_summary_never_raises_on_invalid_plan(self):
        self.editor.plan["points"] = [[0, 0, 0]]
        summary = self.editor.summary()
        self.assertIsInstance(summary, dict)

    def test_speed_zone_add_and_delete(self):
        index = self.editor.add_zone(60.0, 20.0)
        zone = self.editor.mark_list("zone")[index]
        self.assertEqual((zone["from_m"], zone["to_m"]), (20.0, 60.0))
        self.assertTrue(rp.is_number(zone["speed_m_s"]) and zone["speed_m_s"] < self.editor.plan["speed_m_s"])
        self.assertTrue(self.editor.selection_valid(("zone", index)))
        with self.assertRaises(rp.EditRejected):
            self.editor.add_zone(30.0, 30.4)
        self.editor.delete(("zone", index))
        self.assertEqual(self.editor.mark_list("zone"), [])

    def test_depot_points(self):
        self.assertEqual(self.editor.add_depot_point(10, -60), 0)
        self.assertEqual(self.editor.add_depot_point(40, -70), 1)
        depot = self.editor.plan["depot"]
        self.assertEqual(depot["from_station"], 0)
        self.assertEqual([p[:2] for p in depot["points"]], [[10, -60], [40, -70]])
        self.editor.move_depot_point(1, 45, -72)
        self.assertEqual(self.editor.depot_points()[1][:2], [45, -72])
        self.editor.delete(("depot", 1))
        self.editor.delete(("depot", 0))
        self.assertIsNone(self.editor.plan["depot"])
        self.editor.set_closed(False)
        with self.assertRaises(rp.EditRejected):
            self.editor.add_depot_point(10, -60)

    def test_scan_result_applied_as_one_step(self):
        before = copy.deepcopy(self.editor.plan)
        result = {"meshes": [], "roles": {"body": ["Hull"], "doors": ["D1", "D2"], "wheels": []}, "car_length_m": 14.0}
        self.assertTrue(self.editor.apply_scan(result))
        train = self.editor.plan["train"]
        self.assertEqual((train["body"], train["doors"], train["wheels"], train["car_length_m"]), (["Hull"], ["D1", "D2"], [], 14.0))
        self.editor.apply_scan(result, roles={"body": ["Hull"], "doors": [], "wheels": ["W"]}, car_length=11.0)
        self.assertEqual(self.editor.plan["train"]["wheels"], ["W"])
        self.editor.undo()
        self.editor.undo()
        self.assertEqual(self.editor.plan, before)


class FakeEditingTests(EditingTestsMixin, unittest.TestCase):
    model = FakeModelV2()

    def test_v2_helpers(self):
        self.assertEqual(self.editor.auto_stations(4), 4)
        with self.assertRaises(rp.EditRejected) as caught:
            self.editor.auto_stations(9)
        self.assertIn("Only 5", str(caught.exception))
        self.editor.undo()
        self.assertEqual(len(self.editor.mark_list("station")), 2)
        moved, details = self.editor.free_spot()
        self.assertTrue(moved)
        self.assertEqual(self.editor.plan["placement"]["center"], [14000.0, 0.0, 0.0])
        self.assertEqual(self.editor.free_spot()[0], False)

    def test_fix_and_fix_all_are_undoable(self):
        self.editor.plan["stations"][0]["dwell_s"] = 2
        self.editor.plan["stations"][1]["dwell_s"] = 1
        self.editor.plan["train"]["trains"] = 5
        before = copy.deepcopy(self.editor.plan)
        problem = next(p for p in self.editor.summary()["problems"] if p.get("where") == "stations[0]")
        self.assertEqual(self.editor.apply_fix(problem), "Wait 10 s")
        self.assertEqual(self.editor.plan["stations"][0]["dwell_s"], 10)
        self.editor.undo()
        self.assertEqual(self.editor.plan, before)
        with self.assertRaises(rp.EditRejected):
            self.editor.apply_fix({"severity": "warning", "message": "Unfixable"})
        applied = self.editor.fix_all()
        self.assertEqual(sorted(applied), ["Run 3 trains", "Wait 10 s", "Wait 10 s"])
        self.assertEqual([s["dwell_s"] for s in self.editor.plan["stations"]], [10, 10])
        self.assertEqual(self.editor.plan["train"]["trains"], 3)
        self.assertTrue(self.editor.undo())
        self.assertEqual(self.editor.plan, before)
        self.assertEqual(rp.PlanEditor(FakeModelV2()).fix_all(), [])

    def test_fix_all_is_bounded(self):
        editor = rp.PlanEditor(EndlessFixModel())
        applied = editor.fix_all()
        self.assertEqual(len(applied), rp.FIX_ALL_LIMIT)
        self.assertEqual(len(editor.undo_stack), 1)

    def test_v1_model_refuses_v2_edits_plainly(self):
        editor = rp.PlanEditor(FakeModel())
        for action in (lambda: editor.auto_stations(3), editor.free_spot):
            with self.assertRaises(rp.EditRejected) as caught:
                action()
            self.assertIn("newer route_plan.py", str(caught.exception))
        self.assertIsNone(editor.fix_for({"message": "No stations"}))


REAL_MODEL = (ROOT / "route_plan.py").is_file() and importlib.util.find_spec("route_plan") is not None
V2_FUNCTIONS = ("templates", "from_template", "import_project", "signal_positions", "straight_spans", "auto_stations",
                "suggest_fix", "grades", "depot_polyline", "scan_blend", "placement_conflicts", "free_center")


def real_model_has_v2():
    if not REAL_MODEL:
        return False
    import route_plan
    return all(callable(getattr(route_plan, name, None)) for name in V2_FUNCTIONS)


REAL_V2 = real_model_has_v2()


@unittest.skipUnless(REAL_MODEL, "route_plan.py not present yet")
class RealModelEditingTests(EditingTestsMixin, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import route_plan
        cls.model = route_plan

    def setUp(self):
        super().setUp()
        name = self._testMethodName
        if name in ("test_speed_zone_add_and_delete", "test_depot_points") and not REAL_V2:
            self.skipTest("route_plan.py has no v2 functions yet")


# ---------------------------------------------------------------------------
# Window (headless: created then withdrawn)
# ---------------------------------------------------------------------------

def make_root():
    import tkinter as tk
    try:
        root = tk.Tk()
    except tk.TclError as error:
        raise unittest.SkipTest("no display: %s" % error)
    root.withdraw()
    return root


def widgets_needing_tips(widget, skip):
    """Every interactive ttk widget below `widget`, except those inside `skip`."""
    found = []
    for child in widget.winfo_children():
        if child in skip:
            continue
        if child.winfo_class() in ("TButton", "TRadiobutton", "TCheckbutton", "TEntry", "TSpinbox", "TCombobox", "TMenubutton"):
            found.append(child)
        found += widgets_needing_tips(child, skip)
    return found


class WindowTestsBase(unittest.TestCase):
    model_factory = FakeModel

    def make_setup(self):
        module, calls = fake_setup_module()
        return module, calls

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = make_root()
        self.plan_file = Path(self.tmp.name) / "MyLine.routeplan.json"
        self.settings_file = Path(self.tmp.name) / "cache" / "route_planner_settings.json"
        self.dialogs = FakeDialogs(save_path=str(self.plan_file))
        made = self.make_setup()
        self.setup_module, self.calls = made[0], made[1]
        self.state = made[2] if len(made) > 2 else None
        self.planner = rp.Planner(self.root, model=self.model_factory(), setup=self.setup_module, dialogs=self.dialogs,
                                  settings=rp.Settings(self.settings_file))
        self.root.update_idletasks()

    def tearDown(self):
        if self.planner.worker is not None:
            if self.planner.stop_event is not None:
                self.planner.stop_event.set()
            self.planner.worker.join(5)
        self.planner.destroy()
        self.tmp.cleanup()

    def finish_worker(self):
        self.assertIsNotNone(self.planner.worker)
        self.planner.worker.join(5)
        self.planner.process_events()


class WindowTests(WindowTestsBase):
    """v1 model and v1 setup: everything from before keeps working, v2 controls are disabled."""

    def test_constructs_and_tears_down(self):
        self.planner.refresh_summary()
        self.planner.redraw()
        self.assertIn("Length:", self.planner.summary_contents())
        self.assertFalse(self.planner.editor.dirty)
        self.assertEqual(str(self.planner.setup_button.cget("state")), "normal")
        self.assertEqual(self.planner.primary_button.cget("text"), "Set everything up")
        self.assertEqual(str(self.planner.cancel_button.cget("state")), "disabled")

    def test_v2_controls_hidden_with_reason(self):
        planner = self.planner
        for key in ("zone", "depot"):
            self.assertEqual(str(planner.tool_buttons[key].cget("state")), "disabled")
            self.assertIn("newer route_plan.py", planner.tip_text(planner.tool_buttons[key]))
        for widget in (planner.scan_button, planner.auto_button, planner.free_button, planner.slopes_check):
            self.assertEqual(str(widget.cget("state")), "disabled")
            self.assertIn("newer route_plan.py", planner.tip_text(widget))
        bank = planner.field_for(("bank_max_deg",))
        self.assertEqual(str(bank.widgets[0].cget("state")), "disabled")
        self.assertFalse(planner.set_tool("zone"))
        self.assertEqual(planner.tool.get(), "select")
        self.assertIsNone(planner.zone_click(50, -40))
        self.assertIsNone(planner.auto_place_stations(3))
        self.assertIn("newer route_plan.py", planner.status.get())
        self.assertTrue(planner.new())                       # no templates: plain new plan, no dialog
        self.assertEqual(self.dialogs.quick_start_calls, 0)
        planner.refresh_summary()
        self.assertNotIn("Fix", planner.summary_contents())

    def test_every_control_has_a_tooltip(self):
        planner = self.planner
        planner.select(("station", 0))
        missing = [str(w) for w in widgets_needing_tips(self.root, {planner.summary_text})
                   if str(w) not in planner.tooltips]
        self.assertEqual(missing, [])

    def test_car_spinbox_updates_plan_drawing_and_title(self):
        self.planner.refresh_summary()
        self.assertEqual(len(self.planner.canvas.find_withtag("car")), 2)
        self.planner.cars_field.var.set("4")
        self.planner.commit_field(self.planner.cars_field)
        self.assertEqual(self.planner.editor.plan["train"]["cars"], 4)
        self.assertTrue(self.planner.editor.dirty)
        self.assertTrue(self.root.title().startswith("*"))
        self.planner.refresh_summary()
        self.assertEqual(len(self.planner.canvas.find_withtag("car")), 4)

    def test_bad_numeric_entry_is_reverted(self):
        field = self.planner.field_for(("speed_m_s",))
        field.var.set("fast")
        self.planner.commit_field(field)
        self.assertEqual(field.var.get(), "12")
        self.assertEqual(self.planner.editor.plan["speed_m_s"], 12)
        self.assertIn("Speed", self.planner.status.get().title())
        field.var.set("999")
        self.planner.commit_field(field)
        self.assertEqual(self.planner.editor.plan["speed_m_s"], 12)

    def test_shuttle_disables_trains(self):
        widget = self.planner.trains_field.widgets[0]
        self.assertEqual(str(widget.cget("state")), "normal")
        self.planner.set_closed(False)
        self.assertEqual(str(widget.cget("state")), "disabled")
        self.assertFalse(self.planner.editor.plan["closed"])
        self.planner.set_closed(True)
        self.assertEqual(str(widget.cget("state")), "normal")

    def test_commands_select_and_undo(self):
        index = self.planner.add_mark("station", 50, -41)
        self.assertEqual(self.planner.selection, ("station", index))
        self.assertTrue(self.planner.item_fields)
        self.assertIsNone(self.planner.add_mark("crossing", 0, 0))
        self.assertIn("within", self.planner.status.get())
        self.planner.undo()
        self.assertIsNone(self.planner.selection)
        self.assertEqual(len(self.planner.editor.mark_list("station")), 2)

    def test_hit_test_finds_point_and_station(self):
        self.planner.view = rp.View(scale=3, ox=400, oy=300)
        cx, cy = self.planner.view.to_canvas(100, -40)
        self.assertEqual(self.planner.hit_test(cx + 2, cy - 2), ("point", 1))
        cx, cy = self.planner.view.to_canvas(*self.planner.sampler.offset(280.0, 0))
        self.assertEqual(self.planner.hit_test(cx, cy), ("station", 1))
        self.assertIsNone(self.planner.hit_test(400, 300))

    def test_invalid_geometry_does_not_crash(self):
        self.planner.editor.plan["points"] = [[0, 0, 0]]
        self.planner.after_plan_change(rebuild_item=True)
        self.planner.refresh_summary()
        self.assertIn("Track problem", self.planner.status.get())
        self.assertIn("Too few points", self.planner.summary_contents())
        self.assertEqual(self.planner.current_step, 1)

    def test_garbage_plan_values_do_not_crash(self):
        plan = self.planner.editor.plan
        plan["speed_zones"] = [{"from_m": "x"}, 7]
        plan["depot"] = {"points": "nope"}
        plan["stations"][0]["at_m"] = "far"
        self.planner.after_plan_change(rebuild_item=True)
        self.planner.refresh_summary()
        self.planner.select(("point", 0))
        self.planner.hit_test(10, 10)

    def test_schedule_toggle(self):
        self.planner.schedule_var.set(True)
        self.planner._schedule_changed()
        self.assertEqual(self.planner.editor.plan["schedule"]["every_minutes"], 60)
        self.planner.schedule_var.set(False)
        self.planner._schedule_changed()
        self.assertIsNone(self.planner.editor.plan["schedule"])

    def test_save_refuses_game_data_folder(self):
        self.dialogs.save_target = str(rp.game_data_folder() / "Nope.routeplan.json")
        self.assertFalse(self.planner.save_as())
        self.assertTrue(self.dialogs.errors)
        self.assertFalse((rp.game_data_folder() / "Nope.routeplan.json").exists())

    def test_setup_success_flow(self):
        self.assertTrue(self.planner.setup_everything(install=True))
        self.assertTrue(self.plan_file.is_file())
        self.assertEqual(str(self.planner.setup_button.cget("state")), "disabled")
        self.finish_worker()
        log = self.planner.log_contents()
        self.assertIn("Writing project", log)
        self.assertIn("Building", log)
        self.assertIn("FAPMyLine.esp", log)
        name, path, install, stop = self.calls[0]
        self.assertEqual(Path(path), self.plan_file.resolve())
        self.assertTrue(install)
        self.assertIsInstance(stop, threading.Event)
        self.assertEqual(str(self.planner.setup_button.cget("state")), "normal")
        self.assertEqual(self.planner.action_state("Test in game"), "normal")
        self.assertEqual(self.planner.action_state("Remove from game"), "normal")
        self.assertEqual(self.planner.primary_button.cget("text"), "Test in game again")
        self.assertEqual(str(self.planner.link_buttons["report"].cget("state")), "normal")
        self.assertTrue(self.dialogs.infos)
        self.assertTrue(self.planner.playtest())
        self.finish_worker()
        self.assertEqual(self.calls[-1][0], "playtest")
        self.assertIn("no train report", self.planner.log_contents())
        self.assertTrue(self.planner.uninstall())
        self.finish_worker()
        self.assertEqual(self.calls[-1][0], "uninstall")
        self.assertIn("Rolled back", self.planner.log_contents())

    def test_combined_action_without_v2_setup(self):
        self.assertTrue(self.planner.run_action("install_test"))
        self.finish_worker()
        self.assertEqual([c[0] for c in self.calls], ["setup", "playtest"])
        self.assertTrue(self.calls[0][2])

    def test_test_in_game_needs_install(self):
        self.planner.save()
        self.assertEqual(self.planner.action_state("Test in game"), "disabled")
        self.assertFalse(self.planner.playtest())
        self.assertIn("Install the line first", self.planner.status.get())

    def test_setup_error_surfaces(self):
        self.planner._setup, _ = fake_setup_module("fail")
        self.planner.setup_everything()
        self.finish_worker()
        self.assertIn("source .blend file was not found", self.planner.log_contents())
        self.assertEqual(self.dialogs.errors[-1][1], "The source .blend file was not found.")
        self.assertEqual(str(self.planner.setup_button.cget("state")), "normal")
        self.assertEqual(str(self.planner.cancel_button.cget("state")), "disabled")

    def test_unexpected_exception_shows_last_line(self):
        self.planner._setup, _ = fake_setup_module("crash")
        self.planner.setup_everything()
        self.finish_worker()
        self.assertIn("RuntimeError: disk on fire", self.dialogs.errors[-1][1])
        self.assertIn("See the log", self.dialogs.errors[-1][1])
        self.assertIn("Traceback", self.planner.log_contents())

    def test_cancel_sets_stop_event(self):
        self.planner._setup, calls = fake_setup_module("wait")
        self.planner.setup_everything()
        self.assertEqual(str(self.planner.cancel_button.cget("state")), "normal")
        stop = self.planner.stop_event
        self.planner.cancel()
        self.assertTrue(stop.is_set())
        self.finish_worker()
        self.assertEqual(self.dialogs.errors[-1][1], "Cancelled.")
        self.assertEqual(str(self.planner.setup_button.cget("state")), "normal")

    def test_close_prompts_when_dirty(self):
        self.planner.set_cars(3)
        self.dialogs.save_changes_answer = None  # Cancel
        self.planner.close()
        self.assertFalse(self.planner.closing)
        self.dialogs.save_changes_answer = True  # Save
        self.planner.close()
        self.assertTrue(self.plan_file.is_file())
        self.assertTrue(self.planner.closing)
        self.assertTrue(self.settings_file.is_file())

    def test_open_existing_plan_and_recent_files(self):
        plan = FakeModel().new_plan("Loaded")
        self.plan_file.write_text(json.dumps(plan))
        self.assertTrue(self.planner.open_path(self.plan_file))
        self.planner.after_plan_change(fit=True, rebuild_item=True)
        self.assertEqual(self.planner.field_for(("name",)).var.get(), "Loaded")
        self.assertFalse(self.planner.editor.dirty)
        self.assertEqual(self.planner.settings.get("recent")[0], str(self.plan_file.resolve()))
        self.assertEqual(self.planner.recent_menu.entrycget(0, "label"), str(self.plan_file.resolve()))
        self.planner.set_cars(5)
        self.dialogs.save_changes_answer = False
        self.assertTrue(self.planner.open_recent(str(self.plan_file)))
        self.assertEqual(self.planner.editor.plan["train"]["cars"], 2)
        missing = Path(self.tmp.name) / "gone.routeplan.json"
        self.planner.settings.add_recent(missing)
        self.assertFalse(self.planner.open_recent(str(missing.resolve())))
        self.assertNotIn(str(missing.resolve()), self.planner.settings.get("recent"))

    def test_window_size_remembered(self):
        self.planner.settings.data["geometry"] = "1500x950+30+40"
        self.planner.settings.save()
        self.planner.destroy()
        self.root = make_root()
        self.planner = rp.Planner(self.root, model=FakeModel(), setup=self.setup_module, dialogs=self.dialogs,
                                  settings=rp.Settings(self.settings_file))
        self.root.update_idletasks()
        self.assertTrue(self.root.geometry().startswith("1500x950") or self.root.wm_geometry().startswith("1500x950"))

    def test_help_and_shortcuts(self):
        text = self.planner.show_shortcuts()
        self.assertEqual(self.dialogs.texts[-1][0], "Keyboard shortcuts")
        for key in ("Ctrl+Z", "Alt+wheel", "Shift", "Right-click", "F1"):
            self.assertIn(key, text)
        self.assertTrue(rp.help_document().is_file())


class V2WindowTestsBase(WindowTestsBase):
    model_factory = FakeModelV2

    def make_setup(self):
        return fake_setup_v2()


class V2WindowTests(V2WindowTestsBase):
    def test_quick_start_template(self):
        self.dialogs.quick_start_choice = {"action": "template", "template": "shuttle", "name": "Harbour",
                                           "cars": 3, "stations": 3, "trains": 2}
        self.assertTrue(self.planner.new())
        plan = self.planner.editor.plan
        self.assertEqual((plan["name"], plan["closed"], plan["train"]["cars"], plan["train"]["trains"]), ("Harbour", False, 3, 1))
        self.assertEqual(len(plan["stations"]), 3)
        self.assertTrue(self.planner.editor.dirty)
        self.assertIsNone(self.planner.plan_path)
        self.dialogs.save_changes_answer = False
        self.dialogs.quick_start_choice = None              # Cancel keeps the plan
        self.assertFalse(self.planner.new())
        self.assertEqual(self.planner.editor.plan["name"], "Harbour")
        self.dialogs.quick_start_choice = {"action": "template", "template": "nope"}
        self.assertFalse(self.planner.new())
        self.assertIn("Could not start", self.dialogs.errors[-1][1])

    def test_quick_start_open_and_import(self):
        plan = FakeModel().new_plan("FromDisk")
        self.plan_file.write_text(json.dumps(plan))
        self.dialogs.open_target = str(self.plan_file)
        self.assertTrue(self.planner.apply_quick_start({"action": "open"}))
        self.assertEqual(self.planner.editor.plan["name"], "FromDisk")
        project = Path(self.tmp.name) / "metro.json"
        project.write_text(json.dumps({"name": "Metro", "route": {"points": []}}))
        self.dialogs.project_target = str(project)
        self.assertTrue(self.planner.apply_quick_start({"action": "import"}))
        self.assertEqual(self.planner.editor.plan["name"], "Metro")
        self.assertTrue(self.planner.editor.dirty)
        bad = Path(self.tmp.name) / "bad.json"
        bad.write_text(json.dumps({"name": "x"}))
        self.assertFalse(self.planner.import_project(bad))
        self.assertIn("not an object project", self.dialogs.errors[-1][1])

    def test_quick_start_on_launch(self):
        self.planner.destroy()
        self.root = make_root()
        self.dialogs.quick_start_choice = {"action": "template", "template": "oval", "name": "Launch", "cars": 2,
                                           "stations": 2, "trains": 1}
        self.planner = rp.Planner(self.root, model=FakeModelV2(), setup=self.setup_module, dialogs=self.dialogs,
                                  settings=rp.Settings(self.settings_file), quick_start=True)
        for _ in range(30):
            self.root.update()
            if self.dialogs.quick_start_calls:
                break
            import time
            time.sleep(0.02)
        self.assertEqual(self.dialogs.quick_start_calls, 1)
        self.assertEqual(self.planner.editor.plan["name"], "Launch")

    def test_step_strip(self):
        planner = self.planner
        planner.refresh_summary()
        self.assertEqual(planner.current_step, 6)
        planner.editor.set_value(("stations",), [])
        planner.after_plan_change()
        planner.refresh_summary()
        self.assertEqual(planner.current_step, 3)
        self.assertEqual(str(planner.step_labels[3].cget("background")), "#2f6db3")
        self.assertIn("Station tool", planner.step_hint.get())
        planner.goto_step(4)
        self.assertEqual(planner.tool.get(), "crossing")
        planner.goto_step(3)
        self.assertEqual(planner.tool.get(), "station")
        self.assertIn("Station tool", planner.status.get())

    def test_primary_button_follows_status(self):
        planner = self.planner
        planner.save()
        self.assertEqual(planner.primary_button.cget("text"), "Set everything up")
        self.state.update(saved=True, built=True, staged=True)
        planner.refresh_status()
        self.assertEqual(planner.primary_button.cget("text"), "Install and test in game")
        self.assertEqual(planner.badge_labels["Built"].cget("text"), "✓ Built")
        self.assertEqual(planner.badge_labels["Installed"].cget("text"), "○ Installed")
        self.assertEqual(planner.action_state("Test in game"), "disabled")
        self.state.update(installed=True)
        planner.refresh_status()
        self.assertEqual(planner.primary_button.cget("text"), "Test in game again")
        self.assertEqual(planner.action_state("Test in game"), "normal")
        self.state.update(stale=True)
        planner.refresh_status()
        self.assertEqual(planner.primary_button.cget("text"), "Install and test in game")
        self.assertIn("Plan changed since the last build", planner.notice_label.cget("text"))
        self.state.update(stale=False, game_running=True)
        planner.refresh_status()
        self.assertEqual(str(planner.primary_button.cget("state")), "disabled")
        self.assertEqual(planner.action_state("Test in game"), "disabled")
        self.assertIn("Fallout 4 is running", planner.notice_label.cget("text"))
        self.assertFalse(planner.playtest())
        self.assertIn("Fallout 4 is running", self.dialogs.errors[-1][1])

    def test_one_button_flow_with_playtest_report(self):
        planner = self.planner
        self.assertTrue(planner.primary())                 # Set everything up
        self.finish_worker()
        setups = [c for c in self.calls if c[0] == "setup"]
        self.assertEqual(len(setups), 1)
        self.assertFalse(setups[0][2])
        self.assertEqual(planner.primary_button.cget("text"), "Install and test in game")
        self.assertTrue(planner.primary())                 # Install and test in game
        self.finish_worker()
        name, _path, install, _stop, playtest = [c for c in self.calls if c[0] == "setup"][-1]
        self.assertTrue(install and playtest)
        log = planner.log_contents()
        self.assertIn("Trains left a station 14 times and arrived 13 times", log)
        self.assertIn("did not crash", log)
        self.assertIn("without problems", planner.status.get())
        self.assertEqual(planner.primary_button.cget("text"), "Test in game again")
        self.assertTrue(planner.primary())                 # Test in game again
        self.finish_worker()
        self.assertEqual([c for c in self.calls if c[0] != "status"][-1][0], "playtest")

    def test_problem_click_selects_and_centres(self):
        planner = self.planner
        planner.editor.plan["stations"][1]["dwell_s"] = 2
        planner.editor.plan["train"]["trains"] = 5
        planner.refresh_summary()
        index = next(i for i, p in enumerate(planner.problem_list) if p.get("where") == "stations[1]")
        self.assertEqual(planner.problem_clicked(index), ("station", 1))
        self.assertEqual(planner.selection, ("station", 1))
        width, height = max(planner.canvas.winfo_width(), 200), max(planner.canvas.winfo_height(), 200)
        cx, cy = planner.view.to_canvas(*planner.sampler.offset(280.0, 0))
        self.assertAlmostEqual(cx, width / 2, delta=1)
        self.assertAlmostEqual(cy, height / 2, delta=1)
        index = next(i for i, p in enumerate(planner.problem_list) if p.get("where") == "train.trains")
        self.assertEqual(planner.problem_clicked(index), ("train", "trains"))
        self.assertIn("Too many trains", planner.status.get())
        self.assertEqual(len(planner.fix_buttons), 3)    # Fix all + two fixes
        self.assertIn("Fix: Wait 10 s", planner.fix_buttons[1].cget("text") + planner.fix_buttons[2].cget("text"))

    def test_fix_and_fix_all_in_window(self):
        planner = self.planner
        planner.editor.plan["stations"][0]["dwell_s"] = 2
        planner.editor.plan["stations"][1]["dwell_s"] = 3
        before = copy.deepcopy(planner.editor.plan)
        planner.refresh_summary()
        index = next(i for i, p in enumerate(planner.problem_list) if p.get("where") == "stations[0]")
        self.assertEqual(planner.apply_fix(index), "Wait 10 s")
        self.assertEqual(planner.editor.plan["stations"][0]["dwell_s"], 10)
        planner.undo()
        self.assertEqual(planner.editor.plan, before)
        applied = planner.fix_all()
        self.assertEqual(len(applied), 2)
        self.assertIn("No problems found", planner.summary_contents())
        planner.undo()
        self.assertEqual(planner.editor.plan, before)
        planner.fix_all()
        planner.fix_all()
        self.assertIn("nothing the planner could fix", planner.status.get())

    def test_auto_place_stations(self):
        self.dialogs.integer_answer = 4
        self.assertEqual(self.planner.auto_place_stations(), 4)
        self.assertEqual(len(self.planner.editor.mark_list("station")), 4)
        self.dialogs.integer_answer = 9
        self.assertIsNone(self.planner.auto_place_stations())
        self.assertIn("Only 5", self.planner.status.get())
        self.assertEqual(len(self.planner.editor.mark_list("station")), 4)
        self.dialogs.integer_answer = None
        self.assertIsNone(self.planner.auto_place_stations())

    def test_speed_zone_tool(self):
        planner = self.planner
        self.assertTrue(planner.set_tool("zone"))
        self.assertIsNone(planner.zone_click(10, -40))
        self.assertAlmostEqual(planner.zone_start, 10.0)
        self.assertIn("click where it should end", planner.status.get())
        self.assertIsNone(planner.zone_click(0, 0))          # too far from the track: start is kept
        index = planner.zone_click(70, -40)
        self.assertEqual(index, 0)
        self.assertIsNone(planner.zone_start)
        zone = planner.editor.plan["speed_zones"][0]
        self.assertEqual((zone["from_m"], zone["to_m"], zone["speed_m_s"]), (10.0, 70.0, 6.0))
        self.assertEqual(planner.selection, ("zone", 0))
        field = planner.field_for(("speed_zones", 0, "speed_m_s"))
        field.var.set("4")
        planner.commit_field(field)
        self.assertEqual(planner.editor.plan["speed_zones"][0]["speed_m_s"], 4)
        self.assertTrue(planner.canvas.find_withtag("zone"))
        planner.view = rp.View(scale=3, ox=400, oy=300)
        cx, cy = planner.view.to_canvas(40, -40)
        self.assertEqual(planner.hit_test(cx, cy), ("zone", 0))
        planner.undo()
        planner.undo()
        self.assertEqual(planner.editor.plan.get("speed_zones") or [], [])

    def test_depot_tool(self):
        planner = self.planner
        self.assertTrue(planner.set_tool("depot"))
        self.assertEqual(planner.depot_click(10, -60), 0)
        self.assertIn("Park Street", planner.status.get())
        self.assertEqual(planner.depot_click(40, -75), 1)
        self.assertEqual(planner.editor.plan["depot"]["from_station"], 0)
        self.assertEqual(len(planner.canvas.find_withtag("depot")), 2)
        self.assertEqual(len(planner.depot_line()), 3)
        planner.set_depot_station(1)
        self.assertEqual(planner.editor.plan["depot"]["from_station"], 1)
        planner.remove_depot()
        self.assertIsNone(planner.editor.plan["depot"])
        planner.undo()
        self.assertEqual(len(planner.editor.depot_points()), 2)
        planner.editor.remove_depot()
        planner.set_closed(False)
        self.assertIsNone(planner.depot_click(10, -60))
        self.assertIn("loop", planner.status.get())

    def test_height_change(self):
        planner = self.planner
        self.assertIsNone(planner.nudge_height(0.5))
        self.assertIn("Select a track point", planner.status.get())
        planner.select(("point", 1))
        self.assertEqual(planner.nudge_height(0.5), 0.5)
        planner._plus_minus(1)
        self.assertEqual(planner.editor.points()[1][2], 1.0)
        self.assertEqual(len(planner.canvas.find_withtag("height")), 1)
        self.assertEqual(planner.field_for(("points", 1, 2)).var.get(), "1")
        planner.refresh_summary()
        self.assertTrue(planner.grade_list)
        self.assertTrue(planner.canvas.find_withtag("legend"))
        planner.select(("point", 1))
        planner._plus_minus(-1)
        self.assertEqual(planner.editor.points()[1][2], 0.5)
        planner.undo()
        self.assertEqual(planner.editor.points()[1][2], 1.0)

    def test_banking_field(self):
        field = self.planner.field_for(("bank_max_deg",))
        self.assertEqual(str(field.widgets[0].cget("state")), "normal")
        field.var.set("5")
        self.planner.commit_field(field)
        self.assertEqual(self.planner.editor.plan["bank_max_deg"], 5)
        field.var.set("12")
        self.planner.commit_field(field)
        self.assertEqual(self.planner.editor.plan["bank_max_deg"], 5)

    def test_scan_blend_fills_parts(self):
        planner = self.planner
        blend = Path(self.tmp.name) / "train.blend"
        blend.write_bytes(b"BLENDER")
        planner.editor.set_value(("train", "source"), str(blend))
        self.dialogs.mesh_choice = {"roles": {"body": ["Body"], "doors": ["DoorL"], "wheels": ["Wheel1", "Lamp"]},
                                    "car_length_m": 12.5}
        self.assertTrue(planner.scan_blend())
        self.finish_worker()
        train = planner.editor.plan["train"]
        self.assertEqual((train["body"], train["doors"], train["wheels"], train["car_length_m"]),
                         (["Body"], ["DoorL"], ["Wheel1", "Lamp"], 12.5))
        self.assertIn("Found 4 parts", planner.log_contents())
        self.assertIn("Scanning train.blend", planner.log_contents())
        self.assertEqual(planner.field_for(("train", "wheels")).var.get(), "Wheel1, Lamp")
        planner.undo()
        self.assertEqual(planner.editor.plan["train"]["wheels"], ["wheel1"])
        planner.editor.set_value(("train", "source"), str(Path(self.tmp.name) / "missing.blend"))
        self.assertFalse(planner.scan_blend())
        self.assertIn("not found", self.dialogs.errors[-1][1])

    def test_scan_errors_are_plain(self):
        planner = self.planner
        blend = Path(self.tmp.name) / "train.blend"
        blend.write_bytes(b"BLENDER")
        planner.editor.set_value(("train", "source"), str(blend))

        def broken(path, emit=None):
            raise ValueError("Blender is not configured.")
        planner.model.scan_blend = broken
        planner.scan_blend()
        self.finish_worker()
        self.assertEqual(self.dialogs.errors[-1][1], "Blender is not configured.")
        self.assertNotIn("Traceback", planner.log_contents())

    def test_free_spot_and_conflicts(self):
        planner = self.planner
        planner.refresh_status()
        self.assertIn("FAPObj_Other.esp", planner.conflict_var.get())
        planner.find_free_spot()
        self.assertEqual(planner.editor.plan["placement"]["center"], [14000.0, 0.0, 0.0])
        self.assertEqual(planner.field_for(("placement", "center", 0)).var.get(), "14000")
        self.assertIn("free", planner.conflict_var.get())
        self.assertIn("Creation Kit coordinates", planner.status.get())
        planner.find_free_spot()
        self.assertIn("already free", planner.status.get())

    def test_snapping_and_shift_in_window(self):
        planner = self.planner
        planner.snap_var.set(True)
        planner.move_point(1, 101.7, -38.2)
        self.assertEqual(planner.editor.points()[1][:2], [100, -40])
        index = planner.add_point(52.4, -41.1)
        self.assertEqual(planner.editor.points()[index][:2], [50, -40])
        planner.snap_var.set(False)
        planner.move_point(index + 2, 130, 41, constrain=True)   # neighbour is point (100, -40)
        x, y = planner.editor.points()[index + 2][:2]
        self.assertAlmostEqual(x, 100)
        self.assertAlmostEqual(y, 41)

    def test_signals_hollow_and_solid(self):
        planner = self.planner
        planner.refresh_summary()
        self.assertEqual(len(planner.canvas.find_withtag("signal_auto")), 2)
        self.assertEqual(len(planner.canvas.find_withtag("signal_manual")), 0)
        planner.add_mark("signal", 50, -40)
        planner.refresh_summary()
        self.assertEqual(len(planner.canvas.find_withtag("signal_manual")), 1)
        self.assertEqual(len(planner.canvas.find_withtag("signal_auto")), 0)

    def test_context_menu_and_readout(self):
        planner = self.planner
        planner.view = rp.View(scale=3, ox=400, oy=300)
        cx, cy = planner.view.to_canvas(100, -40)
        labels = [label for label, _ in planner.context_actions(cx, cy)]
        self.assertIn("Delete this point", labels)
        self.assertIn("Split the stretch after this point", labels)
        dict(planner.context_actions(cx, cy))["Split the stretch after this point"]()
        self.assertEqual(planner.editor.points()[2][:2], [100, 0])
        cx, cy = planner.view.to_canvas(50, -40)
        actions = dict(planner.context_actions(cx, cy))
        self.assertIn("Add crossing here", actions)
        actions["Add crossing here"]()
        self.assertEqual(len(planner.editor.mark_list("crossing")), 1)
        cx, cy = planner.view.to_canvas(*planner.sampler.offset(planner.editor.mark_at("station", 1), 0))
        labels = [label for label, _ in planner.context_actions(cx, cy)]
        self.assertIn("Delete this station", labels)
        self.assertIn("along the line", planner.cursor_readout(50, -41))
        self.assertNotIn("along the line", planner.cursor_readout(0, 0))
        planner.select(("point", 1))
        self.assertEqual(len(planner.canvas.find_withtag("seglen")), 2)

    def test_every_control_has_a_tooltip(self):
        planner = self.planner
        planner.refresh_summary()
        for selection in (("point", 0), ("station", 0)):
            planner.select(selection)
            missing = [str(w) for w in widgets_needing_tips(self.root, {planner.summary_text})
                       if str(w) not in planner.tooltips]
            self.assertEqual(missing, [], selection)
        planner.zone_click(10, -40)
        planner.zone_click(60, -40)
        planner.depot_click(10, -60)
        missing = [str(w) for w in widgets_needing_tips(self.root, {planner.summary_text}) if str(w) not in planner.tooltips]
        self.assertEqual(missing, [])


# ---------------------------------------------------------------------------
# Real modules (when present)
# ---------------------------------------------------------------------------

@unittest.skipUnless(REAL_MODEL, "route_plan.py not present yet")
class RealModelWindowTests(WindowTestsBase):
    @staticmethod
    def model_factory():
        import route_plan
        return route_plan

    def test_real_model_window_edits(self):
        planner = self.planner
        planner.refresh_summary()
        self.assertIn("Length:", planner.summary_contents())
        planner.set_cars(3)
        planner.refresh_summary()
        self.assertEqual(len(planner.canvas.find_withtag("car")), 3)
        self.assertIsNotNone(planner.add_mark("crossing", 50, -40))
        planner.set_closed(False)
        self.assertEqual(str(planner.trains_field.widgets[0].cget("state")), "disabled")
        self.assertTrue(planner.save_as())
        self.assertTrue(self.plan_file.is_file())


@unittest.skipUnless(REAL_V2, "route_plan.py has no v2 functions yet")
class RealModelV2WindowTests(V2WindowTestsBase):
    """The v2 window commands against the real route_plan (train_setup stays a fake)."""

    @staticmethod
    def model_factory():
        import route_plan
        return route_plan

    def test_templates_give_valid_plans(self):
        import route_plan
        templates = route_plan.templates()
        self.assertGreaterEqual(len(templates), 5)
        for template in templates:
            self.assertTrue({"id", "name", "description"} <= set(template))
            plan = rp.quick_start_plan(route_plan, {"template": template["id"], "name": "T", "cars": 2, "stations": 2, "trains": 1})
            errors = [p for p in route_plan.validate(plan) if p.get("severity") == "error"]
            self.assertEqual(errors, [], template["id"])
            self.assertGreater(len(rp.template_preview(route_plan, template["id"])), 2)
        self.dialogs.quick_start_choice = {"action": "template", "template": templates[0]["id"], "name": "Quick",
                                           "cars": 3, "stations": 3, "trains": 1}
        self.assertTrue(self.planner.new())
        self.assertEqual(self.planner.editor.plan["train"]["cars"], 3)
        self.planner.refresh_summary()
        self.assertEqual(self.planner.current_step, 6)

    def test_real_v2_commands(self):
        planner = self.planner
        planner.refresh_summary()
        self.assertIsNotNone(planner.signal_list)
        placed = planner.auto_place_stations(2)
        self.assertEqual(placed, 2, planner.status.get())
        planner.select(("point", 1))
        self.assertEqual(planner.nudge_height(0.5), 0.5)
        planner.refresh_summary()
        self.assertTrue(planner.grade_list)
        length = planner.sampler.length
        planner.set_tool("zone")
        x0, y0 = planner.sampler.pose(length * 0.1)[:2]
        x1, y1 = planner.sampler.pose(length * 0.2)[:2]
        planner.zone_click(x0, y0)
        self.assertIsNotNone(planner.zone_click(x1, y1), planner.status.get())
        planner.refresh_summary()
        self.assertTrue(isinstance(planner.problem_list, list))
        for problem in list(planner.problem_list):
            planner.editor.fix_for(problem)        # never raises
        planner.fix_all()
        cx, cy = planner.view.to_canvas(*planner.sampler.offset(planner.editor.mark_at("station", 0), 0))
        self.assertTrue(planner.context_actions(cx, cy))

    def test_real_depot(self):
        planner = self.planner
        station = planner.editor.mark_at("station", 0)
        x, y, dx, dy = planner.sampler.pose(station)
        lx, ly = rp.left_of(dx, dy)
        for k, (along, side) in enumerate(((20, -12), (60, -25), (110, -25))):
            self.assertEqual(planner.depot_click(x + dx * along + lx * side, y + dy * along + ly * side), k, planner.status.get())
        planner.depot_cache = (None, [])
        line = planner.depot_line()
        self.assertTrue(line == [] or len(line) >= 2)
        planner.refresh_summary()
        planner.remove_depot()
        self.assertIsNone(planner.editor.plan.get("depot"))

    def test_real_import_and_conflicts(self):
        example = ROOT / "examples" / "metro-loop.json"
        if example.is_file():
            self.assertTrue(self.planner.import_project(example), self.dialogs.errors[-1:] or "")
            self.planner.refresh_summary()
        self.planner.refresh_conflicts(force=True)
        self.assertIsInstance(self.planner.conflict_var.get(), str)
        bad = Path(self.tmp.name) / "bad.json"
        bad.write_text(json.dumps({"hello": 1}))
        self.assertFalse(self.planner.import_project(bad))


@unittest.skipUnless(REAL_MODEL and importlib.util.find_spec("train_setup") is not None, "train_setup.py not present")
class RealSetupStatusTests(unittest.TestCase):
    def test_status_on_unbuilt_plan(self):
        import train_setup
        if not callable(getattr(train_setup, "status", None)):
            self.skipTest("train_setup.py has no status() yet")
        with tempfile.TemporaryDirectory() as tmp:
            missing = train_setup.status(str(Path(tmp) / "nothing.routeplan.json"))
            for key in ("saved", "built", "staged", "installed", "stale", "game_running"):
                self.assertIn(key, missing)
            self.assertFalse(missing["built"] or missing["installed"])
            self.assertEqual(rp.primary_action(missing)[0], "setup")
        self.assertTrue(rp._setup_takes_playtest(train_setup))


if __name__ == "__main__":
    unittest.main()
