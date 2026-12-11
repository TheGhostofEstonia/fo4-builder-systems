"""Read-only profiler, effect budgets and request-driven HDR measurement page."""
import json
import os
import tkinter as tk
from tkinter import messagebox, ttk

from .runtime import measure


class RuntimePage:
    def __init__(self, lab, notebook):
        self.lab, self.latest = lab, None
        page = ttk.Frame(notebook, padding=16)
        notebook.add(page, text='Live measurements')
        ttk.Label(page, text='Running F4SE game', font=('Segoe UI', 14)).pack(anchor='w')
        ttk.Label(page, text='Uses this installation’s local DevBench connection. Keep the game rendering; '
                  'measurements wait on a worker and do not change quality settings.', wraplength=850).pack(anchor='w', pady=7)
        pixel = ttk.Frame(page)
        pixel.pack(fill='x', pady=5)
        self.x, self.y = tk.StringVar(value='960'), tk.StringVar(value='600')
        for title, value in (('HDR texel X', self.x), ('Y', self.y)):
            ttk.Label(pixel, text=title).pack(side='left')
            ttk.Entry(pixel, textvariable=value, width=7).pack(side='left', padx=(5, 12))
        self._button(pixel, 'Measure HDR texel', self.pixel)
        ttk.Label(page, text='Top-left render-target coordinates. Raw scene RGB after opaque/sky, before '
                  'water, transparency and tone mapping. Exposure is unknown; values are not nits or lux.',
                  wraplength=850).pack(anchor='w', pady=5)
        row = ttk.Frame(page)
        row.pack(fill='x', pady=8)
        self._button(row, 'Read GPU profiler', lambda: self.run('profiler'))
        self.pass_name, self.milliseconds = tk.StringVar(), tk.StringVar(value='1.0')
        self.passes = ttk.Combobox(row, textvariable=self.pass_name, state='readonly', width=28)
        self.passes.pack(side='left', padx=8)
        ttk.Entry(row, textvariable=self.milliseconds, width=6).pack(side='left')
        ttk.Label(row, text=' ms ').pack(side='left')
        self._button(row, 'Check budget', self.budget)
        ttk.Label(page, text='Budgets use p95 from at least 30 rolling samples, age at most 12 frames. '
                  'Warm up after changing scenes or settings. Missing and stale passes stay explicit.',
                  wraplength=850).pack(anchor='w', pady=5)
        output = ttk.Frame(page)
        output.pack(fill='both', expand=True, pady=5)
        self.output = tk.Text(output, height=10, state='disabled', wrap='word', font=('Consolas', 9))
        self.output.pack(side='left', fill='both', expand=True)
        scroll = ttk.Scrollbar(output, command=self.output.yview)
        scroll.pack(side='right', fill='y')
        self.output.configure(yscrollcommand=scroll.set)
        self._button(page, 'Open latest measurement', self.open_latest, side='top')

    def _button(self, parent, text, command, *, side='left'):
        button = ttk.Button(parent, text=text, command=command)
        button.pack(side=side, anchor='w', padx=(0, 6), pady=3)
        self.lab.buttons.append(button)

    def pixel(self):
        try:
            x, y = int(self.x.get()), int(self.y.get())
        except ValueError:
            messagebox.showerror('HDR measurement', 'Enter integer texel coordinates.')
            return
        self.run('pixel', x=x, y=y)

    def budget(self):
        try:
            value = float(self.milliseconds.get())
        except ValueError:
            messagebox.showerror('GPU budget', 'Enter a numeric GPU budget in milliseconds.')
            return
        self.run('budget', name=self.pass_name.get(), milliseconds=value)

    def run(self, kind, **arguments):
        def done(value):
            self.latest = value['path']
            result = value['result']
            if kind == 'profiler':
                names = [p['name'] for p in result.get('passes', []) if isinstance(p.get('name'), str)]
                self.passes.configure(values=names)
                if names and self.pass_name.get() not in names:
                    self.pass_name.set(names[0])
            self.output.configure(state='normal')
            self.output.delete('1.0', 'end')
            self.output.insert('1.0', json.dumps(result, indent=2))
            self.output.configure(state='disabled')
        self.lab.work(lambda: measure(kind, **arguments), on_done=done)

    def open_latest(self):
        if self.latest:
            os.startfile(self.latest)
