"""Fallout 4 FBX -> 64-bit HKX, using locally installed licensed tools."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import uuid
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent
CONFIG = ROOT / "config.json"
MOTION_MODES = ("auto", "in_place", "planar", "full")
# FBXImporter honours these integer rates; it resampled a custom 25.56 fps take at 12.5 fps.
FRAME_RATES = (24, 25, 30, 48, 50, 60, 100, 120)
REQUIRED_TOOLS = ("fbx_importer", "hct", "fbx_converter", "blender", "hko_template", "pynifly_reader")


class PipelineError(RuntimeError):
    pass


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def game_directory():
    """Keep project/build storage independent of the game installation."""
    config=read_json(CONFIG) if CONFIG.is_file() else {}
    return Path(config.get('game_directory',ROOT.parents[1])).resolve()

def nifly_directory():
    return Path(read_json(CONFIG)['pynifly_reader']).resolve().parents[2]


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def temporary_beside(path):
    """A unique temporary name in path's folder, so concurrent writers never share one."""
    path = Path(path)
    return path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")


def replace_file(temporary, target, attempts=5, delay=0.25):
    """os.replace, retried briefly while another program (CK, NifSkope, the game) holds the target."""
    for attempt in range(attempts):
        try:
            os.replace(temporary, target)
            return
        except PermissionError as error:
            if attempt == attempts - 1:
                raise PipelineError(f"Cannot replace {target}: another program has it open. Close it in the "
                                    "Creation Kit, NifSkope or the game, then retry.") from error
            time.sleep(delay)


def publish_file(source, target, replace=False):
    """Copy source to target atomically. replace=False never overwrites an existing target."""
    source, target = Path(source), Path(target)
    temporary = temporary_beside(target)
    appeared = "Output appeared while converting. Enable replace or choose a new name."
    try:
        shutil.copyfile(source, temporary)
        if replace:
            replace_file(temporary, target)
            return
        try:
            os.link(temporary, target)
            return
        except FileExistsError as error:
            raise PipelineError(appeared) from error
        except OSError:
            pass  # exFAT/FAT and some network shares have no hard links: create exclusively instead.
        with temporary.open("rb") as data:
            try:
                stream = target.open("xb")
            except FileExistsError as error:
                raise PipelineError(appeared) from error
            try:
                with stream:
                    shutil.copyfileobj(data, stream)
            except BaseException:
                target.unlink(missing_ok=True)
                raise
    finally:
        temporary.unlink(missing_ok=True)


