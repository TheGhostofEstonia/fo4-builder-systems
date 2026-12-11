"""Donor-creature workflow: build a creature on a vanilla creature's skeleton, behavior and clip names.

  python creature.py donors                       vanilla creatures, clip counts, installed profiles
  python creature.py profile dog                  import the donor's skeleton.hkx as a skeleton profile
  python creature.py coverage dog FBX_FOLDER      which donor clips your FBX set covers; root motion and events to match
  python creature.py build dog FBX_FOLDER OUTPUT [--clone-as NAME]
                                                  convert covered clips into Meshes/Actors/<folder>/Animations

FBX files match donor clips by path relative to the folder (default/neutral/walkforward_b.fbx) or by a unique
file name (walkforward_b.fbx). Converted clips mirror each donor clip's extracted motion (in place, planar or full).
Each converted clip receives its donor clip's annotations (attack hit frames, footsteps, sounds), re-timed to the
new clip's duration, unless the FBX has its own CLIP.annotations.json or --no-annotations is given.
Nothing is written to the game's Data folder unless OUTPUT points there; overriding a vanilla creature's own folder
requires --allow-override.
"""
from pathlib import Path, PurePosixPath
import argparse, json, re, shutil, sys, tempfile
from pipeline import ROOT, PipelineError, convert, game_directory, read_json, save_json
from ba2_assets import index, extract

ACTORS = "meshes/actors/"


def archives():
    data = game_directory() / "Data"
    return [data / "Fallout4 - Animations.ba2", data / "Fallout4 - Meshes.ba2"]


def actor_files(donor):
    """{relative path under the actor folder: (archive, archive entry)} for one vanilla actor."""
    prefix = f"{ACTORS}{donor.lower()}/"
    files = {}
    for archive in archives():
        if archive.is_file():
            for key, record in index(archive).items():
                if key.startswith(prefix):
                    files.setdefault(key[len(prefix):], (archive, record["name"]))
    if not files:
        raise PipelineError(f"No vanilla actor folder named {donor}. Run 'python creature.py donors'.")
    return files


def donors():
    counts = {}
    for archive in archives():
        if archive.is_file():
            for key in index(archive):
                m = re.match(re.escape(ACTORS) + r"([^/]+)/animations/.+\.hkx$", key)
                if m:
                    counts[m.group(1)] = counts.get(m.group(1), 0) + 1
    profiles = {p.stem for p in (ROOT / "profiles").glob("*.json")}
    return [dict(donor=name, clips=count, profile=name if name in profiles else None) for name, count in sorted(counts.items())]


def import_profile(donor, profile_id=None):
    from profiles_manager import import_skeleton
    profile_id = profile_id or donor.lower()
    target = ROOT / "profiles" / f"{profile_id}.json"
    if target.is_file():
        return target, read_json(target)
    files = actor_files(donor)
    if "characterassets/skeleton.hkx" not in files:
        raise PipelineError(f"{donor} has no characterassets/skeleton.hkx in the archives.")
    archive, entry = files["characterassets/skeleton.hkx"]
    skeleton = extract(archive, entry, ROOT / "reference" / f"{profile_id}.hkx")
    return import_skeleton(skeleton, profile_id, "creature", label=f"{donor} (vanilla donor)")


def donor_skeletons():
    """Bone lists of every vanilla creature skeleton, cached under cache/."""
    cache = ROOT / "cache" / "donor-skeletons.json"
    stamp = [str(a.stat().st_size) + ":" + str(a.stat().st_mtime_ns) for a in archives() if a.is_file()]
    if cache.is_file():
        data = read_json(cache)
        if data.get("archives") == stamp:
            return data["skeletons"]
    from validate_hkx import load_reader
    reader, skeletons = load_reader(), {}
    with tempfile.TemporaryDirectory(prefix="fap-donor-") as work:
        for row in donors():
            files = actor_files(row["donor"])
            if "characterassets/skeleton.hkx" in files:
                archive, entry = files["characterassets/skeleton.hkx"]
                skeleton = reader.load_fo4_skeleton(str(extract(archive, entry, Path(work) / f"{row['donor']}.hkx")))
                if skeleton is not None:
                    skeletons[row["donor"]] = list(skeleton.bones)
    cache.parent.mkdir(parents=True, exist_ok=True)
    save_json(cache, dict(archives=stamp, skeletons=skeletons))
    return skeletons


def matching_donors(bone_names):
    """Vanilla creatures whose complete skeleton is present in an FBX rig, best match first."""
    names = set(bone_names)
    matches = [(len(names) - len(bones), donor) for donor, bones in donor_skeletons().items() if set(bones) <= names]
    return [donor for _, donor in sorted(matches)]


