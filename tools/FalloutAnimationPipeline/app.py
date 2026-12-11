"""Small desktop front end for the Fallout animation pipeline."""
from pathlib import Path
import os
import queue
import subprocess
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import pipeline


class Application:
    def __init__(self, root):
        self.root = root
        root.title("Fallout 4 Animation Studio 3.0")
        root.geometry("1000x880")
        root.minsize(820, 660)
        self.events = queue.Queue()
        self.stop = threading.Event()
        self.worker = None
        self.source = tk.StringVar()
        self.destination = tk.StringVar(value=str(pipeline.ROOT / "exports"))
        self.profile = tk.StringVar(value="human_third")
        self.replace = tk.BooleanVar(value=False)
        self.retarget = tk.BooleanVar(value=True)
        self.motion = tk.StringVar(value="auto")
        self.mapping = tk.StringVar()
        self.footsteps = tk.BooleanVar(value=False)
        self.ui_state_vars={'source':self.source,'destination':self.destination,'profile':self.profile,'motion':self.motion,'mapping':self.mapping}
        try:self.ui_state=pipeline.read_json(pipeline.ROOT/'ui_state.json')
        except (OSError,ValueError):self.ui_state={}
        for key,var in self.ui_state_vars.items():
            if isinstance(self.ui_state.get(key),str):var.set(self.ui_state[key])
        self.status = tk.StringVar(value="Choose an FBX file (or a folder), click Check FBX for suggested settings, then Convert.")
        self.config = pipeline.read_json(pipeline.CONFIG)
        notebook=ttk.Notebook(root);notebook.pack(fill='both',expand=True)
        body = ttk.Frame(notebook, padding=18)
        notebook.add(body,text='Convert animation')
        ttk.Label(body, text="FBX → Fallout 4 HKX", font=("Segoe UI", 18)).pack(anchor="w")
        ttk.Label(body, text="Humanoids, creatures and animated assets • Retargeting • Extracted root motion").pack(anchor="w", pady=(2, 14))
        self.row(body, "FBX file / watch folder", self.source, self.choose_source, self.choose_folder)
        self.row(body, "Export folder", self.destination, self.choose_output)
        options = ttk.Frame(body)
        options.pack(fill="x", pady=10)
        ttk.Label(options, text="Skeleton").pack(side="left")
        self.profiles_box = ttk.Combobox(options, textvariable=self.profile, values=[p.stem for p in (pipeline.ROOT / "profiles").glob("*.json")], state="readonly", width=25)
        self.profiles_box.pack(side="left", padx=10)
        ttk.Checkbutton(options, text="Replace exports (keep backups)", variable=self.replace).pack(side="left", padx=8)
        motion_options = ttk.Frame(body)
        motion_options.pack(fill="x", pady=(0, 6))
        ttk.Label(motion_options, text="Motion").pack(side="left")
        ttk.Combobox(motion_options, textvariable=self.motion, values=pipeline.MOTION_MODES, state="readonly", width=15).pack(side="left", padx=10)
        ttk.Checkbutton(motion_options, text="Automatically retarget to selected skeleton", variable=self.retarget).pack(side="left")
        ttk.Checkbutton(motion_options, text="Detect footsteps", variable=self.footsteps).pack(side="left", padx=8)
        self.row(body, "Optional bone mapping JSON (blank = automatic)", self.mapping, self.choose_mapping)
        actions = ttk.Frame(body)
        actions.pack(fill="x", pady=5)
        self.check_button = ttk.Button(actions, text="Check FBX", command=self.check)
        self.check_button.pack(side="left")
        self.convert_button = ttk.Button(actions, text="Convert FBX / folder", command=self.convert)
        self.convert_button.pack(side="left", padx=8)
        self.watch_button = ttk.Button(actions, text="Watch folder", command=self.watch)
        self.watch_button.pack(side="left", padx=8)
        ttk.Button(actions, text="Stop watch", command=self.stop.set).pack(side="left")
        self.preview_button=ttk.Button(actions,text="Preview HKX in Blender",command=self.preview)
        self.preview_button.pack(side='left',padx=8)
        ttk.Button(actions, text="Open exports", command=self.open_output).pack(side="right")
        helpers = ttk.Frame(body)
        helpers.pack(fill="x", pady=10)
        ttk.Button(helpers, text="Open authoring rig in Blender", command=self.open_rig).pack(side="left")
        ttk.Button(helpers, text="Check tools", command=self.doctor).pack(side="left", padx=8)
        ttk.Button(helpers, text="Tool settings", command=lambda: os.startfile(pipeline.CONFIG)).pack(side="left")
        ttk.Button(helpers, text="Clean old jobs", command=self.clean).pack(side="left", padx=8)
        ttk.Button(helpers, text="Workflow guide", command=lambda: os.startfile(pipeline.ROOT / "README.md")).pack(side="left")
        ttk.Button(helpers, text="Import skeleton profile", command=self.import_profile).pack(side="left", padx=8)
        ttk.Button(helpers, text="Test room guide", command=lambda: os.startfile(pipeline.ROOT / "game_test/README.md")).pack(side="left")
        ttk.Label(body, text="Humanoid aliases map common rigs automatically. Other assets use exact names or your mapping JSON. "
                  "Motion auto chooses planar when the Root travels or turns. A folder converts every FBX in it; unchanged ones are skipped. "
                  "Events (HitFrame, FootLeft, SoundPlay...) come from NAME.annotations.json beside each FBX, written by the Blender add-on from timeline markers.", wraplength=850).pack(anchor="w", pady=(0, 8))
        self.log = tk.Text(root, height=9, wrap="word", state="disabled", font=("Consolas", 10))
        self.log.pack(fill="both", expand=False,padx=12)
        ttk.Label(root, textvariable=self.status, wraplength=950).pack(anchor="w", padx=12,pady=8)
        from studio_ui import build_tabs
        build_tabs(self,notebook)
        root.after(100, self.poll)
        root.protocol("WM_DELETE_WINDOW", self.close)
        threading.Thread(target=self.startup_check, daemon=True).start()

    def startup_check(self):
        try:
            result = pipeline.doctor(emit=lambda _: None)
        except Exception as error:
            self.emit(f"Tool check could not run: {error}")
            return
        problems = [c for c in result["checks"] if c["status"] in ("error", "warning")]
        for item in problems:
            self.emit(f"{item['status'].upper()}: {item['check']}: {item['detail']}")
        if not result["ok"]:
            self.events.put(("status", "Some required tools are missing; see the log, then fix Tool settings."))

    def row(self, body, label, variable, command, folder=None):
        ttk.Label(body, text=label).pack(anchor="w", pady=(5, 2))
        row = ttk.Frame(body)
        row.pack(fill="x")
        ttk.Entry(row, textvariable=variable).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Browse", command=command).pack(side="left", padx=(6, 0))
        if folder:
            ttk.Button(row, text="Folder", command=folder).pack(side="left", padx=(6, 0))

    def choose_source(self):
        path = filedialog.askopenfilename(filetypes=[("FBX animations", "*.fbx"), ("All files", "*.*")])
        if path: self.source.set(path)

    def choose_folder(self):
        path = filedialog.askdirectory()
        if path: self.source.set(path)

    def choose_output(self):
        path = filedialog.askdirectory()
        if path: self.destination.set(path)

    def choose_mapping(self):
        path = filedialog.askopenfilename(filetypes=[("Bone mapping", "*.json")])
        if path: self.mapping.set(path)

    def conversion_options(self):
        return dict(motion=self.motion.get(), retarget=self.retarget.get(), mapping=self.mapping.get() or None,
                    footsteps=self.footsteps.get())

    def import_profile(self):
        from tkinter import simpledialog
        from profiles_manager import import_skeleton
        path = filedialog.askopenfilename(title="Choose a 64-bit Fallout 4 skeleton HKX", filetypes=[("Havok skeleton", "*.hkx")])
        if not path: return
        identifier = simpledialog.askstring("Profile identifier", "Lowercase identifier, for example my_creature:", parent=self.root)
        if not identifier: return
        category = simpledialog.askstring("Asset category", "humanoid, creature, weapon, or prop:", initialvalue="humanoid", parent=self.root)
        if not category: return
        try:
            import_skeleton(path, identifier, category.strip().lower())
            self.profiles_box.configure(values=[p.stem for p in (pipeline.ROOT / "profiles").glob("*.json")])
            self.profile.set(identifier)
        except Exception as error:
            messagebox.showerror("Skeleton import failed", str(error))

    def launch(self, callback):
        if self.worker and self.worker.is_alive():
            return
        self.save_ui_state()
        self.stop.clear()
        self.check_button.configure(state="disabled")
        self.convert_button.configure(state="disabled")
        self.watch_button.configure(state="disabled")
        self.preview_button.configure(state='disabled')
        for button in self.studio_buttons:button.configure(state='disabled')
        def job():
            try:
                callback()
                self.events.put(("status", "Finished. See the log for reports, staged files and installation receipts."))
            except Exception as error:
                self.events.put(("log", str(error)))
                self.events.put(("status", "Task failed. See the log for details."))
            finally:
                self.events.put(("idle", ""))
        self.worker = threading.Thread(target=job, daemon=True)
        self.worker.start()

    def save_ui_state(self):
        from installation import write
        import json
        state={k:v.get() for k,v in self.ui_state_vars.items()}
        try:write(pipeline.ROOT/'ui_state.json',json.dumps(state,indent=2).encode())
        except OSError as error:self.emit('Could not save window preferences: '+str(error))

    def emit(self, value):
        self.events.put(("log", value))

    def preview(self):
        path=filedialog.askopenfilename(title='Choose a third-person human HKX to preview',initialdir=self.destination.get(),filetypes=[('Havok animation','*.hkx')])
        if not path:return
        from preview import build_preview
        def generate():
            project=build_preview(path,emit=self.emit,gender=gender)
            self.events.put(('preview',str(project)))
        self.status.set('Building a skinned Blender preview…')
        gender=self.preview_body.get()
        self.launch(generate)

    def check(self):
        source = Path(self.source.get())
        if not self.source.get().strip() or not source.is_file():
            messagebox.showerror("Choose FBX", "Select an existing FBX animation file to check.")
            return
        self.status.set("Inspecting FBX…")
        def run():
            result = pipeline.check(source, self.emit)
            suggested = result["suggested"]
            def apply():
                if suggested["profile"]:
                    self.profile.set(suggested["profile"])
                    self.retarget.set(suggested["retarget"])
                self.motion.set(suggested["motion"])
                self.status.set("Suggested settings applied." if result["ok"] else "Check found problems; see the log.")
            self.events.put(("callback", apply))
        self.launch(run)

    def convert(self):
        source = Path(self.source.get())
        if not self.source.get().strip() or not source.exists():
            messagebox.showerror("Choose FBX", "Select an existing FBX animation file or a folder of FBX files.")
            return
        profile, replace = self.profile.get(), self.replace.get()
        options = self.conversion_options()
        qa=self.auto_quality.get();loop=self.loop_check.get()
        options["loop"] = loop  # footstep detection treats the last frame as the first
        if source.is_dir():
            self.status.set("Converting every FBX in the folder…")
            self.launch(lambda: pipeline.batch(source, self.destination.get(), profile, replace, self.emit, **options))
            return
        output = Path(self.destination.get()) / (source.stem + ".hkx")
        self.status.set("Converting and validating animation…")
        def run():
            pipeline.convert(source, output, profile, replace, self.emit, **options)
            if qa:
                from quality import analyze
                report = analyze(output, profile, loop)
                self.emit(f"Diagnostics: {output.with_suffix('.hkx.quality.json')}")
                for warning in report["warnings"]:
                    self.emit("Review: " + warning)
        self.launch(run)

    def doctor(self):
        self.status.set("Checking tools…")
        self.launch(lambda: pipeline.doctor(emit=self.emit))

    def clean(self):
        jobs = list(pipeline.job_folders([self.destination.get(), pipeline.ROOT / "exports", pipeline.ROOT / "test-output"]))
        if not jobs:
            messagebox.showinfo("Clean old jobs", "No unreferenced job folders older than 14 days.")
            return
        if messagebox.askyesno("Clean old jobs", f"Delete {len(jobs)} conversion job folders older than 14 days?\n"
                               "Validated HKX files, their receipts and the job folders those receipts reference are kept."):
            self.launch(lambda: pipeline.clean([self.destination.get(), pipeline.ROOT / "exports", pipeline.ROOT / "test-output"],
                                               apply=True, emit=self.emit))

    def watch(self):
        source, output = self.source.get(), self.destination.get()
        if not source.strip() or not Path(source).is_dir():
            messagebox.showerror("Choose folder", "Choose a folder containing exported FBX animations.")
            return
        profile, replace = self.profile.get(), self.replace.get()
        options = self.conversion_options()
        self.status.set("Watching for saved FBX files. Stop takes effect after the current conversion.")
        qa,loop=self.auto_quality.get(),self.loop_check.get()
        self.launch(lambda: pipeline.watch(source, output, profile, replace, self.stop, self.emit, quality=qa,loop=loop,**options))

    def poll(self):
        while not self.events.empty():
            kind, value = self.events.get_nowait()
            if kind == "log":
                self.log.configure(state="normal")
                self.log.insert("end", value + "\n")
                self.log.see("end")
                self.log.configure(state="disabled")
            elif kind == "status": self.status.set(value)
            elif kind == 'preview':
                subprocess.Popen([self.config['blender'],value])
            elif kind == 'callback':value()
            elif kind == "idle":
                self.check_button.configure(state="normal")
                self.convert_button.configure(state="normal")
                self.watch_button.configure(state="normal")
                self.preview_button.configure(state='normal')
                for button in self.studio_buttons:button.configure(state='normal')
        self.root.after(100, self.poll)

    def open_output(self):
        path = Path(self.destination.get())
        path.mkdir(parents=True, exist_ok=True)
        os.startfile(path)

    def open_rig(self):
        path = self.config.get("authoring_rig", "")
        if not path or not Path(path).is_file():
            path = filedialog.askopenfilename(title="Choose Fallout 4 authoring rig", filetypes=[("Blender project", "*.blend")])
        if path:
            subprocess.Popen([self.config["blender"], path], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

    def close(self):
        if self.worker and self.worker.is_alive():
            messagebox.showinfo("Operation running", "Stopping the operation. Wait for its current step and any game-profile restoration to finish, then close the window.")
            self.stop.set()
            return
        self.save_ui_state();self.root.destroy()


if __name__ == "__main__":
    window = tk.Tk()
    Application(window)
    window.mainloop()
