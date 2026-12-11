"""Body Studio: create LooksMenu body types (CBBE / BodyTalk sliders) and give them to NPCs; fit clothing meshes
to the body and dress NPCs in them (Clothing tab).

Started from Creation Kit (CK WORLD TOOLS > Body Studio... / Clothing Studio..., or the Body... and Clothing...
buttons of an Actor dialog). A second launch forwards its NPC to the window that is already open.
    body_studio.py [--npc EDITORID] [--plugin ACTIVE.esp] [--gender Female|Male] [--tab bodies|clothing]
"""
import argparse, queue, sys, threading, traceback
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from multiprocessing.connection import Listener, Client
import body_data as bd
import clothing_data as cd

PIPE = r'\\.\pipe\CKWorldTools-BodyStudio'
KEY = b'ckwt-body-studio'
PREVIEW = (210, 420)
LIMIT = 400


def parse(argv):
    p = argparse.ArgumentParser(description='Body Studio')
    p.add_argument('--npc', default='')
    p.add_argument('--plugin', default='')
    p.add_argument('--gender', choices=bd.GENDERS)
    p.add_argument('--tab', choices=('bodies', 'clothing'), default='')
    return vars(p.parse_args(argv))


def forward(request):
    """Hand the request to an open Body Studio. False when none is running."""
    try:
        with Client(PIPE, family='AF_PIPE', authkey=KEY) as c: c.send(request)
        return True
    except (OSError, EOFError): return False


class Chooser(tk.Toplevel):
    """Modal searchable list. .result holds the chosen item or None."""

    def __init__(self, parent, title, items, prompt):
        super().__init__(parent); self.title(title); self.transient(parent); self.result = None; self.items = items
        ttk.Label(self, text=prompt).pack(anchor='w', padx=8, pady=(8, 2))
        self.search = tk.StringVar(); self.search.trace_add('write', lambda *_: self.fill())
        entry = ttk.Entry(self, textvariable=self.search); entry.pack(fill='x', padx=8)
        self.list = tk.Listbox(self, width=60, height=18, exportselection=False); self.list.pack(fill='both', expand=True, padx=8, pady=4)
        self.list.bind('<Double-1>', lambda e: self.ok())
        row = ttk.Frame(self); row.pack(fill='x', padx=8, pady=(0, 8))
        ttk.Button(row, text='Cancel', command=self.destroy).pack(side='right')
        ttk.Button(row, text='OK', command=self.ok).pack(side='right', padx=4)
        self.bind('<Return>', lambda e: self.ok()); self.bind('<Escape>', lambda e: self.destroy())
        self.fill(); entry.focus_set(); self.grab_set(); self.wait_window()

    def fill(self):
        text = self.search.get().lower(); self.list.delete(0, 'end')
        for item in self.items:
            if text in item.lower(): self.list.insert('end', item)
        if self.list.size(): self.list.selection_set(0)

    def ok(self):
        if self.list.curselection(): self.result = self.list.get(self.list.curselection()[0]); self.destroy()


class NewBody(tk.Toplevel):
    """Name + sex dialog. .result is (name, gender) or None."""

    def __init__(self, parent, title, name, gender, sex_fixed=False):
        super().__init__(parent); self.title(title); self.transient(parent); self.result = None
        self.name = tk.StringVar(value=name); self.gender = tk.IntVar(value=gender)
        ttk.Label(self, text='Name (letters, digits, _)').grid(row=0, column=0, sticky='w', padx=8, pady=(8, 2))
        entry = ttk.Entry(self, textvariable=self.name, width=36); entry.grid(row=1, column=0, columnspan=3, padx=8, sticky='we')
        for i, label in enumerate(('Female', 'Male')):
            ttk.Radiobutton(self, text=label, value=1 - i, variable=self.gender, state='disabled' if sex_fixed else 'normal').grid(row=2, column=i, sticky='w', padx=8, pady=6)
        ttk.Button(self, text='OK', command=self.ok).grid(row=3, column=1, pady=(0, 8), sticky='e')
        ttk.Button(self, text='Cancel', command=self.destroy).grid(row=3, column=2, pady=(0, 8), padx=8)
        self.bind('<Return>', lambda e: self.ok()); self.bind('<Escape>', lambda e: self.destroy())
        entry.select_range(0, 'end'); entry.focus_set(); self.grab_set(); self.wait_window()

    def ok(self):
        self.result = (self.name.get().strip(), self.gender.get()); self.destroy()


class NpcTree:
    """Searchable character list. describe(npc) gives the middle column; the filter box keeps rows where it is not empty."""

    def __init__(self, parent, app, column, describe, filter_label):
        self.app, self.describe = app, describe
        self.frame = ttk.Labelframe(parent, text='Characters')
        search = ttk.Frame(self.frame); search.pack(fill='x', padx=6, pady=6)
        ttk.Label(search, text='Find').pack(side='left')
        self.search = tk.StringVar(); self.search.trace_add('write', lambda *_: self.fill())
        ttk.Entry(search, textvariable=self.search).pack(side='left', fill='x', expand=True, padx=4)
        self.only = tk.BooleanVar(); ttk.Checkbutton(search, text=filter_label, variable=self.only, command=self.fill).pack(side='left')
        ttk.Button(search, text='Rescan', command=app.scan).pack(side='left', padx=(4, 0))
        columns = ('sex', 'info', 'form')
        self.tree = ttk.Treeview(self.frame, columns=columns, height=12, selectmode='browse')
        self.tree.heading('#0', text='Editor ID'); self.tree.column('#0', width=190)
        for c, label, w in zip(columns, ('Sex', column, 'Plugin | Form ID'), (50, 150, 190)): self.tree.heading(c, text=label); self.tree.column(c, width=w, stretch=c != 'sex')
        self.tree.pack(fill='both', expand=True, padx=6)

    def fill(self, select=None):
        text = self.search.get().lower(); only = self.only.get()
        self.tree.delete(*self.tree.get_children())
        shown = 0
        for key, npc in sorted(self.app.npcs.items(), key=lambda kv: kv[1].editor_id.lower()):
            info = self.describe(npc)
            if only and not info: continue
            if text and text not in npc.editor_id.lower() and text not in npc.name.lower(): continue
            if shown >= LIMIT and key != select: continue
            self.tree.insert('', 'end', iid='|'.join(map(str, key)), text=npc.editor_id or '(no editor ID)',
                             values=(bd.GENDERS[npc.gender], info, f'{npc.plugin} | {npc.formid:06X}'))
            shown += 1
        if select and self.tree.exists('|'.join(map(str, select))):
            iid = '|'.join(map(str, select)); self.tree.selection_set(iid); self.tree.see(iid)
        if shown >= LIMIT: self.app.say(f'Showing the first {LIMIT} matches; type to narrow the list.')

    def selected(self):
        sel = self.tree.selection()
        if not sel: return None
        plugin, formid = sel[0].rsplit('|', 1)
        return self.app.npcs.get((plugin, int(formid)))


