"""Pure safety checks plus opt-in real, isolated Blender creature export."""
from pathlib import Path
import json
import os
import subprocess
import sys
import unittest
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import blender_creature_export as author


class CreaturePathTests(unittest.TestCase):
    def test_clip_paths_are_portable_and_donor_relative(self):
        self.assertEqual(author.clip_path("default/neutral/walkforward_b.hkx"), "default/neutral/walkforward_b")
        self.assertEqual(author.clip_path(r"default\neutral\idle_a.fbx"), "default/neutral/idle_a")
        for name in ("../walk", "/walk", r"C:\walk", "x:stream", "a//b", "a/../b", "con", "x/lpt1", "x y", "bad\nclip", ""):
            with self.subTest(name=name), self.assertRaises(ValueError):
                author.clip_path(name)

    def test_actions_cannot_silently_overwrite_each_other(self):
        self.assertEqual(author.action_specs([{"action": "Take", "clip": "default/idle.hkx"}]),
                         [{"action": "Take", "clip": "default/idle"}])
        with self.assertRaises(ValueError):
            author.action_specs([{"action": "A", "clip": "Idle"}, {"action": "B", "clip": "idle"}])
        with self.assertRaises(ValueError):
            author.action_specs([f"clip{i}" for i in range(257)])

    def test_no_armature_is_a_reported_validation_error(self):
        report = author.validate_selection(None, [])
        self.assertFalse(report["valid"])
        self.assertTrue(report["errors"])
        self.assertFalse(report["physical_skeleton_generated"])


@unittest.skipUnless(os.environ.get("FAP_BLENDER_CREATURE_OUT"), "Set private fixture output to run actual Blender exports")
class CreatureBlenderTests(unittest.TestCase):
    def test_real_donor_model_skeleton_actions_and_saved_copy(self):
        proof_root = Path(os.environ["FAP_BLENDER_CREATURE_OUT"]).resolve()
        output = proof_root / ("blender-" + uuid.uuid4().hex[:8])
        output.mkdir(parents=True, exist_ok=True)
        config = json.loads((ROOT / "config.json").read_text(encoding="utf-8-sig"))
        command = [config["blender"], "--background", "--factory-startup", "--python-exit-code", "1",
                   "--python", str(ROOT / "tests/creature_blender_fixture.py"), "--", str(output)]
        completed = subprocess.run(command, capture_output=True, text=True, timeout=240)
        (output / "blender-fixture.log").write_text(completed.stdout + "\n" + completed.stderr, encoding="utf-8")
        self.assertEqual(completed.returncode, 0, (completed.stdout + completed.stderr)[-6000:])
        proof = json.loads((output / "blender-creature-proof.json").read_text())
        (proof_root / "blender-latest-proof.json").write_text(json.dumps({"proof": str(output / "blender-creature-proof.json"),
            "log": str(output / "blender-fixture.log"), "pass": proof["pass"]}, indent=2), encoding="utf-8")
        self.assertTrue(proof["pass"])
        self.assertEqual(proof["template"]["bones"], 39)
        self.assertEqual(len(proof["fbx_readback"]), 2)
        self.assertTrue(proof["dirty_scene_preserved"])
        self.assertTrue(proof["descriptor_preserved"])
        self.assertTrue(proof["profile_published_reference_verified"])
        self.assertTrue(all(not Path(item["original"]).exists() for item in proof["staging_independence"]))
        self.assertLess(proof["skeleton_pose_max_error"], .001)
        self.assertLess(proof["skin_bind_max_error"], .002)
        self.assertLess(proof["normalized_weight_max_error"], .001)


if __name__ == "__main__":
    unittest.main()
