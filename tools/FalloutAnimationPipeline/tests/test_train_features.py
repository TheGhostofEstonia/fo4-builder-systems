"""Platforms, block signals, level crossings, door collision and the parked sequence.

Pure occupancy/signal/crossing timing runs without Blender; the build tests run tests/train_features_fixture.py once in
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
from object_route import (Route, timeline, signal_layout, signal_states, crossing_layout, crossing_states, boom_motion,
                          key_frames, runs, overlaps, BOOM_TRAVEL_S, CROSSING_CLEAR_S)

OUT = ROOT / "test-output/train-features"
U = 70
LOOP = {"radius_m": 20, "station_spacing_m": 42, "speed_m_s": 8, "fps": 10}
SHUTTLE = {"route_type": "shuttle", "path_m": [[0, 0, 0], [60, 0, 0]], "stations_m": [10, 50], "speed_m_s": 8, "fps": 10}
FRONT = REAR = 4.0  # the fixture's single 8 m car


def interpolate(keys, t):
    """Value of linear NIF keys [[time, value], ...] at time t."""
    times = [k[0] for k in keys]
    i = bisect.bisect_right(times, t + 1e-6) - 1
    if i >= len(keys) - 1:
        return keys[-1][1]
    (t0, a), (t1, b) = keys[i], keys[i + 1]
    f = (t - t0) / (t1 - t0) if t1 > t0 else 0
    return [x + (y - x) * f for x, y in zip(a, b)] if isinstance(a, list) else a + (b - a) * f


class SignalTimingTests(unittest.TestCase):
    def test_single_train_on_a_loop(self):
        route = Route(LOOP)
        signals, clear = signal_layout(route, {}, FRONT, REAR)
        self.assertEqual([(s["at_m"], s["station"], s["direction"]) for s in signals], [(9.0, 0, "forward"), (51.0, 1, "forward"), (93.0, 2, "forward")])
        self.assertEqual(signals[0]["block_m"], [9.0, 51.0])
        red = signal_states(route, signals, timeline(route, 1, FRONT, REAR), clear)[0]
        # Standing at station 0 (dwell 6 s): red until 5 s before departure, then green.
        self.assertEqual(runs(red[:60]), [[0, 10]])
        d = [route.sample(f)["distance"] for f in range(route.frames + 1)]
        enter = next(f for f in range(60, route.frames) if d[f] + FRONT > 9.0)
        leave = next(f for f in range(enter, route.frames) if d[f] - REAR >= 51.0)
        self.assertEqual(runs(red)[1], [enter, leave])
        self.assertEqual(red[route.frames], red[0])

    def test_two_trains_combine_their_occupancy(self):
        route = Route(LOOP)
        signals, clear = signal_layout(route, {}, FRONT, REAR)
        one = signal_states(route, signals, timeline(route, 1, FRONT, REAR), clear)
        two = signal_states(route, signals, timeline(route, 2, FRONT, REAR), clear)
        half = route.frames // 2
        self.assertEqual(route.frames % 2, 0)
        for a, b in zip(one, two):
            self.assertEqual(b, [a[f] or a[(f + half) % route.frames] for f in range(route.frames + 1)])
            self.assertGreater(sum(b), sum(a))

    def test_shuttle_has_signals_for_both_directions(self):
        route = Route(SHUTTLE)
        signals, clear = signal_layout(route, {"clear_before_departure_s": 2}, FRONT, REAR)
        self.assertEqual([(s["at_m"], s["direction"], s["station"]) for s in signals], [(19.0, "forward", 0), (41.0, "reverse", 1)])
        self.assertEqual(signals[0]["block_m"], [19.0, math.inf])
        forward, reverse = signal_states(route, signals, timeline(route, 1, FRONT, REAR), clear)
        dwell = route.dwell_list[0]
        self.assertEqual(runs(forward[:dwell]), [[0, dwell - 20]])  # clears 2 s before departure
        self.assertTrue(all(reverse[:dwell]))  # the standing train sits inside the reverse block
        # At station 1 the train departs in reverse: its starting signal is the reverse one.
        start = route.starts[1]
        self.assertTrue(all(forward[start:start + route.dwell_list[1]]))
        self.assertEqual(runs(reverse[start:start + route.dwell_list[1]]), [[0, route.dwell_list[1] - 20]])

    def test_explicit_positions_and_validation(self):
        route = Route(LOOP)
        signals, _ = signal_layout(route, {"positions_m": [100, 20]}, FRONT, REAR)
        self.assertEqual([(s["at_m"], s["station"]) for s in signals], [(20.0, 0), (100.0, 2)])
        self.assertEqual(signals[1]["block_m"], [100.0, 20.0 + route.length])
        for raw in ({"positions_m": [500]}, {"colour": 1}, {"clear_before_departure_s": -1}, {"positions_m": [5, 5]}, []):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                signal_layout(route, raw, FRONT, REAR)

    def test_loop_overlap_wraps(self):
        route = Route(LOOP)
        L = route.length
        self.assertTrue(overlaps(route, L - 2, L + 2, 1, 5))
        self.assertTrue(overlaps(route, -2, 2, L - 1, L + 3))
        self.assertFalse(overlaps(route, 10, 14, 15, 20))


class CrossingTimingTests(unittest.TestCase):
    def check(self, route, count, crossing):
        lowered, occupied = crossing_states(route, crossing, timeline(route, count, FRONT, REAR))
        ahead, behind = round(crossing["warning_s"] * route.fps), round(CROSSING_CLEAR_S * route.fps)
        F = route.frames
        for start, end in runs(occupied[:F]):
            self.assertTrue(all(lowered[f % F] for f in range(start - ahead, end + behind)))
        # Nothing lowers unless a train covers the road within warning_s ahead or CROSSING_CLEAR_S behind.
        for f in range(F):
            self.assertEqual(lowered[f], any(occupied[(f + k) % F] for k in range(-behind, ahead + 1)))
        motion = boom_motion(lowered, route.fps)
        travel = round(BOOM_TRAVEL_S * route.fps)
        for f in range(F):
            if occupied[f]:
                self.assertEqual(motion[f], 1.0)
            if not any(lowered[(f - k) % F] for k in range(travel + 1)):
                self.assertEqual(motion[f], 0.0)
        return lowered, occupied, motion

    def test_single_train(self):
        route = Route(LOOP)
        crossing = crossing_layout(route, [{"at_m": 60, "warning_s": 6}])[0]
        lowered, occupied, motion = self.check(route, 1, crossing)
        (start, end), = runs(occupied[:route.frames])
        self.assertEqual(runs(lowered[:route.frames]), [[start - 60, end + 30]])
        # Lowering starts at the window and takes 4 s; raising starts when the window ends.
        self.assertEqual(motion[start - 61], 0.0)
        self.assertEqual(motion[start - 21], 1.0)
        self.assertLess(motion[start - 22], 1.0)
        self.assertGreater(motion[end + 30 + 38], 0.0)
        self.assertEqual(motion[end + 30 + 39], 0.0)
        frames = key_frames(motion)
        rebuilt = [interpolate([[i, motion[i]] for i in frames], f) for f in range(len(motion))]
        self.assertTrue(all(abs(a - b) < 1e-9 for a, b in zip(rebuilt, motion)))
        self.assertLessEqual(len(frames), 6)

    def test_two_trains(self):
        route = Route(LOOP)
        crossing = crossing_layout(route, [{"at_m": 60, "warning_s": 6}])[0]
        lowered, occupied, _ = self.check(route, 2, crossing)
        self.assertEqual(len(runs(occupied[:route.frames])), 2)

    def test_shuttle_both_directions(self):
        route = Route(SHUTTLE)
        crossing = crossing_layout(route, [{"at_m": 30, "warning_s": 5}])[0]
        lowered, occupied, _ = self.check(route, 1, crossing)
        self.assertEqual(len(runs(occupied[:route.frames])), 2)

    def test_validation(self):
        route = Route(LOOP)
        for raw in ([{"at_m": 500}], [{"at_m": 5, "warning_s": 2}], [{"at_m": 5, "gate": 1}], {}, [{"warning_s": 9}]):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                crossing_layout(route, raw)


class FeatureBuildTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from pipeline import load_config
        OUT.mkdir(parents=True, exist_ok=True)
        result = subprocess.run([load_config()["blender"], "--background", "--factory-startup", "--python-exit-code", "1",
                                 "--python", str(ROOT / "tests/train_features_fixture.py"), "--", str(OUT)],
                                capture_output=True, text=True, timeout=600)
        (OUT / "blender.log").write_text(result.stdout + "\n" + result.stderr)
        if result.returncode:
            raise AssertionError((result.stdout + result.stderr)[-4000:])
        cls.r = json.loads((OUT / "results.json").read_text())

    def config(self, name):
        return json.loads((OUT / (name + ".json")).read_text())

    def predicted(self, name):
        config = self.config(name)
        route = Route(config)
        count = config.get("trains", 1)
        return config, route, timeline(route, count, FRONT, REAR)

    def test_builds(self):
        for name in ("features", "two", "shuttle", "plain_collision"):
            self.assertNotIn("error", self.r[name], name)
        self.assertIn("door_collision needs moving_collision", self.r["bad_door"]["error"])

    def test_parked_sequence_holds_frame_zero_with_closed_doors(self):
        for name in ("features", "two", "shuttle"):
            seqs = self.r[name + "_nif"]["sequences"]
            self.assertEqual(set(seqs), {"FAPObjectLoop", "FAPObjectParked"})
            loop, parked = seqs["FAPObjectLoop"], seqs["FAPObjectParked"]
            self.assertEqual(set(parked), set(loop))
            self.assertEqual(self.r[name]["parked_animation"], "FAPObjectParked")
            for node, keys in parked.items():
                for channel in ("t", "q", "x"):
                    if not keys[channel]:
                        continue
                    self.assertEqual(len(keys[channel]), 2, node)
                    self.assertEqual(keys[channel][0][1], keys[channel][1][1], node)
                    self.assertEqual(keys[channel][0][1], loop[node][channel][0][1], (node, channel))
            # Doors at rest (the source door positions); the loop never moves them further in at frame 0.
            self.assertEqual(parked["Door"]["t"][0][1], [87.5, 0.0, 0.0])
            self.assertEqual(parked["DoorR"]["t"][0][1], [-87.5, 70.0, 0.0])
        self.assertNotIn("FAPObjectParked", self.r["plain_collision_nif"]["sequences"])
        self.assertNotIn("parked_animation", self.r["plain_collision"])

    def test_platforms_with_static_collision(self):
        m = self.r["features"]
        self.assertEqual([(p["station"], p["side"]) for p in m["platforms"]], [(0, "left"), (1, "right"), (2, "left"), (2, "right")])
        self.assertEqual(m["platform_left_door_side"], "+X")
        first = m["platforms"][0]
        # Station 0 at (20, 0, 0) heading +Y; left doors on +X: centre 1.6 + 4/2 m out, top 1.1 m above the rail top (z 0).
        for a, b in zip(first["center_units"], [(20 + 3.6) * U, 0, 1.1 * U]):
            self.assertAlmostEqual(a, b, places=3)
        self.assertEqual((first["yaw_rad"], first["length_m"], first["top_units"]), (0.0, 12.0, 77.0))
        route = Route(self.config("features"))
        for p in m["platforms"][1:]:
            self.assertAlmostEqual(p["yaw_rad"], math.remainder(route.point(route.stations[p["station"]])[1], math.tau), places=2)
        left, right = m["platforms"][2:]
        self.assertAlmostEqual(math.dist(left["center_units"][:2], right["center_units"][:2]), 2 * 3.6 * U, places=1)
        st = self.r["features_stations"]
        self.assertEqual(st["root"], "BSFadeNode")
        self.assertEqual(st["bsx"] & 2, 2)
        c = st["collision"]
        self.assertEqual((c["flags"], c["body_id"], c["dynamic"], c["layers"], set(c["types"])), (0, 0, [False], [1], {"compressed_mesh"}))
        self.assertEqual(c["faces"], m["platform_collision"]["triangles"])
        self.assertTrue(m["platform_collision"]["static_ok"] and m["platform_collision"]["heights_ok"])
        self.assertAlmostEqual(max(v[2] for v in c["verts"]) * 69.99125, 77, delta=1)
        self.assertEqual(set(st["shapes"]), {"Platform_01_L", "Platform_02_R", "Platform_03_L", "Platform_03_R"})
        for verts in st["shapes"].values():
            self.assertAlmostEqual(max(v[2] for v in verts), 77, places=2)
        # Shuttle: no doors at station 2 keeps its marker; custom height in the two-train build.
        self.assertEqual(set(self.r["shuttle_stations"]["shapes"]), {"Platform_01_R", "Station_02"})
        self.assertEqual([p["top_units"] for p in self.r["two"]["platforms"]], [.9 * U] * 3)
        self.assertIsNone(self.r["plain_collision_stations"]["collision"])

    def test_signal_lamps_switch_at_predicted_frames(self):
        for name in ("features", "two", "shuttle"):
            config, route, rows = self.predicted(name)
            signals, clear = signal_layout(route, config["signals"], FRONT, REAR)
            states = signal_states(route, signals, rows, clear)
            manifest = self.r[name]["signals"]["signals"]
            loop = self.r[name + "_nif"]["sequences"]["FAPObjectLoop"]
            for sig, red, entry in zip(signals, states, manifest):
                self.assertEqual(entry["red_frames"], runs(red), (name, sig["name"]))
                for colour, lit in (("Red", red), ("Green", [not r for r in red])):
                    keys = loop[sig["name"] + "_" + colour]["t"]
                    # Two keys per switch (the lamp moves over one frame) plus both ends.
                    self.assertLessEqual(len(keys), 4 * len(runs(red)) + 2)
                    for f in range(route.frames + 1):
                        y = interpolate(keys, f / route.fps)[1]
                        self.assertAlmostEqual(y, -.18 * U if lit[f] else 0.0, places=3, msg=(name, sig["name"], colour, f))
            shapes = self.r[name + "_nif"]["shapes"]
            lamp = shapes[signals[0]["name"] + "_Red_Geometry"]
            self.assertTrue(lamp["colors"] and lamp["vertex_colors_flag"])

    def test_door_collision_bodies(self):
        m = self.r["features"]
        self.assertEqual(m["door_collision_nodes"], ["Door", "DoorR"])
        doors = [c for c in m["moving_collision"] if c.get("door")]
        self.assertEqual([(c["node"], c["parent"]) for c in doors], [("Door", "FAPObjectMotion"), ("DoorR", "FAPObjectMotion")])
        self.assertTrue(all(c["matches_vanilla_cart"] and c["decoded_faces"] == 12 for c in m["moving_collision"]))
        nodes = self.r["features_nif"]["nodes"]
        self.assertTrue(nodes["Door"]["collision"] and nodes["DoorR"]["collision"] and nodes["FAPObjectMotion"]["collision"])
        self.assertEqual(self.r["features_nif"]["bsx"], 11)
        plain = self.r["plain_collision_nif"]
        self.assertFalse(plain["nodes"]["Door"]["collision"])
        self.assertEqual(plain["bsx"], 3)
        self.assertNotIn("door_collision_nodes", self.r["plain_collision"])

    def test_crossing_booms_down_exactly_while_trains_are_near(self):
        for name in ("features", "two", "shuttle"):
            config, route, rows = self.predicted(name)
            crossing = crossing_layout(route, config["crossings"])[0]
            lowered, occupied = crossing_states(route, crossing, rows)
            motion = boom_motion(lowered, route.fps)
            entry = self.r[name]["crossings"][0]
            self.assertEqual(entry["lowered_frames"], runs(lowered))
            loop = self.r[name + "_nif"]["sequences"]["FAPObjectLoop"]
            for side, sign in (("R", 1), ("L", -1)):
                keys = loop["FAPCrossing01_Boom" + side]["x"]
                for f in range(route.frames + 1):
                    angle = interpolate(keys, f / route.fps)
                    down = abs(angle) < 1e-4
                    self.assertEqual(down, motion[f] >= 1 - 1e-9, (name, side, f))
                    if occupied[f]:
                        self.assertTrue(down, (name, side, f))
                    if motion[f] == 0:
                        self.assertAlmostEqual(angle, sign * math.radians(85), places=4)
            self.assertIsNone(entry["collision"])

    def test_projects_without_new_keys_match_the_previous_exporter(self):
        r = self.r
        if "plain_backup" not in r:
            self.skipTest("pre-feature backup exporter not present")
        self.assertNotIn("error", r["plain"])
        self.assertEqual(r["plain_structure"], r["plain_backup_structure"])

        def normalized(manifest, folder):
            m = json.loads(json.dumps(manifest).replace("\\\\" + folder + "\\\\", "\\\\X\\\\"))
            m.pop("track_sha256")
            return m
        self.assertEqual(normalized(r["plain"], "plain"), normalized(r["plain_backup"], "plain_backup"))


if __name__ == "__main__":
    unittest.main()
