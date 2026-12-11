"""Guided material copies and saved-source exports in the Lighting Lab worker owner."""
import copy
import json
from pathlib import Path
import re
import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import uuid

from . import ROOT
from .material_files import FORMATS, inspect_material
from .material_roundtrip import USAGES, WORKSPACE, _schema


def _stem(value):
    return re.sub(r'[^A-Za-z0-9_]+', '_', value).strip('_')[:64] or 'paint'


def _material_destination(name, source):
    return 'Materials/CKWorldTools/MaterialRoundtrip/'+name+'/'+Path(source).name


def _texture_destination(name, source, slot):
    return 'Textures/CKWorldTools/MaterialRoundtrip/'+name+'/'+_stem(Path(source).stem)+'_'+_stem(slot)+'.dds'


def _slots(info):
    # Environment maps require a cube workflow; material inheritance is not a texture edit.
    return tuple(slot for slot in info['textures'] if slot not in ('RootMaterialPath', 'EnvMap'))


class _Outcome(dict):
    """Carry callback data while keeping the host's operation log readable."""
    def __init__(self, text, data):
        super().__init__(data)
        self.text = text

    def __str__(self):
        return self.text


class MaterialPage:
    def __init__(self, lab, notebook, *, workspace=WORKSPACE):
        self.lab, self.workspace = lab, Path(workspace).resolve()
        self.info, self.inspected_source = None, None
        self.edits, self.provenance, self.extra_sources = {}, {}, {}
        self.frame = ttk.Frame(notebook, padding=8)
        notebook.add(self.frame, text='Materials')
        self.tabs = ttk.Notebook(self.frame)
        self.tabs.pack(fill='both', expand=True)
        self.edit_page = ttk.Frame(self.tabs, padding=8)
        self.export_page = ttk.Frame(self.tabs, padding=12)
        self.tabs.add(self.edit_page, text='Texture edits and publish')
        self.tabs.add(self.export_page, text='Export saved Blender / GIMP source')
        self.project_id = tk.StringVar(value='MaterialProject')
        self.material = tk.StringVar()
        self.slot, self.usage = tk.StringVar(), tk.StringVar(value='albedo_opacity')
        self.image, self.format = tk.StringVar(), tk.StringVar(value='BC7_UNORM_SRGB')
        self.allow_loss = tk.BooleanVar(value=False)
        self.plan = tk.StringVar()
        self.summary = tk.StringVar(value='1. Choose and inspect a FO4 BGSM/BGEM v2 material. The source stays unchanged.')
        self.destination = tk.StringVar(value='Publishes a separate material copy in this project namespace.')
        self.export_app = tk.StringVar(value='Blender')
        self.export_file, self.export_image = tk.StringVar(), tk.StringVar()
        self.export_space = tk.StringVar(value='srgb')
        self.invert_green = tk.BooleanVar(value=False)
        self.export_status = tk.StringVar(value='Save your source first. Exported PNGs automatically retain their source provenance.')
        self._build_edit()
        self._build_export()
        self.project_id.trace_add('write', self._project_changed)
        self.material.trace_add('write', self._source_changed)

    def _row(self, parent, row, title, variable, browse=None, readonly=False):
        ttk.Label(parent, text=title).grid(row=row, column=0, sticky='w', padx=(0, 8), pady=3)
        entry = ttk.Entry(parent, textvariable=variable, state='readonly' if readonly else 'normal')
        entry.grid(row=row, column=1, sticky='ew', pady=3)
        if browse:
            cell = ttk.Frame(parent)
            cell.grid(row=row, column=2, sticky='e', padx=(5, 0))
            self.lab.button(cell, 'Browse', browse)
        return entry

    def _actions(self, parent, row, actions, columnspan=3):
        frame = ttk.Frame(parent)
        frame.grid(row=row, column=0, columnspan=columnspan, sticky='w')
        for title, action in actions:
            cell = ttk.Frame(frame)
            cell.pack(side='left', padx=(0, 7))
            self.lab.button(cell, title, action)
        return frame

    def _build_edit(self):
        page = self.edit_page
        page.columnconfigure(1, weight=1)
        page.rowconfigure(8, weight=1)
        self._row(page, 0, 'Project ID', self.project_id)
        self._row(page, 1, 'Source material', self.material, self.choose_material)
        self._actions(page, 2, [('Inspect material', self.inspect), ('Load recipe', self.load), ('Save recipe', self.save)])
        ttk.Label(page, textvariable=self.summary, wraplength=770).grid(row=3, column=0, columnspan=3, sticky='w', pady=(2, 4))
        choices = ttk.Frame(page)
        choices.grid(row=4, column=0, columnspan=3, sticky='ew')
        for index, (title, variable) in enumerate((('Texture slot', self.slot), ('Channel usage', self.usage), ('DDS format', self.format))):
            choices.columnconfigure(index, weight=1)
            ttk.Label(choices, text=title).grid(row=0, column=index, sticky='w')
            combo = ttk.Combobox(choices, textvariable=variable, state='readonly')
            combo.grid(row=1, column=index, sticky='ew', padx=(0, 7), pady=(1, 4))
            if index == 0:
                self.slot_box = combo
                combo.bind('<<ComboboxSelected>>', self._slot_changed)
            elif index == 1:
                self.usage_box = combo
                combo.bind('<<ComboboxSelected>>', self._usage_changed)
            else:
                combo.configure(values=tuple(FORMATS))
        self._row(page, 5, 'Edited PNG / DDS', self.image, self.choose_image)
        ttk.Checkbutton(page, text='Allow source-channel loss (for example RGB normal → BC5 RG, or one-bit BC1 alpha)',
                        variable=self.allow_loss).grid(row=6, column=0, columnspan=3, sticky='w', pady=2)
        self._actions(page, 7, [('Add / replace texture edit', self.add), ('Remove selected edit', self.remove)])
        table_frame = ttk.Frame(page)
        table_frame.grid(row=8, column=0, columnspan=3, sticky='nsew', pady=3)
        self.table = ttk.Treeview(table_frame, columns=('slot', 'usage', 'format', 'source'), show='headings', height=3, selectmode='browse')
        for key, title, width in (('slot', 'Slot', 85), ('usage', 'Channel usage', 170), ('format', 'Format', 155), ('source', 'Edited source', 300)):
            self.table.heading(key, text=title)
            self.table.column(key, width=width, minwidth=65, stretch=key == 'source')
        self.table.pack(side='left', fill='both', expand=True)
        scrollbar = ttk.Scrollbar(table_frame, orient='vertical', command=self.table.yview)
        scrollbar.pack(side='right', fill='y')
        self.table.configure(yscrollcommand=scrollbar.set)
        self.table.bind('<<TreeviewSelect>>', self._select)
        self._row(page, 9, 'Staged plan', self.plan, self.choose_plan)
        self._actions(page, 10, [('Stage listed edits', self.stage), ('Publish staged plan', self.publish)])
        self._row(page, 11, 'Material copy', self.destination, readonly=True)
        ttk.Label(page, text='Close Fallout 4 and CK before publishing. Restart fullscreen through F4SE. No texture hot reload.\nA new material copy needs an explicit mesh material link; this page does not rewrite NIFs.',
                  wraplength=770).grid(row=12, column=0, columnspan=3, sticky='w', pady=(2, 0))

    def _build_export(self):
        page = self.export_page
        page.columnconfigure(1, weight=1)
        ttk.Label(page, text='Export saved paint images or an XCF visible composite. The saved source is never rewritten.',
                  wraplength=760).grid(row=0, column=0, columnspan=3, sticky='w', pady=(0, 12))
        ttk.Label(page, text='Authoring application').grid(row=1, column=0, sticky='w', padx=(0, 8))
        app = ttk.Combobox(page, textvariable=self.export_app, values=('Blender', 'GIMP 3.2.4'), state='readonly', width=18)
        app.grid(row=1, column=1, sticky='w', pady=4)
        app.bind('<<ComboboxSelected>>', self._app_changed)
        self._row(page, 2, 'Saved source', self.export_file, self.choose_export_source)
        self.export_image_entry = self._row(page, 3, 'Blender image name', self.export_image)
        ttk.Label(page, text='Image color space').grid(row=4, column=0, sticky='w', padx=(0, 8))
        ttk.Combobox(page, textvariable=self.export_space, values=('srgb', 'linear'), state='readonly', width=18).grid(row=4, column=1, sticky='w', pady=5)
        self.green_box = ttk.Checkbutton(page, text='Invert green channel explicitly (Blender only)', variable=self.invert_green)
        self.green_box.grid(row=5, column=0, columnspan=3, sticky='w', pady=5)
        ttk.Label(page, text='Use srgb for albedo/emissive color and linear for normal/specular/mask data.\nBlender images must be tagged sRGB or Non-Color respectively. GIMP color sources must use the sRGB profile.\nNo automatic normal flip, roughness conversion, resizing or source precision reduction.',
                  wraplength=760).grid(row=6, column=0, columnspan=3, sticky='w', pady=10)
        self._actions(page, 7, [('Export saved source to PNG', self.export)])
        ttk.Label(page, textvariable=self.export_status, wraplength=760).grid(row=8, column=0, columnspan=3, sticky='w', pady=12)
        ttk.Label(page, text='After export, the PNG fills the texture-edit form. Choose its slot, usage and format, then use Add / replace.\nThis page exports saved paint images, not arbitrary Blender procedural node materials.',
                  wraplength=760).grid(row=9, column=0, columnspan=3, sticky='w')

    def _error(self, error):
        messagebox.showerror('Material roundtrip', str(error), parent=self.frame)

    def _project_changed(self, *_):
        self.plan.set('')
        self._show_destination()

    def _source_changed(self, *_):
        self.info, self.inspected_source = None, None
        self.edits, self.extra_sources = {}, {}
        self.slot_box.configure(values=())
        self.slot.set('')
        self.table.delete(*self.table.get_children())
        self.plan.set('')
        self.summary.set('Inspect this material before adding texture edits.')
        self._show_destination()

    def _show_destination(self):
        if self.material.get().strip():
            self.destination.set(_material_destination(self.project_id.get().strip(), self.material.get().strip()))
        else:
            self.destination.set('Choose and inspect a source material first.')

    def _choose(self, variable, title, filetypes):
        if self.lab.busy:
            return
        path = filedialog.askopenfilename(parent=self.frame, title=title, filetypes=filetypes)
        if path:
            variable.set(path)

    def choose_material(self):
        self._choose(self.material, 'Source FO4 material', [('Fallout 4 material', '*.bgsm *.bgem')])

    def choose_image(self):
        self._choose(self.image, 'Edited texture source', [('PNG or complete DDS', '*.png *.dds')])

    def choose_plan(self):
        self._choose(self.plan, 'Staged material plan', [('Staged plan', 'plan.json')])

    def choose_export_source(self):
        blender = self.export_app.get() == 'Blender'
        self._choose(self.export_file, 'Saved authoring source', [('Blender scene' if blender else 'GIMP image', '*.blend' if blender else '*.xcf')])

    def inspect(self):
        if self.lab.busy:
            return
        source = self.material.get().strip()
        if not source:
            self._error('Choose a source BGSM or BGEM material first.')
            return
        def run():
            return _Outcome('Inspected material: '+source, {'source': str(Path(source).resolve()), 'info': inspect_material(source)})
        self.lab.work(run, on_done=self._inspected)

    def _inspected(self, result):
        if str(Path(self.material.get().strip()).resolve()) != result['source']:
            self.lab.log('Material source changed while inspecting. Inspect the current source again.')
            return
        self.info, self.inspected_source = result['info'], result['source']
        supported = _slots(self.info)
        self.slot_box.configure(values=supported)
        self.slot.set(supported[0] if supported else '')
        self._slot_changed()
        self.summary.set(f"{self.info['signature']} v{self.info['version']}: {len(supported)} editable 2D slots; "
                         f"{self.info['unknown_tail_bytes']} unknown tail bytes preserved. Only listed texture paths change.")
        self._show_destination()

    def _slot_changed(self, _event=None):
        slot = self.slot.get()
        options = tuple(name for name, (expected, _, _) in USAGES.items() if expected in (None, slot))
        self.usage_box.configure(values=options)
        default = {'Diffuse': 'albedo_opacity', 'Normal': 'tangent_normal_xy', 'Specular': 'specular_smoothness_rg', 'Glow': 'emissive_rgb'}.get(slot, 'rgba')
        if slot == 'Normal' and self.info and self.info['model_space_normals']:
            default = 'model_normal_rgb'
        self.usage.set(default)
        self._usage_changed()

    def _usage_changed(self, _event=None):
        usage = self.usage.get()
        self.format.set('BC7_UNORM_SRGB' if usage in ('albedo_opacity', 'emissive_rgb') else
                        'BC5_UNORM' if usage in ('tangent_normal_xy', 'specular_smoothness_rg') else
                        'BC4_UNORM' if usage == 'mask_r' else 'BC7_UNORM')

    def _draft(self):
        if not self.info or self.inspected_source != str(Path(self.material.get().strip()).resolve()):
            raise ValueError('Inspect the current source material first.')
        slot, source, format_ = self.slot.get(), self.image.get().strip(), self.format.get()
        if slot not in _slots(self.info) or not source or format_ not in FORMATS:
            raise ValueError('Choose an inspected 2D slot, an edited PNG/DDS and a DDS format.')
        source = str(Path(source).resolve())
        entry = {'slot': slot, 'source': source, 'destination': _texture_destination(self.project_id.get().strip(), source, slot),
                 'format': format_, 'color_space': 'srgb' if format_.endswith('_SRGB') else 'linear',
                 'usage': self.usage.get(), 'allow_channel_loss': self.allow_loss.get()}
        # Preserve a loaded custom filename inside the owned namespace.
        if slot in self.edits and Path(self.edits[slot]['source']).resolve() == Path(source):
            entry['destination'] = self.edits[slot]['destination']
        if source in self.provenance:
            entry['export_manifest'] = self.provenance[source]
        return entry

    def add(self):
        if self.lab.busy:
            return
        try:
            entry = self._draft()
            proposed = dict(self.edits, **{entry['slot']: entry})
            self._recipe(proposed)
            self.edits = proposed
            self.plan.set('')
            self._render_edits(entry['slot'])
        except Exception as error:
            self._error(error)

    def _render_edits(self, selected=None):
        self.table.delete(*self.table.get_children())
        for slot, entry in self.edits.items():
            self.table.insert('', 'end', iid=slot, values=(slot, entry['usage'], entry['format'], entry['source']))
        if selected and selected in self.edits:
            self.table.selection_set(selected)

    def _select(self, _event=None):
        if self.lab.busy or not self.table.selection():
            return
        entry = self.edits.get(self.table.selection()[0])
        if entry:
            self.slot.set(entry['slot'])
            self._slot_changed()
            self.usage.set(entry['usage']); self.format.set(entry['format'])
            self.image.set(entry['source']); self.allow_loss.set(entry.get('allow_channel_loss', False))

    def remove(self):
        if not self.lab.busy and self.table.selection():
            self.edits.pop(self.table.selection()[0], None)
            self.plan.set('')
            self._render_edits()

    def _recipe(self, edits=None):
        if not self.info or self.inspected_source != str(Path(self.material.get().strip()).resolve()):
            raise ValueError('Inspect the current source material first.')
        name = self.project_id.get().strip()
        entries = copy.deepcopy(list((self.edits if edits is None else edits).values()))
        for entry in entries:
            parts = entry['destination'].replace('\\', '/').split('/')
            parts[3] = name
            entry['destination'] = '/'.join(parts)
        value = {'schema': 1, 'id': name,
                 'material': {'source': self.inspected_source, 'sha256': self.info['sha256'],
                              'destination': _material_destination(name, self.inspected_source)}, 'textures': entries}
        if self.extra_sources:
            value['sources'] = dict(self.extra_sources)
        return _schema(value)

    def _stage_recipe(self):
        value = self._recipe()
        if self.image.get().strip():
            draft = self._draft()
            listed = next((entry for entry in value['textures'] if entry['slot'] == draft['slot']), None)
            draft['destination'] = _texture_destination(value['id'], draft['source'], draft['slot']) if listed is None else listed['destination']
            if draft != listed:
                raise ValueError('Use Add / replace texture edit to include your current choices before staging.')
        return value

    def stage(self):
        if self.lab.busy:
            return
        from .material_roundtrip import stage
        from installation import write
        try:
            recipe = self._stage_recipe()
        except Exception as error:
            self._error(error)
            return
        fingerprint = json.dumps(recipe, sort_keys=True)
        workspace = self.workspace
        def run():
            path = workspace/recipe['id']/'recipes'/('ui-'+time.strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:8]+'.json')
            write(path, json.dumps(recipe, indent=2).encode())
            return str(stage(path, workspace=workspace))
        def done(plan):
            try:
                current = json.dumps(self._recipe(), sort_keys=True)
            except ValueError:
                current = None
            if current == fingerprint:
                self.plan.set(plan)
                self.summary.set('Staged and validated; the plan is filled below. Publish with Fallout 4 and CK closed.')
            else:
                self.lab.log('Staged earlier form values; stage your current project again. Earlier plan: '+str(plan))
        self.lab.work(run, on_done=done)

    def publish(self):
        if self.lab.busy:
            return
        from .material_roundtrip import publish
        plan, workspace = self.plan.get().strip(), self.workspace
        if not plan:
            self._error('Stage listed edits or choose an existing staged material plan first.')
            return
        def done(result):
            self.summary.set('Published material copy and textures. The rollback receipt is in the operation log.')
        def run():
            result = publish(plan, workspace=workspace)
            return _Outcome('Published material copy and textures. Receipt: '+result['receipt']+
                            '\nRestart fullscreen through F4SE to load the new assets.', result)
        self.lab.work(run, on_done=done)

    def save(self):
        if self.lab.busy:
            return
        try:
            recipe = self._stage_recipe()
        except Exception as error:
            self._error(error)
            return
        path = filedialog.asksaveasfilename(parent=self.frame, title='Save material recipe', defaultextension='.json',
                                          initialfile=recipe['id']+'-material.json', filetypes=[('Material recipe', '*.json')])
        if path:
            if Path(path).suffix.lower() != '.json':
                self._error('Save recipes as JSON; authoring files are never overwritten by this page.')
                return
            from installation import write
            raw = json.dumps(recipe, indent=2).encode()
            self.lab.work(lambda: (write(path, raw), 'Saved material recipe: '+path)[1])

    def load(self):
        if self.lab.busy:
            return
        selected = filedialog.askopenfilename(parent=self.frame, title='Load material recipe', filetypes=[('Material recipe', '*.json')])
        if not selected:
            return
        def run():
            path = Path(selected).resolve()
            recipe = _schema(json.loads(path.read_text(encoding='utf-8-sig')))
            def absolute(value):
                source = Path(value)
                return str((path.parent/source).resolve() if not source.is_absolute() else source.resolve())
            source = absolute(recipe['material']['source'])
            info = inspect_material(source)
            if info['sha256'] != recipe['material']['sha256']:
                raise ValueError('Material source changed after this recipe was saved.')
            expected = _material_destination(recipe['id'], source)
            if recipe['material']['destination'].replace('\\', '/').casefold() != expected.casefold():
                raise ValueError('This guided page publishes a material copy at '+expected+'. Use the advanced CLI for recipes targeting another material destination.')
            recipe['material']['source'] = source
            for entry in recipe['textures']:
                if entry['slot'] not in _slots(info):
                    raise ValueError('This page does not edit cube/inheritance or absent slots: '+entry['slot'])
                entry['source'] = absolute(entry['source'])
                entry.setdefault('allow_channel_loss', False)
                if entry.get('export_manifest'):
                    entry['export_manifest'] = absolute(entry['export_manifest'])
            recipe['sources'] = {absolute(p): value for p, value in recipe.get('sources', {}).items()}
            return _Outcome('Loaded material recipe: '+str(path), {'recipe': recipe, 'info': info})
        def done(result):
            recipe, info = result['recipe'], result['info']
            self.project_id.set(recipe['id']); self.material.set(recipe['material']['source'])
            self._inspected({'source': recipe['material']['source'], 'info': info})
            self.edits = {entry['slot']: entry for entry in recipe['textures']}
            self.extra_sources = recipe['sources']
            for entry in self.edits.values():
                if entry.get('export_manifest'):
                    self.provenance[entry['source']] = entry['export_manifest']
            self._render_edits(next(iter(self.edits), None))
            # Host clears busy after this callback, so populate without relying on a selection event.
            if self.edits:
                entry = next(iter(self.edits.values()))
                self.slot.set(entry['slot']); self._slot_changed()
                self.usage.set(entry['usage']); self.format.set(entry['format'])
                self.image.set(entry['source']); self.allow_loss.set(entry.get('allow_channel_loss', False))
        self.lab.work(run, on_done=done)

    def _app_changed(self, _event=None):
        blender = self.export_app.get() == 'Blender'
        self.export_image_entry.configure(state='normal' if blender else 'disabled')
        self.green_box.configure(state='normal' if blender else 'disabled')
        if not blender:
            self.invert_green.set(False)

    def export(self):
        if self.lab.busy:
            return
        from .material_export import export_source
        from installation import digest, write
        app = 'blender' if self.export_app.get() == 'Blender' else 'gimp'
        source, image = self.export_file.get().strip(), self.export_image.get().strip()
        space, invert, workspace = self.export_space.get(), self.invert_green.get(), self.workspace
        if not source or (app == 'blender' and not image):
            self._error('Choose a saved source and, for Blender, its named paint image.')
            return
        if app == 'gimp' and invert:
            self._error('Make GIMP channel edits explicitly in the XCF; green inversion here is for Blender.')
            return
        def run():
            path = Path(source).resolve()
            spec = {'name': _stem(image if app == 'blender' else path.stem+'_composite')+'.png', 'color_space': space}
            if app == 'blender':
                spec['image'] = image
                if invert:
                    spec.update(swizzle=['r', '1-g', 'b', 'a'], allow_channel_changes=True)
            job = {'schema': 1, 'app': app, 'source': str(path), 'source_sha256': digest(path), 'images': [spec]}
            job_path = workspace/'ui-jobs'/('export-'+uuid.uuid4().hex+'.json')
            write(job_path, json.dumps(job, indent=2).encode())
            manifest = export_source(job_path, workspace=workspace)
            exported = json.loads(Path(manifest).read_text())
            return _Outcome('Exported saved source with '+exported['version']+'. Provenance: '+str(manifest),
                            {'manifest': str(manifest), 'files': exported['files'], 'version': exported['version']})
        def done(result):
            source_image = next(iter(result['files']))
            self.provenance[str(Path(source_image).resolve())] = result['manifest']
            self.image.set(source_image)
            self.export_status.set('Exported with '+result['version']+'. PNG and source hashes retained: '+source_image)
            self.summary.set('Exported PNG filled below. Choose its slot, usage and format, then Add / replace the texture edit.')
            self.tabs.select(self.edit_page)
        self.lab.work(run, on_done=done)
