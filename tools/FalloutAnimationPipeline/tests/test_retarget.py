"""Mapping, skeleton-profile and real Blender retarget regression checks."""
import importlib.util
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from profiles_manager import import_skeleton, metadata, validate_profile
from retarget_fbx import ALIASES, ESSENTIAL, normalized, resolve_mapping


class MappingTests(unittest.TestCase):
    def setUp(self):
        self.profile = json.loads((ROOT / "profiles/human_third.json").read_text())

    def test_exact_mapping(self):
        mapping, methods = resolve_mapping(self.profile["bones"], self.profile)
        self.assertEqual(len(mapping), 95)
        self.assertEqual(set(methods.values()), {"exact"})

    def test_mixamo_mapping(self):
        names = ["mixamorig:" + ALIASES[b][0] for b in ESSENTIAL]
        mapping, methods = resolve_mapping(names, self.profile)
        self.assertTrue(set(ESSENTIAL).issubset(mapping))
        self.assertIn("humanoid-alias", methods.values())
        self.assertEqual(mapping["Pelvis"], mapping["COM"])

    def test_unreal_mapping(self):
        names = [ALIASES[b][1] if len(ALIASES[b]) > 1 else ALIASES[b][0] for b in ESSENTIAL]
        mapping, _ = resolve_mapping(names, self.profile)
        self.assertTrue(set(ESSENTIAL).issubset(mapping))

    def test_missing_essential_rejected(self):
        with self.assertRaisesRegex(ValueError, "Missing essential"):
            resolve_mapping(["Hips", "Head"], self.profile)

    def test_explicit_mapping_and_invalid_override(self):
        mapping, methods = resolve_mapping(self.profile["bones"] + ["CustomHead"], self.profile,
                                           {"bones": {"HEAD": "CustomHead"}})
        self.assertEqual(mapping["HEAD"], "CustomHead")
        self.assertEqual(methods["HEAD"], "explicit")
        with self.assertRaisesRegex(ValueError, "absent"):
            resolve_mapping(self.profile["bones"], self.profile, {"HEAD": "Missing"})

    def test_nonhumanoid_requires_full_mapping(self):
        profile = dict(self.profile, category="creature")
        with self.assertRaisesRegex(ValueError, "Missing essential"):
            resolve_mapping(self.profile["bones"][:-1], profile)

    def test_category_and_profile_validation(self):
        self.assertEqual(metadata(self.profile)["category"], "humanoid")
        validate_profile(self.profile)
        invalid = dict(self.profile, parents=[0] + self.profile["parents"][1:])
        with self.assertRaises(ValueError):
            validate_profile(invalid)

    def test_import_reference_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            target, profile = import_skeleton(self.profile["reference_path"], "test_import", "humanoid", destination=tmp)
            self.assertEqual(profile["bones"], self.profile["bones"])
            self.assertTrue(target.is_file())
            with self.assertRaises(FileExistsError):
                import_skeleton(self.profile["reference_path"], "test_import", "humanoid", destination=tmp)


class BlenderIntegrationTests(unittest.TestCase):
    def test_renamed_fbx_retargets_and_preserves_complete_hierarchy(self):
        config = json.loads((ROOT / "config.json").read_text())
        if not Path(config["blender"]).is_file():
            self.skipTest("Configured Blender executable unavailable")
        out = ROOT / "test-output/retarget"
        out.mkdir(parents=True, exist_ok=True)
        fixture = out / "make_mixamo_fixture.py"
        fixture.write_text('''import bpy,json,sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from retarget_fbx import ALIASES
root=Path(__file__).resolve().parents[2]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.fbx(filepath=str(root/'examples/CharacterAnimation.fbx'),use_anim=True)
arm=next(o for o in bpy.data.objects if o.type=='ARMATURE')
# Rename the real existing FBX's body/finger bones to namespace-prefixed aliases.
for bone in arm.data.bones:
    if bone.name in ALIASES and bone.name!='Pelvis':bone.name='mixamorig:'+ALIASES[bone.name][0]
arm.name='MixamoRig'
action=arm.animation_data.action
bpy.context.scene.frame_start=int(action.frame_range[0]);bpy.context.scene.frame_end=int(action.frame_range[1])
bpy.ops.object.select_all(action='DESELECT');arm.select_set(True);bpy.context.view_layer.objects.active=arm
bpy.ops.export_scene.fbx(filepath=str(root/'test-output/retarget/mixamo-source.fbx'),use_selection=True,object_types={'ARMATURE'},add_leaf_bones=False,bake_anim_use_all_actions=False,bake_anim_use_nla_strips=False,bake_anim_simplify_factor=0)
''', encoding="utf-8")
        def blender(script, *arguments):
            result = subprocess.run([config["blender"], "--background", "--factory-startup", "--python", str(script),
                                     *(["--", *map(str, arguments)] if arguments else [])], capture_output=True, timeout=90)
            self.assertEqual(result.returncode, 0, result.stdout.decode(errors="replace") + result.stderr.decode(errors="replace"))
        blender(fixture)
        output, report = out / "mixamo-retargeted.fbx", out / "mixamo-report.json"
        blender(ROOT / "retarget_fbx.py", "--input", out / "mixamo-source.fbx", "--profile", ROOT / "profiles/human_third.json",
                "--output", output, "--report", report)
        result = json.loads(report.read_text())
        self.assertTrue(result["valid"])
        self.assertGreater(sum(v == "humanoid-alias" for v in result["mapping_methods"].values()), 20)
        self.assertGreater(result["max_source_delta_rotation_radians"], 0.05)
        inspected = out / "mixamo-inspection.json"
        blender(ROOT / "inspect_fbx.py", "--input", output, "--output", inspected)
        inspection = json.loads(inspected.read_text())
        self.assertFalse(inspection["errors"])
        profile = json.loads((ROOT / "profiles/human_third.json").read_text())
        arm = inspection["armatures"][0]
        actual = {b["name"]: b["parent"] for b in arm["canonical_bones"]}
        expected = {b: profile["bones"][p] if p >= 0 else None for b, p in zip(profile["bones"], profile["parents"])}
        self.assertEqual(actual, expected)
        self.assertEqual(arm["sampling"]["nonunit_scale_count"], 0)
        # Exercise the full application path, including automatic hips travel
        # transfer and real HCT reference-frame extraction.
        blender(out / "make_hips_motion.py")
        from pipeline import convert
        receipt = convert(out / "mixamo-walk.fbx", out / "mixamo-walk-integrated.hkx",
                          overwrite=True, retarget=True, motion="planar", emit=lambda _: None)
        self.assertTrue(receipt["root_motion"]["valid"])
        self.assertGreater(receipt["root_motion"]["distance"], 30)
        self.assertTrue(math.isfinite(receipt["root_motion"]["distance"]))
        self.assertEqual(receipt["retarget_report"]["root_motion_source_resolved"], "hips-planar")


if __name__ == "__main__":
    unittest.main()
