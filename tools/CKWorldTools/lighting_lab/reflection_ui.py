"""Guided native material-reflection authoring; worker results return through Tk."""
import json
import math
from pathlib import Path
import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import uuid

from .material_ui import _Outcome
from .reflection_authoring import WORKSPACE, inspect_reflective_material, _schema
from .reflection_cube import validate_probe


class ReflectionPage:
    def __init__(self, lab, notebook, *, workspace=WORKSPACE):
        self.lab, self.workspace = lab, Path(workspace).resolve()
        self.info, self.inspected_material = None, None
        self._filling_capture = False
        self.frame = ttk.Frame(notebook, padding=12)
        notebook.add(self.frame, text='Reflections')
        self.frame.columnconfigure(1, weight=1)
        self.project_id = tk.StringVar(value='ReflectionProject')
        self.blend, self.probe, self.material, self.plan = (tk.StringVar() for _ in range(4))
        self.origin, self.cycles = tk.StringVar(value='0 0 0'), tk.StringVar(value='64')
        self.exposure, self.prefilter = tk.StringVar(value='0'), tk.StringVar(value='1024')
        self.destination = tk.StringVar(value='Choose a source material to see its new copy destination.')
        self.status = tk.StringVar(value='Inspect an environment-mapped BGSM v2 material, then bake or choose retained HDR faces.')
        ttk.Label(self.frame, text='Author one static reflection environment and assign it through a material. Source scenes and material settings remain unchanged.',
                  wraplength=770).grid(row=0, column=0, columnspan=3, sticky='w', pady=(0, 8))
        self._row(1, 'Project ID', self.project_id)
        self._row(2, 'Saved Blender scene', self.blend, self.choose_blend)
        capture = ttk.Frame(self.frame)
        capture.grid(row=3, column=0, columnspan=3, sticky='ew', pady=3)
        ttk.Label(capture, text='Capture origin X Y Z').pack(side='left', padx=(0, 8))
        ttk.Entry(capture, textvariable=self.origin, width=24).pack(side='left')
        ttk.Label(capture, text='Cycles samples').pack(side='left', padx=(15, 6))
        ttk.Spinbox(capture, textvariable=self.cycles, from_=1, to=1024, width=7).pack(side='left')
        ttk.Label(capture, text='128 px × 6 HDR faces').pack(side='left', padx=12)
        self._actions(4, [('Bake saved scene', self.bake), ('Inspect source material', self.inspect)])
        self._row(5, 'Retained HDR bake', self.probe, self.choose_probe)
        self._row(6, 'Source BGSM', self.material, self.choose_material)
        options = ttk.Frame(self.frame)
        options.grid(row=7, column=0, columnspan=3, sticky='ew', pady=4)
        ttk.Label(options, text='Exposure EV').pack(side='left', padx=(0, 7))
        ttk.Entry(options, textvariable=self.exposure, width=9).pack(side='left')
        ttk.Label(options, text='GGX samples per mip texel').pack(side='left', padx=(16, 7))
        ttk.Combobox(options, textvariable=self.prefilter, values=('64', '128', '256', '512', '1024', '2048'), state='readonly', width=8).pack(side='left')
        ttk.Label(self.frame, text='Exposure multiplies scene radiance by 2^EV (−32…32). Mapped linear RGB must fit 0…1 in the native 128 px BGRA8 cube.\nHDR overflow fails with a limit to review; there is no automatic clamp, tone map or exposure adjustment. Original HDR EXRs are retained.',
                  wraplength=770).grid(row=8, column=0, columnspan=3, sticky='w', pady=6)
        self._row(9, 'Staged plan', self.plan, self.choose_plan)
        self._actions(10, [('Stage reflection and material copy', self.stage), ('Publish staged plan', self.publish)])
        self._row(11, 'Material copy', self.destination, readonly=True)
        ttk.Label(self.frame, textvariable=self.status, wraplength=770).grid(row=12, column=0, columnspan=3, sticky='w', pady=5)
        ttk.Label(self.frame, text='Source BGSM must already enable environment mapping and nonzero specular, with resolved root inheritance.\nNo spatial probe selection, box projection or wall-visibility claim. Link the material copy to an authored mesh explicitly.\nClose Fallout 4 and CK before publishing; restart fullscreen through F4SE. No live texture-cache refresh.',
                  wraplength=770).grid(row=13, column=0, columnspan=3, sticky='w', pady=(5, 0))
        self.material.trace_add('write', self._material_changed)
        self.project_id.trace_add('write', self._invalidate)
        for variable in (self.exposure, self.prefilter, self.probe):
            variable.trace_add('write', self._invalidate)
        for variable in (self.blend, self.origin, self.cycles):
            variable.trace_add('write', self._capture_changed)

    def _row(self, row, title, variable, browse=None, readonly=False):
        ttk.Label(self.frame, text=title).grid(row=row, column=0, sticky='w', padx=(0, 8), pady=3)
        ttk.Entry(self.frame, textvariable=variable, state='readonly' if readonly else 'normal').grid(row=row, column=1, sticky='ew', pady=3)
        if browse:
            cell = ttk.Frame(self.frame)
            cell.grid(row=row, column=2, sticky='e', padx=(6, 0))
            self.lab.button(cell, 'Browse', browse)

    def _actions(self, row, actions):
        frame = ttk.Frame(self.frame)
        frame.grid(row=row, column=0, columnspan=3, sticky='w')
        for title, action in actions:
            cell = ttk.Frame(frame)
            cell.pack(side='left', padx=(0, 8))
            self.lab.button(cell, title, action)

    def _error(self, error):
        messagebox.showerror('Authored reflections', str(error), parent=self.frame)

    def _invalidate(self, *_):
        self.plan.set('')
        name, source = self.project_id.get().strip(), self.material.get().strip()
        self.destination.set('Materials/CKWorldTools/ReflectionProbes/'+name+'/'+Path(source).name if source else 'Choose a source material first.')

    def _material_changed(self, *_):
        self.info, self.inspected_material = None, None
        self.status.set('Inspect the source BGSM to verify its native reflection settings first.')
        self._invalidate()

    def _capture_changed(self, *_):
        if not self._filling_capture:
            self.probe.set('')
            self._invalidate()

    def _choose(self, variable, title, filetypes):
        if self.lab.busy:
            return
        selected = filedialog.askopenfilename(parent=self.frame, title=title, filetypes=filetypes)
        if selected:
            variable.set(selected)

    def choose_blend(self):
        self._choose(self.blend, 'Saved reflection scene', [('Blender scene', '*.blend')])

    def choose_material(self):
        self._choose(self.material, 'Environment-mapped source material', [('FO4 material', '*.bgsm')])

    def choose_plan(self):
        self._choose(self.plan, 'Staged reflection plan', [('Staged plan', 'plan.json')])

    def choose_probe(self):
        if self.lab.busy:
            return
        selected = filedialog.askopenfilename(parent=self.frame, title='Existing retained 128 px HDR bake', filetypes=[('Radiance probe', '*.json')])
        if selected:
            def run():
                checked = validate_probe(selected)
                return _Outcome('Validated retained HDR bake: '+selected, {'path': str(Path(selected).resolve()), 'source': checked['probe']['source']})
            self.lab.work(run, on_done=self._set_capture)

    def _set_capture(self, result):
        source = result['source']
        self._filling_capture = True
        try:
            self.blend.set(source['blend'])
            self.origin.set(' '.join(map(str, source.get('origin_source_units', (0, 0, 0)))))
            self.cycles.set(str(source.get('cycles_samples', 64)))
        finally:
            self._filling_capture = False
        self.probe.set(result['path'])
        self.status.set('Six retained HDR faces validated. Review exposure and source material before staging.')

    def inspect(self):
        if self.lab.busy:
            return
        selected = self.material.get().strip()
        if not selected:
            self._error('Choose a source BGSM material first.')
            return
        def run():
            return _Outcome('Inspected native reflection material: '+selected,
                            {'source': str(Path(selected).resolve()), 'info': inspect_reflective_material(selected)})
        def done(result):
            if str(Path(self.material.get().strip()).resolve()) != result['source']:
                self.lab.log('Material changed while inspecting; inspect the current source again.')
                return
            self.info, self.inspected_material = result['info'], result['source']
            self.status.set('Compatible BGSM v2: environment mapping and specular already enabled; existing settings and unknown bytes will be preserved.')
        self.lab.work(run, on_done=done)

    def bake(self):
        if self.lab.busy:
            return
        from .reflection_authoring import bake
        try:
            selected = self.blend.get().strip()
            origin = tuple(map(float, self.origin.get().split()))
            samples = int(self.cycles.get())
            if not selected or len(origin) != 3 or not all(math.isfinite(v) for v in origin):
                raise ValueError('Choose a saved scene and enter three finite world coordinates.')
        except ValueError as error:
            self._error(error)
            return
        fingerprint = (selected, self.origin.get(), self.cycles.get())
        workspace = self.workspace
        def run():
            probe = bake(selected, origin, samples=samples, workspace=workspace, log=self.lab.log)
            return _Outcome('Retained 128 px reflection HDR bake: '+str(probe),
                            {'path': str(probe), 'source': validate_probe(probe)['probe']['source']})
        def done(result):
            if (self.blend.get().strip(), self.origin.get(), self.cycles.get()) == fingerprint:
                self._set_capture(result)
            else:
                self.lab.log('Baked earlier capture values; choose that retained bake explicitly or bake current inputs again: '+result['path'])
        self.lab.work(run, on_done=done)

    def _recipe(self):
        if not self.info or self.inspected_material != str(Path(self.material.get().strip()).resolve()):
            raise ValueError('Inspect the current source BGSM first; reflection flags are never enabled automatically.')
        if not self.probe.get().strip():
            raise ValueError('Bake the saved scene or choose an existing retained 128 px HDR bake first.')
        return _schema({'schema': 1, 'id': self.project_id.get().strip(), 'probe': str(Path(self.probe.get().strip()).resolve()),
                        'material': {'source': self.inspected_material, 'sha256': self.info['sha256']},
                        'exposure_ev': float(self.exposure.get()), 'prefilter_samples': int(self.prefilter.get())})

    def stage(self):
        if self.lab.busy:
            return
        from .reflection_authoring import stage
        from installation import write
        try:
            recipe = self._recipe()
        except Exception as error:
            self._error(error)
            return
        fingerprint = json.dumps(recipe, sort_keys=True)
        workspace = self.workspace
        def run():
            path = workspace/recipe['id']/'recipes'/('ui-'+time.strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:8]+'.json')
            write(path, json.dumps(recipe, indent=2).encode())
            try:
                plan = stage(path, workspace=workspace, log=self.lab.log)
            except ValueError as error:
                # Surface the native-range refusal in the ordinary host error log;
                # retain its complete worker traceback/log for diagnosis.
                text = str(error)
                if 'Reflection filtering failed; see ' in text:
                    log = Path(text.split('Reflection filtering failed; see ', 1)[1])
                    if log.is_file():
                        detail = next((line.strip() for line in reversed(log.read_text().splitlines()) if 'would clip HDR radiance' in line), None)
                        if detail:
                            raise ValueError(detail+'\n'+text) from error
                raise
            value = json.loads(Path(plan).read_text())
            filtering = json.loads(Path(value['filter_receipt']).read_text())
            return _Outcome('Staged native reflection cube and material. Plan: '+str(plan),
                            {'plan': str(plan), 'source_peak': filtering['source_peak_radiance'], 'mapped_peak': filtering['mapped_peak_radiance']})
        def done(result):
            try:
                current = json.dumps(self._recipe(), sort_keys=True)
            except ValueError:
                current = None
            if current == fingerprint:
                self.plan.set(result['plan'])
                self.status.set(f"Staged without HDR clipping. Source peak {result['source_peak']:.5g}; mapped linear peak {result['mapped_peak']:.5g}. Plan filled above.")
            else:
                self.lab.log('Staged earlier form values; stage the current project again. Earlier plan: '+result['plan'])
        self.lab.work(run, on_done=done)

    def publish(self):
        if self.lab.busy:
            return
        from .reflection_authoring import publish
        path, workspace = self.plan.get().strip(), self.workspace
        if not path:
            self._error('Stage a reflection or choose an existing staged plan first.')
            return
        def run():
            result = publish(path, workspace=workspace)
            return _Outcome('Published native material reflection. Receipt: '+result['receipt']+
                            '\nRestart fullscreen through F4SE; material linking and appearance require explicit runtime review.', result)
        def done(_result):
            self.status.set('Published native cube and material. Rollback receipt is in the operation log; restart fullscreen through F4SE.')
        self.lab.work(run, on_done=done)
