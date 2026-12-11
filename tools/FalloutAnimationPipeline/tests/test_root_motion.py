from pathlib import Path
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pipeline
from root_motion import configure_root_motion, read_root_motion, validate_root_motion


class RootMotionTests(unittest.TestCase):
    def tree(self):
        return ET.parse(pipeline.load_config()["hko_template"])

    def test_planar_and_turning_are_extracted_before_compression(self):
        tree = self.tree()
        configure_root_motion(tree, "planar")
        root = tree.getroot()
        filters = [node.get("name") for node in root.findall("hkobject[@class='hctFilterData']")]
        self.assertLess(filters.index("Extract Motion"), filters.index("Spline Compression"))
        self.assertEqual(root.find("hkobject[@class='hctExtractMotionOptions']/hkparam[@name='allowTurning']").text, "true")
        self.assertEqual(root.find("hkobject[@class='hctExtractMotionOptions']/hkparam[@name='allowUpDown']").text, "false")

    def test_mode_switch_is_idempotent_and_counts_filters(self):
        tree = self.tree()
        configure_root_motion(tree, "planar")
        configure_root_motion(tree, "full")
        root = tree.getroot()
        self.assertEqual(len(root.findall("hkobject[@class='hctExtractMotionOptions']")), 1)
        count = root.find("hkobject[@class='hctConfigurationData']/hkparam[@name='numFilters']").text
        self.assertEqual(int(count), len(root.findall("hkobject[@class='hctFilterData']")))
        self.assertEqual(root.find("hkobject[@class='hctExtractMotionOptions']/hkparam[@name='allowUpDown']").text, "true")

    def test_in_place_preserves_legacy_configuration(self):
        tree = self.tree()
        before = ET.tostring(tree.getroot())
        configure_root_motion(tree, "in_place")
        self.assertEqual(before, ET.tostring(tree.getroot()))

    def test_unknown_mode_fails_closed(self):
        with self.assertRaises(ValueError):
            configure_root_motion(self.tree(), "guess")

    def test_nonhuman_root_node_is_explicit(self):
        tree = self.tree()
        configure_root_motion(tree, "planar", root_name="Dogmeat_Root")
        self.assertEqual(tree.find("hkobject[@class='hctExtractMotionOptions']/hkparam[@name='alternateReferenceFrame']").text, "Dogmeat_Root")

    def test_truncated_binary_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "bad.hkx"
            file.write_bytes(b"hkx")
            self.assertFalse(validate_root_motion(file)["valid"])

    def test_real_hct_planar_displacement_and_yaw(self):
        fixture = ROOT / "test-output/rootmotion/planar/animation.hkx"
        self.assertTrue(fixture.exists(), "Generate actual HCT fixtures with test-output/rootmotion/run_fixture.py")
        motion = validate_root_motion(fixture, "planar", require_motion=True)
        self.assertTrue(motion["valid"], motion)
        self.assertGreater(motion["sample_count"], 20)
        self.assertAlmostEqual(motion["distance"], (120**2 + 40**2)**0.5, delta=4)
        self.assertAlmostEqual(motion["yaw_degrees"], 90, delta=2.1)
        self.assertEqual(motion["max_vertical_displacement"], 0)

    def test_real_hct_full_preserves_vertical_arc(self):
        motion = validate_root_motion(ROOT / "test-output/rootmotion/full/animation.hkx", "full", require_motion=True)
        self.assertTrue(motion["valid"], motion)
        self.assertGreater(motion["max_vertical_displacement"], 19)
        self.assertLess(motion["max_vertical_displacement"], 20.1)
        self.assertFalse(validate_root_motion(ROOT / "test-output/rootmotion/full/animation.hkx", "planar")["valid"])

    def test_actual_pose_root_loses_extracted_yaw(self):
        from validate_hkx import load_reader
        animation = load_reader().load_fo4_animation(str(ROOT / "test-output/rootmotion/full/animation.hkx"))
        for rotation in animation.tracks[0].rotations:
            self.assertLess(abs(rotation[2]), 0.002)


if __name__ == "__main__":
    unittest.main()
