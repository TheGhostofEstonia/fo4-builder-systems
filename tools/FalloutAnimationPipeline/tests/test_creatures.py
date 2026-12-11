"""Bone-map templates, explicit rest bones, vanilla donor skeletons, clip coverage and donor clones."""
from pathlib import Path
import json
import re
import shutil
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pipeline
import creature
from retarget_fbx import resolve_mapping

OUT = ROOT / "test-output/creatures"
DOG = pipeline.profile_data("dogmeat")
FIXTURE = ROOT / "test-output/retarget/dogmeat.fbx"


def foreign(name):
    """Blender/Rigify-style renaming of a Dogmeat bone."""
    base = name.replace("Dogmeat_", "")
    m = re.match(r"(Rear|Front)_([LR])Leg(.*)", base)
    if m:
        return f"DEF-{m.group(1).lower()}_leg{m.group(3).lower()}.{m.group(2)}"
    m = re.match(r"(.*?)_?([LR])(\d?)$", base)
    return "DEF-" + (f"{m.group(1).lower()}{m.group(3)}.{m.group(2)}" if m and m.group(1) else base.lower())


def inspection(rename, extra=()):
    bones = DOG["bones"]
    rows = [{"name": rename(b), "parent": rename(bones[p]) if p >= 0 else None} for b, p in zip(bones, DOG["parents"])]
    rows += [{"name": e, "parent": rename(bones[0])} for e in extra]
    return {"armatures": [{"name": "Armature", "bones": rows, "canonical_bones": rows}]}


class MappingTests(unittest.TestCase):
    def test_template_recovers_renamed_creature_rig(self):
        result = pipeline.suggest_mapping(inspection(foreign, extra=["MCH-ik_target.L", "prop_socket"]), DOG)
        self.assertEqual(result["bones"], {b: foreign(b) for b in DOG["bones"]})
        self.assertEqual(sorted(result["unused_source_bones"]), ["MCH-ik_target.L", "prop_socket"])

    def test_sides_never_cross(self):
        result = pipeline.suggest_mapping(inspection(foreign), DOG)
        for target, source in result["bones"].items():
            self.assertEqual(pipeline.bone_shape(target)[1], pipeline.bone_shape(source)[1], (target, source))

    def test_missing_bones_become_null_and_null_means_rest(self):
        dropped = {"Dogmeat_Tongue4", "Dogmeat_Tongue5"}
        rows = inspection(foreign)
        rows["armatures"][0]["bones"] = rows["armatures"][0]["canonical_bones"] = [r for r in rows["armatures"][0]["bones"]
                                                                                    if r["name"] not in {foreign(b) for b in dropped}]
        result = pipeline.suggest_mapping(rows, DOG)
        self.assertTrue(all(result["bones"][b] is None for b in dropped))
        names = [r["name"] for r in rows["armatures"][0]["bones"]]
        mapping, methods = resolve_mapping(names, DOG, result)
        self.assertEqual({b for b, m in methods.items() if m == "rest"}, dropped)
        with self.assertRaisesRegex(ValueError, "null to keep them at rest"):
            resolve_mapping(names, DOG, {})


class DonorTests(unittest.TestCase):
    def test_donor_list_and_skeleton_match(self):
        self.assertIn("dogmeat", [d["donor"] for d in creature.donors()])
        self.assertEqual(creature.matching_donors(DOG["bones"] + ["ExtraBone"])[0], "dogmeat")

    def test_coverage_and_clone(self):
        fbx = OUT / "fbx"
        shutil.rmtree(OUT, ignore_errors=True)
        (fbx / "default/neutral").mkdir(parents=True)
        shutil.copyfile(FIXTURE, fbx / "default/neutral/walkforward_b.fbx")
        shutil.copyfile(FIXTURE, fbx / "unrelated.fbx")
        report = creature.coverage("dogmeat", fbx, emit=lambda _: None)
        self.assertEqual([c["clip"] for c in report["covered"]], ["default/neutral/walkforward_b.hkx"])
        self.assertEqual(report["covered"][0]["donor"]["motion"], "planar")
        self.assertIn("FootFront", report["events_needed"])
        manifest = creature.build("dogmeat", fbx, OUT / "out", clone_as="testhound", fill_missing=False, emit=lambda _: None)
        actor = Path(manifest["folder"])
        self.assertTrue((actor / "animations/default/neutral/walkforward_b.hkx").is_file())
        self.assertTrue((actor / "characterassets/skeleton.hkx").is_file())
        self.assertTrue(any(p.startswith("behaviors/") for p in manifest["copied_from_donor"]))
        self.assertFalse(any(actor.rglob(".fo4-animation-jobs")))
        # The fixture stands still while the donor walk travels: that must be flagged.
        self.assertIn("travels", manifest["results"][0].get("warning", ""))

    def test_refuses_to_override_vanilla_folder_in_data(self):
        with self.assertRaisesRegex(pipeline.PipelineError, "overrides the vanilla creature"):
            creature.build("dogmeat", OUT, pipeline.game_directory() / "Data", emit=lambda _: None)


if __name__ == "__main__":
    unittest.main()
