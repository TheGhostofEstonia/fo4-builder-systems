"""Standalone CKWorldTools front end; workers never call Tk or edit CK state."""
import json
import os
from pathlib import Path
import queue
import threading
import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import uuid

from . import ROOT, GAME


class LightingLab:
    def __init__(self, root):
        self.root, self.events, self.busy = root, queue.Queue(), False
        self.plan = None
        root.title('CK World Tools — Lighting Lab')
        root.geometry('1080x900')
        root.minsize(1000, 860)
        body = ttk.Frame(root, padding=18)
        body.pack(fill='both', expand=True)
        ttk.Label(body, text='Lighting Lab', font=('Segoe UI', 22)).pack(anchor='w')
        ttk.Label(body, text='Trace lighting and materials, build a controlled room, compare frame captures.').pack(anchor='w', pady=(0, 16))
        notebook = ttk.Notebook(body)
        notebook.pack(fill='both', expand=True)
        inspection = ttk.Notebook(notebook)
        notebook.add(inspection, text='Inspect')
        authoring = ttk.Notebook(notebook)
        notebook.add(authoring, text='Author lighting')
        assets = ttk.Notebook(notebook)
        notebook.add(assets, text='Assets')
        self.buttons = []
        audit = ttk.Frame(inspection, padding=16)
        inspection.add(audit, text='Saved lighting audit')
        self.cell = tk.StringVar(value='CKWLightingLab')
        ttk.Label(audit, text='Cell editor ID').pack(anchor='w')
        ttk.Entry(audit, textvariable=self.cell).pack(fill='x', pady=6)
        ttk.Label(audit, text='Reads saved records in the active load order. Reports inheritance, overrides, lights, materials and textures.', wraplength=760).pack(anchor='w', pady=8)
        self.button(audit, 'Audit cell', self.audit)
        self.button(audit, 'Open latest report', self.open_report)
        self.coverage_height = tk.StringVar(value='0')
        ttk.Label(audit, text='Coverage slice height (game units)').pack(anchor='w', pady=(12, 0))
        ttk.Entry(audit, textvariable=self.coverage_height, width=16).pack(anchor='w', pady=4)
        self.button(audit, 'Coverage and brightness provenance', self.open_diagnostics)
        fixture = ttk.Frame(authoring, padding=16)
        authoring.add(fixture, text='Comparison room')
        ttk.Label(fixture, text='Five comparison panels: matte, gloss, normal detail, emissive and alpha test.\nIncludes shadowed and unshadowed lights and three fixed views.', wraplength=760).pack(anchor='w', pady=8)
        self.button(fixture, 'Build and stage room', self.stage)
        self.button(fixture, 'Publish staged room', self.publish)
        ttk.Label(fixture, text='Publish with CK and Fallout 4 closed. In a disposable F4SE session:\n\nbat CKWLightingLab-enter\nbat CKWLightingLab-wide\n\nOther views: CKWLightingLab-materials and CKWLightingLab-shadow.\nDo not save the test session.', justify='left').pack(anchor='w', pady=14)
        capture = ttk.Frame(notebook, padding=16)
        notebook.add(capture, text='Frame captures')
        self.label = tk.StringVar(value='baseline')
        self.presentmon = tk.StringVar(value=str(Path.home() / 'Documents/FO4LightingResearch/2026-11-14/packages/PresentMon-2.6.0-x64.exe'))
        self.view = tk.StringVar(value='wide')
        self.elevate = tk.BooleanVar(value=True)
        self.delay = tk.StringVar(value='15')
        for title, variable in [('Run label', self.label), ('PresentMon portable executable', self.presentmon)]:
            ttk.Label(capture, text=title).pack(anchor='w')
            ttk.Entry(capture, textvariable=variable).pack(fill='x', pady=5)
        ttk.Combobox(capture, textvariable=self.view, values=('wide', 'materials', 'shadow'), state='readonly').pack(anchor='w', pady=8)
        ttk.Checkbutton(capture, text='Request administrator access for the PresentMon trace', variable=self.elevate).pack(anchor='w')
        delay_row = ttk.Frame(capture)
        delay_row.pack(anchor='w', pady=5)
        ttk.Label(delay_row, text='Preparation time after consent (seconds) ').pack(side='left')
        ttk.Spinbox(delay_row, textvariable=self.delay, from_=5, to=120, width=5).pack(side='left')
        ttk.Label(capture, text='After consent, return to the game, close the pause menu and apply the selected view before recording starts. Keep the camera still for the 30 second capture. Settings and versions are saved with the result.', wraplength=760).pack(anchor='w', pady=8)
        self.button(capture, 'Capture warm run', self.capture)
        self.button(capture, 'Compare two captures', self.compare)
        self.button(capture, 'Open results folder', lambda: os.startfile(ROOT / 'runs'))
        from .authoring_ui import AuthoringPage
        self.authoring = AuthoringPage(self, authoring)
        from .probe_ui import ProbePage
        self.probes = ProbePage(self, authoring)
        from .native_ui import NativeLightingPage
        self.native = NativeLightingPage(inspection, GAME)
        inspection.add(self.native, text='Native CK')
        from .material_ui import MaterialPage
        self.materials = MaterialPage(self, assets)
        from .runtime_ui import RuntimePage
        self.runtime = RuntimePage(self, inspection)
        from .reflection_ui import ReflectionPage
        self.reflections = ReflectionPage(self, authoring)
        from .build_ui import BuildPage
        self.builds = BuildPage(self, assets)
        self.status = tk.Text(body, height=7, state='disabled', wrap='word')
        self.status.pack(fill='x', pady=(12, 0))
        root.after(150, self.poll)
        root.protocol('WM_DELETE_WINDOW', self.close)

    def button(self, parent, title, action):
        button = ttk.Button(parent, text=title, command=action)
        button.pack(anchor='w', pady=4)
        self.buttons.append(button)

    def work(self, action, on_done=None):
        if self.busy:
            return
        self.busy = True
        for button in self.buttons:
            button.configure(state='disabled')
        def run():
            try:
                self.events.put(('done', (action(), on_done)))
            except Exception as error:
                self.events.put(('error', str(error)))
        threading.Thread(target=run, daemon=True).start()

    def log(self, text):
        self.events.put(('log', text))

    def audit(self):
        from .audit import audit
        cell = self.cell.get().strip()
        output = ROOT / 'runs' / ('audit-' + time.strftime('%Y%m%d-%H%M%S') + '-' + uuid.uuid4().hex[:6])
        def run():
            audit(cell, output, log=self.log)
            (ROOT / 'latest-report.json').write_text(json.dumps({'path': str(output / 'report.html')}))
            return 'Report saved: ' + str(output / 'report.html')
        self.work(run)

    def open_report(self):
        try:
            os.startfile(json.loads((ROOT / 'latest-report.json').read_text())['path'])
        except Exception as error:
            messagebox.showerror('Lighting Lab', str(error))

    def open_diagnostics(self):
        from .diagnostics import write_diagnostics
        try:
            height = float(self.coverage_height.get())
            report_path = Path(json.loads((ROOT / 'latest-report.json').read_text())['path']).with_name('report.json')
        except Exception as error:
            messagebox.showerror('Lighting Lab', 'Run an audit first and enter a numeric slice height.\n' + str(error))
            return
        def run():
            path = write_diagnostics(json.loads(report_path.read_text()), report_path.parent, height)
            os.startfile(path)
            return 'Coverage/provenance view: ' + str(path)
        self.work(run)

    def stage(self):
        from .fixture import stage
        def run():
            plan = stage(log=self.log)
            return 'Room staged: ' + str(Path(plan['build']) / 'plan.json')
        self.work(run)

    def publish(self):
        from .fixture import publish
        def run():
            plan = json.loads((ROOT / 'latest-stage.json').read_text())['plan']
            result = publish(plan)
            return 'Room published. Rollback receipt: ' + result['receipt']
        self.work(run)

    def capture(self):
        from .capture import capture
        label, tool, view = self.label.get(), Path(self.presentmon.get()), self.view.get()
        elevate = self.elevate.get()
        try:
            delay = int(self.delay.get())
            if not 5 <= delay <= 120:
                raise ValueError()
        except ValueError:
            messagebox.showerror('Lighting Lab', 'Preparation time must be 5..120 seconds.')
            return
        def run():
            self.log(f'Return to the fixed game view after consent; recording starts after {delay} seconds.')
            result = capture(label, tool, view=view, log=self.log, elevate=elevate, delay=delay)
            return json.dumps(result['summary'], indent=2)
        self.work(run)

    def compare(self):
        from .capture import compare
        first = filedialog.askopenfilename(title='Before manifest', initialdir=ROOT / 'runs', filetypes=[('Capture manifest', '*.json')])
        if not first:
            return
        second = filedialog.askopenfilename(title='After manifest', initialdir=ROOT / 'runs', filetypes=[('Capture manifest', '*.json')])
        if second:
            def run():
                report = compare(first, second)
                output = ROOT / 'runs' / ('comparison-' + uuid.uuid4().hex[:8] + '.json')
                output.write_text(json.dumps(report, indent=2))
                return 'Comparison saved: ' + str(output)
            self.work(run)

    def poll(self):
        try:
            while True:
                kind, value = self.events.get_nowait()
                if kind == 'done':
                    value, callback = value
                    if callback:
                        try:
                            display = callback(value)
                            if display is not None:
                                value = display
                        except Exception as error:
                            value = str(value)+'\nResult display failed: '+str(error)
                self.status.configure(state='normal')
                self.status.insert('end', str(value) + '\n')
                self.status.see('end')
                self.status.configure(state='disabled')
                if kind != 'log':
                    self.busy = False
                    for button in self.buttons:
                        button.configure(state='normal')
        except queue.Empty:
            pass
        self.root.after(150, self.poll)

    def close(self):
        if self.busy or self.native.busy:
            self.log('Wait for the current operation before closing.')
        else:
            self.root.destroy()


def launch():
    (ROOT / 'runs').mkdir(exist_ok=True)
    root = tk.Tk()
    LightingLab(root)
    root.mainloop()
