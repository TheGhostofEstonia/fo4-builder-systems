"""Several trains on one loop and the generated Track.nif (runs tests/train_export_fixture.py in headless Blender)."""
from pathlib import Path
import hashlib
import json
import math
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from object_route import Route
from pipeline import load_config

OUT = ROOT / "test-output/trains"
U = 70


def normalized(manifest, folder):
    return json.loads(json.dumps(manifest).replace("\\\\" + folder + "\\\\", "\\\\X\\\\").replace("\\\\" + folder + ".json", "\\\\X.json"))


class TrainExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        OUT.mkdir(parents=True, exist_ok=True)
        result = subprocess.run([load_config()["blender"], "--background", "--factory-startup", "--python-exit-code", "1",
                                 "--python", str(ROOT / "tests/train_export_fixture.py"), "--", str(OUT)],
                                capture_output=True, text=True, timeout=600)
        (OUT / "blender.log").write_text(result.stdout + "\n" + result.stderr)
        if result.returncode:
            raise AssertionError((result.stdout + result.stderr)[-4000:])
        cls.r = json.loads((OUT / "results.json").read_text())
        cls.keys = cls.r["keys"]

    def config(self, name):
        return json.loads((OUT / (name + ".json")).read_text())

    def test_projects_without_new_keys_are_unchanged(self):
        r = self.r
        for name in ("legacy", "one", "two", "track"):
            self.assertNotIn("error", r[name], name)
        self.assertEqual(self.keys["one"], self.keys["legacy"])
        self.assertTrue(r["nif_equal"]["plain_one"] and r["nif_equal"]["collision_one"])
        extra = {"trains", "train_offset_frames", "train_offset_s", "min_headway_m", "min_headway_observed_m", "train_node_prefixes"}
        self.assertEqual(set(r["one"]) - set(r["legacy"]), extra)
        self.assertEqual({k: v for k, v in normalized(r["one"], "one").items() if k not in extra}, normalized(r["legacy"], "legacy"))
        if "backup" not in r:
            self.skipTest("pre-trains backup exporter not present")
        # The exporter before this feature, on the same project and the same Route code.
        self.assertEqual(normalized(r["legacy"], "legacy"), normalized(r["backup"], "backup"))
        self.assertEqual(self.keys["legacy"], self.keys["backup"])
        self.assertTrue(r["nif_equal"]["plain_backup"])

    def test_two_trains_run_half_a_cycle_apart(self):
        m = self.r["two"]
        self.assertEqual(m["motion_nodes"], ["FAPObjectMotion", "T2_FAPObjectMotion"])
        self.assertEqual([c["node"] for c in m["moving_collision"]], ["FAPObjectMotion", "T2_FAPObjectMotion"])
        self.assertTrue(all(c["matches_vanilla_cart"] for c in m["moving_collision"]))
        route = Route(self.config("two"))
        self.assertEqual((m["trains"], m["train_offset_frames"]), (2, route.frames / 2))
        self.assertGreaterEqual(m["min_headway_observed_m"], 10)
        k = self.keys["two"]
        self.assertTrue({"T2_Door", "T2_Wheel"} <= set(k))
        first, second = k["FAPObjectMotion"]["translations"], k["T2_FAPObjectMotion"]["translations"]
        self.assertEqual(first, self.keys["legacy"]["FAPObjectMotion"]["translations"])
        self.assertEqual(len(second), route.frames + 1)
        half = route.frames / 2
        for i in range(0, route.frames + 1, 7):
            point = route.sample((i + half) % route.frames)["point"]
            self.assertAlmostEqual(second[i][0], point[0] * U, delta=.01)
            self.assertAlmostEqual(second[i][1], point[1] * U, delta=.01)
            if i + half <= route.frames and half == int(half):
                for a, b in zip(second[i], first[i + int(half)]):
                    self.assertAlmostEqual(a, b, delta=1e-6)

    def test_headway_violation_and_shuttle_rejected(self):
        self.assertRegex(self.r["headway"].get("error", ""), r"comes within .* m of train .* at frame \d+ .*min_headway_m is 1000")
        self.assertIn("needs a loop route", self.r["shuttle"].get("error", ""))

    def test_track_rails_and_sleepers(self):
        m = self.r["track"]
        path = Path(m["track_model"])
        self.assertTrue(path.is_file())
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), m["track_sha256"])
        route = Route(self.config("track"))
        segments, sleepers = max(8, math.ceil(route.length / 1.0)), round(route.length / .6)
        self.assertEqual((m["track"]["segments"], m["track"]["sleepers"]), (segments, sleepers))
        nif = self.r["track_nif"]
        self.assertEqual(nif["root"], "BSFadeNode")
        self.assertEqual({n: s["tris"] for n, s in nif["shapes"].items()}, {"Rail_L": 8 * segments, "Rail_R": 8 * segments, "Sleepers": 12 * sleepers})

    def test_shuttle_track_covers_the_path_with_capped_rails(self):
        t = self.r["shuttle_track"]["track"]
        self.assertFalse(t["closed"])
        self.assertEqual((t["segments"], t["sleepers"]), (50, round(50 / .7)))
        self.assertEqual(t["shapes"], {"Rail_L": 8 * 50 + 4, "Rail_R": 8 * 50 + 4, "Sleepers": 12 * t["sleepers"]})

    def test_rail_tops_carry_the_wheels(self):
        config = self.config("track")
        route = Route(config)
        segments = self.r["track"]["track"]["segments"]
        # Wheel bottom at frame 0 (lead point at station 0, distance 0) from the exported motion node.
        wheel_bottom = self.keys["track"]["FAPObjectMotion"]["translations"][0][2] + self.r["source_low_m"] * U
        self.assertAlmostEqual(wheel_bottom, (route.point(0)[0][2] + config["ground_offset_m"]) * U, delta=.01)
        verts = self.r["track_nif"]["shapes"]["Rail_R"]["verts"]
        for ring in (0, segments // 8):
            d = route.length * ring / segments
            (x, y, z), yaw = route.point(d)
            near = [v for v in verts if math.hypot(v[0] - x * U, v[1] - y * U) < (1.435 / 2 + .1) * U]
            nearest = min(near, key=lambda v: abs(math.hypot(v[0] - x * U, v[1] - y * U) - 1.435 / 2 * U) + abs(v[2] - z * U))
            ring_verts = [v for v in near if math.dist(v[:2], nearest[:2]) < .2 * U]
            self.assertAlmostEqual(max(v[2] for v in ring_verts), (z + config["ground_offset_m"]) * U, delta=.5, msg=d)
        self.assertAlmostEqual(self.r["track"]["track"]["rail_top_offset_units"], config["ground_offset_m"] * U, places=4)


if __name__ == "__main__":
    unittest.main()
