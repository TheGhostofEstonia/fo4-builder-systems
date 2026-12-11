"""Shuttle/loop routes, trapezoidal speed, grade pitch, banking, consists, bogies, key reduction and moving collision."""
from pathlib import Path
import json
import math
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from object_route import Route
from pipeline import game_directory, nifly_directory

OUT = ROOT / "test-output/vehicles"
SHUTTLE = {"route_type": "shuttle", "path_m": [[0, 0, 0], [100, 0, 0], [100, 100, 5]], "stations_m": [10, 100, 190],
           "max_accel_m_s2": 1.0, "speed_m_s": 12, "follow_grade": True, "bank_max_deg": 6, "heading_window_m": 2,
           "station_doors": ["left", "both", "right"]}


class RouteTests(unittest.TestCase):
    def test_legacy_circle_is_unchanged(self):
        route = Route({})
        # Matches the 6764-sample lap of the installed FAPTrainDemo validation.
        self.assertEqual((route.frames, len(route.stations), route.dwell_frames), (6764, 13, 180))
        self.assertEqual(route.sample(0)["door"], 0)

    def test_shuttle_visits_out_and_back_and_closes_its_cycle(self):
        route = Route(SHUTTLE)
        self.assertEqual(route.stops, [0, 1, 2, 1])
        self.assertEqual(route.legs, [90, 90, -90, -90])
        first, last = route.sample(0), route.sample(route.frames)
        self.assertEqual(first["distance"], last["distance"])
        self.assertAlmostEqual(first["wheel"], last["wheel"], places=9)

    def test_trapezoid_respects_acceleration_and_speed(self):
        for length in (3, 20, 90, 400):
            route = Route({"route_type": "shuttle", "path_m": [[0, 0, 0], [length, 0, 0]], "max_accel_m_s2": .8, "speed_m_s": 15})
            v = [route.sample(i)["velocity"] for i in range(route.frames + 1)]
            self.assertLessEqual(max(abs(x) for x in v), 15 + 1e-6)
            self.assertLessEqual(max(abs(b - a) * route.fps for a, b in zip(v, v[1:])), .8 + 1e-6, length)

    def test_station_door_sides(self):
        route = Route(SHUTTLE)
        opened = []
        for leg, start in enumerate(route.starts):
            frames = range(start, start + route.dwell_list[leg])
            opened.append((max(abs(route.sample(f)["door"]) for f in frames) > 0, max(abs(route.sample(f)["door_right"]) for f in frames) > 0))
        self.assertEqual(opened, [(True, False), (True, True), (False, True), (True, True)])

    def test_grade_pitch_and_bank(self):
        route = Route(SHUTTLE)
        self.assertAlmostEqual(route.pose(150)["pitch"], math.atan(.05), places=6)
        circle = Route({"radius_m": 100, "bank_max_deg": 10, "speed_m_s": 12})
        self.assertAlmostEqual(circle.pose(10)["bank"], math.atan(144 / (9.81 * 100)), places=6)
        clamped = Route({"radius_m": 40, "bank_max_deg": 3, "speed_m_s": 12})
        self.assertAlmostEqual(clamped.pose(10)["bank"], math.radians(3), places=9)

    def test_car_on_bogie_chord(self):
        circle = Route({"radius_m": 20})
        pose = circle.vehicle_pose(0, 0, 5)
        self.assertAlmostEqual(math.hypot(*pose["point"][:2]), 20 * math.cos(5 / 20), places=6)

    def test_report_flags_comfort_and_overhang(self):
        # Stations at 10 m and 10.1 m from the path ends.
        warnings = Route(SHUTTLE).report(30, 12)["warnings"]
        self.assertTrue(any("start of the path" in w for w in warnings))
        self.assertTrue(any("end there" in w for w in warnings))
        self.assertFalse(any("overhang" in w for w in Route(SHUTTLE).report(6, 6)["warnings"]))
        self.assertTrue(any("acceleration" in w.lower() for w in Route({"speed_m_s": 30, "radius_m": 50}).report()["warnings"]))

    def test_invalid_vehicle_settings_rejected(self):
        for config in ({"route_type": "shuttle", "path_m": [[0, 0, 0]]}, {"bank_max_deg": 45}, {"max_accel_m_s2": -1},
                       {**SHUTTLE, "station_doors": ["left"]}, {**SHUTTLE, "station_doors": ["up", "left", "left"]},
                       {"route_type": "shuttle"}, {"stations_m": [5, 5]}):
            with self.subTest(config=config), self.assertRaises(ValueError):
                Route(config)


class ConsistBuildTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from object_project import build
        OUT.mkdir(parents=True, exist_ok=True)
        wheels = ["wheel" + str(i) for i in range(1, 9)]
        cls.config = {"source": str(game_directory() / "Tools/FAPTrainDemo/UserTrain-original.blend"), "output": str(OUT / "consist"),
                      "radius_m": 30, "station_spacing_m": 60, "speed_m_s": 8, "max_accel_m_s2": 1, "bank_max_deg": 4,
                      "units_per_meter": 70, "source_units_per_meter": 1, "reduce_keys": True, "moving_collision": True,
                      "cars": [{"body": ["trainbody"], "doors": ["door"],
                                "bogies": [{"wheels": wheels[:4], "offset_m": 4}, {"wheels": wheels[4:], "offset_m": -4}]},
                               {"body": ["trainbody"], "wheels": wheels}]}
        path = OUT / "consist.json"
        path.write_text(json.dumps(cls.config, indent=2))
        cls.manifest = build(path, emit=lambda _: None)

    def test_nodes_and_collision(self):
        m = self.manifest
        self.assertEqual(m["motion_nodes"], ["FAPCar1Motion", "FAPCar1Bogie1", "FAPCar1Bogie2", "FAPCar2Motion"])
        self.assertEqual([c["node"] for c in m["moving_collision"]], ["FAPCar1Motion", "FAPCar2Motion"])
        self.assertTrue(all(c["matches_vanilla_cart"] for c in m["moving_collision"]))
        self.assertAlmostEqual(m["cars"][0]["pivot_m"], 4)
        self.assertGreater(m["key_reduction"]["removed"], 0)

    def test_every_moving_part_keeps_its_controller(self):
        sys.path.insert(0, str(nifly_directory() / "io_scene_nifly"))
        from pyn.pynifly import NifFile
        with NifFile(self.manifest["model"]) as nif:
            flags = nif.rootNode.get_extra_data("BSXFlags").flags
            blocks = {b.node_name: b for b in nif.rootNode.controller.sequences["FAPObjectLoop"].controlled_blocks}
            # Animated + Havok + Complex: two collision objects.
            self.assertEqual(flags, 11)
            self.assertEqual(len(blocks), 4 + 1 + 16)
            car, bogie = (blocks[n].interpolator.data for n in ("FAPCar1Motion", "FAPCar1Bogie1"))
            self.assertTrue(car.translations and car.qrotations and bogie.qrotations)
            # On the circle the bogie heads along its own tangent, ahead of the car body.
            route = Route(self.config)
            front = route.vehicle_pose(0, -4)
            body = route.vehicle_pose(0, 0, 4)
            self.assertGreater(abs(math.remainder(front["yaw"] - body["yaw"], math.tau)), math.radians(5))


def blender_fixture(mode, out):
    """Run tests/mesh_export_fixture.py headless; returns its results.json."""
    import subprocess
    from pipeline import load_config
    out.mkdir(parents=True, exist_ok=True)
    result = subprocess.run([load_config()["blender"], "--background", "--factory-startup", "--python-exit-code", "1",
                             "--python", str(ROOT / "tests/mesh_export_fixture.py"), "--", mode, str(out)],
                            capture_output=True, text=True, timeout=300)
    (out / "blender.log").write_text(result.stdout + "\n" + result.stderr)
    if result.returncode:
        raise AssertionError((result.stdout + result.stderr)[-4000:])
    return json.loads((out / "results.json").read_text())


def outward(verts, tris):
    """True when every triangle's normal points away from the shape's vertex centroid."""
    centre = [sum(v[i] for v in verts) / len(verts) for i in range(3)]
    for a, b, c in tris:
        p, q, r = verts[a], verts[b], verts[c]
        e1 = [q[i] - p[i] for i in range(3)]
        e2 = [r[i] - p[i] for i in range(3)]
        n = (e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2], e1[0] * e2[1] - e1[1] * e2[0])
        mid = [(p[i] + q[i] + r[i]) / 3 - centre[i] for i in range(3)]
        if sum(n[i] * mid[i] for i in range(3)) <= 0:
            return False
    return True


class SourceMeshExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = blender_fixture("object", OUT / "source-mesh")
        cls.manifest = cls.results["manifest"]
        sys.path.insert(0, str(nifly_directory() / "io_scene_nifly"))
        from pyn.pynifly import NifFile
        with NifFile(cls.manifest["model"]) as nif:
            cls.shapes = {s.name: dict(verts=list(s.verts), uvs=list(s.uvs), tris=list(s.tris), shader=s.shader.name) for s in nif.shapes}

    @staticmethod
    def corners(shape, mirror=1):
        return {(round(v[0] * mirror), round(v[1]), round(v[2]), round(uv[0], 4), round(uv[1], 4)) for v, uv in zip(shape["verts"], shape["uvs"])}

    def test_source_uvs_and_material_survive(self):
        body = self.shapes["Body_Geometry"]
        self.assertEqual(body["shader"], "Materials\\FAPTest\\Paint.bgsm")
        # PyNifly stores V flipped; each exported corner keeps its source UV.
        source = {(round(x), round(y), round(z), round(u, 4), round(1 - v, 4)) for x, y, z, u, v in self.results["body_corners"]}
        self.assertEqual(self.corners(body), source)
        parts = self.manifest["part_sources"]
        self.assertEqual(parts["Body"], {"uv_source": "uv_layer:UVMap", "materials": ["FAPTestPaint"], "missing_materials": [], "mirrored": False})
        self.assertEqual(self.manifest["parts_without_uvs"], ["Wheel"])
        self.assertEqual(parts["Wheel"]["uv_source"], "planar_fallback")

    def test_mirrored_part_faces_outward_with_attached_uvs(self):
        door = self.shapes["Door_Geometry"]
        self.assertTrue(self.manifest["part_sources"]["Door"]["mirrored"])
        body = self.shapes["Body_Geometry"]
        self.assertTrue(outward(door["verts"], door["tris"]) and outward(body["verts"], body["tris"]))
        # The X-mirrored cube carries the same UV at each mirrored corner.
        self.assertEqual(self.corners(door, -1), self.corners(body))

    def test_failed_rebuild_leaves_previous_outputs(self):
        self.assertEqual(self.results["failure"], "Forced collision verification failure")
        self.assertTrue(self.results["unchanged"])
        self.assertEqual(self.results["staging_left"], [])


if __name__ == "__main__":
    unittest.main()
