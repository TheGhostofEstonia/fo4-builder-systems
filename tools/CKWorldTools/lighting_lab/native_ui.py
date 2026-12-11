"""Embeddable Lighting Lab page. It never launches or closes Creation Kit."""
from __future__ import annotations

import queue
import threading
import tkinter as tk
from tkinter import ttk

from .native_client import FIELDS, NativeLightingClient


class NativeLightingPage(ttk.Frame):
    def __init__(self, parent, game_root, launcher=None, *, client=None):
        super().__init__(parent, padding=10)
        self.client = client or NativeLightingClient(game_root, launcher)
        self._snapshot = None
        self._lights = []
        self._busy = False
        self._closed = False
        self._results = queue.Queue()
        self._poll_id = None
        self.status = tk.StringVar(value="Open Creation Kit, then request a fresh snapshot.")
        self.capability = tk.StringVar(value="Native record history: off by default. Capability has not been queried.")
        self.dialog_name = tk.StringVar()
        self.value = tk.StringVar()

        toolbar = ttk.Frame(self)
        toolbar.pack(fill="x")
        self.refresh_button = ttk.Button(toolbar, text="Request fresh native snapshot", command=self.refresh)
        self.refresh_button.pack(side="left")
        ttk.Label(toolbar, textvariable=self.capability, wraplength=550).pack(side="left", padx=12)
        ttk.Label(self, textvariable=self.status, wraplength=760).pack(fill="x", pady=(8, 6))

        selection = ttk.LabelFrame(self, text="Native Cell View selection and open Reference dialogs", padding=6)
        selection.pack(fill="x", pady=5)
        self.selection = tk.Text(selection, height=3, wrap="word", state="disabled")
        self.selection.pack(fill="x")
        ttk.Label(selection, text="Selection comes from CK's Cell View rows. Open a Light base-form dialog in CK to inspect its unsaved values.", wraplength=760).pack(anchor="w", pady=(4, 0))

        fields = ttk.LabelFrame(self, text="Unsaved text in an open native Light dialog", padding=6)
        fields.pack(fill="both", expand=True, pady=5)
        self.dialogs = ttk.Combobox(fields, textvariable=self.dialog_name, state="disabled")
        self.dialogs.pack(fill="x", pady=(0, 5))
        self.dialogs.bind("<<ComboboxSelected>>", self._show_dialog)
        self.fields = ttk.Treeview(fields, columns=("value", "editable", "undo"), show="tree headings", height=5, selectmode="browse")
        self.fields.heading("#0", text="Field")
        self.fields.heading("value", text="Current native text")
        self.fields.heading("editable", text="Editable")
        self.fields.heading("undo", text="Text undo")
        self.fields.column("#0", width=210)
        self.fields.column("value", width=160)
        self.fields.column("editable", width=80)
        self.fields.column("undo", width=80)
        self.fields.pack(fill="both", expand=True)
        self.fields.bind("<<TreeviewSelect>>", self._choose_field)
        edit = ttk.Frame(fields)
        edit.pack(fill="x", pady=6)
        ttk.Label(edit, text="New numeric text:").pack(side="left")
        self.entry = ttk.Entry(edit, textvariable=self.value, width=22, state="disabled")
        self.entry.pack(side="left", padx=6)
        self.edit_button = ttk.Button(edit, text="Set unsaved value", command=self.edit_text, state="disabled")
        self.edit_button.pack(side="left", padx=3)
        self.text_undo_button = ttk.Button(edit, text="Undo this text", command=self.undo_text, state="disabled")
        self.text_undo_button.pack(side="left", padx=3)
        ttk.Label(fields, text="These actions edit the open field and use its real text undo buffer. CK's native OK/Apply commits the Light record. Cancel in CK discards pending dialog edits. A changed field or stale dialog is refused.", wraplength=760).pack(anchor="w")

        records = ttk.LabelFrame(self, text="Committed Lighting record history — experimental", padding=6)
        records.pack(fill="x", pady=5)
        self.record_undo_button = ttk.Button(records, text="Lighting record undo", command=self.record_undo, state="disabled")
        self.record_undo_button.pack(side="left", padx=(0, 6))
        self.record_redo_button = ttk.Button(records, text="Lighting record redo", command=self.record_redo, state="disabled")
        self.record_redo_button.pack(side="left", padx=(0, 8))
        ttk.Label(records, text="Separate from text undo and CK Ctrl+Z. Disabled by default; native copy/compare history requires an explicitly enabled, matching CK build. Close Light dialogs and refresh before use. Live acceptance is still required.", wraplength=520).pack(side="left")
        self.bind("<Destroy>", self._destroyed, add=True)

    @property
    def busy(self):
        """The owner must wait while a queued native request may still complete."""
        return self._busy

    def _destroyed(self, event):
        if event.widget is self:
            self._closed = True
            if self._poll_id is not None:
                self.after_cancel(self._poll_id)
                self._poll_id = None

    def _dialog(self):
        index = self.dialogs.current()
        return self._lights[index] if 0 <= index < len(self._lights) else None

    def _field(self):
        rows = self.fields.selection()
        return rows[0] if rows and rows[0] in FIELDS else None

    def _controls(self):
        self.refresh_button.configure(state="disabled" if self._busy else "normal")
        self.dialogs.configure(state="readonly" if self._lights and not self._busy else "disabled")
        dialog, field = self._dialog(), self._field()
        editable = bool(not self._busy and self._snapshot and dialog and field and int(dialog["dialog_token"], 16) and dialog["editable_fields"][field])
        self.entry.configure(state="normal" if editable else "disabled")
        self.edit_button.configure(state="normal" if editable else "disabled")
        self.text_undo_button.configure(state="normal" if editable and dialog["undo_fields"][field] else "disabled")
        history = self._snapshot["history"] if self._snapshot else {}
        record = not self._busy and history.get("enabled") and not self._lights
        self.record_undo_button.configure(state="normal" if record and history.get("undo_count") else "disabled")
        self.record_redo_button.configure(state="normal" if record and history.get("redo_count") else "disabled")

    def _show_dialog(self, _event=None):
        old = self._field()
        self.fields.delete(*self.fields.get_children())
        dialog = self._dialog()
        if dialog:
            for field in FIELDS:
                self.fields.insert("", "end", iid=field, text=field.replace("_", " "), values=(dialog["fields"][field], "Yes" if dialog["editable_fields"][field] else "No", "Yes" if dialog["undo_fields"][field] else "No"))
            self.fields.selection_set(old if old in FIELDS else next(iter(FIELDS)))
        self._choose_field()

    def _choose_field(self, _event=None):
        dialog, field = self._dialog(), self._field()
        self.value.set(dialog["fields"][field] if dialog and field else "")
        self._controls()

    def _show_snapshot(self, snapshot):
        old = self._dialog()
        old_identity = (old.get("editor_id"), old["title"]) if old else None
        self._snapshot = snapshot
        self._lights = [dialog for dialog in snapshot["dialogs"] if dialog["kind"] == "light"] if snapshot else []
        self.dialogs.configure(values=[f"{d.get('editor_id') or '(unnamed)'} — {d['title']}" for d in self._lights])
        if self._lights:
            index = next((i for i, d in enumerate(self._lights) if (d.get("editor_id"), d["title"]) == old_identity), 0)
            self.dialogs.current(index)
        else:
            self.dialog_name.set("")
        lines = []
        if snapshot:
            history = snapshot["history"]
            mode = "enabled for this process; live acceptance pending" if history["enabled"] else "off (default), or exact-build checks refused it"
            self.capability.set(f"Native record history: {mode}. Undo {history['undo_count']}; redo {history['redo_count']}.")
            for dialog in snapshot["dialogs"]:
                if dialog["kind"] == "cell_view":
                    for row in dialog.get("selected_rows", []):
                        lines.append(" | ".join(f"{key}: {value}" for key, value in row.items()))
                    if dialog.get("selection_truncated"):
                        lines.append("Selection is truncated; narrow the Cell View selection.")
                elif dialog["kind"] == "reference":
                    lines.append(f"Reference {dialog.get('editor_id', '')}: {dialog.get('reference_id', '')} | base: {dialog.get('base', '')}")
        else:
            self.capability.set("Fresh snapshot required. Native record history is off by default.")
        self.selection.configure(state="normal")
        self.selection.delete("1.0", "end")
        self.selection.insert("1.0", "\n".join(lines) or "No selected Cell View rows or open Reference dialog in this snapshot.")
        self.selection.configure(state="disabled")
        self._show_dialog()

    def _submit(self, action, message):
        if self._busy or self._closed:
            return
        self._busy = True
        self.status.set(message)
        self._controls()

        def work():
            try:
                self._results.put((action(), None))
            except Exception as error:
                self._results.put((self.client.snapshot, str(error)))

        threading.Thread(target=work, name="CK native lighting request", daemon=True).start()
        self._poll_id = self.after(40, self._poll)

    def _poll(self):
        self._poll_id = None
        if self._closed:
            return
        try:
            snapshot, error = self._results.get_nowait()
        except queue.Empty:
            self._poll_id = self.after(40, self._poll)
            return
        self._busy = False
        self._show_snapshot(snapshot)
        self.status.set(error or f"Fresh CK snapshot: process {snapshot['pid']}, request {snapshot['request_sequence']}. Review the current values before editing.")
        self._controls()

    def refresh(self):
        self._submit(self.client.refresh, "Requesting a fresh snapshot from the existing CK UI thread…")

    def edit_text(self):
        dialog, field = self._dialog(), self._field()
        if dialog and field:
            token, value = dialog["dialog_token"], self.value.get()
            self._submit(lambda: self.client.edit_text(token, field, value), "Checking the captured field and setting its unsaved numeric text…")

    def undo_text(self):
        dialog, field = self._dialog(), self._field()
        if dialog and field:
            token = dialog["dialog_token"]
            self._submit(lambda: self.client.undo_text(token, field), "Checking the captured field and undoing its uncommitted text…")

    def record_undo(self):
        self._submit(self.client.record_undo, "Checking committed Lighting history before native record undo…")

    def record_redo(self):
        self._submit(self.client.record_redo, "Checking committed Lighting history before native record redo…")
