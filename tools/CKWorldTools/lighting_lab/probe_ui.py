"""Background Blender bake and checked interior-profile handoff."""
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from . import ROOT


class ProbePage:
    def __init__(self, lab, notebook):
        self.lab = lab
        frame = ttk.Frame(notebook, padding=12)
        notebook.add(frame, text='Interior probes')
        ttk.Label(frame, text='Bake one uniform diffuse ambient for a closed interior. Use a saved Blender scene whose world XYZ matches the exported room.', wraplength=760).pack(anchor='w')
        self.source, self.probe = tk.StringVar(), tk.StringVar()
        self.cell = tk.StringVar(value='0x800~CKWRoomAuthoringDemo.esp')
        self.origin = tk.StringVar(value='0 0 100')
        self.resolution, self.samples, self.scale = tk.StringVar(value='64'), tk.StringVar(value='64'), tk.StringVar(value='1')
        self.plan = tk.StringVar()
        for title, variable, browse in (
                ('Blender source', self.source, lambda: self.choose(self.source, '*.blend')),
                ('Bake JSON', self.probe, lambda: self.choose(self.probe, '*.json')),
                ('CELL: 0xLocalID~Plugin.esp', self.cell, None),
                ('Origin X Y Z (source units)', self.origin, None),
                ('Publish plan', self.plan, lambda: self.choose(self.plan, 'plan.json'))):
            row = ttk.Frame(frame)
            row.pack(fill='x', pady=3)
            ttk.Label(row, text=title, width=30).pack(side='left')
            ttk.Entry(row, textvariable=variable).pack(side='left', expand=True, fill='x')
            if browse:
                ttk.Button(row, text='Browse', command=browse).pack(side='left', padx=3)
        row = ttk.Frame(frame)
        row.pack(anchor='w', pady=5)
        for title, variable in (('Face size', self.resolution), ('Cycles samples', self.samples), ('Radiance scale', self.scale)):
            ttk.Label(row, text=title).pack(side='left', padx=3)
            ttk.Entry(row, textvariable=variable, width=7).pack(side='left', padx=3)
        lab.button(frame, 'Bake saved Blender scene', self.bake)
        lab.button(frame, 'Stage interior profile', self.stage)
        lab.button(frame, 'Publish staged interior profile', self.publish)
        ttk.Label(frame, text='Bakes leave the source scene unchanged. Publishing requires CK and Fallout 4 closed.\nEnable the authored interior mode before game startup; see the guide. Dynamic Cubemaps must be unloaded.\nThis mode supplies no spatial interpolation, authored reflections or wall visibility.', wraplength=760).pack(anchor='w', pady=7)

    def choose(self, variable, pattern):
        if not self.lab.busy:
            path = filedialog.askopenfilename(initialdir=ROOT/'probes', filetypes=[('Source', pattern)])
            if path:
                variable.set(path)

    def bake(self):
        from .probes import bake_scene
        try:
            source = self.source.get()
            origin = tuple(map(float, self.origin.get().split()))
            resolution, samples = int(self.resolution.get()), int(self.samples.get())
        except ValueError:
            messagebox.showerror('Interior probes', 'Enter numeric X Y Z, face size and samples.')
            return
        self.lab.work(lambda: str(bake_scene(source, origin, resolution, samples, self.lab.log)), on_done=self.probe.set)

    def stage(self):
        from .probe_profiles import stage
        try:
            probe, cell, scale = self.probe.get(), self.cell.get(), float(self.scale.get())
        except ValueError:
            messagebox.showerror('Interior probes', 'Enter a numeric radiance scale.')
            return
        self.lab.work(lambda: str(stage(probe, cell, scale)), on_done=self.plan.set)

    def publish(self):
        from .probe_profiles import publish
        plan = self.plan.get()
        self.lab.work(lambda: 'Published interior profiles. Receipt: '+publish(plan)['receipt'])