def clip_info(archive, entry, reader, folder):
    """Duration, frame count, extracted motion and annotations of one vanilla clip."""
    from root_motion import read_root_motion
    path = extract(archive, entry, Path(folder) / PurePosixPath(entry).name)
    animation = reader.load_fo4_animation(str(path))
    motion = read_root_motion(path)
    mode = "in_place"
    if motion["present"] and (motion["distance"] > 1 or abs(motion["yaw_degrees"]) > 2):
        mode = "full" if motion.get("max_vertical_displacement", 0) > 5 else "planar"
    return dict(duration=animation.duration, frames=animation.num_frames, motion=mode,
                travel_units=round(motion["distance"], 2), turn_degrees=round(motion["yaw_degrees"], 2),
                annotations=[dict(time=round(a.time, 4), text=a.text) for a in animation.annotations])


def match_sources(donor_clips, folder):
    """Pair FBX files with donor clip paths (relative path first, then a unique file name)."""
    folder = Path(folder)
    by_name = {}
    for clip in donor_clips:
        by_name.setdefault(PurePosixPath(clip).stem, []).append(clip)
    pairs, unknown = {}, []
    for fbx in sorted(folder.rglob("*")):
        if fbx.suffix.lower() != ".fbx" or ".fo4-animation-jobs" in fbx.parts:
            continue
        relative = fbx.relative_to(folder).with_suffix(".hkx").as_posix().lower()
        if relative in donor_clips:
            clip = relative
        elif len(by_name.get(fbx.stem.lower(), [])) == 1:
            clip = by_name[fbx.stem.lower()][0]
        else:
            unknown.append(str(fbx))
            continue
        if clip in pairs:
            unknown.append(str(fbx))
        else:
            pairs[clip] = fbx
    return pairs, unknown


def coverage(donor, folder, emit=print):
    from validate_hkx import load_reader
    files = actor_files(donor)
    clips = sorted(k[len("animations/"):] for k in files if k.startswith("animations/") and k.endswith(".hkx"))
    pairs, unknown = match_sources(clips, folder)
    reader, covered = load_reader(), []
    with tempfile.TemporaryDirectory(prefix="fap-donor-") as work:
        for clip, fbx in sorted(pairs.items()):
            archive, entry = files["animations/" + clip]
            covered.append(dict(clip=clip, fbx=str(fbx), donor=clip_info(archive, entry, reader, work)))
    events = sorted({a["text"] for c in covered for a in c["donor"]["annotations"]})
    result = dict(donor=donor, folder=str(Path(folder).resolve()), donor_clips=len(clips), covered=covered,
                  missing=[c for c in clips if c not in pairs], unknown_fbx=unknown, events_needed=events)
    emit(f"{donor}: {len(covered)}/{len(clips)} donor clips covered by FBX files; {len(unknown)} FBX files match no donor clip.")
    if events:
        emit("Donor clips carry annotations that FBX conversion does not reproduce: " + ", ".join(events[:12]) + (" ..." if len(events) > 12 else ""))
    return result


def transfer_annotations(clip, donor, duration):
    """Copy the donor clip's events onto a converted clip, scaled to its duration. Returns the events."""
    import hkx_annotations as notes
    events = notes.retime(donor["annotations"], donor["duration"], duration)
    notes.write_annotations(clip, events)
    return events


