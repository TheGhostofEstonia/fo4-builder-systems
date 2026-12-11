"""Exact importer timing, motion auto-detection, preflight check, clear errors, batch and cleanup."""
from pathlib import Path
import json
import math
import os
import shutil
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pipeline
from root_motion import read_root_motion

OUT = ROOT / "test-output/usability"
TURN = ROOT / "test-output/rootmotion/MovingTurningRoot.fbx"
WAVE = ROOT / "examples/HandWave.fbx"


def quiet(_):
    pass


class TimingTests(unittest.TestCase):
    def test_exact_timing_keeps_final_pose_and_duration(self):
        receipt = pipeline.convert(TURN, OUT / "turn-exact.hkx", overwrite=True, emit=quiet, motion="planar")
        self.assertEqual(receipt["timing"], "exact")
        self.assertEqual(receipt["timing_detail"]["mode"], "importer-compensated")
        motion = read_root_motion(OUT / "turn-exact.hkx")
        # Fixture: 90 degree turn and (120, 40) units of travel over 1.8 s.
        self.assertAlmostEqual(motion["yaw_degrees"], 90, delta=0.05)
        self.assertAlmostEqual(motion["distance"], math.hypot(120, 40), delta=0.05)
        self.assertAlmostEqual(receipt["animation"]["duration"], 1.8, places=4)

    def test_legacy_timing_reproduces_dropped_final_frame(self):
        pipeline.convert(TURN, OUT / "turn-legacy.hkx", overwrite=True, emit=quiet, motion="planar", timing="legacy")
        self.assertAlmostEqual(read_root_motion(OUT / "turn-legacy.hkx")["yaw_degrees"], 88, delta=0.05)

    def test_unknown_timing_rejected(self):
        with self.assertRaisesRegex(pipeline.PipelineError, "Timing"):
            pipeline.convert(TURN, OUT / "never.hkx", timing="guess", emit=quiet)

    def test_timing_check_catches_a_dropped_sample(self):
        inspected = {"actions": [{"duration_seconds": 1.8}], "fps": 25.0, "timing": {"hkx_samples": 45}}
        pipeline.check_timing({"duration": 1.8000000477, "num_frames": 45}, inspected, exact=True)
        # HCT spreads the remaining samples over the whole take: same duration, one sample short.
        with self.assertRaisesRegex(pipeline.PipelineError, "44 samples"):
            pipeline.check_timing({"duration": 1.8, "num_frames": 44}, inspected, exact=True)
        with self.assertRaisesRegex(pipeline.PipelineError, "prepared None"):
            pipeline.check_timing({"duration": 1.8, "num_frames": 45}, dict(inspected, timing=None), exact=True)
        # Legacy timing drops the final sample by design; only the duration is checked.
        pipeline.check_timing({"duration": 1.8, "num_frames": 44}, inspected, exact=False)

    def test_timing_check_rejects_a_frame_of_duration_error(self):
        inspected = {"actions": [{"duration_seconds": 1.8}], "fps": 25.0, "timing": {"hkx_samples": 45}}
        for exact in (True, False):
            with self.assertRaisesRegex(pipeline.PipelineError, "duration"):
                pipeline.check_timing({"duration": 1.8 - 1 / 25, "num_frames": 45}, inspected, exact)

    def test_frame_rate_policy(self):
        pipeline.check_frame_rate(30.0)
        for rate in (25.555, 29.97, None):
            with self.assertRaisesRegex(pipeline.PipelineError, "frame rate"):
                pipeline.check_frame_rate(rate)


class MotionSuggestionTests(unittest.TestCase):
    def inspection(self, horizontal=0.0, vertical=0.0, yaw=0.0, hips=0.0, promoted=True):
        return {"armatures": [{"name": "Root" if promoted else "Armature", "armature_object_is_root": promoted,
                               "bones": [{"name": "COM" if promoted else "mixamorig:Hips"}],
                               "motion_summary": {"rig_height": 1.2, "root": {"horizontal": horizontal, "vertical": vertical,
                                                                              "yaw_degrees": yaw},
                                                  "top_bones": {"COM": {"horizontal": hips, "vertical": 0}}}}]}

    def test_static_root_is_in_place(self):
        self.assertEqual(pipeline.suggest_motion(self.inspection(hips=0.02))[0], "in_place")

    def test_travel_or_turn_is_planar(self):
        self.assertEqual(pipeline.suggest_motion(self.inspection(horizontal=1.0))[0], "planar")
        self.assertEqual(pipeline.suggest_motion(self.inspection(yaw=90))[0], "planar")

    def test_height_change_is_full(self):
        self.assertEqual(pipeline.suggest_motion(self.inspection(horizontal=1.0, vertical=0.5))[0], "full")

    def test_hips_travel_only_counts_for_rootless_retargeting(self):
        self.assertEqual(pipeline.suggest_motion(self.inspection(hips=1.0, promoted=False), retarget=True)[0], "planar")
        self.assertEqual(pipeline.suggest_motion(self.inspection(hips=1.0, promoted=False), retarget=False)[0], "in_place")
        self.assertEqual(pipeline.suggest_motion(self.inspection(hips=1.0, promoted=True), retarget=True)[0], "in_place")

    def test_auto_detects_real_moving_root(self):
        receipt = pipeline.convert(TURN, OUT / "turn-auto.hkx", overwrite=True, emit=quiet, motion="auto")
        self.assertEqual(receipt["motion_mode"], "planar")
        self.assertIn("turns 90", receipt["motion_auto_reason"])


