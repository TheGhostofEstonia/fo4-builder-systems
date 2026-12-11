"""Head/tail lights, crossing flashers and the depot spur (FAPObjectToDepot / FAPObjectStabled / FAPObjectFromDepot).

Pure slot, spur, timing and flasher helpers run without Blender; the build tests run tests/depot_lights_fixture.py once in
headless Blender and read the written NIFs back."""
from pathlib import Path
import bisect
import json
import math
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from object_route import (Route, Polyline, timeline, crossing_layout, crossing_states, boom_motion, key_frames, train_phase,
                          light_states, flasher_series, flasher_plan, crossing_active, depot_spur, depot_order, depot_slots,
                          depot_plan, depot_position, journey_point, move_profile, profile_distance, profile_time)

OUT = ROOT / "test-output/depot-lights"
U = 70
LOOP = {"radius_m": 20, "station_spacing_m": 42, "speed_m_s": 8, "fps": 10}
SHUTTLE = {"route_type": "shuttle", "path_m": [[0, 0, 0], [60, 0, 0]], "stations_m": [10, 50], "speed_m_s": 8, "fps": 10}
FRONT = REAR = 4.0  # the fixture's single 8 m car


def spur_path(route, at=9.0):
    (jx, jy, _), yaw = route.point(at)
    h = yaw + math.pi / 2
    tx, ty = math.cos(h), math.sin(h)
    return [[jx + tx * 2, jy + ty * 2, 0], [jx + tx * 30, jy + ty * 30, 0], [jx + tx * 30 - 28, jy + ty * 30 + 10, 0]]


def interpolate(keys, t):
    times = [k[0] for k in keys]
    i = bisect.bisect_right(times, t + 1e-6) - 1
    if i < 0:
        return keys[0][1]
    if i >= len(keys) - 1:
        return keys[-1][1]
    (t0, a), (t1, b) = keys[i], keys[i + 1]
    f = (t - t0) / (t1 - t0) if t1 > t0 else 0
    return [x + (y - x) * f for x, y in zip(a, b)] if isinstance(a, list) else a + (b - a) * f


def d0s(route, count):
    return [route.sample(train_phase(route, 0, k, count))["distance"] for k in range(count)]


