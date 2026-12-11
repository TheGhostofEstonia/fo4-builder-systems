"""Small state/transition editor for the existing packed Havok graph backend."""
from pathlib import Path
import argparse,copy,json,math,tempfile
import tkinter as tk
from tkinter import ttk,messagebox
from installation import digest,transact
from behavior_pipeline import read_project,ROOT

def save(path,config,expected):
    path=Path(path).resolve()
    if digest(path)!=expected:raise ValueError('Project changed in another editor; reopen it before saving')
    # Validate with absolute references in a scratch copy, preserving the user's
    # original relative paths in the saved document.
    check=copy.deepcopy(config)
    for state in check['states']:state['animation']=str((path.parent/state['animation']).resolve())
    if str(check.get('profile','')).endswith('.json'):check['profile']=str((path.parent/check['profile']).resolve())
    with tempfile.TemporaryDirectory() as tmp:
        trial=Path(tmp)/'project.json';trial.write_text(json.dumps(check));read_project(trial)
    result=transact({path:json.dumps(config,indent=2).encode()},history=ROOT/'install-history',label='Edit behavior transitions')
    return result

class Designer:
    def __init__(self,root,path):
        self.root=root;self.path=Path(path).resolve();self.config=json.loads(self.path.read_text(encoding='utf-8-sig'));self.hash=digest(self.path)
        read_project(self.path);root.title('Animation Studio — State Graph');root.geometry('1040x760')
        ttk.Label(root,text='Edit clips in the existing clip editor. Here, connect states with animation events.',padding=8).pack()
        self.canvas=tk.Canvas(root,bg='#17212b',height=430);self.canvas.pack(fill='both',expand=True)
        self.edges=tk.Listbox(root,height=6);self.edges.pack(fill='x',padx=8)
        controls=ttk.Frame(root,padding=8);controls.pack(fill='x')
        names=[s['name'] for s in self.config['states']]
        self.source=tk.StringVar(value=names[0]);self.target=tk.StringVar(value=names[-1]);self.event=tk.StringVar(value='FAP_CustomTransition')
        for label,var in (('From',self.source),('To',self.target)):
            ttk.Label(controls,text=label).pack(side='left');ttk.Combobox(controls,textvariable=var,values=names,state='readonly',width=18).pack(side='left',padx=5)
        ttk.Entry(controls,textvariable=self.event,width=26).pack(side='left',padx=5)
        ttk.Button(controls,text='Add transition',command=self.add).pack(side='left',padx=5)
        ttk.Button(controls,text='Remove selected',command=self.remove).pack(side='left',padx=5)
        ttk.Button(root,text='Save with rollback receipt',command=self.commit).pack(pady=8)
        self.status=tk.StringVar(value='Edits are not saved until Save.');ttk.Label(root,textvariable=self.status).pack()
        self.refresh()
    def refresh(self):
        self.canvas.delete('all');self.edges.delete(0,'end');states=self.config['states'];locations={}
        for i,state in enumerate(states):
            angle=2*math.pi*i/len(states);locations[state['name']]=(500+320*math.cos(angle),215+150*math.sin(angle))
        for edge in self.config.get('transitions',[]):
            a,b=locations[edge['from']],locations[edge['to']];self.canvas.create_line(*a,*b,arrow=tk.LAST,fill='#80d6ef',width=2)
            self.canvas.create_text((a[0]+b[0])/2,(a[1]+b[1])/2,text=edge['event'],fill='#eeeeee')
            self.edges.insert('end',edge['from']+' → '+edge['to']+' : '+edge['event'])
        for state in states:
            x,y=locations[state['name']];self.canvas.create_rectangle(x-65,y-22,x+65,y+22,fill='#334f62',outline='#9ed3e6')
            self.canvas.create_text(x,y,text=state['name'],fill='white')
    def add(self):
        self.config.setdefault('transitions',[]).append({'from':self.source.get(),'to':self.target.get(),'event':self.event.get()});self.refresh()
    def remove(self):
        selected=self.edges.curselection()
        if selected:self.config['transitions'].pop(selected[0]);self.refresh()
    def commit(self):
        try:
            result=save(self.path,self.config,self.hash);self.hash=digest(self.path);self.status.set('Saved. Rollback receipt: '+result['receipt'])
        except Exception as error:messagebox.showerror('State graph',str(error))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('project');a=p.parse_args();root=tk.Tk();Designer(root,a.project);root.mainloop()
