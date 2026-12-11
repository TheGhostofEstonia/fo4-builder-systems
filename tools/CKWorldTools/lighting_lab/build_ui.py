"""Incremental staged builds through the existing dependency and cache owner."""
import os
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .build_incremental import read_json, run


class BuildPage:
    def __init__(self, lab, notebook):
        self.lab, self.latest = lab, None
        page = ttk.Frame(notebook, padding=16)
        notebook.add(page, text='Incremental builds')
        ttk.Label(page, text='Build changed source assets', font=('Segoe UI', 14)).pack(anchor='w')
        ttk.Label(page, text='Original-geometry object LOD and saved Blender radiance probes. Unchanged '
                  'inputs reuse products only after content verification. Source trees and build output '
                  'must be separate from the game installation.', wraplength=870).pack(anchor='w', pady=10)
        self.project = tk.StringVar()
        ttk.Label(page, text='Build project JSON').pack(anchor='w')
        row = ttk.Frame(page)
        row.pack(fill='x', pady=7)
        ttk.Entry(row, textvariable=self.project).pack(side='left', fill='x', expand=True)
        ttk.Button(row, text='Browse', command=self.browse).pack(side='left', padx=6)
        for text, action in (('Build changed assets', self.build), ('Open last build receipt', self.open_latest)):
            button = ttk.Button(page, text=text, command=action)
            button.pack(anchor='w', pady=4)
            lab.buttons.append(button)
        ttk.Label(page, text='Requested LOD presets: 250 m / 500 m / 1 km / 2.5 km / strict 5 km. '
                  'The original geometry is retained. These presets require the experimental runtime '
                  'consumer; exported metadata alone does not enforce visibility.', wraplength=870).pack(anchor='w', pady=12)
        ttk.Label(page, text='This page stages products and never installs them. Native CK PreVis and '
                  'precombine execution remains unavailable until its isolated worker and generated '
                  'record ownership pass native validation.', wraplength=870).pack(anchor='w', pady=5)
        self.summary = tk.StringVar(value='Choose a build project to begin.')
        ttk.Label(page, textvariable=self.summary, wraplength=870, justify='left').pack(anchor='w', pady=12)

    def browse(self):
        path = filedialog.askopenfilename(title='Choose an incremental build project', filetypes=[('Build project', '*.json')])
        if path:
            self.project.set(path)

    def build(self):
        path = Path(self.project.get()).resolve()
        if not path.is_file():
            messagebox.showerror('Incremental builds', 'Choose an existing build project JSON.')
            return
        def action():
            report = run(path, emit=self.lab.log)
            value = read_json(path)
            work = (path.parent / value['work']).resolve()
            return {'path': str(work / 'latest-run.json'), 'report': report}
        def done(value):
            self.latest = value['path']
            report = value['report']
            jobs = report['jobs']
            reused = sum(bool(job['reused']) for job in jobs.values())
            self.summary.set(f"Completed {len(jobs)} jobs; reused {reused}. "
                             f"Time including verification: {report['elapsed_seconds']:.2f} s.\nReceipt: {self.latest}")
            return self.summary.get()
        self.lab.work(action, on_done=done)

    def open_latest(self):
        if self.latest:
            os.startfile(self.latest)
