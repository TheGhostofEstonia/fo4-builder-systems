"""Creature project authoring UI. Long operations use saved, checked snapshots."""
from __future__ import annotations
import argparse
import copy
import hashlib
import importlib
import json
import math
import os
from pathlib import Path
import queue
import re
import tempfile
import threading
import tkinter as tk
from tkinter import filedialog,messagebox,ttk

ROOT=Path(__file__).resolve().parent
MAX_PROJECT_BYTES=1024*1024
MAX_LOG_CHARS=1024*1024
BEHAVIOR_MODES=('Reuse template behavior','Author a new ground-creature graph')
CLIP_ROLES=('idle','walk','run','turn_left','turn_right','attack','death')
AI_CHOICES={'aggression':('Inherit','Unaggressive','Aggressive','Very aggressive','Frenzied'),
            'confidence':('Inherit','Cowardly','Cautious','Average','Brave','Foolhardy'),
            'assistance':('Inherit','Helps nobody','Helps allies','Helps friends and allies')}
ATTACHMENTS=('combat_style','factions','packages','keywords','spells','race_spells','voice_type','death_item','body_parts','attack_spell')

def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def json_object(text):
    value=json.loads(text,parse_constant=lambda value:(_ for _ in ()).throw(ValueError('Nonfinite JSON value: '+value)))
    if not isinstance(value,dict):raise ValueError('Advanced CK data must be a JSON object.')
    return value

