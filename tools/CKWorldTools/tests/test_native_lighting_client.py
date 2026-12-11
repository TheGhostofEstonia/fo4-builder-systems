"""Protocol fixtures only: never attach to, start, or send input to CK."""
import copy
import json
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest

from lighting_lab.native_client import FIELDS, WIRE, NativeLightingClient, NativeLightingError, validate_snapshot


def snapshot(sequence=1, *, enabled=False, light=True):
    return {
        "version": 1, "transport_version": 1, "pid": 12345,
        "request_sequence": sequence, "snapshot_token": f"{sequence:016x}",
        "history": {"enabled": enabled, "undo_count": 1 if enabled else 0, "redo_count": 0, "revision": 7},
        "dialogs": [{"kind": "light", "dialog_token": f"{sequence + 500:016x}", "title": "Light: test", "editor_id": "CKWTestLight",
                     "fields": {k: "256" if k == "radius" else "1" for k in FIELDS},
                     "editable_fields": {k: True for k in FIELDS}, "undo_fields": {k: k == "radius" for k in FIELDS}}] if light else [],
    }


class BridgeFixture:
    def __init__(self, root, **kwargs):
        self.root = Path(root)
        self.folder = self.root / "Logs" / "CKWorldTools"
        self.folder.mkdir(parents=True)
        self.launcher = self.root / "CKWorldTools.exe"
        self.launcher.touch()
        self.data = snapshot(**kwargs)
        self.calls = []
        self.requests = []
        self.status = 1
        self.silent = False
        self.write()

    def write(self):
        (self.folder / "lighting_snapshot.json").write_text(json.dumps(self.data), encoding="utf-8")

    def renew(self):
        self.data["request_sequence"] += 1
        self.data["snapshot_token"] = f"{self.data['request_sequence']:016x}"
        for dialog in self.data["dialogs"]:
            dialog["dialog_token"] = f"{self.data['request_sequence'] + 500:016x}"
        self.write()

    def run(self, arguments, **options):
        self.calls.append((arguments, options))
        if self.silent:
            return subprocess.CompletedProcess(arguments, 0, "", "")
        if arguments[1] == "--lighting-snapshot":
            self.renew()
        elif arguments[1] == "--lighting-command":
            values = WIRE.unpack(bytes.fromhex(arguments[2]))
            self.requests.append(values)
            size, version, pid, sequence, token, dialog, op, field, revision, request_id, expected, value = values
            assert size == 316 and version == 1 and pid == self.data["pid"]
            assert sequence == self.data["request_sequence"] and token == int(self.data["snapshot_token"], 16)
            expected = expected.decode("utf-16le").split("\0", 1)[0]
            value = value.decode("utf-16le").split("\0", 1)[0]
            if op in (1, 2):
                target = self.data["dialogs"][0]
                assert dialog == int(target["dialog_token"], 16)
                name = next(k for k, v in FIELDS.items() if v[0] == field)
                assert expected == target["fields"][name]
                if self.status == 1:
                    target["fields"][name] = value if op == 1 else "256"
            else:
                assert not dialog and not field and not expected and not value and revision == 7
            self.renew()
            result = {"version": 1, "pid": pid, "request_id": f"{request_id:016x}", "status": self.status, "snapshot_sequence": self.data["request_sequence"]}
            (self.folder / f"lighting_result_{pid}_{request_id:016x}.json").write_text(json.dumps(result), encoding="utf-8")
        else:
            raise AssertionError("Unapproved launcher argument")
        return subprocess.CompletedProcess(arguments, 0, "", "")


class NativeClientTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.bridge = BridgeFixture(self.temp.name)
        self.client = NativeLightingClient(self.temp.name, runner=self.bridge.run, timeout=0.05)

    def test_exact_wire_and_separate_text_undo(self):
        data = self.client.refresh()
        old = copy.deepcopy(data)
        result = self.client.edit_text(data["dialogs"][0]["dialog_token"], "radius", "512")
        self.assertEqual(result["dialogs"][0]["fields"]["radius"], "512")
        self.assertEqual(self.bridge.requests[0][6:8], (1, 1))
        self.assertEqual(len(self.bridge.calls[-1][0][2]), 632)
        self.assertFalse(self.bridge.calls[-1][1]["shell"])
        self.assertEqual(self.bridge.calls[-1][0][1], "--lighting-command")
        self.assertEqual(self.bridge.requests[0][2:5], (12345, old["request_sequence"], int(old["snapshot_token"], 16)))
        result = self.client.undo_text(result["dialogs"][0]["dialog_token"], "radius")
        self.assertEqual(self.bridge.requests[-1][6], 2)
        self.assertEqual(result["dialogs"][0]["fields"]["radius"], "256")

    def test_old_dialog_tokens_and_arbitrary_fields_never_send(self):
        data = self.client.refresh()
        self.client.refresh()
        before = len(self.bridge.calls)
        with self.assertRaises(NativeLightingError):
            self.client.edit_text(data["dialogs"][0]["dialog_token"], "radius", "512")
        with self.assertRaises(NativeLightingError):
            self.client.edit_text("0000000000000001", 5058, "512")
        self.assertEqual(len(self.bridge.calls), before)

    def test_invalid_numeric_values_do_not_send(self):
        data = self.client.refresh()
        token = data["dialogs"][0]["dialog_token"]
        before = len(self.bridge.calls)
        for field, value in (("radius", "1e3"), ("radius", "-1"), ("red", "256"), ("fov", "181"), ("fade", "nan"), ("fade", "inf"), ("fade", "1; calc"), ("fade", "1\0"), ("fade", "1" * 65)):
            with self.subTest(field=field, value=value), self.assertRaises(NativeLightingError):
                self.client.edit_text(token, field, value)
        self.assertEqual(len(self.bridge.calls), before)

    def test_record_history_defaults_off_and_requires_closed_dialogs(self):
        self.client.refresh()
        before = len(self.bridge.calls)
        with self.assertRaisesRegex(NativeLightingError, "disabled"):
            self.client.record_undo()
        self.bridge.data["history"]["enabled"] = True
        self.bridge.data["history"]["undo_count"] = 1
        self.client.refresh()
        with self.assertRaisesRegex(NativeLightingError, "Close native Light"):
            self.client.record_undo()
        self.bridge.data["dialogs"] = []
        self.client.refresh()
        self.client.record_undo()
        self.assertEqual(self.bridge.requests[-1][6:9], (3, 0, 7))
        self.assertEqual(len(self.bridge.calls), before + 3)
        self.bridge.data["history"]["redo_count"] = 1
        self.client.refresh()
        self.client.record_redo()
        self.assertEqual(self.bridge.requests[-1][6], 4)

    def test_server_stale_rejection_returns_new_snapshot_and_never_retries(self):
        data = self.client.refresh()
        self.bridge.status = 6
        with self.assertRaises(NativeLightingError) as failure:
            self.client.edit_text(data["dialogs"][0]["dialog_token"], "radius", "512")
        self.assertEqual(failure.exception.status, 6)
        self.assertEqual(len(self.bridge.requests), 1)
        self.assertGreater(self.client.snapshot["request_sequence"], data["request_sequence"])

    def test_uncertain_timeout_consumes_snapshot(self):
        data = self.client.refresh()
        self.bridge.silent = True
        with self.assertRaisesRegex(NativeLightingError, "queued"):
            self.client.edit_text(data["dialogs"][0]["dialog_token"], "radius", "512")
        self.assertIsNone(self.client.snapshot)
        before = len(self.bridge.calls)
        with self.assertRaisesRegex(NativeLightingError, "fresh"):
            self.client.edit_text(data["dialogs"][0]["dialog_token"], "radius", "512")
        self.assertEqual(len(self.bridge.calls), before)

    def test_public_snapshot_copy_cannot_change_expected_text(self):
        data = self.client.refresh()
        data["pid"] = 999
        data["dialogs"][0]["fields"]["radius"] = "malicious"
        current = self.client.snapshot
        self.assertEqual(current["pid"], 12345)
        self.assertEqual(current["dialogs"][0]["fields"]["radius"], "256")

    def test_missing_or_old_bridge_protocol_refused(self):
        for changes in ({"transport_version": 0}, {"pid": True}, {"snapshot_token": "00"}):
            data = snapshot()
            data.update(changes)
            with self.assertRaises(NativeLightingError):
                validate_snapshot(data)
        data = snapshot()
        del data["dialogs"][0]["editable_fields"]["radius"]
        with self.assertRaises(NativeLightingError):
            validate_snapshot(data)

    def test_missing_launcher_does_not_start_any_process(self):
        self.bridge.launcher.unlink()
        with self.assertRaisesRegex(NativeLightingError, "missing"):
            self.client.refresh()
        self.assertEqual(self.bridge.calls, [])


class NativePageTests(unittest.TestCase):
    def test_page_status_and_separate_undo_controls(self):
        import tkinter as tk
        from lighting_lab.native_ui import NativeLightingPage
        root = tk.Tk()
        root.withdraw()
        try:
            page = NativeLightingPage(root, "C:/unused-test-root", client=object())
            self.assertFalse(page.busy)
            with self.assertRaises(AttributeError):
                page.busy = True
            page._show_snapshot(snapshot())
            self.assertIn("off (default)", page.capability.get())
            self.assertEqual(str(page.edit_button["state"]), "normal")
            self.assertEqual(str(page.text_undo_button["state"]), "normal")
            self.assertEqual(str(page.record_undo_button["state"]), "disabled")
            page._show_snapshot(snapshot(enabled=True, light=False))
            self.assertEqual(str(page.record_undo_button["state"]), "normal")
            self.assertEqual(str(page.text_undo_button["state"]), "disabled")
            page._show_snapshot(None)
            self.assertEqual(str(page.edit_button["state"]), "disabled")
            page.destroy()
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main()