class Studio:
    def __init__(self, root, request):
        self.root, self.store = root, bd.Store()
        self.sliders = {g: bd.sliders(g) for g in (0, 1)}
        self.meshes, self.bounds, self.mesh_errors = {}, {}, {}
        self.npcs, self.outfits, self.extra, self.pending, self.requests = {}, None, [], None, queue.Queue()
        self.current, self.dirty, self.preview_job, self.building = None, False, None, False
        root.title('Body Studio — CK World Tools'); root.geometry('1400x820'); root.minsize(1100, 640)
        root.protocol('WM_DELETE_WINDOW', self.close)
        self.layout()
        self.fill_bodies()
        self.handle(request)
        threading.Thread(target=self.serve, daemon=True).start()
        root.after(250, self.poll)

    # ------------------------------------------------------------ layout
    def layout(self):
        r = self.root
        top = ttk.Frame(r); top.pack(fill='x', padx=8, pady=(8, 0))
        self.save_button = ttk.Button(top, text='Save', command=self.save, state='disabled'); self.save_button.pack(side='right')
        ttk.Label(top, text='Bodies: LooksMenu BodyGen files Data\\F4SE\\Plugins\\F4EE\\BodyGen\\Loose\\' + bd.OWN + '_*.ini.   Clothing: '
                  + cd.PLUGIN + ', ' + cd.DISTR + ', Meshes\\' + cd.FOLDER, foreground='#555').pack(side='left')
        self.status = ttk.Label(self.root, text='', anchor='w', relief='sunken'); self.status.pack(fill='x', side='bottom')
        self.tabs = ttk.Notebook(r); self.tabs.pack(fill='both', expand=True, padx=8, pady=8)
        main = ttk.Panedwindow(self.tabs, orient='horizontal'); self.tabs.add(main, text='  Bodies  ')

        left = ttk.Frame(main); main.add(left, weight=1)
        bodies = ttk.Labelframe(left, text='Bodies'); bodies.pack(fill='both', expand=False)
        self.body_list = tk.Listbox(bodies, height=10, exportselection=False); self.body_list.pack(fill='both', expand=True, padx=6, pady=(6, 2))
        self.body_list.bind('<<ListboxSelect>>', lambda e: self.select_body())
        row = ttk.Frame(bodies); row.pack(fill='x', padx=6, pady=(0, 6))
        for text, command in (('New…', self.new_body), ('Duplicate…', self.duplicate), ('Rename…', self.rename), ('Delete', self.delete)):
            ttk.Button(row, text=text, command=command, width=10).pack(side='left', padx=(0, 4))
        imports = ttk.Menubutton(row, text='Import'); menu = tk.Menu(imports, tearoff=False)
        menu.add_command(label='BodySlide preset…', command=self.import_bodyslide)
        menu.add_command(label='Existing BodyGen body…', command=self.import_template)
        imports['menu'] = menu; imports.pack(side='left')

        self.people = NpcTree(left, self, 'Body Studio body', self.body_text, 'With Body Studio body')
        people = self.people.frame; people.pack(fill='both', expand=True, pady=(8, 0))
        self.people.tree.bind('<<TreeviewSelect>>', lambda e: self.show_npc())
        row = ttk.Frame(people); row.pack(fill='x', padx=6, pady=6)
        ttk.Button(row, text='Give selected body', command=self.assign).pack(side='left')
        ttk.Button(row, text='Remove Body Studio body', command=self.unassign).pack(side='left', padx=4)
        self.npc_info = ttk.Label(people, text='', wraplength=520, justify='left'); self.npc_info.pack(fill='x', padx=6, pady=(0, 6))

        middle = ttk.Labelframe(main, text='Sliders'); main.add(middle, weight=1); self.slider_frame = middle
        bar = ttk.Frame(middle); bar.pack(fill='x', padx=6, pady=6)
        ttk.Label(bar, text='Filter').pack(side='left')
        self.slider_search = tk.StringVar(); self.slider_search.trace_add('write', lambda *_: self.filter_sliders())
        ttk.Entry(bar, textvariable=self.slider_search, width=18).pack(side='left', padx=4)
        self.only_changed = tk.BooleanVar(); ttk.Checkbutton(bar, text='Only changed', variable=self.only_changed, command=self.filter_sliders).pack(side='left')
        ttk.Button(bar, text='Reset all', command=self.reset).pack(side='right')
        holder = ttk.Frame(middle); holder.pack(fill='both', expand=True)
        self.canvas = tk.Canvas(holder, highlightthickness=0); scroll = ttk.Scrollbar(holder, orient='vertical', command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=scroll.set); scroll.pack(side='right', fill='y'); self.canvas.pack(side='left', fill='both', expand=True)
        self.canvas.bind_all('<MouseWheel>', self.wheel)
        self.rows = {0: {}, 1: {}}; self.panels = {}
        for g in (0, 1): self.panels[g] = self.build_sliders(g)
        self.extra_label = ttk.Label(middle, text='', foreground='#555'); self.extra_label.pack(fill='x', padx=6, pady=4)

        right = ttk.Labelframe(main, text='Preview'); main.add(right, weight=0)
        self.views = tk.Canvas(right, width=PREVIEW[0] * 2 + 12, height=PREVIEW[1], background='#2b2d31', highlightthickness=0)
        self.views.pack(padx=6, pady=6)
        self.view_items = [self.views.create_image(0, 0, anchor='nw'), self.views.create_image(PREVIEW[0] + 12, 0, anchor='nw')]
        self.view_images = [None, None]
        self.preview_note = ttk.Label(right, text='', wraplength=PREVIEW[0] * 2, justify='left', foreground='#555'); self.preview_note.pack(fill='x', padx=6)
        self.clothing = ClothingTab(self)

    def build_sliders(self, gender):
        panel = ttk.Frame(self.canvas); groups = {}
        for s in self.sliders[gender]:
            if s.category not in groups:
                groups[s.category] = ttk.Labelframe(panel, text=s.category); groups[s.category].pack(fill='x', padx=4, pady=3)
            frame = ttk.Frame(groups[s.category]); frame.pack(fill='x', padx=4)
            ttk.Label(frame, text=s.label, width=17).pack(side='left')
            var, text = tk.DoubleVar(value=0.0), tk.StringVar(value='0')
            scale = ttk.Scale(frame, from_=s.minimum, to=s.maximum, variable=var, length=170, command=lambda v, m=s.morph: self.moved(m, float(v)))
            scale.pack(side='left', padx=4)
            entry = ttk.Entry(frame, textvariable=text, width=7); entry.pack(side='left')
            entry.bind('<Return>', lambda e, m=s.morph: self.typed(m)); entry.bind('<FocusOut>', lambda e, m=s.morph: self.typed(m))
            self.rows[gender][s.morph] = (frame, groups[s.category], var, text, s)
        panel.bind('<Configure>', lambda e: self.canvas.configure(scrollregion=self.canvas.bbox('all'), width=max(int(self.canvas['width']), panel.winfo_reqwidth())))
        return panel

    def wheel(self, event):
        widget = self.root.winfo_containing(event.x_root, event.y_root)
        if widget is not None and str(widget).startswith(str(self.slider_frame)): self.canvas.yview_scroll(-event.delta // 120, 'units')

    # ------------------------------------------------------------ bodies
    def body(self):
        return self.store.bodies.get(self.current)

    def fill_bodies(self, select=None):
        names = sorted(self.store.bodies, key=str.lower)
        self.body_list.delete(0, 'end')
        for n in names: self.body_list.insert('end', f'{n}   ({bd.GENDERS[self.store.bodies[n].gender]})')
        select = select if select in self.store.bodies else (self.current if self.current in self.store.bodies else (names[0] if names else None))
        if select: self.body_list.selection_set(names.index(select)); self.body_list.see(names.index(select))
        self.current = select; self.show_body()

    def select_body(self):
        sel = self.body_list.curselection()
        if sel: self.current = sorted(self.store.bodies, key=str.lower)[sel[0]]; self.show_body()

    def show_body(self):
        body = self.body()
        gender = body.gender if body else 1
        self.canvas.delete('panel'); self.canvas.create_window(0, 0, window=self.panels[gender], anchor='nw', tags='panel')
        self.slider_frame.configure(text=f'Sliders — {body.name} ({bd.GENDERS[gender]})' if body else 'Sliders — create or select a body')
        self.building = True
        for morph, (frame, group, var, text, s) in self.rows[gender].items():
            value = body.values.get(morph, 0.0) if body else 0.0
            var.set(value); text.set(f'{value:.3g}')
        self.building = False
        known = {s.morph for s in self.sliders[gender]}
        extra = [m for m in (body.values if body else {}) if m not in known]
        self.extra_label.configure(text=f'Also kept unchanged (no slider here): {", ".join(extra)}' if extra else '')
        self.filter_sliders(); self.schedule_preview()

    def filter_sliders(self):
        body = self.body(); gender = body.gender if body else 1
        text = self.slider_search.get().lower(); changed = self.only_changed.get()
        visible = set()
        for morph, (frame, group, var, _, s) in self.rows[gender].items():
            show = (not text or text in s.label.lower() or text in morph.lower() or text in s.category.lower()) and (not changed or (body and abs(body.values.get(morph, 0)) > 1e-6))
            frame.pack_forget()
            if show: frame.pack(fill='x', padx=4); visible.add(group)
        for group in {r[1] for r in self.rows[gender].values()}:
            group.pack_forget()
        for group in dict.fromkeys(r[1] for r in self.rows[gender].values()):
            if group in visible: group.pack(fill='x', padx=4, pady=3)
        self.canvas.yview_moveto(0)

    def moved(self, morph, value):
        if self.building or not self.body(): return
        value = round(value, 3)
        self.rows[self.body().gender][morph][3].set(f'{value:.3g}')
        self.set_value(morph, value)

    def typed(self, morph):
        body = self.body()
        if not body: return
        var, text = self.rows[body.gender][morph][2:4]
        try: value = float(text.get())
        except ValueError: text.set(f'{var.get():.3g}'); return
        if abs(value - body.values.get(morph, 0.0)) < 1e-9: return
        self.building = True; var.set(value); self.building = False
        self.set_value(morph, value)

    def set_value(self, morph, value):
        body = self.body()
        if abs(value) < 1e-6: body.values.pop(morph, None)
        else: body.values[morph] = value
        self.changed(); self.schedule_preview()

    def changed(self):
        self.dirty = True; self.save_button.configure(state='normal'); self.root.title('Body Studio — CK World Tools *')

    def ask_name(self, title, name, gender, fixed=False, current=None):
        while True:
            d = NewBody(self.root, title, name, gender, fixed)
            if not d.result: return None
            name, gender = d.result
            problem = self.store.validate_name(name, current)
            if not problem: return name, gender
            messagebox.showerror(title, problem, parent=self.root)

    def new_body(self):
        npc = self.selected_npc()
        result = self.ask_name('New body', 'NewBody', npc.gender if npc else (self.body().gender if self.body() else 1))
        if result:
            self.store.bodies[result[0]] = bd.Body(result[0], result[1], {}); self.changed(); self.fill_bodies(result[0])

    def duplicate(self):
        body = self.body()
        if not body: return
        result = self.ask_name('Duplicate body', body.name + '_Copy', body.gender, fixed=True)
        if result:
            self.store.bodies[result[0]] = bd.Body(result[0], body.gender, dict(body.values)); self.changed(); self.fill_bodies(result[0])

    def rename(self):
        body = self.body()
        if not body: return
        result = self.ask_name('Rename body', body.name, body.gender, fixed=True, current=body.name)
        if result and result[0] != body.name:
            self.store.rename(body.name, result[0]); self.current = result[0]; self.changed(); self.fill_bodies(result[0]); self.fill_npcs()

    def delete(self):
        body = self.body()
        if not body: return
        users = sum(a.body == body.name for a in self.store.assignments.values())
        note = f'\n\n{users} character(s) using it go back to their other BodyGen body.' if users else ''
        if messagebox.askyesno('Delete body', f'Delete {body.name}?{note}', parent=self.root):
            self.store.delete(body.name); self.current = None; self.changed(); self.fill_bodies(); self.fill_npcs()

    def reset(self):
        body = self.body()
        if body and body.values and messagebox.askyesno('Reset all', f'Set every slider of {body.name} to 0?', parent=self.root):
            known = {s.morph for s in self.sliders[body.gender]}
            for m in [m for m in body.values if m in known]: del body.values[m]
            self.changed(); self.show_body()

    def apply_import(self, values, source):
        body = self.body()
        if not body:
            messagebox.showinfo('Import', 'Create or select the body to import into first.', parent=self.root); return
        known = {s.morph for s in self.sliders[body.gender]}
        kept = {m: v for m, v in values.items() if m in known and abs(v) > 1e-6}
        dropped = sorted(m for m in values if m not in known)
        if body.values and not messagebox.askyesno('Import', f'Replace the sliders of {body.name} with {source}?', parent=self.root): return
        extra = {m: v for m, v in body.values.items() if m not in known}
        body.values = {**kept, **extra}; self.changed(); self.show_body()
        self.say(f'Imported {len(kept)} sliders from {source}.' + (f' Skipped {len(dropped)} without a {bd.GENDERS[body.gender].lower()} LooksMenu slider: {", ".join(dropped[:8])}{"…" if len(dropped) > 8 else ""}' if dropped else ''))

    def import_bodyslide(self):
        path = filedialog.askopenfilename(parent=self.root, title='BodySlide preset file', initialdir=str(bd.DATA / 'Tools/BodySlide/SliderPresets'), filetypes=[('BodySlide presets', '*.xml')])
        if not path: return
        presets = bd.bodyslide_presets(path)
        choice = Chooser(self.root, 'BodySlide preset', sorted(presets), 'Choose a preset. Values are BodySlide percent / 100.').result
        if choice: self.apply_import(presets[choice], f'BodySlide preset "{choice}"')

    def import_template(self):
        library = bd.template_library()
        choice = Chooser(self.root, 'BodyGen body', sorted(library, key=str.lower), 'Bodies from other BodyGen files (for example Silhouette):').result
        if choice: self.apply_import(library[choice], choice)

    # ------------------------------------------------------------ characters
    def scan(self, done=None):
        self.say('Reading NPCs and outfits from the load order…')
        plugins = bd.load_order(extra=self.extra)

        def work():
            try: result = (bd.scan_npcs(plugins), cd.outfit_index(plugins))
            except Exception as e: result = e
            self.requests.put(('scanned', result, done))
        threading.Thread(target=work, daemon=True).start()

    def scanned(self, result, done):
        if isinstance(result, Exception):
            self.say(f'Could not read plugins: {result}'); return
        self.npcs, self.outfits = result; self.fill_npcs(); self.say(f'{len(self.npcs)} NPCs in the load order.')
        if done: done()

    def body_text(self, npc):
        return ', '.join(f'{b} ({bd.GENDERS[g][0]})' if npc.is_player() else b for g, b in self.store.assigned(npc))

    def fill_npcs(self, select=None):
        self.people.fill(select); self.clothing.people.fill(select)

    def selected_npc(self):
        return self.people.selected()

    def body_values(self, npc, gender):
        """LooksMenu values of the Body Studio body this NPC gets as the given sex ({} when none)."""
        name = next((b for g, b in self.store.assigned(npc) if g == gender), None) if npc else None
        body = self.store.bodies.get(name)
        return (body.values if body else {}), name

    def show_npc(self):
        npc = self.selected_npc()
        if not npc: self.npc_info.configure(text=''); return
        lines = [f'{npc.editor_id}  {npc.name}'.strip() + f' — {bd.GENDERS[npc.gender].lower()}, {npc.plugin} {npc.formid:06X}' + (f', last changed by {npc.source}' if npc.source.lower() != npc.plugin.lower() else '')]
        own = self.store.assigned(npc)
        others = bd.other_assignments(npc)
        if own:
            lines.append('Body Studio: ' + ', '.join(f'{b} ({bd.GENDERS[g].lower()})' for g, b in own) + ' — overrides the lines below.' if others else 'Body Studio: ' + ', '.join(b for _, b in own))
        for stem, gender, templates in others:
            shown = ' | '.join(templates[:3]) + (' …' if len(templates) > 3 else '')
            lines.append(f'{stem}: {shown}' + (f' ({bd.GENDERS[gender].lower()})' if gender is not None and npc.is_player() else ''))
        if not own and not others: lines.append('No NPC-specific BodyGen body: LooksMenu uses race/random rules or the built body.')
        self.npc_info.configure(text='\n'.join(lines))
        if not own: return
        match = next((b for g, b in own if g == npc.gender), own[0][1])
        if match in self.store.bodies and match != self.current: self.fill_bodies(match)

    def assign(self):
        npc, body = self.selected_npc(), self.body()
        if not npc or not body:
            messagebox.showinfo('Give body', 'Select a body and a character first.', parent=self.root); return
        try: self.store.assign(npc, body.name)
        except ValueError as e: messagebox.showerror('Give body', str(e), parent=self.root); return
        self.changed(); self.fill_npcs((npc.plugin.lower(), npc.formid)); self.show_npc()
        self.say(f'{npc.editor_id} gets {body.name}. Save to write it for LooksMenu.')

    def unassign(self):
        npc = self.selected_npc()
        if npc and self.store.assigned(npc):
            self.store.unassign(npc); self.changed(); self.fill_npcs((npc.plugin.lower(), npc.formid)); self.show_npc()

    # ------------------------------------------------------------ preview
    def schedule_preview(self):
        if self.preview_job: self.root.after_cancel(self.preview_job)
        self.preview_job = self.root.after(180, self.preview)

    def mesh(self, gender):
        if gender not in self.meshes and gender not in self.mesh_errors:
            try:
                self.meshes[gender] = bd.BodyMesh(gender)
                zmin, zmax, radius = bd.render(self.meshes[gender].morph({}), 8, 8, 0)[1]
                pad = (zmax - zmin) * 0.03
                self.bounds[gender] = (zmin - pad, zmax + pad, radius * 1.15)
            except Exception as e: self.mesh_errors[gender] = str(e)
        return self.meshes.get(gender)

    def preview(self):
        self.preview_job = None
        body = self.body(); gender = body.gender if body else 1
        mesh = self.mesh(gender)
        if not mesh:
            self.preview_note.configure(text=f'Preview unavailable: {self.mesh_errors.get(gender)}'); return
        meshes = mesh.morph(body.values if body else {})
        for i, yaw in enumerate((0, 90)):
            ppm, _ = bd.render(meshes, PREVIEW[0], PREVIEW[1], yaw, self.bounds[gender])
            self.view_images[i] = tk.PhotoImage(data=ppm, format='PPM')  # binary PPM; Tk does not take it base64-encoded
            self.views.itemconfigure(self.view_items[i], image=self.view_images[i])
        self.preview_note.configure(text=f'Your BodySlide-built {bd.BODY_MESH[gender]}.nif with these LooksMenu sliders on top, as LooksMenu applies them in game. Creation Kit\'s own preview does not show LooksMenu sliders.')

    # ------------------------------------------------------------ requests, saving
    def handle(self, request):
        """Open the NPC that Creation Kit asked for (after scanning plugins, including CK's active file)."""
        plugin = request.get('plugin') or ''
        if plugin and plugin.lower() not in (p.lower() for p in self.extra): self.extra.append(plugin)
        edid = request.get('npc') or ''
        if not edid:
            if request.get('tab') == 'clothing': self.tabs.select(self.clothing.frame)
            if not self.npcs: self.scan()
            return
        self.people.search.set(edid); self.clothing.people.search.set(edid)
        if request.get('tab') == 'clothing': self.tabs.select(self.clothing.frame)
        elif request.get('tab') == 'bodies': self.tabs.select(0)

        def find():
            matches = [k for k, n in self.npcs.items() if n.editor_id.lower() == edid.lower()]
            if not matches:
                self.say(f'{edid} is not in the saved plugins yet. Save your plugin in Creation Kit, then press Rescan.'); return
            key = next((k for k in matches if self.npcs[k].source.lower() == plugin.lower()), matches[0])
            self.people.search.set(edid); self.clothing.people.search.set(edid); self.fill_npcs(key); self.show_npc(); self.clothing.show_npc()
            npc = self.npcs[key]; wanted = request.get('gender')
            note = ''
            if wanted and bd.GENDERS.index(wanted) != npc.gender: note = f' Creation Kit shows {wanted.lower()}: save the plugin and Rescan to use that sex.'
            self.say(f'Opened from Creation Kit: {edid}.' + note)
        self.scan(find)

    def serve(self):
        try: listener = Listener(PIPE, family='AF_PIPE', authkey=KEY)
        except OSError: return
        while True:
            try:
                with listener.accept() as c: self.requests.put(('request', c.recv(), None))
            except Exception: continue

    def poll(self):
        try:
            while True:
                kind, value, extra = self.requests.get_nowait()
                if kind == 'scanned': self.scanned(value, extra)
                elif kind == 'call': value(extra)
                else:
                    self.root.deiconify(); self.root.lift(); self.root.attributes('-topmost', True)
                    self.root.after(300, lambda: self.root.attributes('-topmost', False)); self.root.focus_force()
                    self.handle(value)
        except queue.Empty: pass
        self.root.after(250, self.poll)

    def save(self):
        clothing = self.clothing.dirty
        if clothing and not self.npcs:
            messagebox.showinfo('Save', 'Wait until the characters are read from the load order: the outfits keep the parts of each NPC\'s own outfit that the new clothing does not cover.', parent=self.root); return
        if self.store.external_change() and not messagebox.askyesno('Save', 'The Body Studio files changed on disk since they were opened. Overwrite them?', parent=self.root): return
        try:
            self.store.save()
            changed = self.clothing.store.save(self.npcs, bd.load_order(extra=self.extra)) if clothing else []
        except (OSError, ValueError) as e: messagebox.showerror('Save', f'Could not save: {e}', parent=self.root); return
        self.dirty = self.clothing.dirty = False; self.save_button.configure(state='disabled'); self.root.title('Body Studio — CK World Tools')
        note = f'Saved {len(self.store.bodies)} bodies and {len(self.store.assignments)} character choices'
        if clothing:
            note += f', {len(self.clothing.store.items)} clothing items and {len(self.clothing.store.outfits)} outfits'
            if changed: note += f' ({cd.PLUGIN} enabled in {", ".join(str(p.parent.name) + chr(92) + p.name for p in changed)})'
            if not (bd.DATA / 'F4SE/Plugins/po3_SpellPerkItemDistributorF4.dll').is_file(): note += '. Install Spell Perk Item Distributor (F4): it gives the NPCs their outfits'
        self.say(note + '. They apply when an NPC first loads in a game (new game, or NPCs not yet met).')
        self.clothing.refresh()

    def close(self):
        if self.dirty:
            answer = messagebox.askyesnocancel('Body Studio', 'Save changes before closing?', parent=self.root)
            if answer is None: return
            if answer:
                self.save()
                if self.dirty: return
        self.root.destroy()

    def say(self, text):
        self.status.configure(text=' ' + text)


CLOTH_COLORS = ((86, 112, 146), (146, 104, 74), (98, 132, 90), (132, 86, 118), (150, 140, 96))


class ClothingTab:
    """Clothing tab: fit clothing meshes to the body, choose slots, put them on characters, preview with their body."""

    def __init__(self, app):
        self.app, self.root, self.store = app, app.root, cd.ClothingStore()
        self.references, self.shapes, self.current, self.dirty, self.busy, self.preview_job = {}, {}, None, False, False, None
        self.frame = ttk.Panedwindow(app.tabs, orient='horizontal'); app.tabs.add(self.frame, text='  Clothing  ')
        left = ttk.Frame(self.frame); self.frame.add(left, weight=1)
        items = ttk.Labelframe(left, text='Clothing items'); items.pack(fill='both', expand=True)
        self.list = tk.Listbox(items, height=10, exportselection=False); self.list.pack(fill='both', expand=True, padx=6, pady=(6, 2))
        self.list.bind('<<ListboxSelect>>', lambda e: self.select())
        row = ttk.Frame(items); row.pack(fill='x', padx=6, pady=(0, 6))
        self.buttons = [ttk.Button(row, text=t, command=c, width=11) for t, c in (('Add mesh…', self.add), ('Refit', self.refit), ('Delete', self.delete))]
        for b in self.buttons: b.pack(side='left', padx=(0, 4))
        props = ttk.Labelframe(left, text='Item'); props.pack(fill='x', pady=(8, 0))
        self.info = ttk.Label(props, text='', wraplength=430, justify='left'); self.info.pack(fill='x', padx=6, pady=(6, 4))
        self.style = tk.StringVar()
        for key, label in cd.STYLES.items():
            ttk.Radiobutton(props, text=label, value=key, variable=self.style, command=self.restyle).pack(anchor='w', padx=6)
        slots = ttk.Frame(props); slots.pack(fill='x', padx=6, pady=6)
        ttk.Label(slots, text='Biped slots').pack(side='left')
        self.slots = tk.StringVar(); self.slot_entry = ttk.Entry(slots, textvariable=self.slots, width=24); self.slot_entry.pack(side='left', padx=4)
        self.slot_entry.bind('<Return>', lambda e: self.custom())
        self.apply_button = ttk.Button(slots, text='Apply', command=self.custom); self.apply_button.pack(side='left')
        self.slot_names = ttk.Label(props, text='', wraplength=430, justify='left', foreground='#555'); self.slot_names.pack(fill='x', padx=6, pady=(0, 6))
        props.bind('<Configure>', lambda e: [w.configure(wraplength=max(200, e.width - 16)) for w in (self.info, self.slot_names)])

        middle = ttk.Frame(self.frame); self.frame.add(middle, weight=1)
        self.people = NpcTree(middle, app, 'Clothing Studio items', lambda n: ', '.join(self.store.worn(n)), 'Wearing Clothing Studio items')
        self.people.frame.pack(fill='both', expand=True)
        self.people.tree.bind('<<TreeviewSelect>>', lambda e: self.show_npc())
        row = ttk.Frame(self.people.frame); row.pack(fill='x', padx=6, pady=6)
        ttk.Button(row, text='Put item on', command=self.dress).pack(side='left')
        ttk.Button(row, text='Take item off', command=self.undress).pack(side='left', padx=4)
        ttk.Button(row, text='Take all off', command=lambda: self.undress(True)).pack(side='left')
        self.npc_info = ttk.Label(self.people.frame, text='', wraplength=520, justify='left'); self.npc_info.pack(fill='x', padx=6, pady=(0, 6))
        self.people.frame.bind('<Configure>', lambda e: self.npc_info.configure(wraplength=max(200, e.width - 16)), add='+')

        right = ttk.Labelframe(self.frame, text='Preview'); self.frame.add(right, weight=0)
        self.views = tk.Canvas(right, width=PREVIEW[0] * 2 + 12, height=PREVIEW[1], background='#2b2d31', highlightthickness=0); self.views.pack(padx=6, pady=6)
        self.view_items = [self.views.create_image(0, 0, anchor='nw'), self.views.create_image(PREVIEW[0] + 12, 0, anchor='nw')]
        self.view_images = [None, None]
        self.note = ttk.Label(right, text='', wraplength=PREVIEW[0] * 2, justify='left', foreground='#555'); self.note.pack(fill='x', padx=6)
        self.app.tabs.bind('<<NotebookTabChanged>>', lambda e: self.schedule_preview(), add='+')
        self.fill()

    # ------------------------------------------------------------ items
    def item(self):
        return self.store.items.get(self.current)

    def fill(self, select=None):
        names = sorted(self.store.items, key=str.lower)
        self.list.delete(0, 'end')
        for n in names: self.list.insert('end', f'{n}   ({bd.GENDERS[self.store.items[n].gender]}, {self.store.items[n].style})')
        select = select if select in self.store.items else (self.current if self.current in self.store.items else (names[0] if names else None))
        if select: self.list.selection_set(names.index(select)); self.list.see(names.index(select))
        self.current = select; self.show_item()

    def select(self):
        sel = self.list.curselection()
        if sel: self.current = sorted(self.store.items, key=str.lower)[sel[0]]; self.show_item()

    def show_item(self):
        item = self.item()
        if not item:
            self.info.configure(text='Add a Fallout 4 clothing NIF. It is fitted to your BodySlide-built body: skin weights for unskinned meshes, '
                                     'and the LooksMenu morphs so it follows every character\'s Body Studio body.')
            self.style.set(''); self.slots.set(''); self.slot_names.configure(text=''); self.schedule_preview(); return
        fitted = self.store.fitted.get(item.name)
        lines = [f'{item.name} — fitted to the {bd.GENDERS[item.gender].lower()} body' + (' (not saved yet)' if fitted else ''),
                 f'Source: {item.source}', f'Mesh: Data\\Meshes\\{item.mesh}']
        if fitted: lines.append('Fit: ' + '; '.join(fitted.notes or ['skinned mesh kept as is']) + '. Covers: ' + (', '.join(fitted.covered) or 'head'))
        self.info.configure(text='\n'.join(lines))
        self.style.set(item.style); self.slots.set(cd.slots_text(item.armo_slots))
        self.show_slots(); self.schedule_preview()

    def show_slots(self):
        item = self.item()
        if not item: return
        self.slot_entry.configure(state='normal' if item.style == 'custom' else 'disabled')
        self.apply_button.configure(state='normal' if item.style == 'custom' else 'disabled')
        names = lambda slots: ', '.join(f'{s} {cd.SLOT_NAMES.get(s, "")}'.strip() for s in slots)
        text = f'Item: {names(item.armo_slots)}'
        if item.arma_slots != item.armo_slots: text += f'\nShown on the body as: {names(item.arma_slots)}'
        self.slot_names.configure(text=text)

    def restyle(self):
        item = self.item()
        if not item or self.style.get() == item.style: return
        self.store.restyle(item.name, self.style.get()); self.changed(); self.fill(item.name)

    def custom(self):
        item = self.item()
        if not item: return
        try: slots = cd.parse_slots(self.slots.get())
        except ValueError as e: messagebox.showerror('Biped slots', str(e), parent=self.root); return
        self.store.restyle(item.name, 'custom', slots); self.changed(); self.fill(item.name)

    def changed(self):
        self.dirty = True; self.app.changed()

    def reference(self, gender):
        if gender not in self.references: self.references[gender] = cd.Reference(gender)
        return self.references[gender]

    def run_fit(self, name, gender, path, done):
        """Fit in the background; done(result or exception) runs on the Tk thread."""
        self.busy = True
        for b in self.buttons: b.configure(state='disabled')
        self.app.say(f'Fitting {path.name if hasattr(path, "name") else path} to the {bd.GENDERS[gender].lower()} body…')

        def work():
            try: result = cd.fit(path, self.reference(gender))
            except Exception as e: result = e
            self.app.requests.put(('call', finish, result))

        def finish(result):
            self.busy = False
            for b in self.buttons: b.configure(state='normal')
            if isinstance(result, Exception): messagebox.showerror('Clothing', f'Could not fit {name}: {result}', parent=self.root); self.app.say(''); return
            done(result)
        threading.Thread(target=work, daemon=True).start()

    def add(self):
        from pathlib import Path
        path = filedialog.askopenfilename(parent=self.root, title='Clothing mesh (Fallout 4 NIF)', initialdir=str(bd.DATA / 'Meshes'), filetypes=[('NIF meshes', '*.nif')])
        if not path: return
        path = Path(path)
        npc = self.people.selected()
        name = ''.join(c if c.isalnum() or c == '_' else '_' for c in path.stem)[:64] or 'Clothing'
        while True:
            d = NewBody(self.root, 'New clothing item — fit to which body?', name, npc.gender if npc else 1)
            if not d.result: return
            name, gender = d.result
            problem = self.store.validate_name(name)
            if not problem: break
            messagebox.showerror('New clothing item', problem, parent=self.root)

        def done(fitted):
            self.store.add(name, fitted, path); self.shapes.pop(name, None); self.changed(); self.fill(name)
            self.app.say(f'{name} fitted ({sum(len(s.verts) for s in fitted.shapes)} vertices, {max(len(s.morphs) for s in fitted.shapes)} body morphs). '
                         'Put it on characters, then Save to write the mesh, plugin and outfits.')
        self.run_fit(name, gender, path, done)

    def refit(self):
        item = self.item()
        if not item: return
        from pathlib import Path
        source = Path(item.source)
        if not source.is_file(): messagebox.showerror('Refit', f'The source mesh is gone: {source}', parent=self.root); return

        def done(fitted):
            style, slots = item.style, item.armo_slots
            self.store.add(item.name, fitted, source, style, slots); self.shapes.pop(item.name, None); self.changed(); self.fill(item.name)
            self.app.say(f'{item.name} refitted to the current body mesh. Save to write it.')
        self.run_fit(item.name, item.gender, source, done)

    def delete(self):
        item = self.item()
        if not item: return
        users = sum(item.name in o.items for o in self.store.outfits.values())
        note = f'\n\n{users} character(s) wearing it go back to their own outfit (or the rest of their Clothing Studio outfit).' if users else ''
        if messagebox.askyesno('Delete clothing item', f'Delete {item.name}? Its mesh files are removed when you save.{note}', parent=self.root):
            self.store.delete(item.name); self.shapes.pop(item.name, None); self.current = None; self.changed(); self.fill(); self.people.fill()

    # ------------------------------------------------------------ characters
    def show_npc(self):
        npc = self.people.selected()
        if not npc: self.npc_info.configure(text=''); self.schedule_preview(); return
        worn = self.store.worn(npc)
        lines = [f'{npc.editor_id}  {npc.name}'.strip() + f' — {bd.GENDERS[npc.gender].lower()}, {npc.plugin} {npc.formid:06X}']
        _, body = self.app.body_values(npc, npc.gender)
        lines.append(f'Body: {body} (Body Studio); the clothing follows its sliders.' if body else 'Body: no Body Studio body; the clothing follows whatever LooksMenu body the character gets.')
        if worn:
            lines.append('Clothing Studio outfit: ' + ', '.join(worn))
            index = self.app.outfits
            if npc.outfit and index:
                total = len(index[1].get(npc.outfit, []))
                new_mask = 0
                for n in worn: new_mask |= cd.mask(self.store.items[n].armo_slots)
                kept = len(cd.kept_outfit_items(npc, new_mask, index))
                lines.append(f'Keeps {kept} of the {total} items of the default outfit; the rest share biped slots with the new clothing.')
            elif not npc.outfit: lines.append('The character has no default outfit; the Clothing Studio outfit becomes it.')
        else: lines.append('Wears its default outfit. Select a clothing item and press Put item on.')
        self.npc_info.configure(text='\n'.join(lines)); self.schedule_preview()

    def dress(self):
        npc, item = self.people.selected(), self.item()
        if not npc or not item: messagebox.showinfo('Put item on', 'Select a clothing item and a character first.', parent=self.root); return
        try: removed = self.store.dress(npc, item.name)
        except ValueError as e: messagebox.showerror('Put item on', str(e), parent=self.root); return
        self.changed(); self.people.fill((npc.plugin.lower(), npc.formid)); self.show_npc()
        self.app.say(f'{npc.editor_id} wears {item.name}' + (f' instead of {", ".join(removed)} (same biped slots)' if removed else '') + '. Save to write the outfit.')

    def undress(self, everything=False):
        npc, item = self.people.selected(), self.item()
        if not npc or not self.store.worn(npc): return
        self.store.undress(npc, None if everything else (item.name if item else None))
        self.changed(); self.people.fill((npc.plugin.lower(), npc.formid)); self.show_npc()

    def refresh(self):
        """After saving: fitted meshes are now read back from disk."""
        self.fill(self.current); self.people.fill()

    # ------------------------------------------------------------ preview
    def schedule_preview(self):
        if self.preview_job: self.root.after_cancel(self.preview_job)
        self.preview_job = self.root.after(200, self.preview)

    def item_shapes(self, name):
        if name not in self.shapes:
            try: self.shapes[name] = self.store.preview(name)
            except Exception as e: self.shapes[name] = []; self.app.say(f'Could not read {name} for the preview: {e}')
        return self.shapes[name]

    def preview(self):
        self.preview_job = None
        if self.app.tabs.select() != str(self.frame): return
        npc, item = self.people.selected(), self.item()
        gender = item.gender if item else (npc.gender if npc else 1)
        mesh = self.app.mesh(gender)
        if not mesh: self.note.configure(text=f'Preview unavailable: {self.app.mesh_errors.get(gender)}'); return
        values, body = self.app.body_values(npc, gender)
        names = [n for n in (self.store.worn(npc) if npc else []) if self.store.items[n].gender == gender]
        if item and item.name not in names: names.append(item.name)
        meshes = mesh.morph(values)
        zmin, zmax, radius = self.app.bounds[gender]
        for i, name in enumerate(names):
            color = CLOTH_COLORS[i % len(CLOTH_COLORS)]
            for verts, tris, morphs in self.item_shapes(name):
                verts = bd.morphed(verts, morphs, values); meshes.append((verts, tris, color))
                zmax = max(zmax, max(v[2] for v in verts) + 2)
        for i, yaw in enumerate((0, 90)):
            ppm, _ = bd.render(meshes, PREVIEW[0], PREVIEW[1], yaw, (zmin, zmax, radius))
            self.view_images[i] = tk.PhotoImage(data=ppm, format='PPM')
            self.views.itemconfigure(self.view_items[i], image=self.view_images[i])
        who = f'{npc.editor_id} with ' + (f'Body Studio body {body}' if body else 'the built body') if npc else 'The built body'
        self.note.configure(text=f'{who}, wearing {", ".join(names) or "no Clothing Studio items"}. The clothing uses the same LooksMenu morphs as the body, so it follows each character\'s body in game.')


def main(argv=None):
    request = parse(sys.argv[1:] if argv is None else argv)
    if forward(request): return
    root = tk.Tk()
    root.report_callback_exception = lambda *e: messagebox.showerror('Body Studio', ''.join(traceback.format_exception(*e))[-1500:])
    Studio(root, request)
    root.mainloop()


if __name__ == '__main__':
    main()
