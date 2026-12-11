from pathlib import Path
import json
import struct
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pipeline
from validate_hkx import validate


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.profile = pipeline.profile_data("human_third")
        self.names = self.profile["bones"]
        self.bones = [{"name": name, "parent": self.names[p] if p >= 0 else None}
                      for name, p in zip(self.names, self.profile["parents"])]

    def report(self):
        return {"errors": [], "armatures": [{"name": "Character", "bones": self.bones}]}

    def test_correct_hierarchy(self):
        pipeline.validate_fbx(self.report(), self.profile)

    def test_promoted_root_container(self):
        bones = [{"name": b["name"], "parent": None if b["parent"] == "Root" else b["parent"]}
                 for b in self.bones if b["name"] != "Root"]
        pipeline.validate_fbx({"errors": [], "armatures": [{"name": "Root", "bones": bones}]}, self.profile)

    def test_missing_bone_fails(self):
        self.bones.pop()
        with self.assertRaises(pipeline.PipelineError):
            pipeline.validate_fbx(self.report(), self.profile)

    def test_wrong_parent_fails(self):
        self.bones[2]["parent"] = "Root"
        with self.assertRaisesRegex(pipeline.PipelineError, "Wrong parent"):
            pipeline.validate_fbx(self.report(), self.profile)

    def test_case_mismatch_fails(self):
        self.bones[13]["name"] = "Head"
        with self.assertRaises(pipeline.PipelineError):
            pipeline.validate_fbx(self.report(), self.profile)

    def test_multiple_export_rigs_fail(self):
        report = self.report()
        report["armatures"] *= 2
        with self.assertRaises(pipeline.PipelineError):
            pipeline.validate_fbx(report, self.profile)

    def test_preflight_errors_fail(self):
        report = self.report()
        report["errors"] = ["Root motion"]
        with self.assertRaises(pipeline.PipelineError):
            pipeline.validate_fbx(report, self.profile)

    def test_header_platform_rejected(self):
        raw = bytearray((ROOT / "exports/CharacterAnimation.hkx").read_bytes())
        raw[16] = 4
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "wrong.hkx"
            path.write_bytes(raw)
            with self.assertRaises(pipeline.PipelineError):
                pipeline.validate_header(path)
            self.assertFalse(validate(path, self.names)["valid"])

    def test_truncated_hkx_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "truncated.hkx"
            path.write_bytes(b"\x00" * 20)
            self.assertFalse(validate(path, self.names)["valid"])

    def test_real_hkx_decompresses_and_matches_rig(self):
        result = validate(ROOT / "exports/CharacterAnimation.hkx", self.names)
        self.assertTrue(result["valid"], result["errors"])
        self.assertEqual(result["num_tracks"], 95)
        self.assertGreater(result["animated_track_count"], 0)
        self.assertEqual(result["nonfinite_count"], 0)

    def test_wrong_track_order_rejected(self):
        names = list(self.names)
        names[1], names[2] = names[2], names[1]
        self.assertFalse(validate(ROOT / "exports/CharacterAnimation.hkx", names)["valid"])

    def test_protect_existing_export(self):
        with self.assertRaisesRegex(pipeline.PipelineError, "Output exists"):
            pipeline.convert(ROOT / "examples/CharacterAnimation.fbx", ROOT / "exports/CharacterAnimation.hkx")


if __name__ == "__main__":
    unittest.main()
