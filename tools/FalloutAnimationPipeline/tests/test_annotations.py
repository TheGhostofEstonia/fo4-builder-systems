"""Lossless annotation writing, readback against PyNifly, footstep detection against vanilla events."""
from pathlib import Path
import json
import shutil
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pipeline
import hkx_annotations as notes
import footsteps
from ba2_assets import index, extract
from root_motion import read_root_motion
from validate_hkx import load_reader

OUT = ROOT / "test-output/annotations"
ARCHIVE = pipeline.game_directory() / "Data" / "Fallout4 - Animations.ba2"
VANILLA = {
    "walk": "meshes/actors/character/animations/mt/neutral/walkforward.hkx",
    "attack": "meshes/actors/character/animations/h2h/attackbackwarda.hkx",
    "dogwalk": "meshes/actors/dogmeat/animations/default/neutral/walkforward_b.hkx",
    "dogsneak": "meshes/actors/dogmeat/animations/default/sneak/walkforward_b.hkx",
}
# Pipeline-made HCT clips: one in place, one with extracted root motion.
HCT_IN_PLACE = ROOT / "exports/HandWave.hkx"
HCT_ROOT_MOTION = ROOT / "examples/PathWalk/PathWalk.hkx"
EVENTS = [dict(time=0.0, text="SoundPlay.NPCHumanFootstepWalk"), dict(time=0.4, text="FootLeft"),
          dict(time=0.5, text="HitFrame")]


def vanilla(key):
    target = OUT / "vanilla" / (key + ".hkx")
    if not target.is_file():
        record = index(ARCHIVE)[VANILLA[key]]
        extract(ARCHIVE, record["name"], target)
    return target


def decoded(path):
    animation = load_reader().load_fo4_animation(str(path))
    return [(t.translations, t.rotations, t.scales) for t in animation.tracks]


@unittest.skipUnless(ARCHIVE.is_file(), "needs the installed Fallout4 - Animations.ba2")
class ReaderTests(unittest.TestCase):
    def test_reader_matches_pynifly_on_vanilla_clips(self):
        reader = load_reader()
        for key in VANILLA:
            path = vanilla(key)
            ours = sorted((e["time"], e["text"]) for e in notes.read_annotations(path))
            theirs = sorted((round(a.time, 6), a.text) for a in reader.load_fo4_animation(str(path)).annotations)
            self.assertEqual(ours, theirs, key)

    def test_vanilla_events_live_on_track_zero(self):
        events = notes.read_annotations(vanilla("attack"))
        self.assertTrue(events)
        self.assertEqual({e["track"] for e in events}, {0})
        self.assertIn("HitFrame", {e["text"] for e in events})