def save_json(path, data):
    path = Path(path)
    temporary = temporary_beside(path)
    try:
        temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        replace_file(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def load_config():
    config = read_json(CONFIG)
    missing = [f"{key}: {config.get(key)}" for key in REQUIRED_TOOLS if not config.get(key) or not Path(config[key]).is_file()]
    if missing:
        raise PipelineError("Missing tools (run 'python pipeline.py doctor'):\n" + "\n".join(missing) + f"\nEdit {CONFIG}.")
    return config


def run(command, work, label, emit=print, timeout=300, accepted=(0,)):
    emit(f"{label}...")
    try:
        result = subprocess.run([str(x) for x in command], cwd=work, capture_output=True,
                                timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired as error:
        (work / f"{label}.log").write_bytes((error.stdout or b"") + (error.stderr or b""))
        raise PipelineError(f"{label} timed out. See {work}.") from error
    log = result.stdout + b"\n" + result.stderr
    (work / f"{label}.log").write_bytes(log)
    if result.returncode not in accepted:
        raise PipelineError(f"{label} failed ({result.returncode}). See {work / (label + '.log')}.")
    return log.decode("utf-8", errors="replace")


def blender_script(config, script, arguments, work, label, emit=print, report=None):
    """Run a pipeline script in background Blender and surface its report's errors on failure."""
    command = [config["blender"], "--background", "--factory-startup", "--python-exit-code", "1",
               "--python", ROOT / script, "--", *arguments]
    try:
        return run(command, work, label, emit)
    except PipelineError as error:
        data = read_json(report) if report and Path(report).is_file() else {}
        details = data.get("errors") or ([data["error"]] if data.get("error") else [])
        if not details:
            raise
        raise PipelineError(f"{label}: " + "\n".join(details) + f"\nLog: {work / (label + '.log')}") from error


def inspect_fbx(config, fbx, work, root_name, emit=print, report=None, prepared=None,
                allow_root_motion=True, legacy_timing=False, label="inspect-fbx", strict=True):
    report = Path(report or work / "fbx-inspection.json")
    arguments = ["--input", fbx, "--output", report, "--root-name", root_name]
    arguments += ["--allow-root-motion"] if allow_root_motion else []
    arguments += ["--prepared", prepared] if prepared else []
    arguments += ["--legacy-timing"] if legacy_timing else []
    try:
        blender_script(config, "inspect_fbx.py", arguments, work, label, emit, report)
    except PipelineError:
        if strict or not report.is_file():
            raise
    return read_json(report)


def suggest_motion(inspection, retarget=False, root_name="Root"):
    """Choose in_place/planar/full from the source's world-space Root travel."""
    arm = next((a for a in inspection.get("armatures", []) if a.get("motion_summary")), None)
    if arm is None:
        return "in_place", "no animated armature to measure"
    summary = arm["motion_summary"]
    root, scale = summary["root"], max(summary["rig_height"], 0.02)
    if root["horizontal"] > 0.05 * scale or abs(root["vertical"]) > 0.05 * scale or abs(root["yaw_degrees"]) > 5:
        mode = "full" if abs(root["vertical"]) > 0.1 * scale else "planar"
        return mode, (f"Root travels {root['horizontal'] / scale:.2f} rig heights, rises {root['vertical'] / scale:.2f} "
                      f"and turns {root['yaw_degrees']:.0f} degrees")
    # Rigs without a game Root (Mixamo) carry travel on the hips; retargeting moves it to Root.
    has_root = arm.get("armature_object_is_root") or any(b["name"] == root_name for b in arm.get("bones", []))
    travel = max((b["horizontal"] for b in summary["top_bones"].values()), default=0)
    if retarget and not has_root and travel > 0.25 * scale:
        return "planar", f"hips travel {travel / scale:.2f} rig heights; retargeting moves that travel to Root"
    return "in_place", "Root stays in place"


DURATION_TOLERANCE = 0.001  # seconds; 48 validated receipts were within 1e-7 s in every timing mode


def check_timing(animation, inspected, exact):
    """The HKX must play the FBX action for its full duration with every prepared sample.
    HCT spreads whatever samples FBXImporter kept over the whole take, so a dropped sample keeps
    the duration and shows only in the sample count: exact timing checks that count too."""
    source = inspected["actions"][0]["duration_seconds"]
    if abs(animation["duration"] - source) > DURATION_TOLERANCE:
        raise PipelineError(f"HKX duration {animation['duration']:.4f} s differs from the FBX animation's {source:.4f} s.")
    if exact:
        expected = (inspected.get("timing") or {}).get("hkx_samples")
        if animation["num_frames"] != expected:
            raise PipelineError(f"HKX has {animation['num_frames']} samples but the timing-compensated FBX prepared {expected}; "
                                "FBXImporter dropped or added samples, so poses would play at the wrong times.")


def check_frame_rate(fps):
    if fps is None or not any(abs(fps - rate) < 1e-3 for rate in FRAME_RATES):
        raise PipelineError(f"Unsupported FBX frame rate {fps}. Use one of {', '.join(map(str, FRAME_RATES))} fps "
                            "(Fallout 4 clips are 30 fps); FBXImporter mis-samples other rates.")


def profile_path(name):
    path=Path(name)
    return path.resolve() if path.suffix.lower()=='.json' else ROOT/'profiles'/f'{name}.json'

def profile_data(name):
    path = profile_path(name)
    if not path.is_file():
        raise PipelineError(f"Unknown skeleton profile: {name}")
    return read_json(path)


def set_option(tree, class_name, name, value):
    element = tree.find(f".//hkobject[@class='{class_name}']/hkparam[@name='{name}']")
    if element is None:
        raise PipelineError(f"HKO template lacks {class_name}.{name}")
    element.text = str(value)


def make_hko(config, profile, work, motion="in_place"):
    tree = ET.parse(config["hko_template"])
    bones = profile["bones"]
    set_option(tree, "hctAlignSceneToNodeOptions", "nodeNameStr", bones[0])
    rig = work / "rig.txt"
    rig.write_text("[HAVOK SKELETON DEFINITION FILE]\n\n[BONES START]\n" + "\n".join(bones) + "\n[END]\n", encoding="utf-8")
    for name, value in {"rigNodes": ";".join(bones) + ";", "rigFile": str(rig),
                        "useOrderInFile": "true", "substringMatch": "false"}.items():
        set_option(tree, "hctCreateSkeletonOptions", name, value)
    set_option(tree, "hctCreateAnimationsOptions", "rigFilename", "")
    # Standard Blender Z-up export: the old kit matrix swaps the game's axes.
    set_option(tree, "hctSceneTransformOptions", "matrix",
               "(1 0 0 0)(0 1 0 0)(0 0 1 0)(0 0 0 1)")
    set_option(tree, "hctPlatformWriterOptions", "filename", str(work / "animation.hkx"))
    for name, value in {"tagfile": "false", "preset": "MSVC_AMD64", "bytesInPointer": 8,
                        "littleEndian": 1, "reusePaddingOptimized": 0,
                        "emptyBaseClassOptimized": 1, "xmlFormat": "false"}.items():
        set_option(tree, "hctPlatformWriterOptions", name, value)
    path = work / "export.hko"
    tree.write(path, encoding="utf-8", xml_declaration=True)
    if motion != "in_place":
        from root_motion import configure_hko_file
        configure_hko_file(path, mode=motion, root_name=bones[0])
    return path


def validate_fbx(report, profile):
    errors = list(report.get("errors", []))
    required = profile["bones"]
    # Control rigs may coexist with the export rig; identify by the complete game skeleton.
    canonical = []
    for armature in report.get("armatures", []):
        armature = dict(armature)
        bones = [dict(bone) for bone in armature["bones"]]
        root_name = required[0]
        if armature["name"] == root_name and root_name not in {bone["name"] for bone in bones}:
            for bone in bones:
                if bone.get("parent") is None:
                    bone["parent"] = root_name
            bones.insert(0, {"name": root_name, "parent": None})
        armature["bones"] = bones
        canonical.append(armature)
    candidates = [a for a in canonical if set(required).issubset({b["name"] for b in a["bones"]})]
    if len(candidates) != 1:
        errors.append("FBX must contain exactly one armature with every bone in the selected game profile.")
        all_bones = {b["name"] for a in canonical for b in a["bones"]}
        missing = [name for name in required if name not in all_bones]
        if missing:
            errors.append("Missing bones: " + ", ".join(missing))
    else:
        actual = {bone["name"]: bone.get("parent") for bone in candidates[0]["bones"]}
        expected = profile["parents"]
        for index, bone in enumerate(required):
            parent = required[expected[index]] if expected[index] >= 0 else None
            # FBX export can insert an armature container above Root; it must not be a bone.
            if actual[bone] != parent:
                errors.append(f"Wrong parent for {bone}: {actual[bone]!r}; expected {parent!r}.")
    if errors:
        raise PipelineError("FBX validation failed:\n" + "\n".join(errors))


def validate_header(path):
    data = Path(path).read_bytes()
    if len(data) < 64 or data[:8] != struct.pack("<II", 0x57E0E057, 0x10C0C010):
        raise PipelineError("Output is not a Havok binary packfile.")
    if data[16:20] != bytes((8, 1, 0, 1)):
        raise PipelineError(f"Wrong Havok platform layout: {list(data[16:20])}; expected 8011.")
    version = data[40:56].split(b"\0")[0].decode("ascii", errors="replace")
    if version != "hk_2014.1.0-r1":
        raise PipelineError(f"Wrong Havok version: {version}")
    return {"version": version, "pointer_bytes": 8, "layout": "8011", "bytes": len(data)}


def annotation_signature(source, annotations=None, footsteps=False, loop=False):
    """What decides a clip's annotations; batch reconverts when it changes.
    loop only changes footstep detection, so it is recorded only when footsteps are requested."""
    import hkx_annotations as notes
    if annotations is None:
        sidecar = notes.sidecar_for(source)
        authored = digest(sidecar) if sidecar.is_file() else None
    elif isinstance(annotations, (str, Path)):
        authored = digest(annotations)
    else:
        authored = "explicit" if annotations else None
    signature = {"authored": authored, "footsteps": bool(footsteps)}
    if footsteps:
        signature["loop"] = bool(loop)
    return signature


def conversion_signature(profile_name="human_third", motion="in_place", retarget=False, mapping=None,
                         translation_scale="auto", timing="exact"):
    """The requested conversion settings (motion before auto resolution); batch and watch reconvert when they change."""
    path = profile_path(profile_name)
    if mapping and not Path(mapping).is_file():
        raise PipelineError(f"Mapping file not found: {mapping}")
    return {"profile": str(profile_name), "profile_sha256": digest(path) if path.is_file() else None,
            "motion": motion, "retarget": bool(retarget), "mapping_sha256": digest(mapping) if mapping else None,
            "translation_scale": str(translation_scale), "timing": timing}


CONVERSION_OPTIONS = ("motion", "retarget", "mapping", "translation_scale", "timing")


def up_to_date(source, target, profile="human_third", options=None):
    """True when target's validated receipt matches the source, the output bytes and every requested setting.
    An unreadable receipt or input means 'convert again', never an error."""
    options = options or {}
    receipt_path = Path(target).with_suffix(".hkx.receipt.json")
    try:
        if not Path(target).is_file() or not receipt_path.is_file():
            return False
        previous = read_json(receipt_path)
        if not isinstance(previous, dict) or previous.get("status") != "validated" \
                or previous.get("source_sha256") != digest(source) or previous.get("output_sha256") != digest(target):
            return False
        notes = annotation_signature(source, options.get("annotations"), options.get("footsteps"), options.get("loop"))
        recorded = previous.get("annotation_inputs", annotation_signature(source))
        if isinstance(recorded, dict) and "loop" not in recorded:
            notes.pop("loop", None)  # Receipts from before loop was recorded.
        if recorded != notes or previous.get("correction_inputs") != correction_signature(options.get("corrections")):
            return False
        requested = conversion_signature(profile, **{k: options[k] for k in CONVERSION_OPTIONS if k in options})
        if "conversion_inputs" in previous:
            return previous["conversion_inputs"] == requested
        # Older receipts: compare the settings they recorded.
        legacy = {"profile": requested["profile"], "retargeting": requested["retarget"], "timing": requested["timing"]}
        if requested["motion"] != "auto":
            legacy["motion_mode"] = requested["motion"]
        return all(previous[key] == value for key, value in legacy.items() if key in previous)
    except (OSError, ValueError, PipelineError):
        return False


def clip_annotations(source, hkx, profile_name, profile, annotations=None, footsteps=False, loop=False):
    """Annotation events for a converted clip.

    annotations: None reads CLIP.annotations.json beside the FBX when present (written by the
    Blender add-on from timeline markers); a path reads that JSON; a list is used as given;
    False disables authored events. footsteps=True adds contacts detected from the clip.
    Returns (origin, authored events, detected events).
    """
    import hkx_annotations as notes
    origin, authored = None, []
    if annotations is None:
        sidecar = notes.sidecar_for(source)
        if sidecar.is_file():
            origin, authored = str(sidecar), notes.load_events(sidecar)
    elif isinstance(annotations, (str, Path)):
        origin, authored = str(Path(annotations).resolve()), notes.load_events(annotations)
    elif annotations:
        origin, authored = "caller", [dict(time=float(e["time"]), text=str(e["text"])) for e in annotations]
    detected = []
    if footsteps:
        import footsteps as feet
        from validate_hkx import load_reader
        animation = load_reader().load_fo4_animation(str(hkx))
        detected = feet.detect(animation, profile, Path(str(profile_name)).stem, loop=loop)
    return origin, authored, detected


def correction_signature(path):
    if path is None:return None
    from contact_correction import settings
    path=Path(path).resolve();settings(read_json(path))
    return {'settings_sha256':digest(path),'baker_sha256':digest(ROOT/'correct_fbx.py'),
            'planner_sha256':digest(ROOT/'contact_correction.py')}


def hand_edit_warning(output):
    """A warning when output's receipt records 'pipeline.py annotate' edits that reconversion discards."""
    try:
        edits = read_json(Path(output).with_suffix(".hkx.receipt.json")).get("annotation_edits")
    except (OSError, ValueError, AttributeError):
        return None
    if not edits:
        return None
    return (f"Warning: replacing {Path(output).name}, whose annotations were edited with 'annotate' "
            f"({len(edits)} edit(s)); the new clip has only the source's annotations.")


def convert(source, output, profile_name="human_third", overwrite=False, emit=print,
            motion="in_place", retarget=False, mapping=None, translation_scale="auto", timing="exact",
            annotations=None, footsteps=False, loop=False, corrections=None):
    """timing='exact' resamples for FBXImporter so the HKX keeps the final pose and exact duration;
    'legacy' feeds the normalized FBX directly (drops the final source frame).
    annotations/footsteps/loop: see clip_annotations(); events are written losslessly onto track 0."""
    if motion not in MOTION_MODES:
        raise PipelineError("Motion mode must be auto, in_place, planar, or full.")
    if timing not in ("exact", "legacy"):
        raise PipelineError("Timing must be exact or legacy.")
    source, output = Path(source).resolve(), Path(output).resolve()
    if source.suffix.lower() != ".fbx" or not source.is_file():
        raise PipelineError(f"Input must be an existing FBX: {source}")
    if output.suffix.lower() != ".hkx" or output == source:
        raise PipelineError("Choose an .hkx output filename.")
    if output.exists() and not overwrite:
        raise PipelineError(f"Output exists: {output}. Choose another name or enable replace.")
    config, profile = load_config(), profile_data(profile_name)
    correction_inputs=correction_signature(corrections)
    conversion_inputs = conversion_signature(profile_name, motion, retarget, mapping, translation_scale, timing)
    output.parent.mkdir(parents=True, exist_ok=True)
    work = output.parent / ".fo4-animation-jobs" / (source.stem + "-" + uuid.uuid4().hex[:12])
    work.mkdir(parents=True)
    receipt = {"status": "running", "source": str(source), "source_sha256": digest(source),
               "output": str(output), "profile": str(profile_name), "work": str(work),
               "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
               "scope": "non-additive; file conversion validation", "motion_mode": motion,
               "retargeting": bool(retarget), "timing": timing}
    receipt['correction_inputs']=correction_inputs
    receipt["conversion_inputs"] = conversion_inputs
    save_json(work / "receipt.json", receipt)
    try:
        # Stage a stable input copy: a watch-folder save cannot change this job midway.
        staged = work / "input.fbx"
        shutil.copyfile(source, staged)
        if digest(staged) != receipt["source_sha256"]:
            raise PipelineError("Source changed while copying. Save it again, then retry.")
        normalized = work / "normalized.fbx"
        try:
            run([config["fbx_converter"], staged, normalized, "/f201300", "/binary", "/v"],
                work, "normalize-fbx", emit)
        except PipelineError as error:
            raise PipelineError(f"Autodesk FBX Converter could not read {source.name}; re-export it from Blender as a "
                                f"binary FBX. Log: {work / 'normalize-fbx.log'}") from error
        if not normalized.is_file() or normalized.stat().st_size < 100:
            raise PipelineError("Autodesk converter produced no binary FBX.")
        root_name = profile["bones"][0]
        if motion == "auto":
            source_report = inspect_fbx(config, normalized, work, root_name, emit, report=work / "source-inspection.json",
                                        label="inspect-source")
            motion, reason = suggest_motion(source_report, retarget, root_name)
            receipt.update(motion_mode=motion, motion_auto_reason=reason)
            emit(f"Motion auto -> {motion}: {reason}.")
        if retarget:
            prepared = work / "retargeted.fbx"
            retarget_report = work / "retarget-report.json"
            arguments = ["--input", normalized, "--profile", profile_path(profile_name),
                         "--output", prepared, "--report", retarget_report, "--translation-scale", translation_scale]
            if mapping:
                arguments += ["--mapping", Path(mapping).resolve()]
            if motion != "in_place":
                arguments += ["--root-motion-source", "auto"]
            blender_script(config, "retarget_fbx.py", arguments, work, "retarget-fbx", emit, retarget_report)
            receipt["retarget_report"] = read_json(retarget_report)
            for warning in receipt['retarget_report'].get('calibration',{}).get('review',[]):
                emit('Retarget calibration: '+warning)
            if receipt["retarget_report"].get("strategy") == "native_absolute":
                emit("Matching game skeleton: preserving authored poses.")
            fingers=[name for name in receipt['retarget_report'].get('unmapped_at_rest',[]) if 'Finger' in name]
            if fingers:
                emit(f"Finger mapping incomplete: {len(fingers)} bones retain the reference pose. Check the skinned preview.")
            if not prepared.is_file():
                raise PipelineError("Retargeting produced no FBX.")
            normalized = prepared
        if corrections:
            corrected=work/'contact-corrected.fbx';correction_report=work/'contact-correction.json'
            correction_settings=work/'correction-settings.json'
            shutil.copyfile(Path(corrections).resolve(),correction_settings)
            if digest(correction_settings)!=correction_inputs['settings_sha256']:
                raise PipelineError('Correction settings changed while starting the conversion')
            blender_script(config,'correct_fbx.py',['--input',normalized,'--output',corrected,
                '--settings',correction_settings,'--report',correction_report],work,'correct-contacts',emit,correction_report)
            receipt['contact_correction']=read_json(correction_report)
            emit('Contact correction: '+str(len(receipt['contact_correction']['contacts']))+' foot segment(s) baked; inspect the preview before publishing.')
            for warning in receipt['contact_correction'].get('warnings',[]):emit('Contact review: '+warning)
            if not corrected.is_file():raise PipelineError('Contact correction produced no FBX')
            normalized=corrected
        exact = timing == "exact"
        prepared = work / "prepared.fbx"
        inspected = inspect_fbx(config, normalized, work, root_name, emit, prepared=prepared if exact else None,
                                allow_root_motion=motion != "in_place", legacy_timing=not exact)
        validate_fbx(inspected, profile)
        check_frame_rate(inspected.get("fps"))
        receipt["fbx_inspection"] = inspected
        havok_input = normalized
        if exact:
            if not prepared.is_file():
                raise PipelineError("Blender produced no timing-compensated FBX. See inspect-fbx.log.")
            # Same Autodesk normalization as the source, so FBXImporter reads one known FBX dialect.
            havok_input = work / "havok-input.fbx"
            run([config["fbx_converter"], prepared, havok_input, "/f201300", "/binary", "/v"], work, "normalize-prepared", emit)
            if not havok_input.is_file() or havok_input.stat().st_size < 100:
                raise PipelineError("Autodesk converter produced no binary FBX from the timing-compensated export.")
            receipt["timing_detail"] = inspected.get("timing")
        hkt = work / "input.hkt"
        run([config["fbx_importer"], "--noTakes=1", f"--output={hkt}", havok_input], work, "fbx-to-hkt", emit)
        if not hkt.is_file() or not hkt.stat().st_size:
            raise PipelineError("FBXImporter produced no HKT.")
        settings = make_hko(config, profile, work, motion)
        hct_log = run([config["hct"], f"--settings={settings}", f"--asset={work}", f"--output={work}",
             "--interactive=0", "--standard=1", "--verbose=2", f"--logfile={work / 'hct-detail.log'}", hkt],
            work, "hkt-to-hkx", emit, accepted=(0, 1))
        if not re.search(r"\b0 Errors\b", hct_log):
            raise PipelineError("Havok reported errors or no successful completion summary. Inspect hkt-to-hkx.log.")
        result = work / "animation.hkx"
        receipt["packfile"] = validate_header(result)
        from validate_hkx import validate
        receipt["animation"] = validate(result, profile["bones"], reader_path=config["pynifly_reader"], skeleton_name=profile["bones"][0])
        save_json(work / "hkx-validation.json", receipt["animation"])
        if not receipt["animation"]["valid"]:
            raise PipelineError("HKX content validation failed: " + "; ".join(receipt["animation"]["errors"]))
        if motion != "in_place":
            from root_motion import validate_root_motion
            receipt["root_motion"] = validate_root_motion(result, mode=motion, reader_path=config["pynifly_reader"])
            if not exact:
                receipt["root_motion"]["endpoint_note"] = "Legacy timing: FBXImporter omits the terminal source sample; preview endpoint/loop continuity."
            if not receipt["root_motion"]["valid"]:
                raise PipelineError("Root motion validation failed: " + "; ".join(receipt["root_motion"]["errors"]))
        check_timing(receipt["animation"], inspected, exact)
        # Annotations: HitFrame, footsteps, sounds. Written after validation, without recompression.
        origin, authored, detected = clip_annotations(source, result, profile_name, profile, annotations, footsteps, loop)
        receipt["annotation_inputs"] = annotation_signature(source, annotations, footsteps, loop)
        if authored or detected:
            import hkx_annotations as notes
            events = notes.merge(authored, detected)
            annotated = work / "annotated.hkx"
            try:
                notes.write_annotations(result, events, annotated)
            except notes.AnnotationError as error:
                raise PipelineError(f"Annotations from {origin or 'footstep detection'}: {error}") from error
            result = annotated
            receipt["animation"] = validate(result, profile["bones"], reader_path=config["pynifly_reader"], skeleton_name=profile["bones"][0])
            if not receipt["animation"]["valid"]:
                raise PipelineError("Annotated HKX failed validation: " + "; ".join(receipt["animation"]["errors"]))
            receipt["annotations"] = {"source": origin, "authored": len(authored), "detected_footsteps": len(detected),
                                      "events": events, "in_game_verified": False}
            emit(f"Annotations: {len(events)} events ({len(authored)} authored, {len(detected)} detected footsteps).")
        elif footsteps:
            # Record the request so "none found" differs from "not requested".
            receipt["annotations"] = {"source": origin, "authored": 0, "detected_footsteps": 0,
                                      "events": [], "in_game_verified": False}
            emit("Annotations: footstep detection found no contacts; no events written.")
        receipt["tools"] = {key: {"path": config[key], "sha256": digest(config[key])}
                            for key in ("fbx_importer", "hct", "fbx_converter", "blender", "pynifly_reader")}
        if output.exists() and not overwrite:
            raise PipelineError("Output appeared while converting. Enable replace or choose a new name.")
        if output.exists():
            backup = work / "previous-output.hkx"
            shutil.copy2(output, backup)
            receipt["previous_output_backup"] = str(backup)
            warning = hand_edit_warning(output)
            if warning:
                emit(f"{warning} Previous clip kept: {backup}")
        # Same-volume atomic replacement; preserve the former export in the job directory.
        publish_file(result, output, replace=overwrite)
        receipt.update(status="validated", output_sha256=digest(output),
                       finished_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
        save_json(output.with_suffix(".hkx.receipt.json"), receipt)
        emit(f"Validated 64-bit HKX: {output}")
        return receipt
    except Exception as error:
        receipt.update(status="failed", error=str(error))
        emit(f"Failed: {error}\nJob details: {work}")
        raise
    finally:
        save_json(work / "receipt.json", receipt)


def watch(folder, output, profile, overwrite=False, stop=None, emit=print, interval=2, quality=False, loop=False, **conversion_options):
    folder, output = Path(folder).resolve(), Path(output).resolve()
    if not folder.is_dir():
        raise PipelineError(f"Watch folder does not exist: {folder}")
    import hkx_annotations as notes
    seen, pending = {}, {}
    emit(f"Watching {folder}. Existing and changed FBX files convert after two stable checks.")
    while stop is None or not stop.is_set():
        for source in sorted(folder.glob("*")):
            if source.suffix.lower() != ".fbx" or not source.is_file():
                continue
            try:
                stat = source.stat()
                sidecar = notes.sidecar_for(source)
                marks = sidecar.stat() if sidecar.is_file() else None
                # Editing CLIP.annotations.json also triggers a reconvert.
                signature = (stat.st_size, stat.st_mtime_ns, marks and (marks.st_size, marks.st_mtime_ns))
                if seen.get(source) == signature:
                    continue
                if pending.get(source) != signature:
                    pending[source] = signature
                    continue
                seen[source] = signature
                target = output / (source.stem + ".hkx")
                if up_to_date(source, target, profile, dict(conversion_options, loop=loop)):
                    emit(f"{source.name}: Up to date; skipped.")
                    continue
                convert(source, target, profile, overwrite, emit, loop=loop, **conversion_options)
                if quality:
                    from quality import analyze
                    report=analyze(output/(source.stem+'.hkx'),profile,loop)
                    emit('Diagnostics: '+str(output/(source.stem+'.hkx.quality.json')))
                    for warning in report['warnings']:emit('Review: '+warning)
            except Exception as error:
                emit(str(error))
        if stop is not None:
            stop.wait(interval)
        else:
            time.sleep(interval)


def profile_matches(inspection):
    """Rank installed profiles against the FBX skeleton: exact hierarchy first, then retargetable."""
    from profiles_manager import list_profiles
    from retarget_fbx import resolve_mapping
    arms = inspection.get("armatures", [])
    if len(arms) != 1:
        return []
    arm = arms[0]
    parents = {b["name"]: b["parent"] for b in arm.get("canonical_bones", arm["bones"])}
    names = [b["name"] for b in arm["bones"]] + ([arm["name"]] if arm.get("armature_object_is_root") else [])
    matches = []
    for profile in list_profiles():
        bones = profile["bones"]
        expected = {b: bones[p] if p >= 0 else None for b, p in zip(bones, profile["parents"])}
        if all(b in parents and parents[b] == expected[b] for b in bones):
            matches.append(dict(profile=profile["id"], match="exact", retarget=False, mapped=len(bones), bones=len(bones),
                                extra_source_bones=len(parents) - len(bones)))
            continue
        try:
            mapping, methods = resolve_mapping(names, profile)
        except ValueError as error:
            matches.append(dict(profile=profile["id"], match="none", reason=str(error)[:200], bones=len(bones)))
            continue
        matches.append(dict(profile=profile["id"], match="retarget", retarget=True, mapped=len(mapping), bones=len(bones),
                            alias_mapped=sum(m == "humanoid-alias" for m in methods.values())))
    order = {"exact": 0, "retarget": 1, "none": 2}
    return sorted(matches, key=lambda m: (order[m["match"]], m.get("extra_source_bones", 0), -m.get("mapped", 0) / m["bones"]))


SIDE_TOKENS = {"l": "l", "left": "l", "r": "r", "right": "r"}


def bone_shape(name):
    """Lowercase name tokens without side markers, plus the side ('l', 'r' or '')."""
    name = name.rsplit(":", 1)[-1]
    name = re.sub(r"([A-Z])([A-Z][a-z])", r"\1 \2", re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name))  # LLegAnkle -> L Leg Ankle
    tokens = [t for t in re.split(r"[^a-z0-9]+|(?<=[a-z])(?=[0-9])|(?<=[0-9])(?=[a-z])", name.lower()) if t]
    sides = {SIDE_TOKENS[t] for t in tokens if t in SIDE_TOKENS}
    return [t for t in tokens if t not in SIDE_TOKENS], (sides.pop() if len(sides) == 1 else "")


def suggest_mapping(inspection, profile, threshold=0.45):
    """Best-guess target->source bone map for an editable retarget JSON; null keeps a bone at rest."""
    import difflib
    arms = inspection.get("armatures", [])
    if len(arms) != 1:
        raise PipelineError("Mapping needs exactly one armature in the FBX.")
    source = {b["name"]: b["parent"] for b in arms[0].get("canonical_bones", arms[0]["bones"])}
    def depths(parents):
        result = {}
        def depth(name):
            if name not in result:
                result[name] = 0 if parents.get(name) is None else depth(parents[name]) + 1
            return result[name]
        for name in parents:
            depth(name)
        return result
    bones = profile["bones"]
    target = {b: bones[p] if p >= 0 else None for b, p in zip(bones, profile["parents"])}
    source_depth, target_depth = depths(source), depths(target)
    deepest = max(max(source_depth.values()), max(target_depth.values()), 1)
    shapes = {}
    for names in (list(source), bones):
        # Tokens on nearly every bone (rig prefixes such as "Dogmeat") carry no information.
        parsed = {name: bone_shape(name) for name in names}
        counts = {}
        for tokens, _ in parsed.values():
            for token in set(tokens):
                counts[token] = counts.get(token, 0) + 1
        common = {t for t, c in counts.items() if c > 0.8 * len(names) and len(names) > 3}
        shapes.update({n: ([t for t in tokens if t not in common], side) for n, (tokens, side) in parsed.items()})
    mapping, confidence, used = {}, {}, set()
    for name in bones:  # profile order is parents-first
        tokens, side = shapes[name]
        best, best_score = None, 0.0
        for candidate in source:
            if candidate in used:
                continue
            if candidate == name:
                best, best_score = candidate, 1.0
                break
            other, other_side = shapes[candidate]
            if side and other_side and side != other_side:
                continue
            similarity = difflib.SequenceMatcher(None, " ".join(tokens), " ".join(other)).ratio()
            parent_agrees = target[name] is not None and mapping.get(target[name]) == source[candidate]
            # Accept only real name evidence, or moderate evidence under an already-matched parent.
            if similarity < 0.5 and not (parent_agrees and similarity >= 0.3):
                continue
            score = 0.6 * similarity + 0.15 * (1 - abs(source_depth[candidate] - target_depth[name]) / deepest)
            score += 0.15 if side and side == other_side else 0.0
            score += 0.25 if parent_agrees else 0.0
            if score > best_score:
                best, best_score = candidate, score
        if best is not None and best_score >= threshold:
            mapping[name], confidence[name] = best, round(min(best_score, 1.0), 3)
            used.add(best)
        else:
            mapping[name], confidence[name] = None, round(best_score, 3)
    return {"bones": mapping, "confidence": confidence, "unused_source_bones": [n for n in source if n not in used],
            "note": "Review every entry. null keeps that game bone at its reference pose. Low confidence (< 0.7) entries are guesses."}


def mapping_template(source, profile_name, output=None, emit=print):
    config, source = load_config(), Path(source).resolve()
    with tempfile.TemporaryDirectory(prefix="fap-map-") as folder:
        work = Path(folder)
        normalized = work / "normalized.fbx"
        run([config["fbx_converter"], source, normalized, "/f201300", "/binary", "/v"], work, "normalize-fbx", lambda _: None)
        inspection = inspect_fbx(config, normalized, work, profile_data(profile_name)["bones"][0], lambda _: None, strict=False)
    result = suggest_mapping(inspection, profile_data(profile_name))
    output = Path(output or source.with_suffix(f".{Path(str(profile_name)).stem}.mapping.json"))
    save_json(output, result)
    mapped = sum(v is not None for v in result["bones"].values())
    unsure = [k for k, v in result["confidence"].items() if result["bones"][k] and v < 0.7]
    emit(f"Mapped {mapped}/{len(result['bones'])} bones; {len(unsure)} low-confidence guesses. Edit, then pass it with --mapping: {output}")
    return output, result


def check(source, emit=print):
    """Preflight an FBX without converting: frames, matching profiles and suggested settings."""
    config, source = load_config(), Path(source).resolve()
    if source.suffix.lower() != ".fbx" or not source.is_file():
        raise PipelineError(f"Input must be an existing FBX: {source}")
    with tempfile.TemporaryDirectory(prefix="fap-check-") as folder:
        work = Path(folder)
        normalized = work / "normalized.fbx"
        run([config["fbx_converter"], source, normalized, "/f201300", "/binary", "/v"], work, "normalize-fbx", lambda _: None)
        inspection = inspect_fbx(config, normalized, work, "Root", lambda _: None, strict=False)
    errors = [e for e in inspection.get("errors", []) if "Root moves" not in e]
    warnings = list(inspection.get("warnings", []))
    fps = inspection.get("fps")
    try:
        check_frame_rate(fps)
    except PipelineError as error:
        errors.append(str(error))
    matches = profile_matches(inspection)
    best = next((m for m in matches if m["match"] != "none"), None)
    donor = None
    if not any(m["match"] == "exact" for m in matches) and len(inspection.get("armatures", [])) == 1:
        try:
            from creature import matching_donors
            arm = inspection["armatures"][0]
            found = matching_donors([b["name"] for b in arm.get("canonical_bones", arm["bones"])])
            donor = found[0] if found else None
        except (OSError, ValueError, PipelineError):
            donor = None
        if donor:
            warnings.append(f"This rig contains the complete vanilla '{donor}' skeleton. Import it with "
                            f"'python creature.py profile {donor}' to convert without retargeting.")
    if best is None:
        errors.append("No installed skeleton profile matches this rig. Import its skeleton (python creature.py profile <donor>), "
                      "or make an editable bone map: python pipeline.py mapping <fbx> --profile <id>.")
    retarget = bool(best and best["retarget"])
    root_name = profile_data(best["profile"])["bones"][0] if best else "Root"
    motion, reason = suggest_motion(inspection, retarget, root_name)
    if best and best["match"] == "retarget" and best["mapped"] < best["bones"]:
        warnings.append(f"{best['bones'] - best['mapped']} {best['profile']} bones have no source bone and stay at rest (often fingers/accessories).")
    action = (inspection.get("actions") or [{}])[0]
    result = dict(input=str(source), ok=not errors, errors=errors, warnings=warnings, fps=fps,
                  frames=int(round(action.get("frame_end", 0) - action.get("frame_start", 0))) + 1 if action else None,
                  duration_seconds=action.get("duration_seconds"),
                  armatures=[dict(name=a["name"], bones=a["bone_count"]) for a in inspection.get("armatures", [])],
                  suggested=dict(profile=best["profile"] if best else None, retarget=retarget, motion=motion, motion_reason=reason,
                                 vanilla_donor=donor),
                  profiles=matches[:5])
    emit(f"{source.name}: {result['frames']} frames at {fps} fps ({result['duration_seconds'] or 0:.2f} s)")
    if best:
        emit(f"Suggested: profile {best['profile']} ({best['match']}, {best.get('mapped')}/{best['bones']} bones), "
             f"retarget {'on' if retarget else 'off'}, motion {motion} ({reason})")
    for message in warnings:
        emit("Warning: " + message)
    for message in errors:
        emit("Problem: " + message)
    return result


def batch(folder, output, profile, overwrite=False, emit=print, recursive=False, **conversion_options):
    """Convert every FBX in a folder once; unchanged sources with a validated receipt are skipped."""
    folder, output = Path(folder).resolve(), Path(output).resolve()
    if not folder.is_dir():
        raise PipelineError(f"Source folder does not exist: {folder}")
    sources = sorted(p for p in (folder.rglob("*") if recursive else folder.glob("*"))
                     if p.suffix.lower() == ".fbx" and p.is_file() and ".fo4-animation-jobs" not in p.parts)
    corrections = conversion_options.get("corrections")
    try:
        correction_signature(corrections)
    except (OSError, ValueError) as error:
        raise PipelineError(f"Invalid corrections file {corrections}: {error}") from error
    results = []
    for index, source in enumerate(sources, 1):
        target = output / source.relative_to(folder).with_suffix(".hkx")
        emit(f"[{index}/{len(sources)}] {source.name}")
        if up_to_date(source, target, profile, conversion_options):
            results.append(dict(source=str(source), output=str(target), status="up-to-date"))
            emit("Up to date; skipped.")
            continue
        try:
            receipt = convert(source, target, profile, overwrite, emit, **conversion_options)
            results.append(dict(source=str(source), output=str(target), status="converted", motion=receipt["motion_mode"],
                                duration=receipt["animation"]["duration"]))
        except Exception as error:
            results.append(dict(source=str(source), output=str(target), status="failed", error=str(error)))
    output.mkdir(parents=True, exist_ok=True)
    summary = dict(folder=str(folder), output=str(output), profile=str(profile), results=results,
                   counts={s: sum(r["status"] == s for r in results) for s in ("converted", "up-to-date", "failed")})
    save_json(output / "batch-summary.json", summary)
    counts = summary["counts"]
    emit(f"Batch finished: {counts['converted']} converted, {counts['up-to-date']} up to date, {counts['failed']} failed. "
         f"Summary: {output / 'batch-summary.json'}")
    for item in results:
        if item["status"] == "failed":
            emit(f"FAILED {Path(item['source']).name}: {item['error'].splitlines()[0]}")
    return summary


def doctor(vendor=False, emit=print):
    """Check every configured tool and dependency, reporting all problems at once."""
    config = read_json(CONFIG)
    checks = []

    def add(name, status, detail):
        checks.append(dict(check=name, status=status, detail=str(detail)))

    if vendor:
        config = vendor_tools(config, emit)
    for key in REQUIRED_TOOLS:
        path = Path(config.get(key) or "")
        add(key, "ok" if path.is_file() else "error", path if path.is_file() else f"missing: {path}")
    for key in ("asset_cc", "java", "hkxpack", "authoring_rig", "behavior_resources"):
        if config.get(key):
            exists = Path(config[key]).exists()
            add(key, "ok" if exists else "warning", config[key] if exists else f"missing (only needed by optional features): {config[key]}")
    risky = [key for key in REQUIRED_TOOLS if "\\downloads\\" in str(config.get(key, "")).lower()]
    if risky:
        add("tool locations", "warning", f"{', '.join(risky)} live in Downloads; cleaning that folder breaks conversion. "
            "Run 'python pipeline.py doctor --vendor' to copy them into the pipeline's tools folder.")
    add("python", "ok" if sys.version_info >= (3, 11) else "error", sys.version.split()[0])
    if Path(config.get("blender", "")).is_file():
        try:
            version = subprocess.run([config["blender"], "--version"], capture_output=True, text=True, timeout=120,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.splitlines()
            add("blender version", "ok", version[0] if version else "unknown")
        except (OSError, subprocess.TimeoutExpired) as error:
            add("blender version", "error", error)
    if Path(config.get("pynifly_reader", "")).is_file():
        try:
            from validate_hkx import load_reader
            reader = load_reader(config["pynifly_reader"])
            missing = [n for n in ("load_fo4_animation", "_parse_hkx_sections") if not hasattr(reader, n)]
            add("pynifly reader", "error" if missing else "ok", f"lacks {missing}" if missing else "HKX decoder loads")
        except Exception as error:
            add("pynifly reader", "error", f"{type(error).__name__}: {error}")
    if Path(config.get("hko_template", "")).is_file():
        try:
            tree = ET.parse(config["hko_template"])
            for option in (("hctCreateSkeletonOptions", "rigNodes"), ("hctPlatformWriterOptions", "filename"),
                           ("hctSceneTransformOptions", "matrix"), ("hctCreateAnimationsOptions", "moveToOriginX")):
                if tree.find(f".//hkobject[@class='{option[0]}']/hkparam[@name='{option[1]}']") is None:
                    raise PipelineError(f"lacks {option[0]}.{option[1]}")
            if tree.find(".//hkobject[@class='hctFilterData'][@name='Spline Compression']") is None:
                raise PipelineError("lacks the Spline Compression filter")
            add("hko template", "ok", "filters present")
        except (ET.ParseError, PipelineError) as error:
            add("hko template", "error", error)
    from profiles_manager import list_profiles, validate_profile
    for profile in list_profiles():
        try:
            validate_profile(profile)
            add("profile " + profile["id"], "ok", f"{len(profile['bones'])} bones")
        except ValueError as error:
            add("profile " + profile["id"], "error", error)
    free = shutil.disk_usage(ROOT).free / 2**30
    add("free disk space", "ok" if free > 5 else "warning", f"{free:.1f} GB on {ROOT.anchor}")
    archive = game_directory() / "Data" / "Fallout4 - Animations.ba2"
    add("game data", "ok" if archive.is_file() else "warning", archive if archive.is_file() else f"not found: {archive} (preview/walk examples need it)")
    jobs = list(job_folders())
    if jobs:
        add("old job folders", "info", f"{len(jobs)} unreferenced conversion job folders; 'python pipeline.py clean' lists them")
    errors = [c for c in checks if c["status"] == "error"]
    for item in checks:
        if item["status"] != "ok":
            emit(f"{item['status'].upper()}: {item['check']}: {item['detail']}")
    emit("All required tools found." if not errors else f"{len(errors)} problem(s) block conversion.")
    return dict(ok=not errors, checks=checks)


def vendor_tools(config, emit=print):
    """Copy small tools kept in Downloads next to the pipeline and repoint config.json (backed up first)."""
    target_root = ROOT / "tools"
    changed = dict(config)
    for key, folder in (("fbx_importer", "FBXImporter"), ("hko_template", "hko")):
        source = Path(config.get(key) or "")
        if "\\downloads\\" not in str(source).lower() or not source.is_file():
            continue
        target = target_root / folder / source.name
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.is_file() or digest(target) != digest(source):
            shutil.copy2(source, target)
        changed[key] = str(target)
        emit(f"Copied {key} to {target}")
    if changed != config:
        backup = ROOT / "backups" / f"config-{time.strftime('%Y%m%d-%H%M%S')}.json"
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(CONFIG, backup)
        save_json(CONFIG, changed)
        emit(f"Updated {CONFIG}; previous settings saved to {backup}")
    return changed


def job_folders(roots=None, days=14):
    """Conversion job folders older than `days` that no current *.hkx.receipt.json references."""
    cutoff = time.time() - days * 86400
    for root in roots or (ROOT / "exports", ROOT / "test-output"):
        for jobs in Path(root).rglob(".fo4-animation-jobs"):
            if not jobs.is_dir() or jobs.is_symlink():
                continue
            referenced = set()
            for receipt in jobs.parent.glob("*.receipt.json"):
                try:
                    referenced.add(str(Path(read_json(receipt).get("work", "")).resolve()).lower())
                except (OSError, ValueError):
                    pass
            for job in jobs.iterdir():
                if (job.is_dir() and not job.is_symlink() and re.search(r"-[0-9a-f]{12}$", job.name)
                        and str(job.resolve()).lower() not in referenced and job.stat().st_mtime < cutoff):
                    yield job


def clean(roots=None, days=14, apply=False, emit=print):
    """List (or with apply=True delete) stale conversion job folders. Validated HKX files and their receipts stay."""
    jobs = list(job_folders(roots, days))
    size = sum(f.stat().st_size for job in jobs for f in job.rglob("*") if f.is_file())
    emit(f"{len(jobs)} job folders older than {days} days are not referenced by a receipt ({size / 2**20:.1f} MB).")
    if apply:
        for job in jobs:
            shutil.rmtree(job)
        emit(f"Deleted {len(jobs)} job folders.")
    elif jobs:
        emit("Nothing deleted. Re-run with --apply to remove them.")
    return dict(count=len(jobs), megabytes=round(size / 2**20, 1), deleted=bool(apply), folders=[str(j) for j in jobs])


def annotate(clip, events_file=None, add=(), footsteps=False, profile="human_third", loop=False,
             clear=False, output=None, emit=print):
    """List or edit a clip's annotations. Edits keep the existing events unless clear/events_file
    replaces them; the original is kept as CLIP.before-annotate.hkx when editing in place."""
    import hkx_annotations as notes
    clip = Path(clip).resolve()
    current = [e for e in notes.read_annotations(clip) if e["track"] == 0]
    if not (events_file or add or footsteps or clear):
        emit(f"{clip.name}: {notes.duration(clip):.3f} s, {len(current)} annotations")
        for event in current:
            emit(f"  {event['time']:8.4f}  {event['text']}")
        return current
    events = [] if clear or events_file else current
    if events_file:
        events = notes.load_events(events_file)
    events = notes.merge(events, [dict(time=float(t), text=x) for t, x in add])
    detected = []
    if footsteps:
        _, _, detected = clip_annotations(clip, clip, profile, profile_data(profile), False, True, loop)
        events = notes.merge(events, detected)
    target = Path(output).resolve() if output else clip
    if target == clip:
        backup = clip.with_name(clip.stem + ".before-annotate.hkx")
        if not backup.exists():
            shutil.copy2(clip, backup)
            emit(f"Original kept: {backup}")
    edited = digest(clip)
    try:
        written = notes.write_annotations(clip, events, target)
    except notes.AnnotationError as error:
        raise PipelineError(str(error)) from error
    emit(f"Wrote {len(written)} annotations to {target}")
    sync_receipt(target, edited, [e for e in written if e["track"] == 0], len(notes.merge(detected)), emit)
    return written


def sync_receipt(target, edited, events, detected, emit=print):
    """After annotate: point target's validated receipt at the edited bytes so batch keeps skipping it
    (annotation_inputs stay those of the source). A receipt for other bytes is left alone."""
    path = target.with_suffix(".hkx.receipt.json")
    if not path.is_file():
        return
    try:
        receipt = read_json(path)
    except (OSError, ValueError):
        receipt = None
    if not isinstance(receipt, dict) or receipt.get("status") != "validated" or receipt.get("output_sha256") != edited:
        emit(f"Warning: {path.name} does not describe the clip that was edited; left unchanged. "
             f"Batch will treat {target.name} as changed.")
        return
    events = [dict(time=e["time"], text=e["text"]) for e in events]
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    receipt.setdefault("annotation_edits", []).append(
        dict(utc=now, previous_output_sha256=edited, output_sha256=digest(target), events=len(events)))
    receipt.update(output_sha256=digest(target), annotations={
        "source": "annotate", "authored": len(events) - detected, "detected_footsteps": detected,
        "events": events, "in_game_verified": False})
    save_json(path, receipt)
    emit(f"Updated {path.name}; batch keeps this edited clip while the source FBX is unchanged.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("convert", "watch", "batch"):
        command = commands.add_parser(name)
        command.add_argument("source", type=Path)
        command.add_argument("output", type=Path)
        command.add_argument("--profile", default="human_third",help='Installed profile identifier or explicit profile JSON path')
        command.add_argument("--overwrite", action="store_true", help="Back up previous HKX before replacing")
        command.add_argument("--motion", choices=MOTION_MODES, default="in_place",
                             help="auto picks in_place/planar/full from the source's Root travel")
        command.add_argument("--retarget", action="store_true", help="Bake source animation onto the target skeleton")
        command.add_argument("--mapping", type=Path, help="Optional explicit target-to-source bone mapping JSON")
        command.add_argument("--translation-scale", default="auto")
        command.add_argument("--legacy-timing", action="store_true",
                             help="Skip FBXImporter frame compensation (previous behaviour: final frame dropped)")
        command.add_argument("--annotations", type=Path,
                             help="Events JSON (default: SOURCE.annotations.json beside each FBX when present)")
        command.add_argument("--footsteps", action="store_true", help="Add footstep events detected from foot contacts")
        command.add_argument("--loop", action="store_true", help="Treat clips as loops when detecting footsteps")
        command.add_argument('--corrections',type=Path,help='Optional contact-lock / local rotation correction JSON')
        if name == "batch":
            command.add_argument("--recursive", action="store_true", help="Include subfolders; output mirrors them")
    command = commands.add_parser("annotate", help="List, add or replace a clip's annotation events")
    command.add_argument("clip", type=Path)
    command.add_argument("--set", dest="events_file", type=Path, help="Replace events with this JSON")
    command.add_argument("--add", nargs=2, action="append", default=[], metavar=("SECONDS", "TEXT"))
    command.add_argument("--footsteps", action="store_true", help="Add detected footstep events")
    command.add_argument("--profile", default="human_third", help="Skeleton profile for footstep detection")
    command.add_argument("--loop", action="store_true")
    command.add_argument("--clear", action="store_true", help="Start from no events")
    command.add_argument("--output", type=Path, help="Write here instead of editing the clip in place")
    command = commands.add_parser("check", help="Inspect an FBX and suggest profile, retargeting and motion mode")
    command.add_argument("source", type=Path)
    command.add_argument("--json", action="store_true")
    command = commands.add_parser("mapping", help="Write an editable target->source bone map for a non-matching rig")
    command.add_argument("source", type=Path)
    command.add_argument("--profile", required=True)
    command.add_argument("--output", type=Path)
    command = commands.add_parser("doctor", help="Check tools, dependencies and profiles")
    command.add_argument("--vendor", action="store_true", help="Copy tools kept in Downloads into tools/ and update config.json")
    command.add_argument("--json", action="store_true")
    command = commands.add_parser("clean", help="List or delete stale conversion job folders")
    command.add_argument("folders", type=Path, nargs="*", help="Output folders to scan (default: exports and test-output)")
    command.add_argument("--days", type=float, default=14)
    command.add_argument("--apply", action="store_true", help="Delete instead of only listing")
    command = commands.add_parser('capture', help='Local video or 33-landmark JSON to a native human HKX')
    command.add_argument('source',type=Path);command.add_argument('output',type=Path)
    command.add_argument('--model',type=Path,help='Installed MediaPipe Pose Landmarker .task; never downloaded automatically')
    command.add_argument('--fps',type=int,choices=FRAME_RATES,default=30);command.add_argument('--overwrite',action='store_true');command.add_argument('--preview',action='store_true');command.add_argument('--corrections',type=Path,help='Optional existing contact/foot-lock settings JSON')
    args = parser.parse_args()
    try:
        if args.command == 'capture':
            from capture import capture
            print(json.dumps(capture(args.source,args.output,args.model,args.fps,args.overwrite,args.preview,corrections=args.corrections),indent=2))
            return 0
        if args.command == "doctor":
            result = doctor(args.vendor, emit=(lambda _: None) if args.json else print)
            if args.json:
                print(json.dumps(result, indent=2))
            return 0 if result["ok"] else 1
        if args.command == "check":
            result = check(args.source, emit=(lambda _: None) if args.json else print)
            if args.json:
                print(json.dumps(result, indent=2))
            return 0 if result["ok"] else 1
        if args.command == "mapping":
            mapping_template(args.source, args.profile, args.output)
            return 0
        if args.command == "clean":
            clean(args.folders or None, args.days, args.apply)
            return 0
        if args.command == "annotate":
            annotate(args.clip, args.events_file, args.add, args.footsteps, args.profile, args.loop, args.clear, args.output)
            return 0
        options = dict(motion=args.motion, retarget=args.retarget, mapping=args.mapping,
                       translation_scale=args.translation_scale, timing="legacy" if args.legacy_timing else "exact",
                       annotations=args.annotations, footsteps=args.footsteps, loop=args.loop,corrections=args.corrections)
        if args.command == "convert":
            convert(args.source, args.output, args.profile, args.overwrite, **options)
        elif args.command == "batch":
            summary = batch(args.source, args.output, args.profile, args.overwrite, recursive=args.recursive, **options)
            return 1 if summary["counts"]["failed"] else 0
        else:
            watch(args.source, args.output, args.profile, args.overwrite, **options)
    except (PipelineError, OSError, ValueError) as error:
        print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
