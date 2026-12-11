"""Small desktop editor shared by the CK menu and standalone launcher."""
from pathlib import Path
import argparse, json, os, queue, subprocess, threading, tkinter as tk
from tkinter import ttk, filedialog, messagebox
import project, worldspace

ROOT = Path(__file__).resolve().parent
BGSM = 'Materials/Landscape/DirtCliffs/DirtCliffSoil01.bgsm'


def default_recipe(mode='mesh'):
    return {'version':1, 'id':'MyTerrain', 'terrain_mode':mode, 'units_per_meter':70,
        'origin_game_units':[0,0,0], 'placement':'worldspace', 'tile_size_m':16,
        'section_triangle_limit':50000,
        'base':{'kind':'grid','size_m':[32,32],'resolution':[32,32],'thickness_m':4,'height_range_m':[0,20]},
        'landscape':{'cells':[2,2],'height_range_m':[0,20]},
        'materials':[{'name':'Soil','color':[.45,.38,.25,1],'bgsm':BGSM,'uv_scale_m':2}],
        'modifiers':[]}


class Editor:
    def __init__(self, root, mode='mesh', path=None):
        self.root=root;self.path=None;self.recipe=default_recipe(mode);self.plan=None
        self.events=queue.Queue();self.cancel=threading.Event();self.busy=False
        root.title('CK World Tools — Terrain Editor');root.geometry('960x790');root.minsize(800,680)
        self.vars={};self.controls={}
        bar=ttk.Frame(root,padding=8);bar.pack(fill='x')
        for title,action in [('New',self.new),('Open project…',self.open),('Save',self.save),
            ('Lighting Lab',lambda:subprocess.Popen([r'C:\Python314\pythonw.exe','-B','-m','lighting_lab'],cwd=ROOT)),
            ('Guide',lambda:os.startfile(ROOT/'GUIDE.md'))]:
            ttk.Button(bar,text=title,command=action).pack(side='left',padx=3)
        self.notebook=ttk.Notebook(root);self.notebook.pack(fill='both',expand=True,padx=10)
        basic_outer=ttk.Frame(self.notebook);self.notebook.add(basic_outer,text='Terrain & worldspace')
        canvas=tk.Canvas(basic_outer,highlightthickness=0)
        scroll=ttk.Scrollbar(basic_outer,orient='vertical',command=canvas.yview)
        scroll.pack(side='right',fill='y');canvas.pack(side='left',fill='both',expand=True);canvas.configure(yscrollcommand=scroll.set)
        basic=ttk.Frame(canvas,padding=12);inside=canvas.create_window((0,0),window=basic,anchor='nw')
        basic.bind('<Configure>',lambda event:canvas.configure(scrollregion=canvas.bbox('all')))
        canvas.bind('<Configure>',lambda event:canvas.itemconfigure(inside,width=event.width))
        def field(key,label,default='',choices=None):
            row=ttk.Frame(basic);row.pack(fill='x',pady=3)
            ttk.Label(row,text=label,width=38).pack(side='left')
            var=tk.StringVar(value=str(default));self.vars[key]=var
            widget=ttk.Combobox(row,textvariable=var,values=choices,state='readonly') if choices else ttk.Entry(row,textvariable=var)
            widget.pack(side='left',fill='x',expand=True)
            self.controls[key]=widget
            return row
        field('id','Worldspace / project ID','MyTerrain')
        field('terrain_mode','Terrain system','mesh',('heightmap','mesh'))
        field('placement','Output','worldspace',('worldspace','palette'))
        ttk.Label(basic,text='worldspace: new world + placed sections   •   palette: mesh STATs for placement in an existing world',wraplength=850).pack(anchor='w',pady=4)
        field('units','Game units per meter',70)
        field('origin','Mesh origin X, Y, Z (game units)','0, 0, 0')
        field('kind','Mesh base','grid',('grid','heightmap','mesh'))
        row=field('input','Heightmap PNG/RAW16 or mesh file')
        ttk.Button(row,text='Browse…',command=self.browse_input).pack(side='left',padx=4)
        field('size','Mesh width, depth (meters)','32, 32')
        field('resolution','Mesh quads X, Y','32, 32')
        field('thickness','Mesh thickness (meters)',4)
        field('tile','Section size (meters)',16)
        field('source_units','Imported mesh units per meter',1)
        field('cells','Native landscape cells X, Y','2, 2')
        field('range','Heightmap min, max (meters)','0, 20')
        field('raw','RAW16 width, height (blank for PNG)','')
        self.blend=tk.BooleanVar()
        self.blend_control=ttk.Checkbutton(basic,text='Conform mesh boundary to existing LAND (grid/heightmap base)',variable=self.blend)
        self.blend_control.pack(anchor='w',pady=7)
        field('blend_world','Existing worldspace ID','Commonwealth')
        row=field('blend_source','Plugin/master defining that world',str(worldspace.GAME/'Data/Fallout4.esm'))
        ttk.Button(row,text='Browse…',command=lambda:self.browse('blend_source')).pack(side='left',padx=4)
        field('blend_width','Boundary blend width (meters)',3)
        advanced=ttk.Frame(self.notebook,padding=10);self.notebook.add(advanced,text='Shapes, paint & materials')
        ttk.Label(advanced,text='Ordered modifiers stay editable in Terrain.blend. Add a preset, then adjust its values here.').pack(anchor='w')
        buttons=ttk.Frame(advanced);buttons.pack(fill='x',pady=6)
        for name,entry in [('Add volume',{'kind':'volume','operation':'ADD','shape':'BOX','center_m':[0,0,1],'size_m':[8,4,2]}),
            ('Cut tunnel',{'kind':'volume','operation':'SUBTRACT','shape':'BOX','center_m':[0,0,-2],'size_m':[3,40,2]}),
            ('Noise',{'kind':'noise','strength_m':1,'scale_m':6}),
            ('Paint',{'kind':'paint','material':0,'center_m':[0,0,0],'radius_m':5,'strength':1,'falloff':1})]:
            ttk.Button(buttons,text=name,command=lambda e=entry:self.add_modifier(e)).pack(side='left',padx=3)
        self.details=tk.Text(advanced,wrap='none',height=22,undo=True);self.details.pack(fill='both',expand=True)
        ttk.Label(advanced,text='Materials use existing game-relative BGSM paths. Weight paint exports vertex colors and face material slots.').pack(anchor='w',pady=6)
        bottom=ttk.Frame(root,padding=10);bottom.pack(fill='x')
        self.build_button=ttk.Button(bottom,text='Build & stage',command=self.build);self.build_button.pack(side='left')
        self.publish_button=ttk.Button(bottom,text='Publish to Data (CK closed)',command=self.publish,state='disabled');self.publish_button.pack(side='left',padx=6)
        ttk.Button(bottom,text='Open Blender source',command=self.open_blend).pack(side='left')
        ttk.Button(bottom,text='Cancel build',command=self.cancel.set).pack(side='right')
        self.status=tk.Text(root,height=6,wrap='word',state='disabled');self.status.pack(fill='x',padx=10,pady=(0,10))
        self.load_values();root.after(150,self.poll);root.protocol('WM_DELETE_WINDOW',self.close)
        for key in ('terrain_mode','kind'):self.vars[key].trace_add('write',lambda *_:self.update_controls())
        self.update_controls()
        if path:self.load(path)

    def update_controls(self):
        native=self.vars['terrain_mode'].get()=='heightmap'
        for key in ('origin','kind','size','resolution','thickness','tile','source_units'):
            state='disabled' if native else ('readonly' if key=='kind' else 'normal')
            if key=='source_units' and self.vars['kind'].get()!='mesh':state='disabled'
            self.controls[key].configure(state=state)
        self.controls['cells'].configure(state='normal' if native else 'disabled')
        self.controls['placement'].configure(state='disabled' if native else 'readonly')
        self.notebook.tab(1,state='disabled' if native else 'normal')
        self.blend_control.configure(state='disabled' if native else 'normal')
        if native:self.vars['placement'].set('worldspace');self.blend.set(False)

    def log(self,text):
        self.status.configure(state='normal');self.status.insert('end',text+'\n');self.status.see('end');self.status.configure(state='disabled')

    def load_values(self):
        c=self.recipe;b=c.get('base',{});l=c.get('landscape',{});blend=c.get('landscape_blend',{})
        join=lambda v:', '.join(map(str,v))
        values={'id':c['id'],'terrain_mode':c.get('terrain_mode','mesh'),'placement':c.get('placement','worldspace'),
            'units':c.get('units_per_meter',70),'origin':join(c.get('origin_game_units',[0,0,0])),
            'kind':b.get('kind','grid'),'input':l.get('heightmap','') if c.get('terrain_mode')=='heightmap' else b.get('path',b.get('heightmap','')),
            'size':join(b.get('size_m',[32,32])),'resolution':join(b.get('resolution',[32,32])),
            'thickness':b.get('thickness_m',4),'tile':c.get('tile_size_m',16),'source_units':b.get('source_units_per_meter',1),
            'cells':join(l.get('cells',[2,2])),'range':join(l.get('height_range_m',[0,20]) if c.get('terrain_mode')=='heightmap' else b.get('height_range_m',[0,20])),
            'raw':join([l.get('width',b.get('heightmap_width','')),l.get('height',b.get('heightmap_height',''))]).strip(', '),
            'blend_world':blend.get('world','Commonwealth'),'blend_source':blend.get('source',str(worldspace.GAME/'Data/Fallout4.esm')),'blend_width':blend.get('width_m',3)}
        if self.path:
            for key in ('input','blend_source'):
                if values[key]:values[key]=str((self.path.parent/values[key]).resolve())
        for k,v in values.items():self.vars[k].set(str(v))
        self.blend.set(bool(blend.get('enabled')))
        self.details.delete('1.0','end');self.details.insert('1.0',json.dumps({k:c.get(k,[]) for k in ('modifiers','materials')},indent=2))

    def collect(self):
        v={k:var.get().strip() for k,var in self.vars.items()}
        def numbers(key,count,convert=float):
            out=[convert(x.strip()) for x in v[key].split(',')]
            if len(out)!=count:raise ValueError(key+' needs '+str(count)+' comma-separated values')
            return out
        c=dict(self.recipe);c.update(json.loads(self.details.get('1.0','end')))
        c.update(id=worldspace.identifier(v['id']),terrain_mode=v['terrain_mode'],placement=v['placement'],units_per_meter=float(v['units']),
            origin_game_units=numbers('origin',3),tile_size_m=float(v['tile']))
        if c['terrain_mode']=='heightmap' and c['placement']=='palette':raise ValueError('Palette output requires mesh terrain')
        b=dict(c.get('base',{}));b.update(kind=v['kind'],size_m=numbers('size',2),resolution=numbers('resolution',2,int),
            thickness_m=float(v['thickness']),height_range_m=numbers('range',2),source_units_per_meter=float(v['source_units']))
        b.pop('path',None);b.pop('heightmap',None)
        if v['input']:b['path']=str(Path(v['input']).resolve())
        l=dict(c.get('landscape',{}));l.update(cells=numbers('cells',2,int),height_range_m=numbers('range',2))
        l.pop('heightmap',None)
        if v['input']:l['heightmap']=str(Path(v['input']).resolve())
        if v['raw']:
            w,h=numbers('raw',2,int);b.update(heightmap_width=w,heightmap_height=h);l.update(width=w,height=h)
        else:
            for key in ('heightmap_width','heightmap_height'):b.pop(key,None)
            for key in ('width','height'):l.pop(key,None)
        c['base']=b;c['landscape']=l;c['landscape_blend']={'enabled':self.blend.get(),'source':v['blend_source'],'world':v['blend_world'],'width_m':float(v['blend_width'])}
        self.recipe=c;return c

    def guarded(self, action):
        try:return action()
        except Exception as e:messagebox.showerror('CK World Tools',str(e),parent=self.root)

    def save(self):
        def action():
            c=self.collect();path=ROOT/'projects'/c['id']/'project.json'
            # Keep projects self-contained by ID; Save never silently overwrites a different project's file.
            if path.exists() and (not self.path or path.resolve()!=self.path.resolve()):
                raise ValueError('That project already exists. Open it or choose a new ID.')
            path.parent.mkdir(parents=True,exist_ok=True);worldspace.write(path,json.dumps(c,indent=2).encode('utf-8'));self.path=path
            if self.plan and (str(path.resolve())!=self.plan['project'] or worldspace.digest(path)!=self.plan['project_sha256']):
                self.plan=None;self.publish_button.configure(state='disabled')
            self.root.title('CK World Tools — '+c['id']);self.log('Saved '+str(path));return path
        return self.guarded(action)

    def load(self,path):
        self.path=Path(path).resolve();self.recipe=json.loads(self.path.read_text(encoding='utf-8'));self.load_values();self.plan=None
        self.publish_button.configure(state='disabled');self.log('Opened '+str(self.path))
        latest=ROOT/'projects'/self.recipe['id']/'latest-stage.json'
        if latest.exists():self.plan=json.loads(latest.read_text());self.publish_button.configure(state='normal')

    def new(self):
        if self.busy:return
        self.recipe=default_recipe(self.vars['terrain_mode'].get());self.path=None;self.plan=None;self.load_values();self.publish_button.configure(state='disabled')

    def open(self):
        if self.busy:return
        p=filedialog.askopenfilename(initialdir=ROOT/'projects',filetypes=[('Terrain project','*.json')])
        if p:self.guarded(lambda:self.load(p))

    def browse(self,key):
        p=filedialog.askopenfilename()
        if p:self.vars[key].set(p)

    def browse_input(self):self.browse('input')

    def add_modifier(self,entry):
        def action():
            data=json.loads(self.details.get('1.0','end'));data.setdefault('modifiers',[]).append(dict(entry))
            self.details.delete('1.0','end');self.details.insert('1.0',json.dumps(data,indent=2))
        self.guarded(action)

    def work(self,action):
        if self.busy:return
        self.busy=True;self.cancel.clear();self.build_button.configure(state='disabled');self.publish_button.configure(state='disabled')
        def run():
            try:self.events.put(('done',action()))
            except Exception as e:self.events.put(('error',str(e)))
        threading.Thread(target=run,daemon=True).start()

    def build(self):
        if self.busy:return
        path=self.save()
        if path:self.work(lambda:project.build(path,lambda s:self.events.put(('log',s)),self.cancel.is_set))

    def publish(self):
        if self.busy or not self.plan:return
        # Unsaved edits must not accidentally publish a stale plan.
        def action():
            current=self.collect();saved=json.loads(self.path.read_text(encoding='utf-8'))
            if current!=saved:raise ValueError('The settings changed. Build & stage again before publishing.')
            self.work(lambda:worldspace.publish(self.plan['plan']))
        self.guarded(action)

    def open_blend(self):
        def action():
            if not self.plan or not self.plan.get('source_blend'):raise ValueError('Build mesh terrain first')
            config=json.loads((ROOT.parent/'FalloutAnimationPipeline/config.json').read_text())
            subprocess.Popen([config['blender'],self.plan['source_blend']])
        self.guarded(action)

    def poll(self):
        try:
            while True:
                kind,data=self.events.get_nowait()
                if kind=='log':self.log(data);continue
                self.busy=False;self.build_button.configure(state='normal')
                if kind=='error':self.log(data);messagebox.showerror('Build / publish',data,parent=self.root)
                elif 'plan' in data:self.plan=data;self.log('Preview: '+data['command'])
                else:self.log('Published. Load the ESP in Creation Kit. Preview: '+data.get('command',''))
                self.publish_button.configure(state='normal' if self.plan else 'disabled')
        except queue.Empty:pass
        self.root.after(150,self.poll)

    def close(self):
        if self.busy:
            self.cancel.set();self.log('Cancelling; close the editor when the worker has stopped.');return
        self.root.destroy()


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--new-worldspace',action='store_true');parser.add_argument('--terrain',choices=['mesh','heightmap'],default='mesh');parser.add_argument('--project',type=Path)
    args=parser.parse_args();root=tk.Tk();Editor(root,args.terrain,args.project);root.mainloop()
