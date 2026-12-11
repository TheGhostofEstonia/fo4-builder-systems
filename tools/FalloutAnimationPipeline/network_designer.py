"""Small track-graph editor. Graph edits are undoable; service paths are plain validated JSON."""
from pathlib import Path
import argparse,copy,json,math,queue,re,shutil,threading,time,uuid
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
from installation import write
from rail_network import Network,from_legacy

ROOT=Path(__file__).resolve().parent

def projection(p,a,b):
    dx,dy=b[0]-a[0],b[1]-a[1];den=dx*dx+dy*dy;t=0 if den<1e-12 else max(0,min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/den))
    q=[a[i]+t*(b[i]-a[i]) for i in range(3)]
    return math.hypot(q[0]-p[0],q[1]-p[1]),t,q

class GraphEditor:
    def __init__(self,data):self.data=copy.deepcopy(data);self.undo_stack=[];self.redo_stack=[]
    def record(self):
        self.undo_stack.append(copy.deepcopy(self.data));del self.undo_stack[:-100];self.redo_stack.clear()
    def undo(self):
        if not self.undo_stack:return False
        self.redo_stack.append(copy.deepcopy(self.data));self.data=self.undo_stack.pop();return True
    def redo(self):
        if not self.redo_stack:return False
        self.undo_stack.append(copy.deepcopy(self.data));self.data=self.redo_stack.pop();return True
    def unique(self,prefix,group):
        prefix=re.sub('[^A-Za-z0-9_]','',prefix)[:42] or 'Item'
        if not prefix[0].isalpha():prefix='N'+prefix
        if prefix not in self.data[group]:return prefix
        for i in range(1,100000):
            name=prefix+'_'+str(i)
            if name not in self.data[group]:return name
        raise ValueError('Too many named graph items')
    def add_node(self,point,name=None):
        from rail_network import point as checked
        point=list(checked(point,'New node'));name=self.unique(name or 'Node','nodes');self.record();self.data['nodes'][name]=point;return name
    def move_node(self,name,point,record=True):
        from rail_network import point as checked
        point=list(checked(point,'Node position'))
        if name not in self.data['nodes']:raise ValueError('Select a graph node')
        if self.data['nodes'][name]==point:return False
        if any(e.get('circle_radius_m') is not None and name in (e['from'],e['to']) for e in self.data['edges'].values()):
            raise ValueError('Convert the circle to a polyline before dragging its node')
        if record:self.record()
        self.data['nodes'][name]=point
        for edge in self.data['edges'].values():
            points=edge.get('path_m')
            if points:
                if edge['from']==name:points[0]=point.copy()
                if edge['to']==name:points[-1]=point.copy()
        return True
    def connect(self,start,end,name=None):
        if start not in self.data['nodes'] or end not in self.data['nodes'] or start==end:raise ValueError('Choose two different nodes')
        if any(e['from']==e['to'] and e['from'] in (start,end) for e in self.data['edges'].values()):raise ValueError('Split the loop edge first so the junction has two distinct rail arms')
        if any({e['from'],e['to']}=={start,end} and not e.get('path_m') for e in self.data['edges'].values()):raise ValueError('These nodes already have a straight edge')
        name=self.unique(name or 'Branch','edges');self.record();self.data['edges'][name]={'from':start,'to':end};return name
    def set_services(self,services):
        if not isinstance(services,list):raise ValueError('Services must be a JSON list')
        if services==self.data.get('services'):return False
        self.record();self.data['services']=copy.deepcopy(services);return True
    def create_service(self,identifier,stops,speed=8.0,dwell=20.0):
        """Create a shuttle through ordered station nodes in one validated undo step."""
        from rail_network import IDENT,number
        if not isinstance(identifier,str) or not IDENT.fullmatch(identifier):raise ValueError('Use a service name starting with a letter, then letters, numbers or underscores (48 maximum)')
        if not isinstance(stops,list) or len(stops)<2:raise ValueError('Choose at least two ordered station nodes')
        speed=number(speed,'Top speed',.01);dwell=number(dwell,'Station dwell',6)
        net=self.validate()
        if any(s['id']==identifier for s in net.services):raise ValueError('That service name already exists')
        path=[]
        for start,end in zip(stops,stops[1:]):
            path.extend(net.path_between(start,end))
        service={'id':identifier,'edges':path,'route_type':'shuttle','station_nodes':list(stops),'config':{
            'station_names':list(stops),'station_dwell_s':[dwell]*len(stops),
            'station_doors':['left']*len(stops),'speed_m_s':speed,'max_accel_m_s2':1.0}}
        candidate=copy.deepcopy(self.data);candidate['services'].append(service);Network(candidate)
        self.record();self.data=candidate;return identifier
    def remove_service(self,identifier):
        candidate=copy.deepcopy(self.data);services=candidate['services']
        candidate['services']=[s for s in services if s.get('id')!=identifier]
        if len(services)==len(candidate['services']):raise ValueError('Choose a service to remove')
        Network(candidate)  # retain at least one valid service
        self.record();self.data=candidate
    def delete(self,kind,name):
        if name not in self.data[kind]:return False
        self.record();self.data[kind].pop(name)
        if kind=='nodes':
            self.data['edges']={n:e for n,e in self.data['edges'].items() if name not in (e['from'],e['to'])}
        return True
    def insert_bend(self,name,segment,t):
        edge=self.data['edges'][name]
        if edge.get('circle_radius_m') is not None:raise ValueError('Convert the circle to a polyline before shaping it')
        points=self.edge_points(name)
        if not 0<=segment<len(points)-1 or not 0<t<1:raise ValueError('Place a bend inside a rail segment')
        point=[a+(b-a)*t for a,b in zip(points[segment],points[segment+1])]
        if min(math.dist(point,points[segment]),math.dist(point,points[segment+1]))<.001:raise ValueError('The bend is too close to an existing point')
        self.record();points.insert(segment+1,point);edge['path_m']=points;return segment+1
    def move_bend(self,name,index,point,record=True):
        from rail_network import point as checked
        point=list(checked(point,'Bend position'));points=self.edge_points(name)
        if not 0<index<len(points)-1:raise ValueError('Move an endpoint by dragging its graph node')
        if point==points[index]:return False
        if min(math.dist(point,points[index-1]),math.dist(point,points[index+1]))<.001:raise ValueError('The bend is too close to its neighbor')
        if record:self.record()
        points[index]=point;self.data['edges'][name]['path_m']=points;return True
    def delete_bend(self,name,index):
        points=self.edge_points(name)
        if not 0<index<len(points)-1:raise ValueError('Endpoints are graph nodes; delete the node explicitly')
        self.record();points.pop(index);self.data['edges'][name]['path_m']=points
    def circle_to_polyline(self,name):
        edge=self.data['edges'].get(name)
        if not edge or edge.get('circle_radius_m') is None:raise ValueError('Select a circle edge first')
        r=float(edge['circle_radius_m']);self.record();edge.pop('circle_radius_m');edge['path_m']=[[r*math.cos(i*math.tau/64),r*math.sin(i*math.tau/64),0] for i in range(65)]
        edge['path_m'][0]=copy.deepcopy(self.data['nodes'][edge['from']]);edge['path_m'][-1]=copy.deepcopy(self.data['nodes'][edge['to']])
    def edge_points(self,name):
        e=self.data['edges'][name]
        if e.get('circle_radius_m') is not None:
            r=e['circle_radius_m'];return [[r*math.cos(i*math.tau/64),r*math.sin(i*math.tau/64),0] for i in range(65)]
        return e.get('path_m') or [self.data['nodes'][e['from']],self.data['nodes'][e['to']]]
    def split_edge(self,name,segment,t,node_name=None):
        edge=self.data['edges'][name]
        if edge.get('circle_radius_m') is not None:raise ValueError('Convert the circle to a polyline before splitting it')
        pts=self.edge_points(name)
        if not 0<=segment<len(pts)-1 or not 0<=t<=1:raise ValueError('Invalid edge split location')
        p=[pts[segment][i]+t*(pts[segment+1][i]-pts[segment][i]) for i in range(3)]
        if math.dist(p,pts[0])<1e-4:return edge['from']
        if math.dist(p,pts[-1])<1e-4:return edge['to']
        self.record();node_name=self.unique(node_name or 'Junction','nodes');self.data['nodes'][node_name]=p
        a=self.unique(name+'_A','edges');self.data['edges'][a]={**copy.deepcopy(edge),'to':node_name,'path_m':copy.deepcopy(pts[:segment+1])+[p.copy()]}
        b=self.unique(name+'_B','edges');self.data['edges'][b]={**copy.deepcopy(edge),'from':node_name,'path_m':[p.copy()]+copy.deepcopy(pts[segment+1:])}
        for key in (a,b):
            pp=self.data['edges'][key]['path_m'];self.data['edges'][key]['path_m']=[p for i,p in enumerate(pp) if i==0 or math.dist(p,pp[i-1])>=1e-5]
        self.data['edges'].pop(name)
        for service in self.data.get('services') or []:
            if not isinstance(service,dict) or not isinstance(service.get('edges'),list):continue
            updated=[]
            for item in service.get('edges') or []:
                if not isinstance(item,(str,dict)):updated.append(item);continue
                old=item if isinstance(item,str) else item.get('edge')
                if old!=name:updated.append(item);continue
                reverse=False if isinstance(item,str) else item.get('reverse',False)
                pair=[b,a] if reverse else [a,b]
                updated.extend([{'edge':e,'reverse':True} for e in pair] if reverse else pair)
            service['edges']=updated
        return node_name
    def validate(self):return Network(self.data)