class WriterTests(unittest.TestCase):
    def setUp(self):
        OUT.mkdir(parents=True, exist_ok=True)

    def check_lossless(self, source):
        target = OUT / ("annotated-" + source.name)
        written = notes.write_annotations(source, EVENTS, target)
        self.assertEqual([(round(e["time"], 5), e["text"]) for e in written],
                         [(round(e["time"], 5), e["text"]) for e in EVENTS])
        self.assertEqual(decoded(source), decoded(target), "pose samples changed")
        self.assertEqual(read_root_motion(source), read_root_motion(target), "extracted motion changed")
        return target

    def test_in_place_clip_keeps_pose_bytes(self):
        self.check_lossless(HCT_IN_PLACE)

    def test_root_motion_clip_keeps_extracted_motion(self):
        target = self.check_lossless(HCT_ROOT_MOTION)
        self.assertTrue(read_root_motion(target)["present"])

    def test_replace_and_clear(self):
        target = self.check_lossless(HCT_IN_PLACE)
        notes.write_annotations(target, [dict(time=1.0, text="attackStop")])
        self.assertEqual([e["text"] for e in notes.read_annotations(target)], ["attackStop"])
        notes.write_annotations(target, [])
        self.assertEqual(notes.read_annotations(target), [])
        self.assertEqual(decoded(HCT_IN_PLACE), decoded(target))

    def test_rejects_bad_events_and_keeps_file(self):
        target = OUT / "rejected.hkx"
        shutil.copyfile(HCT_IN_PLACE, target)
        before = target.read_bytes()
        too_late = notes.duration(target) + 1
        for events in ([dict(time=too_late, text="HitFrame")], [dict(time=0.1, text="")], [dict(time=0.1, text="x" * 300)]):
            with self.assertRaises(notes.AnnotationError):
                notes.write_annotations(target, events)
        self.assertEqual(target.read_bytes(), before)

    def test_retime_and_merge(self):
        scaled = notes.retime([dict(time=0.5, text="HitFrame"), dict(time=1.0, text="attackStop")], 1.0, 1.5)
        self.assertEqual(scaled, [dict(time=0.75, text="HitFrame"), dict(time=1.5, text="attackStop")])
        merged = notes.merge(scaled, [dict(time=0.7505, text="HitFrame"), dict(time=0.2, text="FootLeft")])
        self.assertEqual([e["text"] for e in merged], ["FootLeft", "HitFrame", "attackStop"])

    def test_events_json_frames_and_seconds(self):
        path = OUT / "events.json"
        path.write_text(json.dumps({"fps": 30, "annotations": [{"frame": 15, "text": "HitFrame"}, {"time": 0.2, "text": "FootLeft"}]}))
        self.assertEqual(notes.load_events(path), [dict(time=0.5, text="HitFrame"), dict(time=0.2, text="FootLeft")])

    def test_annotate_command_keeps_original(self):
        target = OUT / "annotate-command.hkx"
        shutil.copyfile(HCT_IN_PLACE, target)
        backup = target.with_name(target.stem + ".before-annotate.hkx")
        backup.unlink(missing_ok=True)
        pipeline.annotate(target, add=[("0.25", "HitFrame")], emit=lambda _: None)
        self.assertEqual(backup.read_bytes(), HCT_IN_PLACE.read_bytes())
        self.assertEqual([e["text"] for e in notes.read_annotations(target)], ["HitFrame"])

    def receipt_for(self, target, output_sha256):
        source = ROOT / "examples/HandWave.fbx"
        receipt = {"status": "validated", "source": str(source), "source_sha256": pipeline.digest(source),
                   "output_sha256": output_sha256, "annotation_inputs": pipeline.annotation_signature(source),
                   "correction_inputs": None, "conversion_inputs": pipeline.conversion_signature()}
        path = target.with_suffix(".hkx.receipt.json")
        path.write_text(json.dumps(receipt), encoding="utf-8")
        return source, path, receipt

    def test_annotate_keeps_matching_receipt_in_sync(self):
        target = OUT / "annotate-receipt.hkx"
        shutil.copyfile(HCT_IN_PLACE, target)
        source, path, before = self.receipt_for(target, pipeline.digest(target))
        self.assertTrue(pipeline.up_to_date(source, target))
        messages = []
        pipeline.annotate(target, add=[("0.25", "HitFrame")], emit=messages.append)
        receipt = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(receipt["output_sha256"], pipeline.digest(target))
        self.assertEqual(receipt["annotation_inputs"], before["annotation_inputs"])
        self.assertEqual(receipt["annotations"]["source"], "annotate")
        self.assertEqual([e["text"] for e in receipt["annotations"]["events"]], ["HitFrame"])
        self.assertFalse(receipt["annotations"]["in_game_verified"])
        self.assertEqual(receipt["annotation_edits"][0]["previous_output_sha256"], before["output_sha256"])
        # Batch keeps skipping the hand-edited clip; a later reconversion warns that the edits go.
        self.assertTrue(pipeline.up_to_date(source, target))
        self.assertIn("edited with 'annotate'", pipeline.hand_edit_warning(target))
        self.assertEqual(list(OUT.glob("*.tmp")), [])

    def test_annotate_warns_and_keeps_mismatching_receipt(self):
        target = OUT / "annotate-stale-receipt.hkx"
        shutil.copyfile(HCT_IN_PLACE, target)
        _, path, _ = self.receipt_for(target, "0" * 64)
        original = path.read_text(encoding="utf-8")
        messages = []
        pipeline.annotate(target, add=[("0.25", "HitFrame")], emit=messages.append)
        self.assertEqual(path.read_text(encoding="utf-8"), original)
        self.assertTrue(any(m.startswith("Warning:") and path.name in m for m in messages), messages)


@unittest.skipUnless(ARCHIVE.is_file(), "needs the installed Fallout4 - Animations.ba2")
class FootstepTests(unittest.TestCase):
    def detect(self, key, profile):
        animation = load_reader().load_fo4_animation(str(vanilla(key)))
        found = footsteps.detect(animation, pipeline.profile_data(profile), profile, loop=True)
        expected = [e for e in notes.read_annotations(vanilla(key)) if e["text"].startswith("Foot")]
        return [e for e in found if e["text"].startswith("Foot")], expected, animation

    def test_human_walk_matches_vanilla_exactly(self):
        found, expected, _ = self.detect("walk", "human_third")
        self.assertEqual([(round(e["time"], 3), e["text"]) for e in found],
                         [(round(e["time"], 3), e["text"]) for e in expected])

    def test_dog_walks_within_two_frames(self):
        for key in ("dogwalk", "dogsneak"):
            found, expected, animation = self.detect(key, "dogmeat")
            tolerance = 2 * animation.frame_duration + 1e-3
            duration = animation.duration
            for event in expected:
                # A loop's frame-0 event equals one at the end of the cycle.
                times = [e["time"] for e in found if e["text"] == event["text"]]
                gaps = [min(abs(t - event["time"]), abs(abs(t - event["time"]) - duration)) for t in times]
                self.assertTrue(gaps and min(gaps) <= tolerance, (key, event, found))


if __name__ == "__main__":
    unittest.main()
