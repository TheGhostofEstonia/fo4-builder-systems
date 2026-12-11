"""Small project/clip editor; no hand editing JSON or receipt paths required."""
from pathlib import Path
import json,tkinter as tk
from tkinter import ttk,filedialog,messagebox
from installation import write
from behavior_pipeline import ROOT,read_project,identifier
TEST_ACTIONS=('ActionIdle','ActionActivate','ActionJump','ActionDraw','ActionSheath','ActionMoveStart','ActionMoveStop')
ENTRY_MODES={'Linked core (tested)':'linked','Native MT selector (experimental)':'subgraph','Root graph (diagnostic)':'direct'}

class Editor:
    def __init__(self,parent,path,on_save):
        self.path=Path(path).resolve();self.on_save=on_save
        self.data=json.loads(self.path.read_text()) if self.path.is_file() else {'id':'MyBehavior','profile':'human_third','entry_mode':'linked','probe_triggers':True,'states':[]}
        self.window=tk.Toplevel(parent);self.window.title('Animation project - clips and transitions');self.window.geometry('1020x690')
        body=ttk.Frame(self.window,padding=15);body.pack(fill='both',expand=True)
        self.name=tk.StringVar(value=self.data['id']);self.cell=tk.StringVar(value=self.data.get('test_cell','FAPAnimationLab'))
        self.profile=tk.StringVar(value=self.data.get('profile','human_third'))
        for label,var in [('Project name',self.name),('Test cell',self.cell)]:
            line=ttk.Frame(body);line.pack(fill='x',pady=3);ttk.Label(line,text=label,width=18).pack(side='left');ttk.Entry(line,textvariable=var).pack(side='left',fill='x',expand=True)
        line=ttk.Frame(body);line.pack(fill='x',pady=3);ttk.Label(line,text='Skeleton profile',width=18).pack(side='left')
        ttk.Combobox(line,textvariable=self.profile,values=[p.stem for p in (ROOT/'profiles').glob('*.json')],state='readonly').pack(side='left')
        self.mode=tk.StringVar(value=next(label for label,value in ENTRY_MODES.items() if value==self.data.get('entry_mode','subgraph')))
        line=ttk.Frame(body);line.pack(fill='x',pady=3);ttk.Label(line,text='Graph integration',width=18).pack(side='left')
        ttk.Combobox(line,textvariable=self.mode,values=list(ENTRY_MODES),state='readonly',width=37).pack(side='left')
        ttk.Label(body,text='The first clip is the default. Select a row to edit it; use Move up to change the default. FBXs are converted automatically.',wraplength=950).pack(anchor='w',pady=9)
        self.tree=ttk.Treeview(body,columns=('name','source','loop','return'),show='headings',height=9)
        for col,label,width in [('name','Name',130),('source','FBX / HKX',570),('loop','Loop',60),('return','After one-shot',130)]:
            self.tree.heading(col,text=label);self.tree.column(col,width=width)
        self.tree.pack(fill='both',expand=True);self.tree.bind('<<TreeviewSelect>>',self.select)
        controls=ttk.Frame(body);controls.pack(fill='x',pady=6)
        for label,fn in [('Add clips...',self.add),('Remove',self.remove),('Move up',self.up)]:ttk.Button(controls,text=label,command=fn).pack(side='left',padx=3)
        fields=ttk.LabelFrame(body,text='Selected clip',padding=10);fields.pack(fill='x')
        self.clip_name=tk.StringVar();self.loop=tk.BooleanVar(value=True);self.after=tk.StringVar();self.motion=tk.StringVar(value='in_place');self.action=tk.StringVar()
        self.reset_actor=tk.BooleanVar()
        ttk.Label(fields,text='Name').grid(row=0,column=0,sticky='w');ttk.Entry(fields,textvariable=self.clip_name).grid(row=0,column=1,sticky='ew',padx=6)
        ttk.Checkbutton(fields,text='Loop',variable=self.loop).grid(row=0,column=2,sticky='w',padx=10)
        ttk.Label(fields,text='Then go to').grid(row=0,column=3);self.returns=ttk.Combobox(fields,textvariable=self.after,width=20);self.returns.grid(row=0,column=4,padx=6)
        ttk.Label(fields,text='FBX root motion').grid(row=1,column=0,sticky='w',pady=8)
        ttk.Combobox(fields,textvariable=self.motion,values=('in_place','planar','full'),state='readonly',width=18).grid(row=1,column=1,sticky='w',padx=6)
        ttk.Label(fields,text='Actor action').grid(row=1,column=2)
        ttk.Combobox(fields,textvariable=self.action,values=('',*TEST_ACTIONS),width=22).grid(row=1,column=3,columnspan=2,padx=6)
        fields.columnconfigure(1,weight=1);ttk.Button(fields,text='Apply row changes',command=self.apply).grid(row=2,column=4,sticky='e')
        ttk.Checkbutton(fields,text='Reset actor to start after finishing',variable=self.reset_actor).grid(row=2,column=0,columnspan=3,sticky='w')
        self.note=tk.StringVar(value='Save before building. Existing advanced project settings are retained.')
        ttk.Label(body,textvariable=self.note,wraplength=950).pack(anchor='w',pady=8)
        bottom=ttk.Frame(body);bottom.pack(fill='x')
        ttk.Button(bottom,text='Save project',command=self.save).pack(side='right',padx=5)
        ttk.Button(bottom,text='Save project as...',command=lambda:self.save(as_new=True)).pack(side='right',padx=5)
        self.refresh()
    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        for i,s in enumerate(self.data['states']):self.tree.insert('', 'end',iid=str(i),values=(s['name'],s['animation'],s.get('loop',True),s.get('return_to','Stay')))
        self.returns.configure(values=['']+[s['name'] for s in self.data['states']])
    def select(self,event=None):
        selected=self.tree.selection()
        if not selected:return
        s=self.data['states'][int(selected[0])];self.clip_name.set(s['name']);self.loop.set(s.get('loop',True));self.after.set(s.get('return_to',''));self.motion.set(s.get('root_motion','in_place'));self.action.set(s.get('action',''))
        self.reset_actor.set(s.get('reset_actor',False))
    def add(self):
        paths=filedialog.askopenfilenames(parent=self.window,filetypes=[('Animation clips','*.hkx *.fbx')])
        for path in paths:
            stem=''.join(c for c in Path(path).stem if c.isascii() and (c.isalnum() or c=='_'))[:40] or 'Clip'
            if not stem[0].isalpha():stem='Clip_'+stem
            name=stem;i=2
            while name.lower() in [s['name'].lower() for s in self.data['states']]:name=stem+'_'+str(i);i+=1
            state={'name':name,'animation':str(Path(path).resolve()),'event':'FAP_'+name,'loop':True}
            used={s.get('action') for s in self.data['states']}
            action=next((a for a in TEST_ACTIONS if a not in used),None)
            if action:state['action']=action
            self.data['states'].append(state)
        self.refresh()
    def remove(self):
        selected=self.tree.selection()
        if selected:del self.data['states'][int(selected[0])];self.refresh()
    def up(self):
        selected=self.tree.selection()
        if not selected or int(selected[0])==0:return
        i=int(selected[0]);states=self.data['states'];states[i-1],states[i]=states[i],states[i-1];self.refresh();self.tree.selection_set(str(i-1))
    def apply(self):
        selected=self.tree.selection()
        if not selected:return True
        try:
            name=identifier(self.clip_name.get().strip());index=int(selected[0]);state=self.data['states'][index];old=state['name']
            if self.reset_actor.get() and (self.loop.get() or not self.after.get()):raise ValueError('Reset requires Loop off and a return state in Then go to')
            if any(i!=index and s['name'].lower()==name.lower() for i,s in enumerate(self.data['states'])):raise ValueError('Clip names must be unique')
            event=state.get('event','FAP_'+old)
            if event=='FAP_'+old:event='FAP_'+name
            previous_motion=state.get('root_motion','in_place')
            state.update(name=name,event=event,loop=self.loop.get(),root_motion=self.motion.get())
            state['reset_actor']=self.reset_actor.get()
            if self.motion.get()!='in_place':state['motion']='animation_driven'
            elif previous_motion!='in_place' and state.get('motion')=='animation_driven':state['motion']='in_place'
            if self.after.get() and not self.loop.get():state['return_to']=self.after.get()
            else:state.pop('return_to',None)
            if self.action.get():state['action']=self.action.get()
            else:state.pop('action',None)
            if name!=old:
                for s in self.data['states']:
                    if s.get('return_to')==old:s['return_to']=name
            self.refresh();self.tree.selection_set(str(index));self.note.set('Row updated. Save the project to keep these changes.');return True
        except ValueError as error:messagebox.showerror('Clip settings',str(error),parent=self.window);return False
    def save(self,as_new=False):
        if not self.apply():return
        try:
            old_id=self.data['id']
            self.data.update(id=identifier(self.name.get().strip()),profile=self.profile.get(),test_cell=self.cell.get().strip(),entry_mode=ENTRY_MODES[self.mode.get()])
            if self.data['id']!=old_id:self.data['output']=str(ROOT/'behavior-projects'/self.data['id'])
            self.data.setdefault('output',str(ROOT/'behavior-projects'/self.data['id']))
            if as_new:
                target=filedialog.asksaveasfilename(parent=self.window,defaultextension='.json',initialfile=self.data['id']+'.json',filetypes=[('Animation project','*.json')])
                if not target:return
                # Preserve input locations when saving in another directory.
                for state in self.data['states']:
                    p=Path(state['animation']);state['animation']=str(p if p.is_absolute() else (self.path.parent/p).resolve())
                out=Path(self.data['output']);self.data['output']=str(out if out.is_absolute() else (self.path.parent/out).resolve())
                for field in ('mapping','source_plugin','profile'):
                    value=self.data.get(field)
                    if value and (field!='profile' or Path(value).suffix.lower()=='.json'):
                        p=Path(value);self.data[field]=str(p if p.is_absolute() else (self.path.parent/p).resolve())
                self.path=Path(target).resolve()
            raw=json.dumps(self.data,indent=2).encode();previous=self.path.read_bytes() if self.path.exists() else None
            write(self.path,raw)
            try:read_project(self.path)
            except Exception:
                if previous is not None:write(self.path,previous)
                else:self.path.unlink()
                raise
            self.on_save(str(self.path));self.note.set('Saved: '+str(self.path))
        except Exception as error:messagebox.showerror('Project settings',str(error),parent=self.window)
