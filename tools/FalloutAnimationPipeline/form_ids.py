"""Opt-in, append-only local FormID ledger. A retired ID never belongs to another name."""
import json
from pathlib import Path
from installation import write
from game_test.plugin_records import records

class FormIDs:
    def __init__(self,path,identifier,source,cell,light=False,seed=None):
        self.path=Path(path);self.light=light;self.used=set()
        identity={'identifier':identifier,'source':source.lower(),'cell':cell.lower()}
        self.data={'version':1,'identity':identity,'light':light,'ids':{},'active':[],'protected':[]}
        if self.path.exists():
            self.data=json.loads(self.path.read_text(encoding='utf-8'))
            if self.data.get('version')!=1 or self.data.get('identity')!=identity:raise ValueError('FormID ledger belongs to another placement')
            if self.data.get('light')!=light:raise ValueError('Changing light/regular mode needs a new identifier and a new game; existing saves retain plugin identity')
        elif seed and Path(seed).exists():
            rows=list(records(seed));h=rows[0];own=sum(k==b'MAST' for k,v in h.subs())
            if bool(h.flags&0x200)!=light:raise ValueError('Cannot change an existing staged plugin between regular and light; use a new identifier')
            for r in rows[1:]:
                if r.form_id>>24==own:
                    if not r.editor_id:raise ValueError('Cannot adopt a staged record without an EditorID')
                    if r.editor_id in self.data['ids']:raise ValueError('Duplicate staged EditorID')
                    self.data['ids'][r.editor_id]=r.form_id&0xffffff
                    if r.signature in (b'REFR',b'ACHR') and r.flags&0x400:self.data['protected'].append(r.editor_id)
            self.data['active']=list(self.data['ids'])
        ids=self.data.get('ids')
        if not isinstance(ids,dict) or any(not isinstance(k,str) or not k or type(v)!=int or not 0x800<=v<=(0xfff if light else 0xffffff) for k,v in ids.items()) or len(set(ids.values()))!=len(ids):
            raise ValueError('Invalid, duplicate or out-of-range FormID ledger')
        if any(k not in ids for field in ('active','protected') for k in self.data.get(field,[])):raise ValueError('Ledger references an unknown record')

    def allocate(self,name):
        if name in self.used:raise ValueError('Duplicate generated EditorID: '+name)
        self.used.add(name);ids=self.data['ids']
        if name not in ids:
            value=max(ids.values(),default=0x7ff)+1
            if value>(0xfff if self.light else 0xffffff):raise ValueError('FormID range exhausted; retired IDs are reserved. Use a new identifier')
            ids[name]=value
        return ids[name]

    def finish(self,protected,allow_retire=False):
        retired=set(self.data.get('active',[]))-self.used
        guarded=retired&set(self.data.get('protected',[]))
        if guarded and not allow_retire:raise ValueError('Removing persistent/script-referenced records needs explicit allow_retire: '+', '.join(sorted(guarded)))
        self.data['active']=sorted(self.used);self.data['protected']=sorted(protected)
        return ['Retired record IDs remain reserved: '+', '.join(sorted(retired))] if retired else []

    @property
    def next_id(self):return max(self.data['ids'].values(),default=0x7ff)+1

    def save(self):write(self.path,(json.dumps(self.data,indent=2)+'\n').encode())