class CheckAndErrorTests(unittest.TestCase):
    def test_check_suggests_native_profile(self):
        result = pipeline.check(WAVE, emit=quiet)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["suggested"]["profile"], "human_third")
        self.assertFalse(result["suggested"]["retarget"])
        self.assertEqual(result["suggested"]["motion"], "in_place")
        self.assertEqual(result["fps"], 30)

    def test_check_suggests_planar_for_moving_root(self):
        self.assertEqual(pipeline.check(TURN, emit=quiet)["suggested"]["motion"], "planar")

    def test_in_place_error_names_the_fix(self):
        with self.assertRaisesRegex(pipeline.PipelineError, "in_place mode does not allow"):
            pipeline.convert(TURN, OUT / "turn-inplace.hkx", overwrite=True, emit=quiet)

    def test_retarget_error_reports_cause(self):
        with self.assertRaisesRegex(pipeline.PipelineError, "retarget-fbx: Missing essential mappings"):
            pipeline.convert(WAVE, OUT / "wave-dogmeat.hkx", "dogmeat", overwrite=True, emit=quiet, retarget=True)


class BatchAndCleanTests(unittest.TestCase):
    def test_batch_converts_then_skips_unchanged(self):
        source = OUT / "batch-in"
        shutil.rmtree(source, ignore_errors=True)
        shutil.rmtree(OUT / "batch-out", ignore_errors=True)
        source.mkdir(parents=True)
        shutil.copyfile(WAVE, source / "Wave.fbx")
        (source / "Broken.fbx").write_bytes(b"not an fbx")
        first = pipeline.batch(source, OUT / "batch-out", "human_third", True, quiet, motion="auto", retarget=True)
        self.assertEqual(first["counts"], {"converted": 1, "up-to-date": 0, "failed": 1})
        broken = next(r for r in first["results"] if r["status"] == "failed")
        self.assertIn("could not read", broken["error"])
        second = pipeline.batch(source, OUT / "batch-out", "human_third", True, quiet, motion="auto", retarget=True)
        self.assertEqual(second["counts"], {"converted": 0, "up-to-date": 1, "failed": 1})
        self.assertTrue((OUT / "batch-out/batch-summary.json").is_file())

    def test_clean_keeps_referenced_and_recent_jobs(self):
        with tempfile.TemporaryDirectory() as folder:
            jobs = Path(folder) / ".fo4-animation-jobs"
            old, kept, recent = (jobs / f"{name}-{'a' * 11}{i}" for i, name in enumerate(("Old", "Kept", "Recent")))
            for job in (old, kept, recent):
                job.mkdir(parents=True)
                (job / "input.hkt").write_bytes(b"x" * 10)
            (Path(folder) / "Kept.hkx.receipt.json").write_text(json.dumps({"work": str(kept)}))
            stale = time.time() - 30 * 86400
            for job in (old, kept):
                os.utime(job, (stale, stale))
            self.assertEqual([j.name for j in pipeline.job_folders([folder])], [old.name])
            self.assertEqual(pipeline.clean([folder], emit=quiet)["count"], 1)
            self.assertTrue(old.exists())
            pipeline.clean([folder], apply=True, emit=quiet)
            self.assertFalse(old.exists())
            self.assertTrue(kept.exists() and recent.exists())


class DoctorTests(unittest.TestCase):
    def test_doctor_reports_every_check(self):
        result = pipeline.doctor(emit=quiet)
        self.assertTrue(result["ok"], [c for c in result["checks"] if c["status"] == "error"])
        names = {c["check"] for c in result["checks"]}
        self.assertTrue({"blender", "hct", "pynifly reader", "hko template", "profile human_third"} <= names)


if __name__ == "__main__":
    unittest.main()
