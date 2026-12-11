"""Observed gameplay through the local DevBench instance and Quest Runtime."""
import json
import time
import urllib.error
import urllib.request
import quest_runtime
class LiveQuest:
    def __init__(self, path, quest):
        self.quest = quest
        self.path = path
        self.host = 'http://127.0.0.1:8930/api/'
        with urllib.request.urlopen(self.host+'health',timeout=5) as response:
            self.instance = json.load(response)['instanceId']
        self.events = []
        self.prefix = 0

    def call(self, tool, **args):
        req = urllib.request.Request(self.host+'tool/'+tool, json.dumps(args).encode(), {
            'Content-Type':'application/json','X-DevBench-Instance':self.instance})
        try:
            with urllib.request.urlopen(req,timeout=12) as res:
                value = json.load(res)
        except urllib.error.HTTPError as error:
            raise RuntimeError(f'{tool}: HTTP {error.code}: '+error.read(4096).decode(errors='replace')) from error
        if 'error' in value: raise RuntimeError(value)
        return value

    def record(self, action, result):
        self.events.append(dict(action=action, time=time.time(), result=result))
        quest_runtime._atomic_json(self.path, dict(instance=self.instance, events=self.events))
        print(action,flush=True)

    def console(self, command):
        if not self.call('console',command=command).get('queued'):
            raise RuntimeError('Console command was refused: '+command)

    def stage(self, expected, timeout=30):
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            row=quest_runtime.inspect(self.quest)
            if row.get('ok') and row['stage']==expected:
                self.prefix=row['form_id'] & 0xFF000000
                self.record('stage '+str(expected),row)
                return row
            time.sleep(.35)
        self.record('stage wait expired',row)
        detail=row.get('error') or f"observed stage {row.get('stage')}, running={row.get('running')}"
        raise RuntimeError(f'Expected stage {expected}: {detail}. Evidence: {self.path}')

    def activate(self, local):
        self.activate_form(self.prefix|local)

    def activate_form(self,form):
        ref=f'{form:08X}'
        self.console('player.moveto '+ref)
        time.sleep(1.0)
        self.console(ref+'.activate player')
        # A note can pause the VM as soon as activation is queued. Read the menu
        # next; requesting a gameplay snapshot here can time out on its modal.
        self.record('player activated '+ref, dict(activator='PlayerRef'))

    def dialog(self, body, index=0, label=None):
        end=time.monotonic()+15
        while time.monotonic()<end:
            d=self.call('menu',action='describe')
            if body.casefold() in d.get('bodyText','').casefold():
                if label is not None:
                    if d.get('buttons',[]).count(label)!=1:
                        raise ValueError('Expected exactly one button '+repr(label)+' in '+repr(d.get('buttons')))
                    index=d['buttons'].index(label)
                self.record('choose button '+str(index),d)
                r=self.call('menu',action='accept',matchBody=body,index=index)
                self.record('button dispatched',r)
                time.sleep(.5)
                return
            time.sleep(.2)
        raise RuntimeError(f'Dialog {body!r} did not appear: {d}')

