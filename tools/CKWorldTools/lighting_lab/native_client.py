"""Fixed-protocol client for the already running, local Creation Kit bridge.

No window handles, Windows messages, record addresses, settings, or arbitrary
commands cross this boundary. Every mutation consumes its captured snapshot.
"""
from __future__ import annotations

import copy
import json
import math
import os
from pathlib import Path
import re
import secrets
import struct
import subprocess
import threading
import time

FIELDS = {
    "radius": (1, True, 4294967295),
    "fov": (2, False, 180),
    "falloff_exponent": (3, False, 1e6),
    "fade": (4, False, 1e6),
    "red": (5, True, 255),
    "green": (6, True, 255),
    "blue": (7, True, 255),
    "volumetric_intensity": (8, False, 1e6),
    "near_clip": (9, False, 1e7),
}
WIRE = struct.Struct("<IIIIQQIIQQ130s130s")
TOKEN = re.compile(r"[0-9a-f]{16}\Z")
STATUSES = {
    2: "The request did not execute on CK's UI thread.",
    3: "The native host or experimental record history is unavailable.",
    4: "The native Light dialog is no longer valid.",
    5: "This field is unavailable or read only in the native dialog.",
    6: "The snapshot or field changed. Review a fresh snapshot before editing.",
    7: "The numeric value is outside this native field's supported range.",
    8: "There is no undo entry for this operation.",
    9: "CK rejected the request; close pending Light dialogs before record undo.",
    10: "The native snapshot buffer was too small.",
    11: "CK's built-in record undo has not been verified for this operation.",
    12: "Native record rollback failed. History was disabled. Do not save this trial; preserve native.log.",
}


class NativeLightingError(RuntimeError):
    def __init__(self, message: str, *, status: int | None = None):
        super().__init__(message)
        self.status = status


def _uint(value, bits=32):
    return type(value) is int and 0 <= value < (1 << bits)


def _token(value, *, zero=False):
    return isinstance(value, str) and TOKEN.fullmatch(value) and (zero or int(value, 16))


def validate_snapshot(data):
    if not isinstance(data, dict) or data.get("transport_version") != 1 or data.get("version") != 1:
        raise NativeLightingError("The bridge snapshot protocol is unavailable. Install the matching bridge and restart CK.")
    if not _uint(data.get("pid")) or not data["pid"] or not _uint(data.get("request_sequence")) or not data["request_sequence"] or not _token(data.get("snapshot_token")):
        raise NativeLightingError("The native snapshot has invalid process or session identity.")
    dialogs, history = data.get("dialogs"), data.get("history")
    if not isinstance(dialogs, list) or len(dialogs) > 1024 or not isinstance(history, dict):
        raise NativeLightingError("The native snapshot is incomplete.")
    if type(history.get("enabled")) is not bool or any(not _uint(history.get(k), 64) for k in ("undo_count", "redo_count", "revision")):
        raise NativeLightingError("The native history capability is invalid.")
    seen = set()
    for dialog in dialogs:
        if not isinstance(dialog, dict) or dialog.get("kind") not in ("light", "reference", "cell_view") or not isinstance(dialog.get("title"), str):
            raise NativeLightingError("The native dialog inventory is invalid.")
        if dialog["kind"] == "light":
            token = dialog.get("dialog_token")
            if not _token(token, zero=True) or (int(token, 16) and token in seen):
                raise NativeLightingError("The native dialog token is invalid.")
            seen.add(token)
            for key in ("fields", "editable_fields", "undo_fields"):
                if not isinstance(dialog.get(key), dict) or any(field not in dialog[key] for field in FIELDS):
                    raise NativeLightingError("The native field inventory is incomplete.")
            if any(not isinstance(dialog["fields"][k], str) for k in FIELDS) or any(type(dialog[key][k]) is not bool for key in ("editable_fields", "undo_fields") for k in FIELDS):
                raise NativeLightingError("The native field inventory has invalid types.")
    return data


def _text(value):
    if not isinstance(value, str) or "\0" in value:
        raise NativeLightingError("Native text must be a string without NUL characters.")
    try:
        encoded = value.encode("utf-16le")
    except UnicodeEncodeError as error:
        raise NativeLightingError("Native text contains an invalid Unicode character.") from error
    if len(encoded) > 128:
        raise NativeLightingError("Native text is limited to 64 UTF-16 characters.")
    return encoded.ljust(130, b"\0")


def _numeric(field, value):
    if field not in FIELDS:
        raise NativeLightingError("Choose one of the supported native Light fields.")
    _text(value)
    _, integral, maximum = FIELDS[field]
    if integral and not re.fullmatch(r"[0-9]+", value):
        raise NativeLightingError("This native field requires decimal digits.")
    if not integral and not re.fullmatch(r"\+?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", value):
        raise NativeLightingError("Enter a nonnegative decimal number, optionally using an exponent.")
    try:
        number = float(value)
    except ValueError as error:
        raise NativeLightingError("Enter a finite numeric value.") from error
    if not math.isfinite(number) or not 0 <= number <= maximum:
        raise NativeLightingError(f"The value must be between 0 and {maximum:g}.")