class DepotHelperTests(unittest.TestCase):
    def setUp(self):
        self.route = Route(LOOP)
        self.raw = {"path_m": spur_path(self.route)}

    def test_slot_assignment_order(self):
        route = self.route
        starts = [100.0, 5.0, 50.0]
        # Forward distances to a junction at 9 m: 34.66, 4, 84.66.
        self.assertEqual(depot_order(route, starts, 9.0), [1, 0, 2])
        slots = depot_slots(60.0, 10.0, 3, 4, 4, 3)
        self.assertEqual(slots, [56.0, 45.0, 34.0])  # the first arrival takes the farthest slot
        plan = depot_plan(route, self.raw, FRONT, REAR, d0s(route, 2))
        self.assertEqual(plan["order"], [0, 1])
        self.assertAlmostEqual(plan["trains"][0]["lead_s"], plan["spur"]["polyline"].length - FRONT)
        self.assertAlmostEqual(plan["trains"][0]["lead_s"] - plan["trains"][1]["lead_s"], 8 + 3)

    def test_spur_validation(self):
        route = self.route
        with self.assertRaisesRegex(ValueError, r"need 23\.0 m"):
            depot_slots(20.0, 4.0, 2, 4, 4, 3)
        spur = depot_spur(route, self.raw, FRONT)
        self.assertAlmostEqual(spur["clear_m"], math.sqrt(24 ** 2 - 20 ** 2), delta=.6)  # tangent line leaves the circle
        self.assertEqual(spur["junction_m"], 9.0)
        self.assertAlmostEqual(math.dist(spur["points"][0], route.point(9)[0]), 0, places=9)
        with self.assertRaisesRegex(ValueError, r"need .* m; extend depot.path_m"):
            depot_plan(route, self.raw, FRONT, REAR, d0s(route, 2)[:1] * 5)
        # A spur that swings back across the circle, one that never leaves it, and a shuttle.
        (jx, jy, _), yaw = route.point(9)
        back = {"path_m": self.raw["path_m"][:2] + [[-30, 0, 0]]}
        with self.assertRaisesRegex(ValueError, "comes back within"):
            depot_spur(route, back, FRONT)
        with self.assertRaisesRegex(ValueError, "never gets"):
            depot_spur(route, {"path_m": [[jx + math.cos(yaw + math.pi / 2) * 3, jy + math.sin(yaw + math.pi / 2) * 3, 0]]}, FRONT)
        with self.assertRaisesRegex(ValueError, "loop route"):
            depot_spur(Route(SHUTTLE), self.raw, FRONT)
        with self.assertRaisesRegex(ValueError, "Unknown depot"):
            depot_spur(route, dict(self.raw, slots=2), FRONT)

    def test_profile_is_trapezoid_and_invertible(self):
        p = move_profile(100, lambda x: 5 if x > 60 else 8, 1.0)
        self.assertAlmostEqual(max(p["speeds"]), 8)
        self.assertTrue(all(v <= 5 + 1e-9 for i, v in enumerate(p["speeds"]) if i * p["step"] > 60 + p["step"]))
        for x in (0, .3, 10, 50, 99.9, 100):
            self.assertAlmostEqual(profile_distance(p, profile_time(p, x)), x, places=6)
        self.assertEqual(profile_distance(p, p["seconds"] + 1), 100)

    def test_sequential_junction_timing_without_overlap(self):
        route = self.route
        for count in (1, 2):
            plan = depot_plan(route, dict(self.raw, slot_gap_m=1), FRONT, REAR, d0s(route, count))
            spur = plan["spur"]["polyline"]
            for which, total in (("to", plan["to_seconds"]), ("from", plan["from_seconds"])):
                t = 0.0
                while t <= total + .1:
                    xs = [depot_position(plan, k, which, t) for k in range(count)]
                    near = [k for k, x in enumerate(xs) if x - REAR < plan["trains"][k]["loop_m"] + 10 and x + FRONT > plan["trains"][k]["loop_m"]]
                    self.assertLessEqual(len(near), 1, (which, t))
                    pts = [journey_point(route, spur, plan["trains"][k]["d0"], plan["trains"][k]["loop_m"], x) for k, x in enumerate(xs)]
                    for a in range(count):
                        for b in range(a + 1, count):
                            self.assertGreater(math.dist(pts[a], pts[b]), FRONT + REAR, (which, t))
                    t += .05
                for k in range(count):
                    tr = plan["trains"][k]
                    end = depot_position(plan, k, which, total)
                    self.assertEqual(end, tr["length"] if which == "to" else 0.0)
            if count == 2:
                first, second = plan["order"]
                self.assertGreater(plan["trains"][second]["to_start"], 0)
                self.assertEqual(plan["trains"][second]["from_start"], 0)

    def test_frame_zero_train_over_the_junction_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "stands over the depot junction"):
            depot_plan(self.route, dict(self.raw, junction_m=2), FRONT, REAR, [0.0])


class LightAndFlasherHelperTests(unittest.TestCase):
    def test_shuttle_reversals_and_loop(self):
        route = Route(SHUTTLE)
        dirs, flips = light_states(route)
        self.assertEqual(len(dirs), route.frames + 1)
        # Out to station 2, then back: the swap is on arrival there, and back to forward at the cycle seam (frame 0 again).
        self.assertEqual(flips, [route.starts[1], route.frames])
        self.assertEqual(dirs[0], 1)
        self.assertEqual(dirs[route.starts[1]], -1)
        loop_dirs, loop_flips = light_states(Route(LOOP))
        self.assertEqual((set(loop_dirs), loop_flips), ({1}, []))

    def test_flasher_schedule(self):
        route = Route(LOOP)
        crossing = crossing_layout(route, [{"at_m": 60, "warning_s": 6, "flashers": True}])[0]
        self.assertEqual((crossing["flashers"], crossing["flash_hz"]), (True, 1.0))
        self.assertNotIn("flashers", crossing_layout(route, [{"at_m": 60}])[0])
        lowered, _ = crossing_states(route, crossing, timeline(route, 2, FRONT, REAR))
        motion = boom_motion(lowered, route.fps)
        active = crossing_active(lowered, motion)
        a, b = flasher_series(active, route.fps, 1.0)
        self.assertEqual((a[-1], b[-1]), (a[0], b[0]))
        for f in range(route.frames):
            self.assertFalse(a[f] and b[f])
            self.assertEqual(bool(a[f] or b[f]), active[f])
            if a[f]:
                self.assertEqual(int(f * 2 / route.fps) % 2, 0)  # 1 Hz at 10 fps: 5 frames each
        plan = flasher_plan([active], route.fps, [1.0])
        self.assertEqual(plan["keys"], 2 * (len(key_frames(a)) + len(key_frames(b))))
        slowed = flasher_plan([active], route.fps, [1.0], cap=plan["keys"] - 1)
        self.assertTrue(slowed["slowed"])
        self.assertLessEqual(slowed["keys"], plan["keys"] - 1)
        self.assertEqual(slowed["flash_hz"], [.5])
        for bad in ([{"at_m": 60, "flashers": 1}], [{"at_m": 60, "flashers": True, "flash_hz": 6}]):
            with self.assertRaises(ValueError):
                crossing_layout(route, bad)


class DepotBuildTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from pipeline import load_config
        OUT.mkdir(parents=True, exist_ok=True)
        result = subprocess.run([load_config()["blender"], "--background", "--factory-startup", "--python-exit-code", "1",
                                 "--python", str(ROOT / "tests/depot_lights_fixture.py"), "--", str(OUT)],
                                capture_output=True, text=True, timeout=900)
        (OUT / "blender.log").write_text(result.stdout + "\n" + result.stderr)
        if result.returncode:
            raise AssertionError((result.stdout + result.stderr)[-4000:])
        cls.r = json.loads((OUT / "results.json").read_text())
        cls.seqs = cls.r["depot_nif"]["sequences"]
        cls.route = Route(LOOP)

    def end(self, keys, seq):
        return interpolate(keys, self.r["depot"]["depot"][{"FAPObjectToDepot": "to_seconds", "FAPObjectFromDepot": "from_seconds"}[seq]])

    def assertSame(self, a, b, msg, angle=False):
        if isinstance(a, list):
            if len(a) == 4 and sum(x * y for x, y in zip(a, b)) < 0:
                b = [-x for x in b]  # q and -q are the same rotation
            for x, y in zip(a, b):
                self.assertAlmostEqual(x, y, delta=.01, msg=msg)
        else:
            self.assertAlmostEqual(math.remainder(a - b, math.tau) if angle else a - b, 0, delta=.01, msg=msg)

    def test_builds_and_contract(self):
        for name in ("depot", "shuttle", "legacy"):
            self.assertNotIn("error", self.r[name], name)
        d = self.r["depot"]["depot"]
        for key in ("path_m", "slots", "to_sequence", "from_sequence", "stabled_sequence", "to_seconds", "from_seconds", "junction_m"):
            self.assertIn(key, d)
        self.assertEqual((d["to_sequence"], d["from_sequence"], d["stabled_sequence"]), ("FAPObjectToDepot", "FAPObjectFromDepot", "FAPObjectStabled"))
        self.assertEqual([s["train"] for s in d["slots"]], [0, 1])
        self.assertEqual(d["junction_m"], 9.0)
        self.assertEqual(self.r["depot"]["lights"]["head"], 4)
        self.assertEqual(self.r["depot"]["lights"]["tail"], 4)
        self.assertEqual(set(self.seqs), {"FAPObjectLoop", "FAPObjectParked", "FAPObjectToDepot", "FAPObjectFromDepot", "FAPObjectStabled"})
        loop = set(self.seqs["FAPObjectLoop"])
        for name in ("FAPObjectToDepot", "FAPObjectFromDepot", "FAPObjectStabled"):
            self.assertEqual(set(self.seqs[name]), loop, name)
        cycles = self.r["depot_nif"]["cycles"]
        self.assertEqual(cycles["FAPObjectStabled"], cycles["FAPObjectLoop"])
        self.assertNotEqual(cycles["FAPObjectToDepot"], cycles["FAPObjectLoop"])  # one-shot (clamp)
        self.assertNotEqual(cycles["FAPObjectFromDepot"], cycles["FAPObjectLoop"])
        self.assertNotIn("depot", self.r["legacy"])
        self.assertNotIn("lights", self.r["legacy"])

    def channels(self, keys):
        return [(c, keys[c]) for c in ("t", "q", "x", "y", "z") if keys and keys[c]]

    def test_parked_is_frame_zero_and_to_depot_starts_there(self):
        parked, loop, to = self.seqs["FAPObjectParked"], self.seqs["FAPObjectLoop"], self.seqs["FAPObjectToDepot"]
        for node, keys in parked.items():
            for c, k in self.channels(keys):
                self.assertEqual(len(k), 2, node)
                self.assertEqual(k[0][1], loop[node][c][0][1], (node, c))
                self.assertSame(to[node][c][0][1], k[0][1], (node, c, "ToDepot start"), angle=c in "xyz")

    def test_to_depot_ends_in_the_stabled_pose(self):
        to, stabled = self.seqs["FAPObjectToDepot"], self.seqs["FAPObjectStabled"]
        for node, keys in stabled.items():
            for c, k in self.channels(keys):
                self.assertEqual(k[0][1], k[-1][1], node)
                self.assertSame(self.end(to[node][c], "FAPObjectToDepot"), k[0][1], (node, c), angle=c in "xyz")
        # Each train stands at its slot on the spur, doors at rest.
        d = self.r["depot"]["depot"]
        spur = Polyline(d["path_m"])
        for slot in d["slots"]:
            node = slot["node_prefix"] + "FAPObjectMotion"
            (x, y, _), _ = spur.point(slot["offset_m"])
            got = stabled[node]["t"][0][1]
            # path_m is rounded to mm per point, so arc length along the many arc points drifts by about 1 cm.
            self.assertAlmostEqual(math.hypot(got[0] - x * U, got[1] - y * U), 0, delta=.03 * U)
        self.assertEqual(stabled["Door"]["t"][0][1], self.seqs["FAPObjectParked"]["Door"]["t"][0][1])

    def test_from_depot_ends_in_the_loop_frame_zero_pose(self):
        frm, loop, stabled = self.seqs["FAPObjectFromDepot"], self.seqs["FAPObjectLoop"], self.seqs["FAPObjectStabled"]
        for node, keys in loop.items():
            for c, k in self.channels(keys):
                self.assertSame(self.end(frm[node][c], "FAPObjectFromDepot"), k[0][1], (node, c), angle=c in "xyz")
                self.assertSame(frm[node][c][0][1], stabled[node][c][0][1], (node, c, "FromDepot start"), angle=c in "xyz")
        # Reversing out: the wheels turn the other way from ToDepot.
        to = self.seqs["FAPObjectToDepot"]
        spin_to = self.end(to["Wheel"]["x"], "FAPObjectToDepot") - to["Wheel"]["x"][0][1]
        spin_from = self.end(frm["Wheel"]["x"], "FAPObjectFromDepot") - frm["Wheel"]["x"][0][1]
        self.assertLess(spin_to, -1)
        self.assertAlmostEqual(spin_from, -spin_to, places=2)

    def test_no_two_trains_overlap_or_share_the_junction(self):
        d = self.r["depot"]["depot"]
        junction = d["junction_point_m"]
        for seq, seconds in (("FAPObjectToDepot", d["to_seconds"]), ("FAPObjectFromDepot", d["from_seconds"])):
            a, b = self.seqs[seq]["FAPObjectMotion"]["t"], self.seqs[seq]["T2_FAPObjectMotion"]["t"]
            visits = [False, False]
            for f in range(round(seconds * 10) + 1):
                pa, pb = interpolate(a, f / 10), interpolate(b, f / 10)
                self.assertGreater(math.dist(pa[:2], pb[:2]), 8 * U, (seq, f))
                near = [math.dist(p[:2], [junction[0] * U, junction[1] * U]) < 6 * U for p in (pa, pb)]
                self.assertLessEqual(sum(near), 1, (seq, f))
                visits = [v or n for v, n in zip(visits, near)]
            self.assertEqual(visits, [True, True], seq)

    def test_head_and_tail_lamps_on_the_right_faces(self):
        nodes, shapes = self.r["depot_nif"]["nodes"], self.r["depot_nif"]["shapes"]
        for prefix in ("", "T2_"):
            for side, sign in (("L", -1), ("R", 1)):
                head, tail = nodes[f"{prefix}FAPLightHead{side}"], nodes[f"{prefix}FAPLightTail{side}"]
                self.assertEqual((head["parent"], tail["parent"]), (prefix + "FAPObjectMotion",) * 2)
                self.assertGreater(head["translation"][1], 4 * U)
                self.assertLess(tail["translation"][1], -4 * U)
                for lamp in (head, tail):
                    self.assertGreater(lamp["translation"][0] * sign, 0)
                    self.assertAlmostEqual(lamp["translation"][2], -1 * U + .6 * 2 * U, places=3)
                self.assertEqual(shapes[f"{prefix}FAPLightHead{side}_Geometry"]["colors"][0][:3], [1.0, 1.0, 1.0])
                self.assertEqual(shapes[f"{prefix}FAPLightTail{side}_Geometry"]["colors"][0][:3], [1.0, 0.0, 0.0])
                self.assertTrue(shapes[f"{prefix}FAPLightHead{side}_Geometry"]["vertex_colors_flag"])
        self.assertNotIn("FAPLightHeadL", self.seqs["FAPObjectLoop"])  # loops never swap: static lamps

    def test_shuttle_lamps_swap_only_at_reversals(self):
        m = self.r["shuttle"]["lights"]
        route = Route(SHUTTLE)
        dirs, flips = light_states(route)
        self.assertEqual(m["reversal_frames"], flips)
        loop = self.r["shuttle_nif"]["sequences"]["FAPObjectLoop"]
        for name, face, lit in (("FrontWhite", 1, 1), ("FrontRed", 1, -1), ("RearRed", -1, 1), ("RearWhite", -1, -1)):
            for side in "LR":
                keys = loop[f"FAPLight{name}{side}"]["t"]
                self.assertLessEqual(len(keys), 2 * len(flips) + 2)
                for f in range(route.frames + 1):
                    y = interpolate(keys, f / route.fps)[1]
                    proud = y * face > 4 * U
                    self.assertEqual(proud, dirs[f] == lit, (name, side, f))
        shapes = self.r["shuttle_nif"]["shapes"]
        self.assertEqual(shapes["FAPLightFrontRedL_Geometry"]["colors"][0][:3], [1.0, 0.0, 0.0])
        self.assertEqual(shapes["FAPLightRearWhiteL_Geometry"]["colors"][0][:3], [1.0, 1.0, 1.0])

    def test_flashers_alternate_only_while_booms_are_down(self):
        route = self.route
        config = json.loads((OUT / "depot.json").read_text())
        crossing = crossing_layout(route, config["crossings"])[0]
        lowered, occupied = crossing_states(route, crossing, timeline(route, 2, FRONT, REAR))
        motion = boom_motion(lowered, route.fps)
        expected = flasher_series(crossing_active(lowered, motion), route.fps, 1.0)
        loop = self.seqs["FAPObjectLoop"]
        lit_frames = 0
        for f in range(route.frames + 1):
            lit = {}
            for post in "RL":
                for n in (1, 2):
                    x = interpolate(loop[f"FAPCrossing01_Flasher{post}{n}"]["t"], f / route.fps)[0]
                    lit[post, n] = abs(x) > 3.065 * U
                    self.assertEqual(lit[post, n], bool(expected[n - 1][f]), (post, n, f))
                self.assertFalse(lit[post, 1] and lit[post, 2], f)
            angle = interpolate(loop["FAPCrossing01_BoomR"]["x"], f / route.fps)
            if any(lit.values()):
                lit_frames += 1
                self.assertTrue(lowered[f] or abs(angle) < math.radians(85) - 1e-4, f)
            if occupied[f]:
                self.assertTrue(lit[("R", 1)] or lit[("R", 2)], f)
        self.assertGreater(lit_frames, 0)
        flashers = self.r["depot"]["crossing_flashers"]
        self.assertEqual(flashers["bell_nodes"], ["FAPCrossing01_Bell"])
        self.assertIn("FAPCrossing01_Bell", self.r["depot_nif"]["nodes"])
        self.assertEqual(flashers["flasher_keys"], sum(len(loop[n]["t"]) for n in flashers["lamp_nodes"]))
        self.assertLessEqual(flashers["flasher_keys"], flashers["flasher_key_cap"])

    def test_track_grows_by_the_spur(self):
        depot, legacy = self.r["depot_track"], self.r["legacy_track"]
        spur = self.r["depot"]["track"]["spur"]
        self.assertEqual({k: v for k, v in depot.items() if not k.startswith("Spur_")}, legacy)
        self.assertEqual(sum(depot.values()) - sum(legacy.values()), spur["triangles"])
        self.assertGreater(spur["triangles"], 0)
        self.assertEqual(depot["Spur_Rail_L"], 8 * spur["segments"] + 4)

    def test_projects_without_new_keys_match_the_previous_exporter(self):
        r = self.r
        if "legacy_backup" not in r:
            self.skipTest("pre-depot backup exporter not present")
        self.assertNotIn("error", r["legacy_backup"])
        for part in ("_nif", "_stations", "_track"):
            self.assertEqual(r["legacy" + part], r["legacy_backup" + part], part)

        def normalized(manifest, folder):
            m = json.loads(json.dumps(manifest).replace("\\\\" + folder + "\\\\", "\\\\X\\\\"))
            m.pop("track_sha256")
            return m
        self.assertEqual(normalized(r["legacy"], "legacy"), normalized(r["legacy_backup"], "legacy_backup"))


if __name__ == "__main__":
    unittest.main()
