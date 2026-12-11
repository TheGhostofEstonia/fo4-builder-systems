"""Settings-aware batch/watch skipping, resilience to bad receipts, and lock-tolerant output publishing.
convert() is mocked, so no Blender or Havok tool runs."""
from contextlib import nullcontext
from pathlib import Path
import json
import shutil
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pipeline


def quiet(_):
    pass


def fake_convert(source, target, profile="human_third", overwrite=False, emit=print, motion="in_place", retarget=False,
                 mapping=None, translation_scale="auto", timing="exact", annotations=None, footsteps=False, loop=False,
                 corrections=None):
    """Stands in for convert(): writes an HKX and a receipt recorded the way convert() records one."""
    target = Path(target)
    if target.exists() and not overwrite:
        raise pipeline.PipelineError(f"Output exists: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"hkx " + str(time.time_ns()).encode())
    receipt = {"status": "validated", "source_sha256": pipeline.digest(source), "output_sha256": pipeline.digest(target),
               "profile": str(profile), "motion_mode": "in_place" if motion == "auto" else motion,
               "retargeting": bool(retarget), "timing": timing,
               "annotation_inputs": pipeline.annotation_signature(source, annotations, footsteps, loop),
               "correction_inputs": pipeline.correction_signature(corrections),
               "conversion_inputs": pipeline.conversion_signature(profile, motion, retarget, mapping, translation_scale, timing),
               "animation": {"duration": 1}}
    pipeline.save_json(target.with_suffix(".hkx.receipt.json"), receipt)
    return receipt


class Folder(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="fap-incremental-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.source = self.root / "in"
        self.source.mkdir()
        self.out = self.root / "out"
        (self.source / "Walk.fbx").write_bytes(b"fbx walk")

    def batch(self, profile="human_third", **options):
        return pipeline.batch(self.source, self.out, profile, True, quiet, **options)["counts"]["converted"]


@patch.object(pipeline, "convert", side_effect=fake_convert)
class BatchSettingsTests(Folder):
    def test_unchanged_settings_skip_and_changed_settings_reconvert(self, converter):
        mapping = self.root / "map.json"
        mapping.write_text(json.dumps({"bones": {"Root": "Root"}}))
        self.assertEqual(self.batch(retarget=True, mapping=mapping), 1)
        self.assertEqual(self.batch(retarget=True, mapping=mapping), 0)
        self.assertEqual(self.batch(retarget=True, mapping=mapping, motion="planar"), 1)
        self.assertEqual(self.batch(retarget=True, mapping=mapping, motion="planar"), 0)
        mapping.write_text(json.dumps({"bones": {"Root": "Hips"}}))  # Same path, new contents.
        self.assertEqual(self.batch(retarget=True, mapping=mapping, motion="planar"), 1)
        self.assertEqual(self.batch(retarget=True, mapping=mapping, motion="planar", translation_scale="1.5"), 1)
        self.assertEqual(self.batch(retarget=True, mapping=mapping, motion="planar", translation_scale="1.5", timing="legacy"), 1)
        self.assertEqual(converter.call_count, 5)

    def test_profile_name_and_contents_are_part_of_the_signature(self, converter):
        profile = self.root / "custom.json"
        shutil.copyfile(pipeline.profile_path("human_third"), profile)
        self.assertEqual(self.batch(), 1)
        self.assertEqual(self.batch(profile=str(profile)), 1)
        self.assertEqual(self.batch(profile=str(profile)), 0)
        data = json.loads(profile.read_text(encoding="utf-8"))
        data["note"] = "edited"
        profile.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(self.batch(profile=str(profile)), 1)

    def test_loop_matters_only_with_footsteps(self, converter):
        self.assertEqual(self.batch(), 1)
        self.assertEqual(self.batch(loop=True), 0)
        self.assertEqual(self.batch(footsteps=True), 1)
        self.assertEqual(self.batch(footsteps=True, loop=True), 1)
        self.assertEqual(self.batch(footsteps=True, loop=True), 0)

    def test_legacy_receipt_compares_only_recorded_fields(self, converter):
        self.batch()
        receipt_path = self.out / "Walk.hkx.receipt.json"
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        del receipt["conversion_inputs"]
        receipt["annotation_inputs"] = {"authored": None, "footsteps": False}
        receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
        self.assertEqual(self.batch(), 0)
        self.assertEqual(self.batch(motion="auto"), 0)  # The resolved motion cannot be compared.
        self.assertEqual(self.batch(motion="planar"), 1)

    def test_legacy_footstep_receipt_without_loop_still_skips(self, converter):
        self.batch(footsteps=True, loop=True)
        receipt_path = self.out / "Walk.hkx.receipt.json"
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        del receipt["annotation_inputs"]["loop"]
        receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
        self.assertEqual(self.batch(footsteps=True, loop=True), 0)

    def test_garbage_receipt_does_not_abort_batch(self, converter):
        (self.source / "Run.fbx").write_bytes(b"fbx run")
        self.batch()
        (self.out / "Run.hkx.receipt.json").write_text('{"status": "valid', encoding="utf-8")
        (self.out / "batch-summary.json").unlink()
        summary = pipeline.batch(self.source, self.out, "human_third", True, quiet)
        self.assertEqual(summary["counts"], {"converted": 1, "up-to-date": 1, "failed": 0})
        self.assertTrue((self.out / "batch-summary.json").is_file())

    def test_invalid_corrections_fail_once_before_any_clip(self, converter):
        corrections = self.root / "corrections.json"
        corrections.write_text("{not json", encoding="utf-8")
        with self.assertRaisesRegex(pipeline.PipelineError, "Invalid corrections file"):
            self.batch(corrections=corrections)
        converter.assert_not_called()


@patch.object(pipeline, "convert", side_effect=fake_convert)
class WatchTests(Folder):
    def test_skips_current_outputs_at_startup_and_reconverts_after_sidecar_edit(self, converter):
        self.batch()
        converter.reset_mock()
        messages, stop = [], threading.Event()
        thread = threading.Thread(target=pipeline.watch, args=(self.source, self.out, "human_third"),
                                  kwargs=dict(overwrite=True, stop=stop, emit=messages.append, interval=0.02))
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not any("Up to date" in x for x in messages) and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(any("Walk.fbx: Up to date; skipped." in x for x in messages), messages)
            converter.assert_not_called()
            (self.source / "Walk.annotations.json").write_text(json.dumps([{"time": 0.1, "text": "HitFrame"}]))
            while not converter.call_count and time.monotonic() < deadline:
                time.sleep(0.02)
        finally:
            stop.set()
            thread.join(5)
        self.assertEqual(converter.call_count, 1, messages)
        self.assertTrue(pipeline.up_to_date(self.source / "Walk.fbx", self.out / "Walk.hkx"))


class PublishTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="fap-publish-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.result = self.root / "result.hkx"
        self.result.write_bytes(b"new clip")
        self.target = self.root / "Clip.hkx"

    def leftovers(self):
        return sorted(p.name for p in self.root.glob("*.tmp"))

    def test_locked_target_gives_clear_message_and_no_temporary(self):
        self.target.write_bytes(b"old clip")
        with patch.object(pipeline.os, "replace", side_effect=PermissionError(13, "in use")) as replace, \
                patch.object(pipeline.time, "sleep") as sleep:
            with self.assertRaisesRegex(pipeline.PipelineError, "Close it in the Creation Kit, NifSkope or the game"):
                pipeline.publish_file(self.result, self.target, replace=True)
        self.assertGreater(replace.call_count, 1)
        self.assertLess(sum(c.args[0] for c in sleep.call_args_list), 2)
        self.assertEqual(self.target.read_bytes(), b"old clip")
        self.assertEqual(self.leftovers(), [])

    def test_transient_lock_is_retried(self):
        self.target.write_bytes(b"old clip")
        real = pipeline.os.replace
        calls = []
        def flaky(*args):
            calls.append(args)
            if len(calls) == 1:
                raise PermissionError(13, "in use")
            return real(*args)
        with patch.object(pipeline.os, "replace", side_effect=flaky), patch.object(pipeline.time, "sleep"):
            pipeline.publish_file(self.result, self.target, replace=True)
        self.assertEqual(self.target.read_bytes(), b"new clip")
        self.assertEqual(self.leftovers(), [])

    def test_no_hard_links_falls_back_to_exclusive_create(self):
        with patch.object(pipeline.os, "link", side_effect=OSError(1, "Incorrect function")):
            pipeline.publish_file(self.result, self.target)
        self.assertEqual(self.target.read_bytes(), b"new clip")
        self.assertEqual(self.leftovers(), [])

    def test_existing_target_is_never_overwritten_without_replace(self):
        self.target.write_bytes(b"someone else's clip")
        for link in (None, OSError(1, "Incorrect function")):
            with patch.object(pipeline.os, "link", side_effect=link) if link else nullcontext():
                with self.assertRaisesRegex(pipeline.PipelineError, "Output appeared while converting"):
                    pipeline.publish_file(self.result, self.target)
            self.assertEqual(self.target.read_bytes(), b"someone else's clip")
            self.assertEqual(self.leftovers(), [])

    def test_save_json_uses_unique_temporaries_and_cleans_up(self):
        path = self.root / "batch-summary.json"
        with patch.object(pipeline.os, "replace", side_effect=PermissionError(13, "in use")), \
                patch.object(pipeline.time, "sleep"):
            with self.assertRaises(pipeline.PipelineError):
                pipeline.save_json(path, {"a": 1})
        self.assertEqual(self.leftovers(), [])
        pipeline.save_json(path, {"a": 2})
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"a": 2})
        self.assertEqual(self.leftovers(), [])


if __name__ == "__main__":
    unittest.main()
