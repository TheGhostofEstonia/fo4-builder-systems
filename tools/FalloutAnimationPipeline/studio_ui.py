"""Small desktop forms backed by the same APIs used by Blender and the CLI."""
from pathlib import Path
import json,os,tkinter as tk
from tkinter import ttk,filedialog,messagebox
from pipeline import ROOT,game_directory

def build_tabs(app,notebook):
    app.studio_buttons=[]
    def tab(title):
        outer=ttk.Frame(notebook);notebook.add(outer,text=title)
        canvas=tk.Canvas(outer,highlightthickness=0);bar=ttk.Scrollbar(outer,orient='vertical',command=canvas.yview)
        bar.pack(side='right',fill='y');canvas.pack(side='left',fill='both',expand=True);canvas.configure(yscrollcommand=bar.set)
        frame=ttk.Frame(canvas,padding=14);window=canvas.create_window((0,0),window=frame,anchor='nw')
        frame.bind('<Configure>',lambda event:canvas.configure(scrollregion=canvas.bbox('all')))
        canvas.bind('<Configure>',lambda event:canvas.itemconfigure(window,width=event.width))
        return frame
    def button(frame,text,command):
        def guarded():
            try:command()
            except Exception as error:messagebox.showerror('Animation Studio',str(error))
        widget=ttk.Button(frame,text=text,command=guarded);widget.pack(side='left',padx=(0,7),pady=6);app.studio_buttons.append(widget);return widget
    def row(frame,label,default='',kind=None):
        value=tk.StringVar(value=default);line=ttk.Frame(frame);line.pack(fill='x',pady=3)
        ttk.Label(line,text=label,width=26).pack(side='left');ttk.Entry(line,textvariable=value).pack(side='left',fill='x',expand=True)
        if kind:
            def browse():
                path=filedialog.askdirectory() if kind=='dir' else filedialog.askopenfilename(filetypes=[(kind,'*.'+kind),('All files','*.*')],initialdir=ROOT)
                if path:value.set(path)
            ttk.Button(line,text='Browse',command=browse).pack(side='left',padx=5)
        return value
    def emit(result):app.emit(json.dumps(result,indent=2,default=str))
    def execute(function,*args,callback=None,**kwargs):
        def work():
            result=function(*args,**kwargs);emit(result)
            if callback:app.events.put(('callback',lambda:callback(result)))
        app.launch(work)
    def actions(frame):
        line=ttk.Frame(frame);line.pack(fill='x');return line

    capture_tab=tab('Video capture')
    ttk.Label(capture_tab,text='One full-body subject, stationary camera and good light. In-place idle/gesture capture; global travel and finger articulation are not recovered.',wraplength=850).pack(anchor='w',pady=8)
    capture_source=row(capture_tab,'Video or landmarks JSON',kind='mp4')
    capture_model=row(capture_tab,'Installed MediaPipe model',kind='task')
    capture_output=row(capture_tab,'Output HKX',str(ROOT/'exports/CapturedGesture.hkx'))
    capture_contacts=row(capture_tab,'Contact correction JSON (optional)',kind='json')
    def capture_video():
        from capture import capture
        execute(capture,capture_source.get(),capture_output.get(),model=capture_model.get() or None,preview=True,corrections=capture_contacts.get() or None,emit=app.emit)
    button(actions(capture_tab),'Capture, convert and build preview',capture_video)
    ttk.Label(capture_tab,text='The model and mediapipe/opencv-python packages must already be installed. No downloads occur. Existing HKX exports are protected; choose a new filename to keep a version.',wraplength=850).pack(anchor='w',pady=6)

    terrain=tab('CK World Tools')
    ttk.Label(terrain,text='Create native heightmap worlds or mesh terrain sections with collision, shapes and landscape boundary conformance.',wraplength=850).pack(anchor='w',pady=8)
    def open_terrain():
        import subprocess,sys
        subprocess.Popen([sys.executable,str(ROOT.parent/'CKWorldTools/app.py')])
    button(actions(terrain),'Open terrain editor',open_terrain)
    button(actions(terrain),'Open terrain guide',lambda:os.startfile(ROOT.parent/'CKWorldTools/GUIDE.md'))

    publish=tab('Publish to NPC')
    ttk.Label(publish,text='Publish an Idle and script binding in a separate dependent ESP. The source plugin is preserved.',wraplength=900).pack(anchor='w',pady=5)
    animation=row(publish,'Validated human HKX',str(ROOT/'exports/HandWave.hkx'),'hkx')
    source=row(publish,'NPC source plugin',str(game_directory()/'Data/FAPAnimationLab.esp'),'esp')
    actor=tk.StringVar();line=ttk.Frame(publish);line.pack(fill='x',pady=5)
    ttk.Label(line,text='NPC base',width=26).pack(side='left');actors=ttk.Combobox(line,textvariable=actor,state='readonly');actors.pack(side='left',fill='x',expand=True)
    def refresh():
        from publishing import actor_choices
        values=[v['editor_id']+' ['+v['form_id']+']' for v in actor_choices(source.get())];actors.configure(values=values)
        if values:actor.set(values[0])
    button(line,'Load NPCs',refresh)
    identifier=row(publish,'Animation identifier','MyAnimation');gap=row(publish,'Repeat gap (seconds)','1');delay=row(publish,'Start delay (seconds)','2')
    destination=row(publish,'Optional nav destination','');ttk.Label(publish,text='Destination: REFR FormID in the source ESP. Requires reachable navmesh; actor walks there before playing.',wraplength=900).pack(anchor='w')
    repeat=tk.BooleanVar();ttk.Checkbutton(publish,text='Repeat animation',variable=repeat).pack(anchor='w')
    plan_path=row(publish,'Staged plan JSON','','json')
    def stage():
        from publishing import build
        if not actor.get():raise ValueError('Load and select an NPC first')
        execute(build,animation.get(),source.get(),actor.get().split('[')[-1].rstrip(']'),identifier.get(),repeat.get(),float(gap.get()),float(delay.get()),destination.get() or None,
            callback=lambda p:plan_path.set(str(Path(p['plugin']).parent/'plan.json')))
    line=actions(publish);button(line,'Stage NPC binding',stage)
    button(line,'Review plan',lambda:os.startfile(plan_path.get()))
    def install():
        from publishing import install
        execute(install,plan_path.get())
    button(line,'Publish staged plan',install)
    ttk.Label(publish,text='The binding affects every instance of this NPC base. Use a unique custom base for a dedicated actor.\nRegular, nonlocalized source ESPs are supported. Existing save script instances may require a fresh test session.',wraplength=900).pack(anchor='w',pady=6)
    slot=tk.StringVar();slots=ttk.Combobox(publish,textvariable=slot,state='readonly');slots.pack(fill='x')
    def refresh_slots():
        from deployment import slots as get_slots
        app.animation_slots=get_slots();slots.configure(values=[s['label'] for s in app.animation_slots])
        if app.animation_slots:slot.set(app.animation_slots[0]['label'])
    def update():
        from deployment import update
        selected=next(s for s in app.animation_slots if s['label']==slot.get());execute(update,animation.get(),selected['path'])
    line=actions(publish);button(line,'Refresh animation slots',refresh_slots);button(line,'Update HKX only',update)
    ttk.Label(publish,text='HKX-only updates retain the ESP, scripts and existing repeat interval. Re-publish the same identifier to update its timing.',wraplength=900).pack(anchor='w')
    refresh_slots()

    behavior=tab('Behavior subgraphs')
    ttk.Label(behavior,text='Choose a saved project, edit its clips, then Build & check or Build & test. FBX conversion, graph export, test actor and CK metadata run together.',wraplength=900).pack(anchor='w',pady=5)
    behavior_project=row(behavior,'Behavior project JSON',app.ui_state.get('behavior_project',str(ROOT/'examples/behavior-linked.json')),'json')
    app.ui_state_vars['behavior_project']=behavior_project
    behavior_status=tk.StringVar(value='Edit clips to choose FBX/HKX inputs, loops, returns and the default clip. Unchanged steps are reused after validation.')
    def edit_project():
        from behavior_editor import Editor
        Editor(app.root,behavior_project.get(),behavior_project.set)
    def new_project():
        path=filedialog.asksaveasfilename(defaultextension='.json',initialdir=ROOT/'examples',initialfile='MyBehavior.json',filetypes=[('Animation project','*.json')])
        if path:
            from behavior_editor import Editor
            Editor(app.root,path,behavior_project.set)
    def project_work(test=False):
        from behavior_workflow import run_project
        path=behavior_project.get()
        def work():
            result=run_project(path,test=test,stop=app.stop,emit=app.emit)
            app.emit(result['summary']+'\nReport: '+str(Path(result['report']).with_suffix('.html')))
            def finished():
                behavior_status.set(result['summary']);artifacts=result['artifacts']
                behavior_build.set(artifacts.get('Build receipt',''));test_plan.set(artifacts.get('Test plan',''));behavior_metadata.set(artifacts.get('CK metadata',''))
            app.events.put(('callback',finished))
        app.launch(work)
    def project_report():
        from behavior_workflow import latest_project
        result=latest_project(behavior_project.get(),check_current=False);os.startfile(Path(result['report']).with_suffix('.html'))
    def publish_project():
        from behavior_workflow import publish_project as publish
        execute(publish,behavior_project.get())
    line=actions(behavior);button(line,'New project',new_project);button(line,'Edit clips',edit_project)
    def edit_state_graph():
        import subprocess,sys
        subprocess.Popen([sys.executable,str(ROOT/'graph_designer.py'),behavior_project.get()])
    button(line,'Edit state graph',edit_state_graph)
    button(line,'Build & check',lambda:project_work(False));button(line,'Build & test',lambda:project_work(True))
    ttk.Button(line,text='Stop',command=app.stop.set).pack(side='left',padx=5)
    line=actions(behavior);button(line,'Open project report',project_report);button(line,'Publish checked project',publish_project)
    button(line,'Quick guide',lambda:os.startfile(ROOT/'BEHAVIORS.md'))
    def walking_example():
        from walk_path import build
        execute(build,ROOT/'examples/walk-path.json',callback=lambda result:behavior_project.set(str(ROOT/'examples/behavior-path-walk.json')))
    line=actions(behavior);button(line,'Build walking example',walking_example)
    button(line,'Walking path guide',lambda:os.startfile(ROOT/'WALK_PATH.md'))
    ttk.Label(behavior,textvariable=behavior_status,wraplength=900).pack(anchor='w',pady=8)
    details=ttk.Frame(behavior);show_details=tk.BooleanVar()
    def toggle_details():
        if show_details.get():details.pack(fill='x')
        else:details.pack_forget()
    ttk.Checkbutton(behavior,text='Advanced: individual steps and diagnostic receipts',variable=show_details,command=toggle_details).pack(anchor='w')
    behavior_build=row(details,'Validated build receipt',str(ROOT/'behavior-projects/FAPSubgraphDemo/latest-build.json'),'json')
    test_plan=row(details,'Staged test plan','','json');behavior_cell=row(details,'Existing test cell','FAPAnimationLab')
    behavior_metadata=row(details,'CK metadata report','','json')
    def build_behavior():
        from behavior_pipeline import build
        execute(build,behavior_project.get(),emit=app.emit,callback=lambda result:behavior_build.set(str(Path(result['work'])/'build.json')))
    def stage_behavior():
        from behavior_registration import stage
        execute(stage,behavior_build.get(),cell_name=behavior_cell.get(),callback=lambda result:test_plan.set(result['plan']))
    def metadata_behavior():
        from behavior_ck import generate
        execute(generate,test_plan.get(),emit=app.emit,stop=app.stop,callback=lambda result:behavior_metadata.set(str(Path(result['work'])/'metadata.json')))
    def publish_behavior():
        from behavior_registration import install
        execute(install,test_plan.get(),behavior_metadata.get())
    line=actions(details);button(line,'Edit raw JSON',lambda:os.startfile(behavior_project.get()));button(line,'Build and validate',build_behavior)
    button(line,'Review build',lambda:os.startfile(behavior_build.get()))
    line=actions(details);button(line,'Stage human test actor',stage_behavior);button(line,'Generate CK metadata',metadata_behavior)
    button(line,'Publish validated test',publish_behavior)
    def probe_behavior():
        from behavior_probe import run
        execute(run,behavior_metadata.get(),stop=app.stop,emit=app.emit)
    line=actions(details);button(line,'Run 75-second sandbox probe',probe_behavior)
    ttk.Button(line,text='Stop probe',command=app.stop.set).pack(side='left',padx=5)
    ttk.Label(details,text='Staging creates a dedicated human Race/NPC and preserves the source lab. CK and game probes use an isolated Data directory. Requests, graph state entry, clip markers and visual quality are separate checks.',wraplength=900).pack(anchor='w',pady=6)
    line=actions(details);button(line,'Tool paths',lambda:os.startfile(ROOT/'config.json'))

    diagnostics=tab('Checks and projects')
    app.auto_quality=tk.BooleanVar(value=True);app.loop_check=tk.BooleanVar();app.preview_body=tk.StringVar(value='male')
    ttk.Checkbutton(diagnostics,text='Run pose diagnostics after desktop conversion',variable=app.auto_quality).pack(anchor='w')
    ttk.Checkbutton(diagnostics,text='Animation is intended to loop',variable=app.loop_check).pack(anchor='w')
    ttk.Combobox(diagnostics,textvariable=app.preview_body,values=('male','female'),state='readonly',width=15).pack(anchor='w',pady=4)
    qa_path=row(diagnostics,'HKX to inspect','','hkx');meshes=row(diagnostics,'Custom NIF meshes (; list)','');skeleton=row(diagnostics,'Optional skeleton NIF','','nif')
    def quality():
        from quality import analyze
        execute(analyze,qa_path.get(),app.profile.get(),app.loop_check.get())
    def preview():
        from preview import build_preview
        execute(build_preview,qa_path.get(),emit=app.emit,gender=app.preview_body.get(),profile=app.profile.get(),
            meshes=[Path(v.strip()) for v in meshes.get().split(';') if v.strip()],skeleton=skeleton.get() or None,
            callback=lambda result:app.events.put(('preview',str(result))))
    line=actions(diagnostics);button(line,'Analyze animation',quality);button(line,'Build and open skinned preview',preview)
    ttk.Label(diagnostics,text='Reports flag loop seams, abrupt joint changes, possible foot sliding and wrist/chest proximity. These checks need visual review. Root trajectory is displayed in Blender; game behavior support is separate.',wraplength=900).pack(anchor='w',pady=6)
    project=row(diagnostics,'Workflow project JSON',str(ROOT/'examples/studio-project.json'),'json');publish_project=tk.BooleanVar()
    ttk.Checkbutton(diagnostics,text='Publish the project’s configured NPC binding after conversion',variable=publish_project).pack(anchor='w')
    def workflow():
        from workflow import run_project
        execute(run_project,project.get(),publish=publish_project.get(),emit=app.emit)
    def check_workflow():
        from workflow import check_project
        execute(check_project,project.get(),publish=publish_project.get())
    line=actions(diagnostics);button(line,'Check project',check_workflow);button(line,'Run project',workflow)
    production=row(diagnostics,'Production build JSON',str(ROOT/'examples/production-build.json'),'json')
    def production_work():
        from production_build import run
        execute(run,production.get(),emit=app.emit)
    button(actions(diagnostics),'Build production project',production_work)
    button(line,'Edit project',lambda:os.startfile(project.get()));button(line,'Open Blender add-on folder',lambda:os.startfile(ROOT/'dist'))
    receipt=row(diagnostics,'Install receipt to roll back','','json')
    def rollback():
        from installation import rollback
        execute(rollback,receipt.get())
    line=actions(diagnostics);button(line,'Roll back installation',rollback);button(line,'Open installation history',lambda:os.startfile(ROOT/'install-history'))

    objects=tab('Animated objects')
    def open_route_planner():
        import subprocess,sys
        subprocess.Popen([sys.executable,str(ROOT/'route_planner.py')],cwd=str(ROOT))
    line=actions(objects);button(line,'Open route planner',open_route_planner)
    def open_network_planner():
        import subprocess,sys
        subprocess.Popen([sys.executable,str(ROOT/'network_designer.py')])
    button(line,'Open network planner',open_network_planner)
    button(line,'Expansion guide',lambda:os.startfile(ROOT/'REMAINING_FEATURES.md'))
    ttk.Label(line,text='Draw a train line, place stations and crossings, then set everything up in one step.').pack(side='left')
    ttk.Label(objects,text='Assign mesh names and origins in a saved Blender file. Builds synchronized travel, wheel rotation, sliding doors and station boxes.',wraplength=900).pack(anchor='w')
    source_blend=row(objects,'Source Blender file',str(game_directory()/'Tools/FAPTrainDemo/UserTrain-original.blend'),'blend')
    out=row(objects,'Project output folder',str(ROOT/'object-projects/MyMechanism'),'dir')
    body=row(objects,'Body meshes (comma list)','trainbody');doors=row(objects,'Door meshes (comma list)','door');wheels=row(objects,'Wheel meshes (comma list)',','.join('wheel'+str(i) for i in range(1,9)))
    values={}
    grid=ttk.Frame(objects);grid.pack(fill='x',pady=4)
    fields=[('radius_m','Circle radius m','100'),('station_spacing_m','Station spacing m','50'),('speed_m_s','Peak speed m/s','8'),('dwell_s','Dwell seconds','6'),
        ('door_s','Door opening seconds','1.2'),('door_hold_s','Door hold seconds','3'),('door_slide_m','Door slide m','-1.05'),('wheel_radius_m','Wheel radius m','.34'),
        ('source_units_per_meter','Source units / meter','1'),('units_per_meter','Game units / meter','70')]
    for i,(key,label,default) in enumerate(fields):
        value=tk.StringVar(value=default);values[key]=value;r=i//2;c=(i%2)*2
        ttk.Label(grid,text=label).grid(row=r,column=c,sticky='w',padx=5,pady=2);ttk.Entry(grid,textvariable=value,width=15).grid(row=r,column=c+1,sticky='ew',padx=5)
    objconfig=row(objects,'Object project JSON','','json');path_json=row(objects,'Optional route path JSON','','json')
    axes=ttk.Frame(objects);axes.pack(fill='x',pady=4);door_axis=tk.StringVar(value='Y');wheel_axis=tk.StringVar(value='X')
    for label,var in (('Door slide axis',door_axis),('Wheel rotation axis',wheel_axis)):
        ttk.Label(axes,text=label).pack(side='left',padx=5);ttk.Combobox(axes,textvariable=var,values=('X','Y','Z'),state='readonly',width=5).pack(side='left',padx=5)
    ttk.Label(objects,text='Vehicle: shuttle runs an open path out and back. Cars follow the lead car along the route; stations and door sides are comma lists (blank = spacing above, left doors).',wraplength=900).pack(anchor='w',pady=(8,2))
    vehicle=ttk.Frame(objects);vehicle.pack(fill='x',pady=2);route_type=tk.StringVar(value='from path')
    ttk.Label(vehicle,text='Route').grid(row=0,column=0,sticky='w',padx=5);ttk.Combobox(vehicle,textvariable=route_type,values=('from path','loop','shuttle'),state='readonly',width=12).grid(row=0,column=1,sticky='w',padx=5)
    extra={}
    for i,(key,label,default) in enumerate([('car_count','Cars','1'),('coupler_gap_m','Coupler gap m','1'),('max_accel_m_s2','Max acceleration m/s2 (blank = eased)','1.0'),
            ('bank_max_deg','Max bank degrees','0'),('stations_m','Stations m (comma)',''),('station_doors','Door side per station','')],1):
        value=tk.StringVar(value=default);extra[key]=value;r=i//2;c=(i%2)*2
        ttk.Label(vehicle,text=label).grid(row=r,column=c,sticky='w',padx=5,pady=2);ttk.Entry(vehicle,textvariable=value,width=18).grid(row=r,column=c+1,sticky='ew',padx=5)
    switches=ttk.Frame(objects);switches.pack(fill='x');follow_grade=tk.BooleanVar(value=True);reduce=tk.BooleanVar(value=True);collide=tk.BooleanVar()
    for text,var in (('Pitch along slopes',follow_grade),('Reduce keyframes (smaller NIF)',reduce),('Experimental moving collision (rideable floor)',collide)):
        ttk.Checkbutton(switches,text=text,variable=var).pack(side='left',padx=5)
    def save_config():
        output=Path(out.get()).resolve();output.mkdir(parents=True,exist_ok=True)
        data={k:float(v.get()) for k,v in values.items()};data.update(source=str(Path(source_blend.get()).resolve()),output=str(output),
            body=[v.strip() for v in body.get().split(',') if v.strip()],doors=[v.strip() for v in doors.get().split(',') if v.strip()],wheels=[v.strip() for v in wheels.get().split(',') if v.strip()],door_axis=door_axis.get(),wheel_axis=wheel_axis.get())
        if path_json.get():
            route_file=json.loads(Path(path_json.get()).read_text());data['path_m']=route_file['path_m']
            if route_file.get('closed') is False:data['route_type']='shuttle'
        if route_type.get()!='from path':data['route_type']=route_type.get()
        data.update(car_count=int(extra['car_count'].get() or 1),coupler_gap_m=float(extra['coupler_gap_m'].get() or 1),follow_grade=follow_grade.get(),
            heading_window_m=1.0,reduce_keys=reduce.get(),moving_collision=collide.get(),bank_max_deg=float(extra['bank_max_deg'].get() or 0))
        if extra['max_accel_m_s2'].get().strip():data['max_accel_m_s2']=float(extra['max_accel_m_s2'].get())
        if extra['stations_m'].get().strip():data['stations_m']=[float(v) for v in extra['stations_m'].get().split(',') if v.strip()]
        if extra['station_doors'].get().strip():data['station_doors']=[v.strip() for v in extra['station_doors'].get().split(',') if v.strip()]
        from object_route import Route
        report=Route(data).report();app.emit(f"Route: {report['length_m']:.0f} m, {report['cycle_seconds']:.0f} s cycle, peak {report['max_speed_m_s']:.1f} m/s")
        for warning in report['warnings']:app.emit('Route review: '+warning)
        config=output/'object-project.json';config.write_text(json.dumps(data,indent=2));objconfig.set(str(config))
    def build():
        from object_project import build
        if not objconfig.get():save_config()
        execute(build,objconfig.get(),emit=app.emit)
    line=actions(objects);button(line,'Save form as project',save_config);button(line,'Build saved project',build);button(line,'Edit project',lambda:os.startfile(objconfig.get()))
    def read_object_project():
        from object_project import project_config
        return project_config(objconfig.get())
    def open_object_preview():
        config=read_object_project();path=Path(config['output'])/'ObjectDemo.blend'
        if not path.is_file():raise ValueError('Build the project first')
        app.events.put(('preview',str(path)))
    button(line,'Open built Blender preview',open_object_preview)
    def open_route_report():
        config=read_object_project();path=Path(config['output'])/'route-report.json'
        if not path.is_file():raise ValueError('Build the project first')
        os.startfile(path)
    button(line,'Route report',open_route_report)
    cell=row(objects,'Cell EditorID','FAPtraintest');object_id=row(objects,'Object identifier','MyMechanism');center=row(objects,'Placement center X,Y,Z','-65,5000,0')
    def stage_object():
        from object_project import stage
        execute(stage,objconfig.get(),source.get(),cell.get(),object_id.get(),[float(v) for v in center.get().split(',')])
    def install_object():
        from object_project import install
        config=read_object_project();execute(install,Path(config['output'])/'object-plan.json')
    line=actions(objects);button(line,'Stage in selected source ESP cell',stage_object);button(line,'Publish staged object',install_object)
    def review_object():
        config=read_object_project();os.startfile(Path(config['output'])/'object-plan.json')
    button(line,'Review object plan',review_object)
    ttk.Label(objects,text='Cell source uses the source ESP selected on the NPC tab. Visual mechanism only: moving passenger collision, banking and navmesh are not generated.',wraplength=900).pack(anchor='w')

    beasts=tab('Creatures')
    ttk.Label(beasts,text='Start in Creature Studio to create a new race from your own Blender skeleton and animations, assign action roles, choose AI and generate native physics. '
              'Existing donor-compatible projects remain supported. The older donor conversion controls below are optional.',wraplength=900).pack(anchor='w',pady=5)
    def open_creature_studio():
        import subprocess,sys
        subprocess.Popen([sys.executable,str(ROOT/'creature_studio.py')],cwd=str(ROOT),
                         creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    button(actions(beasts),'Open Creature Studio',open_creature_studio)
    ttk.Label(beasts,text='Creature Studio connects model receipts, animation folders, typed AI/actor data, staged records and package installation in one saved project.',wraplength=900).pack(anchor='w',pady=5)
    donor=tk.StringVar(value='dogmeat');line=ttk.Frame(beasts);line.pack(fill='x',pady=3)
    ttk.Label(line,text='Donor creature',width=26).pack(side='left');donor_box=ttk.Combobox(line,textvariable=donor,width=30);donor_box.pack(side='left')
    def list_donors():
        from creature import donors
        rows=donors();donor_box.configure(values=[r['donor'] for r in rows])
        app.emit('\n'.join(f"{r['donor']}: {r['clips']} clips, profile {r['profile'] or 'not imported'}" for r in rows))
    button(line,'List donors',list_donors)
    creature_fbx=row(beasts,'FBX folder (donor clip names)','','dir');creature_out=row(beasts,'Output folder (staging)',str(ROOT/'creature-projects'),'dir')
    clone=row(beasts,'Clone as new folder name','')
    def donor_profile():
        from creature import import_profile
        execute(lambda:{'profile':str(import_profile(donor.get())[0])})
    def donor_coverage():
        from creature import coverage
        def work():
            result=coverage(donor.get(),creature_fbx.get(),emit=app.emit)
            for clip in result['missing'][:25]:app.emit('  not covered: '+clip)
        app.launch(work)
    def donor_build():
        from creature import build
        def work():
            manifest=build(donor.get(),creature_fbx.get(),creature_out.get(),clone.get().strip() or None,emit=app.emit)
            for item in manifest['results']:
                if item.get('warning') or item['status']=='failed':app.emit(f"{item['clip']}: {item.get('warning') or item.get('error')}")
        app.launch(work)
    line=actions(beasts);button(line,'Import donor profile',donor_profile);button(line,'Check coverage',donor_coverage);button(line,'Build creature',donor_build)
    ttk.Label(beasts,text='Different bone names: make an editable bone map, then convert with it on the first tab ("Optional bone mapping JSON"). null entries keep a bone at rest.',wraplength=900).pack(anchor='w',pady=(10,2))
    map_fbx=row(beasts,'Rig FBX','','fbx');map_profile=row(beasts,'Target profile','dogmeat')
    def make_map():
        from pipeline import mapping_template
        def work():
            path,_=mapping_template(map_fbx.get(),map_profile.get(),emit=app.emit);app.events.put(('callback',lambda:app.mapping.set(str(path))))
        app.launch(work)
    button(actions(beasts),'Make bone map',make_map)

    tests=tab('Game test')
    ttk.Label(tests,text='Launches a fresh session using Fallout4.exe and only the selected plugins plus their masters. Exit the game before loading your normal saves.',wraplength=900).pack(anchor='w',pady=8)
    testcell=row(tests,'Start cell EditorID','FAPAnimationLab');testplugins=row(tests,'Test plugins (comma list)','FAPAnimationLab.esp')
    def start_test():
        from test_session import run
        execute(run,testcell.get(),[p.strip() for p in testplugins.get().split(',') if p.strip()],stop=app.stop,emit=app.emit)
    def recover():
        from test_session import restore
        execute(restore)
    line=actions(tests);button(line,'Launch isolated test',start_test)
    ttk.Button(line,text='Stop this test',command=app.stop.set).pack(side='left',padx=5)
    button(line,'Recover test profile',recover)
    def preflight():
        from test_session import preflight
        execute(preflight)
    button(actions(tests),'Check runtime installation',preflight)
    ttk.Label(tests,text='The original plugin lists and Fallout4.ini, Fallout4Custom.ini and Fallout4Prefs.ini are restored and hash checked after process exit. If the pipeline is interrupted, close Fallout 4 and use Recover. A fresh Papyrus log is scanned for idle acceptance and actor displacement; visual quality still needs an in-game check. F4SE is not used in this isolated session.',wraplength=900).pack(anchor='w',pady=12)
    button(actions(tests),'Open test reports',lambda:os.startfile(ROOT/'test-sessions'))
