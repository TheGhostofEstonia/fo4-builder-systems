"""Room project editing, staging and publishing in the existing worker owner."""
import json
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from . import ROOT
from .authoring import RoomProject, ROOM_PRESETS, FIXTURE_PRESETS, stage_project, publish_project


class AuthoringPage:
    def __init__(self, lab, notebook):
        self.lab, self.project, self.path, self.plan = lab, RoomProject(), None, None
        frame = ttk.Frame(notebook, padding=12)
        notebook.add(frame, text='Fixture and room presets')
        ttk.Label(frame, text='Edit one fixture assembly as one action. Undo here restores the project; publishing writes a separate ESP.', wraplength=760).pack(anchor='w')
        row = ttk.Frame(frame)
        row.pack(fill='x', pady=5)
        for title, command in [('Open', self.open), ('Save', self.save), ('Undo', self.undo), ('Redo', self.redo)]:
            ttk.Button(row, text=title, command=command).pack(side='left', padx=3)
        self.room = tk.StringVar(value=self.project.data['room_preset'])
        self.fixture = tk.StringVar(value='warm')
        ttk.Combobox(row, textvariable=self.room, values=tuple(ROOM_PRESETS), state='readonly', width=12).pack(side='left', padx=5)
        ttk.Button(row, text='Apply room preset', command=self.apply_room).pack(side='left')
        row2 = ttk.Frame(frame)
        row2.pack(fill='x', pady=4)
        ttk.Combobox(row2, textvariable=self.fixture, values=tuple(FIXTURE_PRESETS), state='readonly', width=16).pack(side='left', padx=3)
        ttk.Button(row2, text='Add fixture assembly', command=self.add_fixture).pack(side='left', padx=3)
        ttk.Button(row2, text='Apply JSON edits', command=self.apply).pack(side='left', padx=3)
        self.editor = tk.Text(frame, height=12, wrap='none', undo=False)
        self.editor.pack(fill='both', expand=True, pady=5)
        self.render()
        lab.button(frame, 'Build and stage authored room', self.stage)
        lab.button(frame, 'Publish staged authored room', self.publish)
        ttk.Label(frame, text='Positions/radii use game units. Material emission RGB follows the companion light. No mesh reduction is applied.\nClose CK and Fallout 4 before publishing. Native CK record undo is a separate capability.', wraplength=760).pack(anchor='w', pady=5)

    def render(self):
        self.editor.delete('1.0', 'end')
        self.editor.insert('1.0', json.dumps(self.project.data, indent=2))
        self.room.set(self.project.data['room_preset'])

    def apply(self):
        if self.lab.busy:
            return False
        try:
            self.project.replace(json.loads(self.editor.get('1.0', 'end')))
            self.render()
            return True
        except Exception as error:
            messagebox.showerror('Room project', str(error))
            return False

    def apply_room(self):
        choice = self.room.get()
        if self.apply():
            value = json.loads(json.dumps(self.project.data))
            value['room_preset'] = choice
            self.project.replace(value)
            self.render()

    def add_fixture(self):
        if self.apply():
            value = json.loads(json.dumps(self.project.data))
            used = {f['id'] for f in value['fixtures']}
            index = 1
            while 'Fixture'+str(index) in used:
                index += 1
            value['fixtures'].append({'id': 'Fixture'+str(index), 'preset': self.fixture.get(), 'position': [0, 100, 170], 'switch': True})
            try:
                self.project.replace(value)
                self.render()
            except ValueError as error:
                messagebox.showerror('Room project', str(error))

    def undo(self):
        if not self.lab.busy and self.project.undo():
            self.render()

    def redo(self):
        if not self.lab.busy and self.project.redo():
            self.render()

    def open(self):
        if self.lab.busy:
            return
        path = filedialog.askopenfilename(title='Lighting room project', initialdir=ROOT/'projects', filetypes=[('Lighting project', '*.json')])
        if path:
            try:
                self.project = RoomProject(json.loads(Path(path).read_text(encoding='utf-8-sig')))
                self.path, self.plan = Path(path), None
                self.render()
            except Exception as error:
                messagebox.showerror('Room project', str(error))

    def save(self):
        if not self.apply():
            return False
        if self.path is None:
            directory = ROOT/'projects'/self.project.data['id']
            directory.mkdir(parents=True, exist_ok=True)
            path = filedialog.asksaveasfilename(title='Save lighting project', initialdir=directory, initialfile='room.json', defaultextension='.json', filetypes=[('Lighting project', '*.json')])
            if not path:
                return False
            self.path = Path(path)
        self.project.save(self.path)
        return True

    def stage(self):
        if self.save():
            path = self.path
            def run():
                plan = stage_project(path, log=self.lab.log)
                # A worker result is data only; Tk state is updated through poll.
                latest = ROOT/'projects'/plan['id']/'latest-stage.json'
                latest.write_text(json.dumps({'plan': str(Path(plan['build'])/'plan.json')}))
                return 'Authored room staged. Preview: '+plan['coc']
            self.lab.work(run)

    def publish(self):
        name = self.project.data['id']
        def run():
            path = json.loads((ROOT/'projects'/name/'latest-stage.json').read_text())['plan']
            return 'Published. Rollback receipt: '+publish_project(path)['receipt']
        self.lab.work(run)