class Application:
    def __init__(self,root,path=None,backend=None):
        self.root=root;self.backend=backend;self.path=None;self.document={};self.disk_hash=None
        self.revision=0;self.dirty=False;self.filling=False;self.events=queue.Queue();self.stop=threading.Event()
        self.worker=None;self.busy=False;self.job=0;self.closed=False;self.closing=False;self.report=None;self.attachment_paths=[]
        self.variables={key:tk.StringVar(root) for key in ('id','display_name','donor_folder','donor_race','donor_npc','model_receipt','animations','behavior','physics','output')}
        self.behavior_mode=tk.StringVar(root,value=BEHAVIOR_MODES[0])
        self.behavior_document={'kind':'creature_behavior','version':1,'clips':[]}
        self.behavior_path=None;self.behavior_disk_hash=None;self.behavior_base=None;self.behavior_error=None
        self.physics_document=None;self.physics_path=None;self.physics_disk_hash=None;self.physics_dirty=False;self.physics_rig=None
        self.form_loading=False;self.clip_pending=False;self.body_pending=False;self.controller_pending=False;self.ai_pending=False
        self.metadata_request=0
        self.path_text=tk.StringVar(root,value='No project selected');self.status=tk.StringVar(root,value='Create or open a creature project. Choose donor-compatible physics or authored skeleton/ragdoll settings.')
        self.root.title('Fallout 4 Creature Studio');self.root.geometry('1120x850');self.root.minsize(800,650)
        self.make_ui()
        for variable in self.variables.values():variable.trace_add('write',self.edited)
        self.behavior_mode.trace_add('write',self.behavior_mode_changed)
        for name,mapping in [('clip',self.clip_fields),('body',self.body_fields),('controller',self.controller_fields),('ai',{**self.ai_fields,**self.stat_fields})]:
            for variable in mapping.values():variable.trace_add('write',lambda *_,name=name:self.form_edited(name))
        self.body_head.trace_add('write',lambda *_:self.form_edited('body'))
        self.data.bind('<<Modified>>',self.data_edited)
        self.files.bind('<<Modified>>',self.files_edited)
        self.root.protocol('WM_DELETE_WINDOW',self.close)
        self.root.bind('<Control-s>',lambda event:self.ui_action(self.save_project))
        self.root.bind('<Control-o>',lambda event:self.choose_open())
        self.root.bind('<Control-n>',lambda event:self.choose_new())
        self.root.bind('<Destroy>',self.destroyed,add='+')
        self.poll_id=self.root.after(50,self.poll)
        if path:self.open_project(path)
        else:self.fill({'kind':'creature_project','version':1,'id':'MyCreature','display_name':'My Creature','donor':{'folder':'molerat','race':'0001D810','npc':'0001D966'},'model_receipt':'assets/model-export.json','animations':'animations','behavior':'behavior.json','data':{},'output':'build'})

    def api(self):
        if self.backend is None:self.backend=importlib.import_module('creature_project')
        return self.backend

    def make_ui(self):
        bar=ttk.Frame(self.root,padding=8);bar.pack(fill='x')
        for text,command in [('New project',self.choose_new),('Open project',self.choose_open),('Save',lambda:self.ui_action(self.save_project)),('Save as',self.choose_save_as),('Latest report',lambda:self.ui_action(self.show_latest))]:
            ttk.Button(bar,text=text,command=command).pack(side='left',padx=(0,6))
        ttk.Label(self.root,textvariable=self.path_text,padding=(12,0,12,7)).pack(fill='x')
        notebook=ttk.Notebook(self.root);notebook.pack(fill='both',expand=True,padx=10,pady=4);self.notebook=notebook
        self.pages={};self.tabs=self.pages;self.page_groups={};self.subnotebooks={}
        quick=ttk.Frame(notebook,padding=12);notebook.add(quick,text='Start');self.pages['start']=quick;self.make_quickstart(quick)
        behavior=ttk.Frame(notebook,padding=10);notebook.add(behavior,text='Animations');self.pages['behavior']=behavior;self.make_behavior_ui(behavior)
        physics=ttk.Frame(notebook,padding=10);notebook.add(physics,text='Physics');self.pages['physics']=physics;self.make_physics_ui(physics)
        advanced=ttk.Frame(notebook,padding=10);notebook.add(advanced,text='AI');self.pages['ai']=advanced;self.make_ai_ui(advanced)
        for key,label in [('review','Review'),('advanced','Advanced')]:
            page=ttk.Frame(notebook,padding=3);notebook.add(page,text=label);self.pages[key]=page
            inner=ttk.Notebook(page);inner.pack(fill='both',expand=True);self.subnotebooks[key]=inner
        settings=ttk.Frame(self.subnotebooks['advanced'],padding=10);self.subnotebooks['advanced'].add(settings,text='Project');self.pages['project']=settings;self.page_groups['project']='advanced'
        ttk.Label(settings,text='A new creature combines a skinned model, matching animation and physical skeletons, behavior, skin records and actor data. Leave physics settings blank to retain donor-compatible physics, or supply authored capsule/controller settings for the new rig.',wraplength=1020).pack(fill='x',pady=(0,10))
        fields=ttk.Frame(settings);fields.pack(fill='x');fields.columnconfigure(1,weight=1)
        definitions=[('Identifier','id',None),('Display name','display_name',None),('Donor actor folder','donor_folder',None),('Vanilla donor Race FormID','donor_race',None),('Vanilla donor NPC FormID','donor_npc',None),('Model export receipt (required)','model_receipt','file'),('Animation FBX folder','animations','directory'),('Skeleton/ragdoll settings (optional)','physics','file'),('Build output folder','output','directory')]
        for row,(label,key,kind) in enumerate(definitions):
            ttk.Label(fields,text=label).grid(row=row,column=0,sticky='w',padx=(0,10),pady=3)
            ttk.Entry(fields,textvariable=self.variables[key]).grid(row=row,column=1,sticky='ew',pady=3)
            if kind:ttk.Button(fields,text='Browse…',command=lambda key=key,kind=kind:self.browse(key,kind)).grid(row=row,column=2,padx=(8,0))
        ttk.Label(settings,text='Common creation steps are on Start here. These native record-template fields remain available for advanced work. Paths are relative to the project; generated outputs stay outside live Data until an explicit installation.',wraplength=1020).pack(fill='x',pady=(8,0))
        advanced=ttk.Frame(self.subnotebooks['advanced'],padding=10);self.subnotebooks['advanced'].add(advanced,text='CK data');self.pages['data']=advanced;self.page_groups['data']='advanced'
        ttk.Label(advanced,text='Optional typed settings. {} and omitted keys retain donor data. Explicit packages, factions, keywords, spells and race_spells arrays replace that collection; [] clears it. Race abilities and Actor spells are separate. attack_spell accepts a vanilla SPEL FormID or null to remove spells from all native attacks. actor_values override matching values. AI: aggression 0–3, confidence 0–4, assistance 0–2. Other keys: combat_style, voice_type, death_item, body_parts.',wraplength=1020).pack(fill='x',pady=(0,8))
        ttk.Label(advanced,text='factions: [{"form_id":"00000000","rank":0}]     actor_values: [{"form_id":"00000000","value":100.0}]\npackages / keywords / spells / race_spells: ["00000000"]     Replace FormID placeholders before building.',wraplength=1020).pack(fill='x',pady=(0,8))
        self.data=tk.Text(advanced,wrap='none',undo=True,height=14,font=('Consolas',10));self.data.pack(fill='both',expand=True)
        ttk.Button(advanced,text='Format JSON',command=lambda:self.ui_action(self.format_data)).pack(anchor='w',pady=6)
        assets=ttk.Frame(self.subnotebooks['advanced'],padding=10);self.subnotebooks['advanced'].add(assets,text='Assets');self.pages['assets']=assets;self.page_groups['assets']='advanced'
        ttk.Label(assets,text='Explicit files to copy into the staged Data folder, including authored materials, textures, morphs, sounds and scripts. Use a JSON array of {"source":"assets/Materials/MyCreature.bgsm","destination":"Materials/MyCreature.bgsm"}. Sources are relative to this project; destinations are bounded Data-relative resource paths. Generated creature assets and plugins cannot be overwritten.',wraplength=1020).pack(fill='x',pady=(0,8))
        self.files=tk.Text(assets,wrap='none',undo=True,height=14,font=('Consolas',10));self.files.pack(fill='both',expand=True)
        self.report_widgets={}
        for name,label in [('readiness','Readiness'),('attachments','Attachments'),('handoff','Creation Kit handoff'),('report','Full report'),('log','Operation log')]:
            frame=ttk.Frame(self.subnotebooks['review'],padding=8);self.subnotebooks['review'].add(frame,text=label)
            self.pages[name]=frame;self.page_groups[name]='review'
            if name=='readiness':
                self.readiness_tree=ttk.Treeview(frame,columns=('component','state','detail'),show='headings',height=7)
                for key,label,width in [('component','Step',220),('state','Status',110),('detail','What to do',650)]:self.readiness_tree.heading(key,text=label);self.readiness_tree.column(key,width=width)
                self.readiness_tree.pack(fill='both',expand=True)
                self.readiness_tree.bind('<Double-1>',lambda event:self.open_readiness_step())
                ttk.Button(frame,text='Go to selected step',command=self.open_readiness_step).pack(anchor='w',pady=5)
            if name=='attachments':
                ttk.Label(frame,text='Typed record/data attachments — authored, donor-retained, missing and unverified').pack(anchor='w')
                self.attachments_text=tk.Text(frame,wrap='word',state='disabled',height=14,font=('Consolas',10));self.attachments_text.pack(fill='both',expand=True,pady=(5,8))
                ttk.Label(frame,text='Available source/build files').pack(anchor='w')
                widget=tk.Listbox(frame,exportselection=False,height=8);widget.pack(fill='both',expand=True)
                ttk.Button(frame,text='Open selected attachment',command=lambda:self.ui_action(self.open_attachment)).pack(anchor='w',pady=6)
            else:
                widget=tk.Text(frame,wrap='word' if name in ('readiness','handoff') else 'none',state='disabled',font=('Consolas',10));widget.pack(fill='both',expand=True)
            self.report_widgets[name]=widget
        operations=ttk.Frame(self.root,padding=8);operations.pack(fill='x');self.operation_buttons={}
        for i,(operation,label) in enumerate([('check','Check project'),('build','Build staged creature'),('generate_metadata','Generate CK animation data'),('install','Install checked creature'),('update_assets','Update creature assets only'),('install_metadata','Install CK animation data')]):
            button=ttk.Button(operations,text=label,command=lambda operation=operation:self.ui_action(lambda:self.run(operation)));button.grid(row=i//3,column=i%3,sticky='ew',padx=(0,8),pady=3);self.operation_buttons[operation]=button
        self.stop_button=ttk.Button(operations,text='Stop operation',command=self.stop.set,state='disabled');self.stop_button.grid(row=0,column=3,rowspan=2,padx=7)
        self.metadata_text=tk.StringVar(self.root,value='Build, then generate CK animation data.');self.metadata_ready=False;self.last_metadata_detail=None
        ttk.Label(self.root,textvariable=self.metadata_text,wraplength=1040,padding=(10,0)).pack(fill='x')
        ttk.Label(self.root,text='Full Install protects an edited plugin. Update assets only preserves existing CK record edits. Installation leaves plugin activation/load order unchanged. Asset checks, native CK animation metadata and gameplay verification are separate steps.',wraplength=1040,padding=(10,0)).pack(fill='x')
        ttk.Label(self.root,textvariable=self.status,wraplength=1040,padding=10).pack(fill='x')

    def select_page(self,page):
        group=self.page_groups.get(page)
        self.notebook.select(self.pages[group or page])
        if group:self.subnotebooks[group].select(self.pages[page])

    def go_to(self,page):self.select_page(page)

    def form_edited(self,name):
        if not self.filling and not self.form_loading:setattr(self,name+'_pending',True);self.edited()

    def flush_forms(self):
        if self.clip_pending:self.apply_clip()
        if self.controller_pending:self.apply_controller()
        if self.body_pending:self.apply_body()
        if self.ai_pending:self.apply_ai_fields()

    def make_quickstart(self,frame):
        ttk.Label(frame,text='Create a new race and creature',font=('Segoe UI',15,'bold')).pack(anchor='w')
        ttk.Label(frame,text='Use your own Blender rig and animations. New ground-creature graphs do not require the template animal’s bone names. The native record template supplies CK record defaults; it is not the new creature’s anatomy.',wraplength=980).pack(fill='x',pady=(5,14))
        fields=ttk.Frame(frame);fields.pack(fill='x');fields.columnconfigure(1,weight=1)
        for row,(label,key) in enumerate([('Name shown in game','display_name'),('Unique identifier','id')]):
            ttk.Label(fields,text=label).grid(row=row,column=0,sticky='w',padx=(0,10),pady=4)
            ttk.Entry(fields,textvariable=self.variables[key]).grid(row=row,column=1,sticky='ew',pady=4)
        ttk.Label(fields,text='Behavior').grid(row=2,column=0,sticky='w')
        ttk.Combobox(fields,textvariable=self.behavior_mode,values=BEHAVIOR_MODES,state='readonly',width=45).grid(row=2,column=1,sticky='w',pady=4)
        ttk.Button(frame,text='Create project…',command=self.choose_new).pack(anchor='w',pady=12)
        for title,detail,page in [
            ('1. Export the model and rig','In Blender: Fallout → Creature authoring. Select the skinned meshes, choose the rig and export a saved copy.','project'),
            ('2. Assign animation roles','Choose idle, walk, optional run/turn/death clips and attacks. Walking clips need forward Root travel; attacks need a HitFrame.','behavior'),
            ('3. Review skeleton and physics','Generate a capsule draft from your exported rig, then edit body sizes, masses and joints.','physics'),
            ('4. Choose AI and gameplay','Start with timid, defensive or hostile behavior, set health/damage and attach native CK data by name.','ai'),
            ('5. Check, build and review','Build → Generate CK animation data → Install creature → Install CK animation data. Staging is private and installation leaves plugin activation unchanged.','readiness')]:
            row=ttk.Frame(frame);row.pack(fill='x',pady=7)
            ttk.Button(row,text=title,command=lambda page=page:self.go_to(page),width=36).pack(side='left',anchor='n')
            ttk.Label(row,text=detail,wraplength=650).pack(side='left',fill='x',expand=True,padx=12)
        ttk.Label(frame,text='Flying, swimming and entirely different locomotion contracts need additional native graph work. Advanced CK fields remain editable.',wraplength=980).pack(fill='x',pady=12)

    def behavior_mode_changed(self,*_):
        if self.filling:return
        if self.behavior_mode.get()==BEHAVIOR_MODES[1] and not self.variables['behavior'].get().strip():self.variables['behavior'].set('behavior.json')
        self.edited();self.draw_behavior()

    def make_behavior_ui(self,frame):
        ttk.Label(frame,text='Assign clips to ground-creature actions. A new graph is generated from these roles; the original template graph is retained when Reuse is selected.',wraplength=1000).pack(fill='x')
        line=ttk.Frame(frame);line.pack(fill='x',pady=5)
        ttk.Combobox(line,textvariable=self.behavior_mode,values=BEHAVIOR_MODES,state='readonly',width=43).pack(side='left')
        ttk.Entry(line,textvariable=self.variables['behavior']).pack(side='left',fill='x',expand=True,padx=6)
        ttk.Button(line,text='Open recipe…',command=lambda:self.ui_action(self.choose_behavior)).pack(side='left')
        self.clips=ttk.Treeview(frame,columns=('id','role','source','event','hit_time'),show='headings',height=6)
        for key,label,width in [('id','Name',120),('role','Role',90),('source','Animation FBX / HKX',440),('event','Attack event',145),('hit_time','Hit time (s)',80)]:self.clips.heading(key,text=label);self.clips.column(key,width=width)
        self.clips.pack(fill='both',expand=True,pady=5);self.clips.bind('<<TreeviewSelect>>',self.select_clip)
        self.clip_fields={key:tk.StringVar(self.root) for key in ('id','role','source','event','hit_time')}
        fields=ttk.LabelFrame(frame,text='Selected clip',padding=7);fields.pack(fill='x')
        for col,(key,label) in enumerate([('id','Name'),('role','Role'),('event','Attack event'),('hit_time','Hit time in seconds')]):
            ttk.Label(fields,text=label).grid(row=0,column=col,sticky='w',padx=3)
            widget=ttk.Combobox(fields,textvariable=self.clip_fields[key],values=CLIP_ROLES,state='readonly',width=14) if key=='role' else ttk.Entry(fields,textvariable=self.clip_fields[key],width=22)
            widget.grid(row=1,column=col,sticky='ew',padx=3);fields.columnconfigure(col,weight=1)
        ttk.Entry(fields,textvariable=self.clip_fields['source']).grid(row=2,column=0,columnspan=3,sticky='ew',padx=3,pady=5)
        ttk.Button(fields,text='Choose animation…',command=self.choose_clip_source).grid(row=2,column=3,sticky='ew',padx=3)
        row=ttk.Frame(frame);row.pack(fill='x',pady=5)
        for label,fn in [('Add clip',self.new_clip),('Apply clip changes',lambda:self.ui_action(self.apply_clip)),('Remove selected',self.remove_clip),('Starter idle / walk rows',self.starter_clips)]:ttk.Button(row,text=label,command=fn).pack(side='left',padx=(0,7))
        ttk.Label(frame,text='Idle is required. Add Walk for a walking creature. Attack event names connect native CK attacks to the graph; a hit time creates HitFrame, or leave it blank to retain an authored HitFrame. No attack damage is produced by the preview.',wraplength=1000).pack(fill='x',pady=4)
        preview=ttk.Frame(frame);preview.pack(fill='both',expand=True,pady=5);preview.rowconfigure(0,weight=1);preview.columnconfigure(0,weight=1)
        self.graph_canvas=tk.Canvas(preview,height=165,bg='#17212b',highlightthickness=0);self.graph_canvas.grid(row=0,column=0,sticky='nsew')
        vertical=ttk.Scrollbar(preview,orient='vertical',command=self.graph_canvas.yview);vertical.grid(row=0,column=1,sticky='ns')
        horizontal=ttk.Scrollbar(preview,orient='horizontal',command=self.graph_canvas.xview);horizontal.grid(row=1,column=0,sticky='ew')
        self.graph_canvas.configure(yscrollcommand=vertical.set,xscrollcommand=horizontal.set)
        self.graph_canvas.bind('<Button-1>',self.pick_graph_clip);self.graph_nodes=[]
        self.new_clip()

    def load_behavior(self,path):
        self.behavior_path=Path(path).resolve();self.behavior_base=self.behavior_path.parent
        self.behavior_disk_hash=digest(path) if self.behavior_path.is_file() else None;self.behavior_error=None
        self.behavior_document={'kind':'creature_behavior','version':1,'clips':[]}
        if self.behavior_disk_hash:
            try:
                if self.behavior_path.stat().st_size>MAX_PROJECT_BYTES:raise ValueError('Behavior recipe exceeds 1 MiB.')
                value=json_object(self.behavior_path.read_text(encoding='utf-8-sig'))
                if value.get('kind')!='creature_behavior' or value.get('version')!=1 or not isinstance(value.get('clips'),list) or not all(isinstance(clip,dict) for clip in value['clips']):raise ValueError('Choose a version 1 creature_behavior recipe.')
                self.behavior_document=value
            except Exception as error:self.behavior_error=str(error)
        self.refresh_clips();self.new_clip()

    def choose_behavior(self):
        path=filedialog.askopenfilename(parent=self.root,filetypes=[('Creature behavior recipe','*.json')])
        if path:
            self.load_behavior(path);self.variables['behavior'].set(str(Path(path).resolve()));self.behavior_mode.set(BEHAVIOR_MODES[1]);self.edited()

    def refresh_clips(self):
        self.clips.delete(*self.clips.get_children())
        for i,clip in enumerate(self.behavior_document.get('clips',[])):self.clips.insert('', 'end',iid=str(i),values=tuple(clip.get(key,'') for key in ('id','role','source','event','hit_time')))
        self.draw_behavior()

    def new_clip(self):
        if hasattr(self,'clips'):self.clips.selection_remove(self.clips.selection())
        self.form_loading=True
        try:
            for key,value in {'id':'','role':'idle','source':'','event':'','hit_time':''}.items():self.clip_fields[key].set(value)
        finally:self.form_loading=False;self.clip_pending=False

    def select_clip(self,event=None):
        selected=self.clips.selection()
        if selected:
            clip=self.behavior_document['clips'][int(selected[0])]
            self.form_loading=True
            try:
                for key,var in self.clip_fields.items():var.set(str(clip.get(key,'')))
            finally:self.form_loading=False;self.clip_pending=False

    def choose_clip_source(self):
        path=filedialog.askopenfilename(parent=self.root,filetypes=[('Animation FBX / HKX','*.fbx *.hkx')])
        if path:self.clip_fields['source'].set(str(Path(path).resolve()))

    def apply_clip(self):
        selected=self.clips.selection();index=int(selected[0]) if selected else None
        clip=copy.deepcopy(self.behavior_document['clips'][index]) if index is not None else {}
        values={key:var.get().strip() for key,var in self.clip_fields.items()}
        if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,47}',values['id']):raise ValueError('Clip name needs an ASCII letter followed by up to 47 letters, digits or underscores.')
        if values['role'] not in CLIP_ROLES:raise ValueError('Choose an animation role.')
        if not values['source'] or Path(values['source']).suffix.lower() not in ('.fbx','.hkx'):raise ValueError('Choose an FBX or HKX animation.')
        others=[row for i,row in enumerate(self.behavior_document['clips']) if i!=index]
        if any(row.get('id','').casefold()==values['id'].casefold() for row in others):raise ValueError('Clip names must be unique.')
        if values['role']!='attack' and any(row.get('role')==values['role'] for row in others):raise ValueError('Use one clip for each non-attack role.')
        clip.update({key:values[key] for key in ('id','role','source')})
        for key in ('event','hit_time'):clip.pop(key,None)
        if values['role']=='attack':
            event=values['event'] or 'meleeStart_'+str(1+sum(row.get('role')=='attack' for row in others))
            if '\0' in event or any(row.get('event')==event for row in others):raise ValueError('Attack events must be nonempty and unique.')
            clip['event']=event
            if values['hit_time']:
                hit=float(values['hit_time'])
                if not math.isfinite(hit) or hit<0:raise ValueError('Hit time must be a finite number of seconds, at least zero.')
                clip['hit_time']=hit
        if index is None:self.behavior_document['clips'].append(clip);index=len(self.behavior_document['clips'])-1
        else:self.behavior_document['clips'][index]=clip
        self.behavior_error=None;self.behavior_mode.set(BEHAVIOR_MODES[1]);self.edited();self.refresh_clips();self.clips.selection_set(str(index));self.clip_pending=False;return clip

    def remove_clip(self):
        selected=self.clips.selection()
        if selected:del self.behavior_document['clips'][int(selected[0])];self.edited();self.refresh_clips();self.new_clip()

    def starter_clips(self):
        existing={row.get('role') for row in self.behavior_document['clips']}
        for role in ('idle','walk'):
            if role not in existing:
                if self.path:
                    source=(self.path.parent/(self.variables['animations'].get().strip() or 'animations')/(role+'.fbx')).resolve()
                    base=self.behavior_base or (self.path.parent/(self.variables['behavior'].get().strip() or 'behavior.json')).resolve().parent
                    try:source=Path(os.path.relpath(source,base)).as_posix()
                    except ValueError:source=str(source)
                else:source='animations/'+role+'.fbx'
                self.behavior_document['clips'].append({'id':role.title(),'role':role,'source':source})
        self.behavior_mode.set(BEHAVIOR_MODES[1]);self.edited();self.refresh_clips()

    def draw_behavior(self):
        if not hasattr(self,'graph_canvas'):return
        canvas=self.graph_canvas;canvas.delete('all');self.graph_nodes=[]
        if self.behavior_mode.get()!=BEHAVIOR_MODES[1]:
            canvas.create_text(440,65,text='Template behavior is retained. Choose Author a new graph to use these roles.',fill='white');canvas.configure(scrollregion=(0,0,1040,165));return
        clips=self.behavior_document.get('clips',[])
        positions={'idle':(110,88),'walk':(285,88),'run':(285,145),'turn_left':(110,145),'turn_right':(110,202)}
        attacks=[i for i,clip in enumerate(clips) if clip.get('role')=='attack']
        locomotion=[i for i,clip in enumerate(clips) if clip.get('role') in positions]
        death=next((i for i,clip in enumerate(clips) if clip.get('role')=='death'),None)
        locations={i:positions[clips[i]['role']] for i in locomotion}
        locations.update({i:(555+175*(row%2),88+54*(row//2)) for row,i in enumerate(attacks)})
        bottom=max(160,max((point[1]+28 for point in locations.values()),default=160))
        canvas.create_rectangle(8,8,825,bottom+12,fill='#1b2b37',outline='#5b7a8d',tags='alive_group')
        canvas.create_text(415,22,text='Alive: locomotion and attacks',fill='white',tags='alive_group')
        for x0,x1,title,tag in [(20,370,'Locomotion','locomotion_group'),(470,810,'Attacks: native engine events','attack_group')]:
            canvas.create_rectangle(x0,40,x1,bottom,fill='#203440',outline='#3f6074',tags=tag)
            canvas.create_text((x0+x1)/2,54,text=title,fill='#b7d7e9',tags=tag)
        idle=next((i for i,c in enumerate(clips) if c.get('role')=='idle'),None)
        if idle is not None:
            routes={'walk':(180,88,215,88),'run':(180,88,198,88,198,145,215,145),
                    'turn_left':(110,108,110,125),'turn_right':(40,88,30,88,30,202,40,202)}
            for role,points in routes.items():
                if any(clips[i].get('role')==role for i in locomotion):canvas.create_line(*points,arrow=tk.BOTH,fill='#80d6ef',tags='locomotion_route')
        else:
            canvas.create_rectangle(40,68,180,108,dash=(3,3),outline='#b7d7e9')
            canvas.create_text(110,88,text='Add idle clip',fill='white')
        if attacks:
            canvas.create_line(370,78,470,78,arrow=tk.LAST,fill='#80d6ef',tags='attack_event_route')
            canvas.create_text(420,65,text='Attack event',fill='white',font=('Segoe UI',8))
            canvas.create_line(470,120,370,120,arrow=tk.LAST,fill='#80d6ef',tags='attack_finish_route')
            canvas.create_text(420,135,text='Clip finishes',fill='white',font=('Segoe UI',8))
        else:canvas.create_text(640,94,text='Add attack clips when needed',fill='#b7d7e9')
        canvas.create_line(825,90,880,90,arrow=tk.LAST,fill='#e9be80',tags='native_ragdoll_route')
        canvas.create_text(854,54,text='Native death /\nragdoll',fill='#e9be80',font=('Segoe UI',8))
        canvas.create_rectangle(880,68,1025,112,fill='#5a4935',outline='#e9be80',tags='native_ragdoll')
        canvas.create_text(952,90,text='Native ragdoll\n(physics)',fill='white',tags='native_ragdoll')
        if death is not None:locations[death]=(952,155)
        for i,(x,y) in locations.items():
            clip=clips[i];role=clip.get('role')
            description=clip.get('event','Attack event') if role=='attack' else 'optional death clip' if role=='death' else role
            canvas.create_rectangle(x-70,y-20,x+70,y+20,fill='#334f62',outline='#9ed3e6',tags='clip_node')
            canvas.create_text(x,y,text=str(clip.get('id',''))+'\n'+str(description),width=134,fill='white',tags='clip_node')
            self.graph_nodes.append((x-70,y-20,x+70,y+20,i))
        note_y=207 if death is not None else 150
        canvas.create_text(952,note_y,text='Kill can enter\nragdoll directly.',fill='#b7d7e9',width=145)
        canvas.configure(scrollregion=(0,0,1040,max(bottom+25,note_y+23)))

    def pick_graph_clip(self,event):
        x=self.graph_canvas.canvasx(event.x);y=self.graph_canvas.canvasy(event.y)
        for x0,y0,x1,y1,i in self.graph_nodes:
            if x0<=x<=x1 and y0<=y<=y1:self.clips.selection_set(str(i));self.clips.see(str(i));self.select_clip();return

    def make_ai_ui(self,frame):
        ttk.Label(frame,text='Choose native game AI and stats. Apply merges these controls into Advanced CK data; unrelated settings stay intact. Inherit removes a local override.',wraplength=1000).pack(fill='x')
        line=ttk.Frame(frame);line.pack(fill='x',pady=7);self.ai_profile=tk.StringVar(self.root,value='defensive')
        ttk.Label(line,text='Starting behavior').pack(side='left')
        ttk.Combobox(line,textvariable=self.ai_profile,values=('timid','defensive','hostile'),state='readonly',width=18).pack(side='left',padx=6)
        ttk.Button(line,text='Apply starting behavior',command=lambda:self.ui_action(self.apply_ai_profile)).pack(side='left')
        ttk.Button(line,text='Read advanced values',command=lambda:self.ui_action(lambda:self.refresh_ai_fields(strict=True))).pack(side='left',padx=8)
        fields=ttk.Frame(frame);fields.pack(fill='x');self.ai_fields={};self.stat_fields={}
        for row,(key,choices) in enumerate(AI_CHOICES.items()):
            self.ai_fields[key]=tk.StringVar(self.root,value='Inherit');ttk.Label(fields,text=key.title(),width=18).grid(row=row,column=0,sticky='w',pady=3)
            ttk.Combobox(fields,textvariable=self.ai_fields[key],values=choices,state='readonly',width=28).grid(row=row,column=1,sticky='w',pady=3)
        for row,(key,label) in enumerate([('health','Health'),('damage','Melee damage'),('speed','Movement speed %')]):
            self.stat_fields[key]=tk.StringVar(self.root);ttk.Label(fields,text=label,width=23).grid(row=row,column=2,sticky='w',padx=(35,4))
            ttk.Entry(fields,textvariable=self.stat_fields[key],width=15).grid(row=row,column=3,sticky='w')
        ttk.Label(frame,text='Blank stat fields inherit the record template. Movement speed does not replace animation Root travel.').pack(anchor='w',pady=5)
        ttk.Button(frame,text='Apply AI and stat values',command=lambda:self.ui_action(self.apply_ai_fields)).pack(anchor='w',pady=(0,8))
        box=ttk.LabelFrame(frame,text='Attach native CK data by name',padding=7);box.pack(fill='both',expand=True)
        line=ttk.Frame(box);line.pack(fill='x');self.attachment_kind=tk.StringVar(self.root,value='combat_style');self.attachment_query=tk.StringVar(self.root)
        ttk.Combobox(line,textvariable=self.attachment_kind,values=ATTACHMENTS,state='readonly',width=19).pack(side='left')
        ttk.Entry(line,textvariable=self.attachment_query).pack(side='left',fill='x',expand=True,padx=5)
        ttk.Button(line,text='Search',command=lambda:self.ui_action(self.search_attachments)).pack(side='left')
        self.catalog=ttk.Treeview(box,columns=('name','form'),show='headings',height=5);self.catalog.heading('name',text='Record name');self.catalog.heading('form',text='FormID');self.catalog.column('name',width=600);self.catalog.column('form',width=140);self.catalog.pack(fill='both',expand=True,pady=5);self.catalog_rows=[]
        row=ttk.Frame(box);row.pack(fill='x')
        ttk.Button(row,text='Attach selected record',command=lambda:self.ui_action(self.attach_record)).pack(side='left')
        ttk.Button(row,text='Inherit selected field',command=lambda:self.ui_action(self.inherit_attachment)).pack(side='left',padx=7)
        ttk.Button(row,text='Clear selected collection',command=lambda:self.ui_action(self.clear_attachment)).pack(side='left')
        self.ai_summary=tk.StringVar(self.root);ttk.Label(box,textvariable=self.ai_summary,wraplength=970).pack(fill='x',pady=7)

    def authoring_api(self):return importlib.import_module('creature_authoring')

    def set_data(self,value):
        self.data.delete('1.0','end');self.data.insert('1.0',json.dumps(value,indent=2,ensure_ascii=False));self.data.edit_modified(False);self.edited();self.refresh_ai_fields()

    def refresh_ai_fields(self,strict=False):
        if not hasattr(self,'data'):return
        value=json_object(self.data.get('1.0','end-1c'));ai=value.get('ai',{});warning=''
        if not isinstance(ai,dict):
            if strict:raise ValueError('AI data must be an object. Repair it in Advanced CK data.')
            ai={};warning='AI data needs repair in Advanced CK data. '
        try:stats=self.authoring_api().actor_stats(value)
        except ImportError:stats={}
        except (TypeError,ValueError) as error:
            if strict:raise
            stats={};warning='Actor stats need repair in Advanced CK data: '+str(error)+'. '
        self.form_loading=True
        try:
            for key,var in self.ai_fields.items():
                number=ai.get(key);choices=AI_CHOICES[key]
                var.set(choices[number+1] if type(number) is int and 0<=number<len(choices)-1 else 'Inherit')
            for key,var in self.stat_fields.items():var.set('' if stats.get(key) is None else str(stats[key]))
        finally:self.form_loading=False;self.ai_pending=False
        keys=[key.replace('_',' ') for key in ATTACHMENTS if key in value]
        self.ai_summary.set(warning+'Current explicit attachments: '+(', '.join(keys) if keys else 'none; record-template values are inherited')+'. Advanced CK data retains complete values.')

    def apply_ai_profile(self):
        if self.ai_pending:self.apply_ai_fields()
        self.set_data(self.authoring_api().apply_ai_profile(json_object(self.data.get('1.0','end-1c')),self.ai_profile.get()))
        self.status.set('Starting AI applied. Review aggression, confidence, factions and stats before building.')

    def apply_ai_fields(self):
        value=json_object(self.data.get('1.0','end-1c'));ai=copy.deepcopy(value.get('ai',{}))
        if not isinstance(ai,dict):raise ValueError('AI data must be an object. Repair it in Advanced CK data before applying these controls.')
        for key,var in self.ai_fields.items():
            choice=var.get()
            if choice=='Inherit':ai.pop(key,None)
            else:ai[key]=AI_CHOICES[key].index(choice)-1
        if ai:value['ai']=ai
        else:value.pop('ai',None)
        helper=self.authoring_api()
        for key,var in self.stat_fields.items():
            text=var.get().strip();value=helper.set_actor_stat(value,key,float(text) if text else None)
        self.set_data(value);return value

    def search_attachments(self):
        kind=self.attachment_kind.get();rows=self.authoring_api().attachment_catalog(kind,self.attachment_query.get().strip(),limit=100)
        self.catalog_rows=rows;self.catalog_kind=kind;self.catalog.delete(*self.catalog.get_children())
        for i,row in enumerate(rows):self.catalog.insert('', 'end',iid=str(i),values=(row.get('editor_id') or row.get('label'),row['form_id']))
        self.status.set(str(len(rows))+' matching native records. Select one and Attach; Advanced CK data remains editable.')

    def attach_record(self):
        selected=self.catalog.selection()
        if not selected:raise ValueError('Search for and select a native record first.')
        kind=self.attachment_kind.get()
        if kind!=getattr(self,'catalog_kind',None):raise ValueError('Search the newly selected field before attaching a record.')
        if self.ai_pending:self.apply_ai_fields()
        form=self.catalog_rows[int(selected[0])]['form_id'];value=json_object(self.data.get('1.0','end-1c'))
        if kind=='factions':
            rows=list(value.get(kind,[]))
            if not any(str(row.get('form_id','')).upper()==form.upper() for row in rows):rows.append({'form_id':form,'rank':0})
            value[kind]=rows
        elif kind in ('packages','keywords','spells','race_spells'):
            rows=list(value.get(kind,[]))
            if form.upper() not in [str(v).upper() for v in rows]:rows.append(form)
            value[kind]=rows
        else:value[kind]=form
        self.set_data(value);return value

    def inherit_attachment(self):
        if self.ai_pending:self.apply_ai_fields()
        value=json_object(self.data.get('1.0','end-1c'));value.pop(self.attachment_kind.get(),None);self.set_data(value)

    def clear_attachment(self):
        if self.ai_pending:self.apply_ai_fields()
        kind=self.attachment_kind.get();value=json_object(self.data.get('1.0','end-1c'))
        if kind in ('factions','packages','keywords','spells','race_spells'):value[kind]=[]
        elif kind=='attack_spell':value[kind]=None
        else:raise ValueError('This field has one native record. Use Inherit, or choose a replacement.')
        self.set_data(value)

    def make_physics_ui(self,frame):
        ttk.Label(frame,text='Generate a starting capsule layout from the exported rig, then review its physical bodies. The generated layout is a draft: check fit, weight, joint limits and controller clearance for the actual creature.',wraplength=1000).pack(fill='x')
        row=ttk.Frame(frame);row.pack(fill='x',pady=6)
        ttk.Entry(row,textvariable=self.variables['physics']).pack(side='left',fill='x',expand=True)
        ttk.Button(row,text='Reload settings',command=lambda:self.ui_action(self.reload_physics)).pack(side='left',padx=6)
        self.physics_button=ttk.Button(row,text='Generate from exported rig…',command=lambda:self.ui_action(self.create_physics_spec));self.physics_button.pack(side='left')
        head=ttk.Frame(frame);head.pack(fill='x',pady=4);self.physics_head=tk.StringVar(self.root)
        ttk.Label(head,text='Head bone (optional)').pack(side='left')
        self.head_picker=ttk.Combobox(head,textvariable=self.physics_head,state='readonly',width=30);self.head_picker.pack(side='left',padx=7)
        ttk.Button(head,text='Read exported bones',command=lambda:self.ui_action(self.load_rig)).pack(side='left')
        ttk.Label(head,text='Choose before generating a new graph’s physics draft.').pack(side='left',padx=10)
        self.bodies=ttk.Treeview(frame,columns=('bone','parent','end','radius','mass','joint'),show='headings',height=7)
        for key,label,width in [('bone','Body bone',175),('parent','Parent body',175),('end','Capsule endpoint',175),('radius','Radius (GU)',90),('mass','Mass (kg)',90),('joint','Joint',95)]:self.bodies.heading(key,text=label);self.bodies.column(key,width=width)
        self.bodies.pack(fill='both',expand=True,pady=5);self.bodies.bind('<<TreeviewSelect>>',self.select_body)
        fields=ttk.LabelFrame(frame,text='Selected physical body',padding=7);fields.pack(fill='x')
        self.body_fields={key:tk.StringVar(self.root) for key in ('bone','parent','end','radius','mass','joint')};self.body_combos={};self.body_head=tk.BooleanVar(self.root)
        for col,(key,label) in enumerate([('bone','Bone'),('parent','Parent body (blank = root)'),('end','Endpoint bone')]):
            ttk.Label(fields,text=label).grid(row=0,column=col,sticky='w',padx=3)
            widget=ttk.Combobox(fields,textvariable=self.body_fields[key],state='readonly',width=25);widget.grid(row=1,column=col,sticky='ew',padx=3);self.body_combos[key]=widget;fields.columnconfigure(col,weight=1)
        line=ttk.Frame(fields);line.grid(row=2,column=0,columnspan=3,sticky='ew',pady=7)
        for key,label in [('radius','Radius (game units)'),('mass','Mass (kg)')]:
            ttk.Label(line,text=label).pack(side='left');ttk.Entry(line,textvariable=self.body_fields[key],width=10).pack(side='left',padx=5)
        ttk.Combobox(line,textvariable=self.body_fields['joint'],values=('ragdoll','hinge'),state='readonly',width=12).pack(side='left',padx=7)
        ttk.Checkbutton(line,text='This body is the head',variable=self.body_head).pack(side='left')
        row=ttk.Frame(frame);row.pack(fill='x',pady=5)
        for label,fn in [('Add body',lambda:self.ui_action(self.new_body)),('Apply body changes',lambda:self.ui_action(self.apply_body)),('Remove selected',lambda:self.ui_action(self.remove_body))]:ttk.Button(row,text=label,command=fn).pack(side='left',padx=(0,7))
        box=ttk.LabelFrame(frame,text='Character controller',padding=7);box.pack(fill='x',pady=5);self.controller_fields={}
        for col,(key,label) in enumerate([('radius','Radius'),('height','Overall height'),('x','Center X'),('y','Center Y'),('z','Center Z')]):
            self.controller_fields[key]=tk.StringVar(self.root);ttk.Label(box,text=label).grid(row=0,column=col,sticky='w',padx=3)
            ttk.Entry(box,textvariable=self.controller_fields[key],width=13).grid(row=1,column=col,sticky='ew',padx=3);box.columnconfigure(col,weight=1)
        ttk.Button(box,text='Apply controller',command=lambda:self.ui_action(self.apply_controller)).grid(row=1,column=5,padx=7)
        ttk.Label(frame,text='Changes are saved with the creature project. Existing angular limits and advanced joint settings are retained when you edit a body without changing its joint type. Full settings remain available in the referenced physics JSON.',wraplength=1000).pack(fill='x',pady=5)

    def load_rig(self):
        if self.path is None:raise ValueError('Save the project and export its Blender rig first.')
        from creature_registration import _receipt
        from native_rig import profile
        receipt=(self.path.parent/self.variables['model_receipt'].get().strip()).resolve()
        _,paths=_receipt(receipt);self.physics_rig=profile(paths['profile'])
        self.head_picker.configure(values=['']+self.physics_rig['bones'])
        for key in ('bone','end'):self.body_combos[key].configure(values=self.physics_rig['bones'])
        self.body_combos['parent'].configure(values=['']+[body['bone'] for body in (self.physics_document or {}).get('bodies',[])])
        return self.physics_rig

    def load_physics(self,path):
        self.physics_path=Path(path).resolve();self.physics_disk_hash=digest(path) if self.physics_path.is_file() else None;self.physics_error=None;self.physics_document=None;self.physics_dirty=False
        self.body_pending=False;self.controller_pending=False
        if self.physics_disk_hash:
            try:
                if self.physics_path.stat().st_size>MAX_PROJECT_BYTES:raise ValueError('Physics settings exceed 1 MiB.')
                value=json_object(self.physics_path.read_text(encoding='utf-8-sig'))
                if value.get('kind')!='creature_physics' or value.get('version')!=1 or not isinstance(value.get('bodies'),list) or not all(isinstance(body,dict) for body in value['bodies']):raise ValueError('Choose version 1 creature_physics settings.')
                self.physics_document=value
            except Exception as error:self.physics_error=str(error)
        self.refresh_physics()

    def reload_physics(self):
        if self.path is None:raise ValueError('Save the project first.')
        value=self.variables['physics'].get().strip()
        if not value:raise ValueError('Choose or generate physics settings first.')
        self.load_physics((self.path.parent/value).resolve())
        if self.physics_error:raise ValueError(self.physics_error)
        self.load_rig();return self.physics_document

    def refresh_physics(self):
        self.bodies.delete(*self.bodies.get_children())
        for i,body in enumerate((self.physics_document or {}).get('bodies',[])):
            joint=body.get('joint',{});kind=joint.get('type','') if isinstance(joint,dict) else 'Invalid joint'
            self.bodies.insert('', 'end',iid=str(i),values=tuple(body.get(key,'') if key!='joint' else kind for key in ('bone','parent','end','radius','mass','joint')))
        controller=(self.physics_document or {}).get('controller',{})
        if not isinstance(controller,dict):controller={}
        center=controller.get('center',[0,0,0])
        if not isinstance(center,(list,tuple)) or len(center)!=3:center=[0,0,0]
        if not self.controller_pending:
            self.form_loading=True
            try:
                for key,var in self.controller_fields.items():var.set(str(center['xyz'.index(key)]) if key in 'xyz' else str(controller.get(key,'')))
            finally:self.form_loading=False
        self.body_combos['parent'].configure(values=['']+[body['bone'] for body in (self.physics_document or {}).get('bodies',[]) if 'bone' in body])
        self.physics_head.set(next((body['bone'] for body in (self.physics_document or {}).get('bodies',[]) if body.get('body_part')==1),''))

    def new_body(self):
        if self.physics_rig is None:self.load_rig()
        self.bodies.selection_remove(self.bodies.selection())
        self.form_loading=True
        try:
            for key,value in {'bone':'','parent':'','end':'','radius':'3','mass':'1','joint':'ragdoll'}.items():self.body_fields[key].set(value)
            self.body_head.set(False)
        finally:self.form_loading=False;self.body_pending=False

    def select_body(self,event=None):
        selected=self.bodies.selection()
        if selected:
            body=self.physics_document['bodies'][int(selected[0])]
            self.form_loading=True
            try:
                for key,var in self.body_fields.items():var.set(str(body.get('joint',{}).get('type','ragdoll') if key=='joint' else body.get(key) or ''))
                self.body_head.set(body.get('body_part')==1)
            finally:self.form_loading=False;self.body_pending=False

    def apply_body(self):
        if not self.physics_document:raise ValueError('Generate or load physics settings first.')
        if self.physics_rig is None:self.load_rig()
        selected=self.bodies.selection();index=int(selected[0]) if selected else None;candidate=copy.deepcopy(self.physics_document)
        body=copy.deepcopy(candidate['bodies'][index]) if index is not None else {}
        values={key:var.get().strip() for key,var in self.body_fields.items()}
        body.update(bone=values['bone'],parent=values['parent'] or None,end=values['end'],radius=float(values['radius']),mass=float(values['mass']))
        kind=values['joint']
        if (index==0 or index is None and not candidate['bodies']) and self.body_head.get():raise ValueError('The main physical body cannot also be the head. Choose a separate head body.')
        if body.get('joint',{}).get('type')!=kind:
            body['joint']={'type':'hinge','twist':[-.9,.9]} if kind=='hinge' else {'type':'ragdoll','twist':[-.35,.35],'cone':.65,'plane':[-.5,.5]}
        body['body_part']=1 if self.body_head.get() else 2 if body.get('body_part',2)==1 else body.get('body_part',2)
        if index is None:candidate['bodies'].append(body);index=len(candidate['bodies'])-1
        else:candidate['bodies'][index]=body
        from native_rig import physics_spec
        self.physics_document=physics_spec(candidate,self.physics_rig);self.physics_dirty=True;self.edited();self.refresh_physics();self.bodies.selection_set(str(index));self.body_pending=False;return body

    def remove_body(self):
        selected=self.bodies.selection()
        if not selected:return
        index=int(selected[0]);bone=self.physics_document['bodies'][index]['bone']
        if any(body.get('parent')==bone for body in self.physics_document['bodies']):raise ValueError('Reparent this body’s children before removing it.')
        if len(self.physics_document['bodies'])==1:raise ValueError('Keep at least one physical body.')
        del self.physics_document['bodies'][index];self.physics_dirty=True;self.edited();self.refresh_physics()

    def apply_controller(self):
        if not self.physics_document:raise ValueError('Generate or load physics settings first.')
        if self.physics_rig is None:self.load_rig()
        values={key:float(var.get()) for key,var in self.controller_fields.items()};candidate=copy.deepcopy(self.physics_document)
        candidate['controller']={'radius':values['radius'],'height':values['height'],'center':[values[key] for key in 'xyz']}
        from native_rig import physics_spec
        self.physics_document=physics_spec(candidate,self.physics_rig);self.physics_dirty=True;self.controller_pending=False;self.edited();return candidate['controller']

    def open_readiness_step(self):
        selected=self.readiness_tree.selection()
        if not selected:return
        row=self.readiness_tree.item(selected[0],'values');text=' '.join(str(value) for value in row).lower()
        page='behavior' if any(word in text for word in ('animation','behavior','hitframe','root travel','clip')) else 'physics' if any(word in text for word in ('physics','ragdoll','controller','skeleton')) else 'ai' if any(word in text for word in ('ai ','attachment','faction','spell','actor value')) else 'project'
        self.go_to(page)

    def ui_action(self,function):
        try:return function()
        except Exception as error:
            self.status.set(str(error));messagebox.showerror('Creature Studio',str(error),parent=self.root);return None

    def edited(self,*_):
        if not self.filling:
            self.revision+=1;self.dirty=True;self.update_title();self.metadata_request+=1
            if hasattr(self,'metadata_text'):
                self.metadata_ready=False;self.metadata_text.set('Unsaved authoring changes: Save, Build and regenerate CK animation data before installing it.');self.set_busy()

    def data_edited(self,event=None):
        if self.data.edit_modified():self.data.edit_modified(False);self.edited()

    def files_edited(self,event=None):
        if self.files.edit_modified():self.files.edit_modified(False);self.edited()

    def update_title(self):
        self.root.title('Fallout 4 Creature Studio — '+(self.path.name if self.path else 'new project')+(' *' if self.dirty else ''))

    def fill(self,raw):
        self.filling=True
        try:
            self.document=copy.deepcopy(raw);donor=raw.get('donor',{})
            for key in self.variables:
                value=donor.get(key.removeprefix('donor_'),'') if key.startswith('donor_') else raw.get(key,'')
                self.variables[key].set('' if value is None else str(value))
            self.data.delete('1.0','end');self.data.insert('1.0',json.dumps(raw.get('data',{}),indent=2,ensure_ascii=False));self.data.edit_modified(False)
            self.files.delete('1.0','end');self.files.insert('1.0',json.dumps(raw.get('data_files',[]),indent=2,ensure_ascii=False));self.files.edit_modified(False)
            self.behavior_mode.set(BEHAVIOR_MODES[1] if raw.get('behavior') else BEHAVIOR_MODES[0])
            if raw.get('behavior') and self.path:self.load_behavior((self.path.parent/raw['behavior']).resolve())
            else:
                self.behavior_document={'kind':'creature_behavior','version':1,'clips':[]};self.behavior_path=None;self.behavior_disk_hash=None;self.behavior_base=self.path.parent if self.path else None;self.behavior_error=None;self.refresh_clips()
            self.physics_rig=None
            self.clip_pending=False;self.body_pending=False;self.controller_pending=False;self.ai_pending=False
            if raw.get('physics') and self.path:self.load_physics((self.path.parent/raw['physics']).resolve())
            else:self.physics_document=None;self.physics_path=None;self.physics_disk_hash=None;self.physics_dirty=False;self.physics_error=None;self.refresh_physics()
            self.refresh_ai_fields()
        finally:self.filling=False
        self.revision+=1;self.dirty=False;self.update_title();self.refresh_metadata_status()

    def raw(self):
        raw=copy.deepcopy(self.document);raw.update(kind='creature_project',version=1)
        for key in ('id','display_name','model_receipt','animations','output'):raw[key]=self.variables[key].get().strip()
        physics=self.variables['physics'].get().strip()
        if physics:raw['physics']=physics
        else:raw.pop('physics',None)
        if self.behavior_mode.get()==BEHAVIOR_MODES[1]:raw['behavior']=self.variables['behavior'].get().strip() or 'behavior.json'
        else:raw.pop('behavior',None)
        raw['donor']={key:self.variables['donor_'+key].get().strip() for key in ('folder','race','npc')}
        text=self.data.get('1.0','end-1c')
        if len(text)>MAX_PROJECT_BYTES:raise ValueError('Advanced data exceeds the project size limit.')
        raw['data']=json_object(text)
        files=self.files.get('1.0','end-1c')
        if len(files)>MAX_PROJECT_BYTES:raise ValueError('Additional file declarations exceed the project size limit.')
        raw['data_files']=json.loads(files)
        if not isinstance(raw['data_files'],list) or any(not isinstance(item,dict) for item in raw['data_files']):raise ValueError('Additional files must be a JSON array of source/destination objects.')
        if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,39}',raw['id']):raise ValueError('Use an ASCII identifier beginning with a letter, up to 40 characters.')
        if not raw['display_name'] or '\0' in raw['display_name']:raise ValueError('Enter a display name without NUL characters.')
        for key in ('race','npc'):
            if not re.fullmatch(r'[0-9A-Fa-f]{8}',raw['donor'][key]):raise ValueError('Donor '+key+' needs an eight-digit vanilla FormID.')
            raw['donor'][key]=raw['donor'][key].upper()
        return raw

    def new_project(self,path):
        path=Path(path).resolve()
        if path.exists():raise ValueError('Choose a new project filename; existing projects are preserved.')
        authored=self.behavior_mode.get()==BEHAVIOR_MODES[1]
        identifier=self.variables['id'].get().strip() or 'MyCreature';name=self.variables['display_name'].get().strip() or 'My Creature'
        raw=self.authoring_api().quickstart_config(identifier,name,ai_profile=self.ai_profile.get(),authored=True) if authored else self.api().new_project(path,identifier=identifier,display_name=name)
        self.path=path;self.disk_hash=digest(path) if path.exists() else None;self.fill(raw)
        if authored:
            self.starter_clips();self.save_project();raw=self.document
        if self.disk_hash is None:self.dirty=True;self.update_title()
        self.path_text.set(str(path));self.clear_report();return raw

    def open_project(self,path):
        path=Path(path).resolve();raw=self.api().read_project(path);self.path=path;self.disk_hash=digest(path)
        self.fill(raw);self.path_text.set(str(path));self.clear_report();self.status.set('Project opened. Check validates the current saved asset and record contract.');return raw

    def save_project(self,path=None):
        if path is None and self.path is None:
            selected=filedialog.asksaveasfilename(parent=self.root,defaultextension='.json',initialfile=self.variables['id'].get()+'.creature.json',filetypes=[('Creature project','*.json')])
            if not selected:return False
            path=selected
        target=Path(path or self.path).resolve();same=self.path==target
        if target.exists() and (not same or self.disk_hash is None or digest(target)!=self.disk_hash):raise ValueError('The target exists or changed outside this editor. Open its current version or Save as a new filename.')
        self.flush_forms()
        raw=self.raw();changes={};guards={}
        if self.path and not same and self.path.parent!=target.parent:
            def rebase(value):
                if not value or Path(value).is_absolute():return value
                source=(self.path.parent/value).resolve()
                try:return Path(os.path.relpath(source,target.parent)).as_posix()
                except ValueError:return str(source)
            for key in ('model_receipt','animations','output','physics'):
                if key in raw:raw[key]=rebase(raw[key])
            for item in raw.get('data_files',[]):
                if isinstance(item.get('source'),str):item['source']=rebase(item['source'])
        if raw.get('behavior'):
            behavior_target=(target.parent/raw['behavior']).resolve()
            if self.path and not same:
                behavior_target=target.with_name(target.stem+'.behavior.json');raw['behavior']=behavior_target.name
            if self.behavior_error and behavior_target==self.behavior_path:raise ValueError('The behavior file could not be read. Repair it and reopen it, or choose a new recipe filename; the original is preserved.')
            expected=self.behavior_disk_hash if behavior_target==self.behavior_path else None
            guards[behavior_target]=expected
            current=digest(behavior_target) if behavior_target.is_file() else None
            if current!=expected:raise ValueError('Behavior recipe exists or changed outside this editor. Reload it before saving.')
            recipe=copy.deepcopy(self.behavior_document)
            if recipe.get('kind')!='creature_behavior' or recipe.get('version')!=1:raise ValueError('Unsupported creature behavior recipe.')
            base=self.behavior_base or (self.path.parent if self.path else target.parent)
            for clip in recipe['clips']:
                source=(base/clip['source']).resolve()
                try:clip['source']=Path(os.path.relpath(source,behavior_target.parent)).as_posix()
                except ValueError:clip['source']=str(source)
            changes[behavior_target]=(json.dumps(recipe,indent=2,ensure_ascii=False,allow_nan=False)+'\n').encode('utf-8')
        if self.physics_dirty and raw.get('physics'):
            physics_target=(target.parent/raw['physics']).resolve()
            if self.path and not same:
                physics_target=target.with_name(target.stem+'.physics.json');raw['physics']=physics_target.name
            expected=self.physics_disk_hash if physics_target==self.physics_path else None
            if physics_target in changes:raise ValueError('Behavior and physics settings need different filenames.')
            guards[physics_target]=expected
            if (digest(physics_target) if physics_target.is_file() else None)!=expected:raise ValueError('Physics settings exist or changed outside this editor. Reload them before saving.')
            changes[physics_target]=(json.dumps(self.physics_document,indent=2,allow_nan=False)+'\n').encode('utf-8')
        if changes:
            from pipeline import game_directory
            data=(game_directory()/'Data').resolve()
            if any(path.is_relative_to(data) for path in changes):raise ValueError('Save authoring settings outside live game Data.')
        if target in changes:raise ValueError('The creature project and its authoring settings need different filenames.')
        payload=(json.dumps(raw,indent=2,ensure_ascii=False,allow_nan=False)+'\n').encode('utf-8')
        if len(payload)>MAX_PROJECT_BYTES:raise ValueError('Project JSON exceeds 1 MiB.')
        target.parent.mkdir(parents=True,exist_ok=True);fd,temporary=tempfile.mkstemp(prefix='.'+target.name+'.',suffix='.tmp',dir=target.parent)
        try:
            with os.fdopen(fd,'wb') as stream:stream.write(payload);stream.flush();os.fsync(stream.fileno())
            self.api().read_project(temporary)
            if same and target.exists() and digest(target)!=self.disk_hash:raise ValueError('Project changed during Save; external edits were preserved.')
            if not same and target.exists():raise ValueError('A project appeared at the new filename; it was preserved.')
            for setting,expected in guards.items():
                if (digest(setting) if setting.is_file() else None)!=expected:raise ValueError('Authoring settings changed during Save; external edits were preserved.')
            from installation import transact
            changes[target]=payload
            transact(changes,history=target.parent/'.creature-history',label='Save creature project and authoring settings')
        finally:
            if Path(temporary).exists():Path(temporary).unlink()
        self.path=target;self.disk_hash=digest(target);self.fill(raw);self.path_text.set(str(target));self.status.set('Project saved.');return True

    def allow_replace(self):
        if not self.dirty:return True
        answer=messagebox.askyesnocancel('Creature Studio','Save the current project before opening another?',parent=self.root)
        return False if answer is None else bool(self.ui_action(self.save_project)) if answer else True

    def choose_new(self):
        if not self.allow_replace():return
        path=filedialog.asksaveasfilename(parent=self.root,defaultextension='.json',initialfile='MyCreature.creature.json',filetypes=[('Creature project','*.json')])
        if path:self.ui_action(lambda:self.new_project(path))

    def choose_open(self):
        if not self.allow_replace():return
        path=filedialog.askopenfilename(parent=self.root,filetypes=[('Creature project','*.json')])
        if path:self.ui_action(lambda:self.open_project(path))

    def choose_save_as(self):
        path=filedialog.asksaveasfilename(parent=self.root,defaultextension='.json',initialfile=self.variables['id'].get()+'.creature.json',filetypes=[('Creature project','*.json')])
        if path:self.ui_action(lambda:self.save_project(path))

    def browse(self,key,kind):
        base=self.path.parent if self.path else ROOT
        selected=filedialog.askdirectory(parent=self.root,initialdir=base) if kind=='directory' else filedialog.askopenfilename(parent=self.root,initialdir=base,filetypes=[('Physics settings' if key=='physics' else 'Model export receipt','*.json')])
        if selected:
            try:value=Path(selected).resolve().relative_to(base).as_posix()
            except ValueError:value=str(Path(selected).resolve())
            self.variables[key].set(value)

    def create_physics_spec(self,path=None):
        if self.busy or self.closing:raise ValueError('Wait for the current operation before creating physics settings.')
        if self.path is None:raise ValueError('Save the creature project before creating physics settings.')
        if self.dirty and not self.save_project():return False
        if self.disk_hash is None or digest(self.path)!=self.disk_hash:raise ValueError('The project changed outside this editor; open its current version first.')
        raw=self.api().read_project(self.path);stamp=digest(self.path)
        from creature_registration import _receipt
        from native_rig import default_spec,generic_spec
        _,paths=_receipt((self.path.parent/raw['model_receipt']).resolve())
        spec=generic_spec(paths['profile'],head=self.physics_head.get() or None) if raw.get('behavior') else default_spec(paths['profile'],raw['donor']['folder'])
        if path is None:
            path=filedialog.asksaveasfilename(parent=self.root,initialdir=self.path.parent,initialfile='physics.json',
                defaultextension='.json',filetypes=[('Creature physics settings','*.json')])
            if not path:return False
        target=Path(path).resolve()
        from pipeline import game_directory
        if target.is_relative_to((game_directory()/'Data').resolve()):raise ValueError('Create physics settings outside live game Data.')
        if target.exists():raise ValueError('Choose a new settings filename; existing authoring data is preserved.')
        if digest(self.path)!=stamp:raise ValueError('The creature project changed while creating physics settings.')
        target.parent.mkdir(parents=True,exist_ok=True)
        with target.open('xb') as stream:
            stream.write((json.dumps(spec,indent=2,allow_nan=False)+'\n').encode('utf-8'));stream.flush();os.fsync(stream.fileno())
        try:value=target.relative_to(self.path.parent).as_posix()
        except ValueError:value=str(target)
        self.variables['physics'].set(value)
        self.load_physics(target)
        self.status.set('Capsule/controller draft created. Review the body table, dimensions, masses and joint limits, then save and Check/Build.')
        return spec

    def format_data(self):
        data=json_object(self.data.get('1.0','end-1c'));self.data.delete('1.0','end');self.data.insert('1.0',json.dumps(data,indent=2,ensure_ascii=False));self.edited()

    def put_text(self,name,value):
        widget=self.report_widgets[name];widget.configure(state='normal');widget.delete('1.0','end');widget.insert('1.0',value);widget.configure(state='disabled')

    def clear_report(self):
        self.report=None;self.attachment_paths=[]
        self.readiness_tree.delete(*self.readiness_tree.get_children())
        for key in ('readiness','handoff','report'):self.put_text(key,'No report for this project snapshot.')
        self.attachments_text.configure(state='normal');self.attachments_text.delete('1.0','end');self.attachments_text.insert('1.0','No attachment report for this snapshot.');self.attachments_text.configure(state='disabled')
        self.report_widgets['attachments'].delete(0,'end')

    def append_log(self,text):
        widget=self.report_widgets['log'];widget.configure(state='normal');widget.insert('end',str(text)+'\n')
        if int(widget.count('1.0','end','chars')[0])>MAX_LOG_CHARS:widget.delete('1.0','end-500000c')
        widget.see('end');widget.configure(state='disabled')

    def display_report(self,report):
        self.report=report;self.put_text('report',json.dumps(report,indent=2,ensure_ascii=False,default=str))
        readiness={'ok':report.get('ok'),'checks':report.get('checks',[]),'warnings':report.get('warnings',[]),'errors':report.get('errors',[])}
        self.put_text('readiness',json.dumps(readiness,indent=2,ensure_ascii=False,default=str))
        self.readiness_tree.delete(*self.readiness_tree.get_children())
        for row in report.get('checks',[]):self.readiness_tree.insert('', 'end',values=(row.get('component','Check'),row.get('state',''),str(row.get('detail',''))))
        for kind in ('errors','warnings'):
            for value in report.get(kind,[]):self.readiness_tree.insert('', 'end',values=(kind[:-1].title(),kind[:-1],str(value)))
        self.attachments_text.configure(state='normal');self.attachments_text.delete('1.0','end');self.attachments_text.insert('1.0',json.dumps(report.get('attachments',[]),indent=2,ensure_ascii=False,default=str));self.attachments_text.configure(state='disabled')
        handoff=report.get('handoff') or report.get('ck_handoff') or report.get('instructions') or 'Build a checked staged package to receive the Creation Kit handoff. Native CK record editing and gameplay verification remain separate.'
        if isinstance(handoff,str) and self.path and len(handoff)<32768 and not any(c in handoff for c in ('\0','\r','\n')):
            try:
                candidate=(self.path.parent/handoff).resolve()
                if candidate.suffix.lower() in ('.txt','.md','.json') and candidate.is_file():handoff=candidate.read_text(encoding='utf-8-sig')[:MAX_PROJECT_BYTES]
            except (OSError,ValueError):pass
        self.put_text('handoff',handoff if isinstance(handoff,str) else json.dumps(handoff,indent=2,ensure_ascii=False,default=str))
        paths=[]
        def visit(value):
            if isinstance(value,dict):
                for child in value.values():visit(child)
            elif isinstance(value,list):
                for child in value:visit(child)
            elif isinstance(value,str) and 0<len(value)<32768 and '\n' not in value and '\r' not in value and '\0' not in value:
                try:
                    path=Path(value);path=path if path.is_absolute() else (self.path.parent/path if self.path else path)
                    if path.exists() and path not in paths:paths.append(path)
                except (OSError,ValueError):pass
        visit(report.get('attachments',[]))
        for key in ('directory','plugin','package','report','handoff'):visit(report.get(key))
        self.attachment_paths=paths;widget=self.report_widgets['attachments'];widget.delete(0,'end')
        for path in paths:widget.insert('end',str(path))

    def open_attachment(self):
        selected=self.report_widgets['attachments'].curselection()
        if selected:os.startfile(self.attachment_paths[selected[0]])

    def show_latest(self):
        if not self.path or self.dirty:raise ValueError('Save the current project before loading its latest report.')
        report=self.api().latest(self.path)
        if not report:raise ValueError('No matching report is available. Check or build this project first.')
        self.display_report(report)

    def run(self,operation):
        if operation not in ('check','build','install','update_assets','generate_metadata','install_metadata'):raise ValueError('Unknown creature operation.')
        if self.busy:raise ValueError('An operation is already running. Stop it or wait for completion.')
        if self.closing:return False
        if (not self.path or self.dirty) and not self.save_project():return False
        self.api().read_project(self.path)
        path=self.path;stamp=digest(path);revision=self.revision;self.job+=1;job=self.job;self.stop=threading.Event();stop=self.stop
        function=getattr(self.api(),operation);self.busy=True;self.set_busy();self.status.set(operation.replace('_',' ').capitalize()+' running for the saved project snapshot…')
        def emit(message):self.events.put((job,'log',str(message),None))
        def work():
            try:
                if digest(path)!=stamp:raise ValueError('Project changed before the operation started.')
                result=function(path,emit=emit,stop=stop)
                self.events.put((job,'result',result,(path,stamp,revision,operation)))
            except Exception as error:self.events.put((job,'error',str(error),(path,stamp,revision,operation)))
            finally:self.events.put((job,'done',None,None))
        self.worker=threading.Thread(target=work,name='CreatureStudio-'+operation,daemon=False);self.worker.start();return True

    def set_busy(self):
        for button in self.operation_buttons.values():button.configure(state='disabled' if self.busy or self.closing else 'normal')
        if not self.busy and not self.closing and not self.metadata_ready:self.operation_buttons['install_metadata'].configure(state='disabled')
        self.physics_button.configure(state='disabled' if self.busy or self.closing else 'normal')
        self.stop_button.configure(state='normal' if self.busy else 'disabled')

    def refresh_metadata_status(self):
        self.metadata_request+=1;request=self.metadata_request;self.metadata_ready=False
        self.metadata_text.set('Build, then generate CK animation data.');self.set_busy()
        if self.closed or self.closing or self.dirty or self.path is None or not hasattr(self.api(),'metadata_status'):return
        path=self.path;snapshot=(path,self.disk_hash,self.revision,self.job);function=self.api().metadata_status
        def status_work():
            try:value=function(path)
            except Exception as error:value={'ready':False,'detail':str(error)}
            self.events.put((request,'metadata_status',value,snapshot))
        threading.Thread(target=status_work,name='CreatureStudio-metadata-status',daemon=True).start()

    def snapshot_current(self,snapshot):
        path,stamp,revision,_=snapshot
        try:return self.path==path and self.revision==revision and not self.dirty and digest(path)==stamp
        except OSError:return False

    def drain_events(self):
        while True:
            try:job,kind,value,snapshot=self.events.get_nowait()
            except queue.Empty:break
            if kind=='metadata_status':
                if job==self.metadata_request and not self.closed and not self.busy and self.snapshot_current(snapshot) and snapshot[3]==self.job:
                    self.metadata_ready=bool(value.get('ready'))
                    self.metadata_text.set('CK animation data is ready to install.' if self.metadata_ready else 'Build, then generate CK animation data.')
                    detail=str(value.get('detail','')).strip()
                    if detail and detail!=self.last_metadata_detail:self.append_log('CK animation data status: '+detail)
                    self.last_metadata_detail=detail;self.set_busy()
                continue
            if job!=self.job:continue
            if kind=='log':self.append_log(value)
            elif kind in ('result','error'):
                if not self.snapshot_current(snapshot):
                    self.append_log('Stale '+snapshot[3]+' completion: '+json.dumps(value,default=str))
                    self.status.set('The operation finished for an older or externally changed project snapshot. Its report was not attached to the current editor. Review its retained files.')
                elif kind=='error':self.append_log(value);self.status.set(snapshot[3].replace('_',' ').capitalize()+' failed: '+value)
                else:
                    if not isinstance(value,dict):self.status.set('The backend returned an unsupported report.');continue
                    try:self.display_report(value);self.status.set(snapshot[3].replace('_',' ').capitalize()+(' completed. Review readiness and the CK handoff.' if value.get('ok',True) else ' found issues. Review readiness before continuing.'))
                    except Exception as error:self.append_log('Report display failed: '+str(error));self.status.set('The operation finished, but its report could not be displayed. Review retained output files: '+str(error))
            elif kind=='done':self.busy=False;self.worker=None;self.refresh_metadata_status()
        if self.closing and not self.busy:self.closing=False;self.set_busy();self.close()

    def poll(self):
        if self.closed:return
        self.poll_id=None
        try:self.drain_events()
        except tk.TclError:self.closed=True;return
        if not self.closed:self.poll_id=self.root.after(50,self.poll)

    def destroyed(self,event):
        if event.widget==self.root:
            self.closed=True;self.stop.set()
            if getattr(self,'poll_id',None):
                try:self.root.after_cancel(self.poll_id)
                except tk.TclError:pass
                self.poll_id=None

    def close(self):
        if self.busy:
            self.closing=True;self.stop.set();self.set_busy();self.status.set('Stopping the owned operation safely before closing…');return
        if self.allow_replace():self.root.destroy()

def create_window(root,path=None):return Application(root,path)

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('project',nargs='?');args=parser.parse_args()
    root=tk.Tk();Application(root,args.project);root.mainloop()

if __name__=='__main__':main()