def build(donor, folder, output, clone_as=None, fill_missing=True, allow_override=False, profile=None, emit=print,
          annotations=True, **options):
    """Convert covered clips into an actor folder; a clone also receives the donor's behaviors and assets.
    annotations=True copies each donor clip's events onto its replacement (see transfer_annotations)."""
    name = (clone_as or donor).lower()
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,47}", name):
        raise PipelineError("Use a lowercase folder name with letters, digits and underscores for --clone-as.")
    output = Path(output).resolve()
    actor = output / "Meshes" / "Actors" / name
    if output == (game_directory() / "Data").resolve() and not clone_as and not allow_override:
        raise PipelineError(f"Writing {donor}'s own folder into Data overrides the vanilla creature for every save. "
                            "Use --clone-as NAME for a new creature, a staging OUTPUT, or --allow-override.")
    profile_path, _ = (Path(profile), None) if profile else import_profile(donor)
    report = coverage(donor, folder, emit)
    files = actor_files(donor)
    results, copied = [], []
    for item in report["covered"]:
        target = actor / "animations" / PurePosixPath(item["clip"])
        # Convert in a work area so job folders never land inside Meshes\Actors (possibly the game's Data).
        staged = output / ".fap-creature-work" / name / PurePosixPath(item["clip"])
        staged.parent.mkdir(parents=True, exist_ok=True)
        try:
            receipt = convert(item["fbx"], staged, str(profile_path), True, emit, motion=item["donor"]["motion"], retarget=True, **options)
            duration = receipt["animation"]["duration"]
            entry = dict(clip=item["clip"], status="converted", motion=item["donor"]["motion"], duration=duration,
                         donor_duration=item["donor"]["duration"])
            # An FBX's own annotations.json (already applied by convert) wins over the donor's events.
            if receipt.get("annotations"):
                entry["annotations"] = dict(source=receipt["annotations"]["source"], count=len(receipt["annotations"]["events"]))
            elif annotations and item["donor"]["annotations"]:
                events = transfer_annotations(staged, item["donor"], duration)
                entry["annotations"] = dict(source="donor, re-timed x%.3f" % (duration / item["donor"]["duration"]), count=len(events))
            else:
                entry["missing_annotations"] = item["donor"]["annotations"]
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(staged, target)
            warnings = []
            if abs(duration - item["donor"]["duration"]) > 0.1 * item["donor"]["duration"]:
                warnings.append(f"Duration {duration:.2f}s differs from the donor's {item['donor']['duration']:.2f}s; graph timing may assume the donor length.")
            travel = receipt.get("root_motion", {}).get("distance", 0)
            if item["donor"]["travel_units"] > 5 and travel < 0.5 * item["donor"]["travel_units"]:
                warnings.append(f"The donor clip travels {item['donor']['travel_units']:.0f} units but this one {travel:.0f}; animate the Root forward. A graph that uses animation-driven movement may leave the creature stationary.")
            if warnings:
                entry["warning"] = " ".join(warnings)
            results.append(entry)
        except Exception as error:
            results.append(dict(clip=item["clip"], status="failed", error=str(error)))
    if clone_as:
        for relative, (archive, entry) in sorted(files.items()):
            is_clip = relative.startswith("animations/") and relative.endswith(".hkx")
            if is_clip and (not fill_missing or relative[len("animations/"):] in {r["clip"] for r in results if r["status"] == "converted"}):
                continue
            extract(archive, entry, actor / PurePosixPath(relative))
            copied.append(relative)
    manifest = dict(donor=donor, folder=str(actor), clone=bool(clone_as), profile=str(profile_path), results=results,
                    copied_from_donor=copied, missing_clips=report["missing"], unknown_fbx=report["unknown_fbx"],
                    events_needed=report["events_needed"],
                    next_steps=["Point a new Race's behavior graph at the cloned project file (Meshes\\Actors\\%s\\...Project.hkx)." % name if clone_as else
                                "Clips replace the donor's clips with the same paths.",
                                "Generate animation metadata in the Creation Kit (-GenerateAnimInfo) after installing.",
                                "Check transferred annotations (HitFrame timing especially) in game; clips listing missing_annotations have none. Without HitFrame attacks deal no damage.",
                                "New skeleton proportions need a matching skeleton.nif and skinned meshes (Blender add-on: Export selected skinned NIF + skeleton)."],
                    runtime_verified=False)
    save_json(output / f"creature-{name}-manifest.json", manifest)
    converted = sum(r["status"] == "converted" for r in results)
    emit(f"{converted} clips converted, {sum(r['status'] == 'failed' for r in results)} failed, {len(copied)} donor files copied. "
         f"Manifest: {output / f'creature-{name}-manifest.json'}")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("donors")
    command = commands.add_parser("profile"); command.add_argument("donor"); command.add_argument("--id")
    command = commands.add_parser("coverage"); command.add_argument("donor"); command.add_argument("folder", type=Path)
    command.add_argument("--json", type=Path, help="Also write the full report here")
    command = commands.add_parser("build"); command.add_argument("donor"); command.add_argument("folder", type=Path); command.add_argument("output", type=Path)
    command.add_argument("--clone-as"); command.add_argument("--no-fill", action="store_true", help="Clone without copying uncovered donor clips")
    command.add_argument("--allow-override", action="store_true"); command.add_argument("--profile", help="Profile JSON to use instead of the donor's")
    command.add_argument("--mapping", type=Path)
    command.add_argument("--no-annotations", action="store_true", help="Do not copy donor clip annotations")
    args = parser.parse_args()
    try:
        if args.command == "donors":
            for row in donors():
                print(f"{row['donor']:<22}{row['clips']:>6} clips   profile: {row['profile'] or '-'}")
        elif args.command == "profile":
            target, profile = import_profile(args.donor, args.id)
            print(f"Profile {profile['id']}: {len(profile['bones'])} bones -> {target}")
        elif args.command == "coverage":
            result = coverage(args.donor, args.folder)
            if args.json:
                save_json(args.json, result)
            for clip in result["missing"][:40]:
                print("  missing:", clip)
        else:
            build(args.donor, args.folder, args.output, args.clone_as, not args.no_fill, args.allow_override, args.profile,
                  annotations=not args.no_annotations, mapping=args.mapping)
    except (PipelineError, OSError, ValueError) as error:
        print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