def save_network(data,path,game_data=None):
    Network(data);path=Path(path).resolve()
    if game_data is None:
        from pipeline import game_directory
        game_data=game_directory()/'Data'
    if path.is_relative_to(Path(game_data).resolve()):raise ValueError('Save authored network files outside game Data')
    backup=None
    if path.exists():
        folder=path.parent/'backups'/('network-designer-'+time.strftime('%Y%m%d'));folder.mkdir(parents=True,exist_ok=True)
        backup=folder/(path.name+'.'+time.strftime('%H%M%S')+'-'+uuid.uuid4().hex[:6]);shutil.copy2(path,backup)
    write(path,(json.dumps(data,indent=2,allow_nan=False)+'\n').encode());return str(backup) if backup else None

class Designer:
    def __init__(self,root,path=None):
        self.root=root;self.path=None;self.saved=None;self.selection=None;self.start_node=None;self.drag=None;self.scale=4;self.center=(0,0)
        self.pan=None;self.bend_drag=None;self.check_queue=queue.SimpleQueue();self.checking=False;self.check_after=None;self.schedule_report=None;self.checked_graph=None
        self.editor=GraphEditor(json.loads((ROOT/'examples/PassingLoop.network.json').read_text(encoding='utf-8')))
        self.tool=tk.StringVar(value='select');self.status=tk.StringVar(value='Drag nodes. Add node on a rail to split it; Connect two nodes to draw a branch. All coordinates are metres.')
        root.title('Fallout 4 Network Planner');root.geometry('1320x850');root.minsize(900,600)
        bar=ttk.Frame(root,padding=6);bar.pack(fill='x')
        for label,command in [('New',self.new),('Open…',self.open),('Import project…',self.import_project),('Save',self.save),('Save as…',self.save_as),('Undo',self.undo),('Redo',self.redo),('Fit',self.fit),('Check',self.check)]:ttk.Button(bar,text=label,command=command).pack(side='left',padx=2)
        tools=ttk.Frame(root,padding=(6,0));tools.pack(fill='x')
        for label,value in [('Select / drag','select'),('Shape rails','shape'),('Add node','node'),('Connect nodes','connect')]:ttk.Radiobutton(tools,text=label,value=value,variable=self.tool,command=self.clear_connect).pack(side='left',padx=4)
        panes=ttk.Panedwindow(root,orient='horizontal');panes.pack(fill='both',expand=True)
        self.canvas=tk.Canvas(panes,background='#f5f4ef',highlightthickness=0);panes.add(self.canvas,weight=3)
        side=ttk.Frame(panes,padding=8);panes.add(side,weight=1)
        ttk.Label(side,text='Selected node XYZ (metres)').pack(anchor='w');coords=ttk.Frame(side);coords.pack(fill='x');self.xyz=[tk.StringVar() for _ in range(3)]
        for var in self.xyz:ttk.Entry(coords,textvariable=var,width=10).pack(side='left',padx=2)
        ttk.Button(side,text='Apply node coordinates',command=self.apply_xyz).pack(anchor='w',pady=4)
        ttk.Button(side,text='Convert selected circle to polyline',command=self.convert_circle).pack(anchor='w',pady=4)
        ttk.Button(side,text='Delete selected node/edge',command=self.delete).pack(anchor='w',pady=4)
        tabs=ttk.Notebook(side);tabs.pack(fill='both',expand=True,pady=(8,0))
        guided=ttk.Frame(tabs,padding=6);advanced=ttk.Frame(tabs,padding=6);timing=ttk.Frame(tabs,padding=6)
        tabs.add(guided,text='New service');tabs.add(advanced,text='Advanced JSON');tabs.add(timing,text='Timetable')
        self.service_name=tk.StringVar(value='NewService');self.service_speed=tk.StringVar(value='8');self.service_dwell=tk.StringVar(value='20')
        for label,var in [('Service name',self.service_name),('Top speed (m/s)',self.service_speed),('Dwell at stations (s)',self.service_dwell)]:
            row=ttk.Frame(guided);row.pack(fill='x',pady=3);ttk.Label(row,text=label,width=22).pack(side='left');ttk.Entry(row,textvariable=var,width=16).pack(side='left',fill='x',expand=True)
        ttk.Label(guided,text='Station nodes in travel order',wraplength=330).pack(anchor='w',pady=(8,2))
        self.stop_node=tk.StringVar();self.node_picker=ttk.Combobox(guided,textvariable=self.stop_node,state='readonly');self.node_picker.pack(fill='x')
        ttk.Button(guided,text='Add station node',command=self.add_stop_node).pack(anchor='w',pady=4)
        self.station_nodes=tk.Listbox(guided,height=6,exportselection=False);self.station_nodes.pack(fill='both',expand=True)
        controls=ttk.Frame(guided);controls.pack(fill='x',pady=4)
        for label,action in [('Up',lambda:self.move_stop(-1)),('Down',lambda:self.move_stop(1)),('Remove',self.remove_stop)]:ttk.Button(controls,text=label,command=action,width=8).pack(side='left',padx=2)
        ttk.Button(guided,text='Create shuttle service',command=self.create_service).pack(anchor='w',pady=4)
        ttk.Label(guided,text='Uses shortest existing rails, then returns along the same path. Stops stay attached to these nodes when rails change. Review the highlighted path; use Advanced JSON for branches, doors or individual dwell times.',wraplength=330).pack(anchor='w')
        self.services=tk.Text(advanced,width=45,height=18,wrap='none',undo=True,font=('Consolas',10));self.services.pack(fill='both',expand=True)
        ttk.Button(advanced,text='Apply service edits',command=self.apply_services).pack(anchor='w',pady=4)
        ttk.Label(advanced,text='Ordered edges, stops and speeds. Reverse an edge with {"edge":"Name","reverse":true}. Multi-service curves must be authored as polylines; depot/legacy signals are unsupported.',wraplength=330).pack(anchor='w',pady=4)
        self.front=tk.StringVar(value='6');self.rear=tk.StringVar(value='6')
        for label,var in [('Front extent (m)',self.front),('Rear extent (m)',self.rear)]:
            row=ttk.Frame(timing);row.pack(fill='x',pady=3);ttk.Label(row,text=label,width=22).pack(side='left');ttk.Entry(row,textvariable=var,width=12).pack(side='left')
        ttk.Label(timing,text='Planning dimensions only. Export checks again using measured whole-train extents. A preview pass is not in-game verification.',wraplength=330).pack(anchor='w',pady=6)
        self.schedule_button=ttk.Button(timing,text='Check timetable',command=self.check_schedule);self.schedule_button.pack(anchor='w',pady=4)
        self.timing_text=tk.Text(timing,width=40,height=12,wrap='word',state='disabled');self.timing_text.pack(fill='both',expand=True)
        for var in (self.front,self.rear):var.trace_add('write',lambda *args:self.invalidate_schedule())
        self.route_service=tk.StringVar();ttk.Label(side,text='Highlight service path').pack(anchor='w',pady=(6,0))
        self.service_picker=ttk.Combobox(side,textvariable=self.route_service,state='readonly');self.service_picker.pack(fill='x');self.service_picker.bind('<<ComboboxSelected>>',lambda e:self.draw())
        ttk.Button(side,text='Remove highlighted service (undoable)',command=self.remove_service).pack(anchor='w',pady=3)
        ttk.Label(root,textvariable=self.status,wraplength=1250,padding=6).pack(fill='x')
        self.canvas.bind('<Button-1>',self.click);self.canvas.bind('<B1-Motion>',self.motion);self.canvas.bind('<ButtonRelease-1>',self.release)
        self.canvas.bind('<MouseWheel>',self.zoom);self.canvas.bind('<Configure>',lambda e:self.draw())
        self.canvas.bind('<Delete>',lambda e:self.delete())
        self.canvas.bind('<Button-2>',self.begin_pan);self.canvas.bind('<B2-Motion>',self.pan_motion);self.canvas.bind('<ButtonRelease-2>',lambda e:setattr(self,'pan',None))
        root.bind('<Control-s>',lambda e:self.save());root.bind('<Control-z>',lambda e:self.undo() if e.widget!=self.services else None);root.bind('<Control-y>',lambda e:self.redo() if e.widget!=self.services else None)
        root.protocol('WM_DELETE_WINDOW',self.close);self.refresh_services()
        if path:self.load_path(path)
        root.after(100,self.fit)
    def refresh_services(self):
        self.services.delete('1.0','end');self.services.insert('1.0',json.dumps(self.editor.data.get('services',[]),indent=2))
        self.node_picker.configure(values=sorted(self.editor.data['nodes']))
        self.service_picker.configure(values=[s.get('id','') for s in self.editor.data.get('services',[]) if isinstance(s,dict)])
    def add_stop_node(self):
        name=self.stop_node.get()
        if name in self.editor.data['nodes']:self.station_nodes.insert('end',name)
    def remove_stop(self):
        selected=self.station_nodes.curselection()
        if selected:self.station_nodes.delete(selected[0])
    def move_stop(self,delta):
        selected=self.station_nodes.curselection()
        if not selected:return
        index=selected[0];target=index+delta
        if 0<=target<self.station_nodes.size():
            value=self.station_nodes.get(index);self.station_nodes.delete(index);self.station_nodes.insert(target,value);self.station_nodes.selection_set(target)
    def create_service(self):
        if not self.apply_services():return False
        try:
            name=self.editor.create_service(self.service_name.get().strip(),list(self.station_nodes.get(0,'end')),float(self.service_speed.get()),float(self.service_dwell.get()))
            self.refresh_services();self.route_service.set(name);self.draw();self.status.set('Created '+name+'. Highlight shows its rails. Check timetable with your train dimensions before export.');return True
        except ValueError as e:messagebox.showerror('Create service',str(e),parent=self.root);return False
    def remove_service(self):
        if not self.apply_services():return
        try:
            self.editor.remove_service(self.route_service.get());self.route_service.set('');self.refresh_services();self.draw();self.status.set('Service removed; graph rails retained. Undo restores it.')
        except ValueError as e:messagebox.showerror('Remove service',str(e),parent=self.root)
    def check_schedule(self):
        if self.checking or not self.apply_services():return
        try:
            from rail_network import number
            front=number(float(self.front.get()),'Front extent');rear=number(float(self.rear.get()),'Rear extent')
            snapshot=copy.deepcopy(self.editor.data);Network(snapshot)
        except ValueError as e:messagebox.showerror('Check timetable',str(e),parent=self.root);return
        self.schedule_report=None;self.checking=True;self.schedule_button.configure(state='disabled');self.status.set('Checking whole-train reservations with the supplied planning dimensions…')
        def work():
            try:result=Network(snapshot).schedule(front,rear).report();error=None
            except Exception as e:result=None;error=str(e)
            self.check_queue.put((snapshot,(front,rear),result,error))
        threading.Thread(target=work,daemon=True).start();self.check_after=self.root.after(100,self.poll_schedule)
    def poll_schedule(self):
        try:snapshot,dimensions,result,error=self.check_queue.get_nowait()
        except queue.Empty:self.check_after=self.root.after(100,self.poll_schedule);return
        self.check_after=None;self.checking=False;self.schedule_button.configure(state='normal')
        try:
            current=copy.deepcopy(self.editor.data);current['services']=json.loads(self.services.get('1.0','end'));current_dimensions=(float(self.front.get()),float(self.rear.get()))
        except ValueError:current=None;current_dimensions=None
        if snapshot!=current or dimensions!=current_dimensions:
            text='Graph changed during the check. Run Check timetable again.'
        elif error:text=error
        else:
            self.schedule_report=result;self.checked_graph=snapshot
            text=f"Planning check passed: {result['cycle_seconds']:.2f} s common cycle\nFront {result['front_m']:g} m; rear {result['rear_m']:g} m\n\n"
            for service in result['services']:text+=f"{service['id']}: starts +{service['offset_s']:.2f} s; runs {service['natural_seconds']:.2f} s; padding {service['padding_s']:.2f} s\n"
            text+='\nRebuild with actual meshes to validate measured dimensions. No game verification.'
        self.timing_text.configure(state='normal');self.timing_text.delete('1.0','end');self.timing_text.insert('1.0',text);self.timing_text.configure(state='disabled');self.status.set(text.splitlines()[0])
    def invalidate_schedule(self):
        if self.schedule_report is not None:
            self.schedule_report=None;self.checked_graph=None
            self.timing_text.configure(state='normal');self.timing_text.delete('1.0','end');self.timing_text.insert('1.0','Plan or dimensions changed. Run Check timetable again.');self.timing_text.configure(state='disabled')
    def apply_services(self):
        try:
            if self.editor.set_services(json.loads(self.services.get('1.0','end'))):self.invalidate_schedule()
            return True
        except (ValueError,TypeError) as e:messagebox.showerror('Services',str(e),parent=self.root);return False
    def dirty(self):
        try:services=json.loads(self.services.get('1.0','end'))
        except ValueError:return True
        current=copy.deepcopy(self.editor.data);current['services']=services;return current!=self.saved
    def confirm(self):return not self.dirty() or messagebox.askyesno('Unsaved network','Discard unsaved network changes?',parent=self.root)
    def new(self):
        if not self.confirm():return
        self.editor=GraphEditor(json.loads((ROOT/'examples/PassingLoop.network.json').read_text(encoding='utf-8')));self.path=None;self.saved=None;self.selection=None;self.refresh_services();self.fit()
    def load_path(self,path):
        data=json.loads(Path(path).read_text(encoding='utf-8-sig'));Network(data);self.editor=GraphEditor(data);self.path=Path(path).resolve();self.saved=copy.deepcopy(data);self.selection=None;self.refresh_services();self.fit()
    def open(self):
        if not self.confirm():return
        path=filedialog.askopenfilename(parent=self.root,filetypes=[('Network','*.network.json'),('JSON','*.json')])
        if path:
            try:self.load_path(path)
            except (ValueError,OSError) as e:messagebox.showerror('Open network',str(e),parent=self.root)
    def import_project(self):
        if not self.confirm():return
        path=filedialog.askopenfilename(parent=self.root,filetypes=[('Object project','*.json')])
        if path:
            try:
                data=from_legacy(json.loads(Path(path).read_text(encoding='utf-8-sig')));self.editor=GraphEditor(data);self.saved=None;self.path=None;self.refresh_services();self.fit()
            except (ValueError,OSError,TypeError) as e:messagebox.showerror('Import project',str(e),parent=self.root)
    def save_as(self):
        path=filedialog.asksaveasfilename(parent=self.root,initialfile='MyLine.network.json',defaultextension='.network.json',filetypes=[('Network','*.network.json')])
        return self.save(path) if path else False
    def save(self,path=None):
        if not self.apply_services():return False
        if path is None and self.path is None:return self.save_as()
        target=Path(path) if path else self.path
        try:
            backup=save_network(self.editor.data,target);self.path=target.resolve();self.saved=copy.deepcopy(self.editor.data)
            self.status.set('Saved '+str(self.path)+(f' (previous file backed up to {backup})' if backup else '')+'. Build with your train source to check measured extents and reservations.');return True
        except (ValueError,OSError) as e:messagebox.showerror('Save network',str(e),parent=self.root);return False
    def check(self):
        if not self.apply_services():return
        try:
            n=self.editor.validate();self.status.set(f'Valid graph: {len(n.nodes)} nodes, {len(n.edges)} edges, {len(n.services)} services. Build checks reservations against measured train dimensions.')
        except ValueError as e:messagebox.showerror('Check network',str(e),parent=self.root)
    def fit(self):
        pp=[p for n in self.editor.data['edges'] for p in self.editor.edge_points(n)]+list(self.editor.data['nodes'].values())
        if not pp:return
        xs,ys=[p[0] for p in pp],[p[1] for p in pp];self.center=((max(xs)+min(xs))/2,(max(ys)+min(ys))/2)
        self.scale=min(max(100,self.canvas.winfo_width()-80)/max(10,max(xs)-min(xs)),max(100,self.canvas.winfo_height()-80)/max(10,max(ys)-min(ys)));self.draw()
    def xy(self,p):return self.canvas.winfo_width()/2+(p[0]-self.center[0])*self.scale,self.canvas.winfo_height()/2-(p[1]-self.center[1])*self.scale
    def world(self,x,y):return [(x-self.canvas.winfo_width()/2)/self.scale+self.center[0],-(y-self.canvas.winfo_height()/2)/self.scale+self.center[1],0]
    def draw(self):
        c=self.canvas;c.delete('all')
        if self.schedule_report is not None and self.checked_graph!=self.editor.data:self.invalidate_schedule()
        service=next((s for s in self.editor.data.get('services',[]) if isinstance(s,dict) and s.get('id')==self.route_service.get()),{})
        highlighted={p if isinstance(p,str) else p.get('edge') for p in service.get('edges',[]) if isinstance(p,(str,dict))}
        for name in self.editor.data['edges']:
            pp=self.editor.edge_points(name);flat=[v for p in pp for v in self.xy(p)];selected=self.selection==('edges',name)
            c.create_line(*flat,fill='#bb5b14' if selected else '#167a50' if name in highlighted else '#344b60',width=5 if selected or name in highlighted else 3)
            middle=pp[len(pp)//2];x,y=self.xy(middle);c.create_text(x,y-10,text=name,font=('Segoe UI',9),fill='#46545f')
            if self.tool.get()=='shape' and self.editor.data['edges'][name].get('circle_radius_m') is None:
                for i,p in enumerate(pp[1:-1],1):
                    x,y=self.xy(p);chosen=self.selection==('bend',(name,i));c.create_rectangle(x-5,y-5,x+5,y+5,fill='#bb5b14' if chosen else 'white',outline='#344b60',width=2)
        for name,p in self.editor.data['nodes'].items():
            x,y=self.xy(p);color='#ba5b14' if self.selection==('nodes',name) or self.start_node==name else '#2767ad'
            c.create_oval(x-7,y-7,x+7,y+7,fill=color,outline='white');c.create_text(x+10,y+10,text=name,anchor='nw',font=('Segoe UI',10))
    def hit_node(self,x,y):
        candidates=[(math.hypot(self.xy(p)[0]-x,self.xy(p)[1]-y),n) for n,p in self.editor.data['nodes'].items()]
        return min(candidates)[1] if candidates and min(candidates)[0]<14 else None
    def hit_edge(self,x,y):
        p=self.world(x,y);best=None
        for name in self.editor.data['edges']:
            pp=self.editor.edge_points(name)
            for i,(a,b) in enumerate(zip(pp,pp[1:])):
                d,t,q=projection(p,a,b)
                if best is None or d<best[0]:best=(d,name,i,t)
        return best[1:] if best and best[0]*self.scale<10 else None
    def hit_bend(self,x,y):
        for name in self.editor.data['edges']:
            if self.editor.data['edges'][name].get('circle_radius_m') is not None:continue
            for i,p in enumerate(self.editor.edge_points(name)[1:-1],1):
                a,b=self.xy(p)
                if math.hypot(a-x,b-y)<10:return name,i
        return None
    def select(self,kind,name):
        self.selection=(kind,name)
        if kind=='nodes':
            for var,v in zip(self.xyz,self.editor.data['nodes'][name]):var.set(f'{v:.3f}')
        self.draw()
    def click(self,e):
        if not self.apply_services():return
        self.canvas.focus_set()
        name=self.hit_node(e.x,e.y);edge=self.hit_edge(e.x,e.y)
        try:
            if self.tool.get()=='shape' and not name:
                bend=self.hit_bend(e.x,e.y);inserted=False
                if not bend and edge:bend=(edge[0],self.editor.insert_bend(*edge));inserted=True
                if bend:self.selection=('bend',bend);self.bend_drag=(*bend,inserted);self.draw();self.status.set('Drag the square to shape the rail. Delete removes this bend; Undo restores it. Endpoints stay attached to nodes.')
            elif self.tool.get()=='node':
                name=name or (self.editor.split_edge(*edge) if edge else self.editor.add_node(self.world(e.x,e.y)));self.refresh_services();self.select('nodes',name)
            elif self.tool.get()=='connect':
                if name is None:self.status.set('Connect: click two existing nodes; use Add node first if needed.');return
                if self.start_node is None:self.start_node=name;self.status.set('Connect: choose the second node.');self.draw()
                else:
                    self.editor.connect(self.start_node,name);self.start_node=None;self.refresh_services();self.draw();self.status.set('Branch added. Include its edge name in a service path before building.')
            elif name:self.select('nodes',name);self.drag=(name,False)
            elif edge:self.select('edges',edge[0])
            else:self.selection=None;self.draw()
        except ValueError as error:self.status.set(str(error))
    def motion(self,e):
        if self.bend_drag:
            name,index,recorded=self.bend_drag;p=self.world(e.x,e.y);p[2]=self.editor.edge_points(name)[index][2]
            try:
                if self.editor.move_bend(name,index,[round(v,3) for v in p],record=not recorded):self.bend_drag=(name,index,True);self.draw()
            except ValueError as error:self.status.set(str(error))
            return
        if not self.drag:return
        name,recorded=self.drag;p=self.world(e.x,e.y);p[2]=self.editor.data['nodes'][name][2]
        try:
            if self.editor.move_node(name,[round(v,3) for v in p],record=not recorded):self.drag=(name,True);self.select('nodes',name)
        except ValueError as error:self.status.set(str(error));self.drag=None
    def release(self,e):self.drag=None;self.bend_drag=None
    def zoom(self,e):
        before=self.world(e.x,e.y);self.scale=max(.02,min(1000,self.scale*(1.2 if e.delta>0 else 1/1.2)));after=self.world(e.x,e.y)
        self.center=(self.center[0]+before[0]-after[0],self.center[1]+before[1]-after[1]);self.draw()
    def begin_pan(self,e):self.pan=(e.x,e.y,self.center)
    def pan_motion(self,e):
        if self.pan:
            x,y,center=self.pan;self.center=(center[0]-(e.x-x)/self.scale,center[1]+(e.y-y)/self.scale);self.draw()
    def clear_connect(self):self.start_node=None;self.draw()
    def apply_xyz(self):
        if not self.selection or self.selection[0]!='nodes':return
        try:self.editor.move_node(self.selection[1],[float(v.get()) for v in self.xyz]);self.draw()
        except ValueError as e:messagebox.showerror('Node position',str(e),parent=self.root)
    def convert_circle(self):
        if not self.selection or self.selection[0]!='edges':return
        try:self.editor.circle_to_polyline(self.selection[1]);self.draw();self.status.set('Circle converted to a 64-segment polyline. Exact legacy-circle output is intentionally changed.')
        except ValueError as e:messagebox.showerror('Convert circle',str(e),parent=self.root)
    def delete(self):
        if not self.selection:return
        if self.selection[0]=='bend':self.editor.delete_bend(*self.selection[1])
        else:self.editor.delete(*self.selection)
        self.selection=None;self.refresh_services();self.draw();self.status.set('Deleted. Service paths may need editing; Check reports missing edges. Undo restores the full edit.')
    def undo(self):
        if self.editor.undo():self.selection=None;self.refresh_services();self.draw()
    def redo(self):
        if self.editor.redo():self.selection=None;self.refresh_services();self.draw()
    def close(self):
        if self.confirm():
            if self.check_after:self.root.after_cancel(self.check_after)
            self.root.destroy()

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('network',nargs='?');a=p.parse_args();root=tk.Tk();Designer(root,a.network);root.mainloop()
if __name__=='__main__':main()