class NativeLightingClient:
    def __init__(self, game_root, launcher=None, *, runner=subprocess.run, timeout=8.0):
        self.game_root = Path(game_root).resolve()
        self.launcher = Path(launcher).resolve() if launcher else self.game_root / "CKWorldTools.exe"
        self.folder = self.game_root / "Logs" / "CKWorldTools"
        self.snapshot_path = self.folder / "lighting_snapshot.json"
        self.runner, self.timeout = runner, timeout
        self._snapshot = None
        self._lock = threading.Lock()

    @property
    def snapshot(self):
        with self._lock:
            return copy.deepcopy(self._snapshot)

    def _read(self, path):
        try:
            if path.stat().st_size > 2 * 1024 * 1024:
                return None
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def _run(self, arguments):
        if not self.launcher.is_file():
            raise NativeLightingError("The CKWorldTools launcher is missing. Install the matching native bridge first.")
        try:
            result = self.runner([str(self.launcher), *arguments], cwd=str(self.game_root), shell=False,
                                 capture_output=True, text=True, timeout=self.timeout,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise NativeLightingError("The native request did not finish. Its result is uncertain; refresh and review before another edit.") from error
        if result.returncode:
            raise NativeLightingError((result.stderr or "The existing Creation Kit bridge refused this request.").strip())

    def _wait(self, path, accept):
        deadline = time.monotonic() + self.timeout
        while True:
            data = self._read(path)
            if data is not None and accept(data):
                return data
            if time.monotonic() >= deadline:
                raise NativeLightingError("CK has not returned a matching result. The request may still be queued; refresh and review before another edit.")
            time.sleep(0.04)

    @staticmethod
    def _identity(data):
        return (data.get("pid"), data.get("request_sequence"), data.get("snapshot_token")) if isinstance(data, dict) else None

    def refresh(self):
        with self._lock:
            old = self._identity(self._read(self.snapshot_path))
            self._snapshot = None
            self._run(["--lighting-snapshot"])
            data = self._wait(self.snapshot_path, lambda value: self._identity(value) != old)
            self._snapshot = copy.deepcopy(validate_snapshot(data))
            return copy.deepcopy(self._snapshot)

    def _command(self, operation, dialog_token=None, field=None, value=""):
        with self._lock:
            snapshot = self._snapshot
            if snapshot is None:
                raise NativeLightingError("Request a fresh native snapshot before editing.")
            validate_snapshot(snapshot)
            expected, field_id, dialog_id = "", 0, 0
            if operation in (1, 2):
                if field not in FIELDS:
                    raise NativeLightingError("Choose a supported native Light field.")
                dialog = next((d for d in snapshot["dialogs"] if d["kind"] == "light" and d["dialog_token"] == dialog_token), None)
                if dialog is None or not _token(dialog_token):
                    raise NativeLightingError("The Light dialog is absent or stale. Request a fresh snapshot.")
                if not dialog["editable_fields"][field]:
                    raise NativeLightingError("This field is read only in the native dialog.")
                if operation == 1:
                    _numeric(field, value)
                elif not dialog["undo_fields"][field]:
                    raise NativeLightingError("This field has no uncommitted text undo.")
                expected = dialog["fields"][field]
                field_id, dialog_id = FIELDS[field][0], int(dialog_token, 16)
            elif operation in (3, 4):
                history = snapshot["history"]
                if not history["enabled"]:
                    raise NativeLightingError("Experimental native record history is disabled (the default).")
                if any(d["kind"] == "light" for d in snapshot["dialogs"]):
                    raise NativeLightingError("Close native Light dialogs, then refresh before committed record undo or redo.")
                if not history["redo_count" if operation == 4 else "undo_count"]:
                    raise NativeLightingError("There is no committed Lighting history entry for this operation.")
            else:
                raise NativeLightingError("Unsupported native lighting operation.")
            request_id = secrets.randbits(64) or 1
            wire = WIRE.pack(WIRE.size, 1, snapshot["pid"], snapshot["request_sequence"],
                             int(snapshot["snapshot_token"], 16), dialog_id, operation, field_id,
                             snapshot["history"]["revision"], request_id, _text(expected), _text(value))
            # A queued write is never automatically retried, even after timeout.
            self._snapshot = None
            self._run(["--lighting-command", wire.hex()])
            result_path = self.folder / f"lighting_result_{snapshot['pid']}_{request_id:016x}.json"
            result = self._wait(result_path, lambda r: isinstance(r, dict) and r.get("version") == 1 and r.get("pid") == snapshot["pid"] and r.get("request_id") == f"{request_id:016x}")
            sequence = result.get("snapshot_sequence")
            if _uint(sequence) and sequence:
                data = self._wait(self.snapshot_path, lambda r: isinstance(r, dict) and r.get("pid") == snapshot["pid"] and _uint(r.get("request_sequence")) and r["request_sequence"] >= sequence)
                self._snapshot = copy.deepcopy(validate_snapshot(data))
            status = result.get("status")
            if type(status) is not int or status != 1:
                raise NativeLightingError(STATUSES.get(status, "The native bridge returned an unknown failure."), status=status)
            if self._snapshot is None:
                raise NativeLightingError("The operation completed, but a fresh snapshot is unavailable. Refresh before editing again.")
            return copy.deepcopy(self._snapshot)

    def edit_text(self, dialog_token, field, value):
        return self._command(1, dialog_token, field, value)

    def undo_text(self, dialog_token, field):
        return self._command(2, dialog_token, field)

    def record_undo(self):
        return self._command(3)

    def record_redo(self):
        return self._command(4)
