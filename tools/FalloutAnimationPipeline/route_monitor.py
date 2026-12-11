"""Fresh-log follower and approximate prediction. Relative real-time delay includes pauses; not timetable lateness."""
import math,time
from pathlib import Path

class LogFollower:
    def __init__(self,path,started=0):
        self.path=Path(path);self.started=started;self.offset=0;self.pending=b'';self.identity=None;self.prefix=b''
    def poll(self):
        try:
            with self.path.open('rb') as f:
                import os
                s=os.fstat(f.fileno())
                if s.st_mtime<self.started:return []
                identity=(s.st_dev,s.st_ino);prefix=f.read(min(128,self.offset))
                if identity!=self.identity or s.st_size<self.offset or prefix!=self.prefix[:len(prefix)]:
                    self.offset=0;self.pending=b''
                self.identity=identity;f.seek(self.offset);raw=f.read();self.offset=f.tell()
                f.seek(0);self.prefix=f.read(min(128,self.offset))
        except FileNotFoundError:return []
        lines=(self.pending+raw).split(b'\n');self.pending=lines.pop()
        return [line.decode('utf-8','replace').rstrip('\r') for line in lines]

def parse(line,identifier):
    token='FAP_MONITOR|'
    if token not in line:return None
    p=line[line.index(token):].strip().split('|')
    if len(p) not in (8,9) or p[1]!=identifier or p[2] not in ('arrive','depart','loop','park','sleep','depot'):return None
    try:
        event=dict(kind=p[2],stop=int(p[3]),station=int(p[4]),real_s=float(p[5]),phase_s=float(p[6]),cycle_s=float(p[7]))
    except ValueError:return None
    if not all(math.isfinite(event[k]) for k in ('real_s','phase_s','cycle_s')) or event['cycle_s']<=0 or not 0<=event['phase_s']<=event['cycle_s']:return None
    if len(p)==9:
        try:lag=float(p[8])
        except ValueError:return None
        if not math.isfinite(lag) or lag<0:return None
        event['dispatch_lag_s']=lag
    return event

class Monitor:
    def __init__(self,identifier):self.identifier=identifier;self.anchor=None;self.rows=[];self.previous=None;self.delay=0.0
    def feed(self,line,now=None):
        e=parse(line,self.identifier)
        if e is None:return None
        now=time.monotonic() if now is None else now
        if self.previous and e['real_s']<self.previous['real_s']:
            self.previous=None;self.delay=0.0  # a new game process/timebase
        if e['kind'] in ('loop','park','sleep','depot'):self.delay=0.0;self.previous=None
        if self.previous and e['kind'] in ('arrive','depart'):
            elapsed=e['real_s']-self.previous['real_s'];scheduled=e['phase_s']-self.previous['phase_s'];cycle=e['cycle_s']
            # Preserve whole cycles if a buffered burst spans several loops.
            scheduled+=round((elapsed-scheduled)/cycle)*cycle
            self.delay+=elapsed-scheduled
        e.update(seen_at=now,delay_s=round(self.delay,3),predicted=True)
        self.anchor=e
        if e['kind'] in ('arrive','depart'):self.previous=e
        if e['kind']=='loop':self.previous=e
        self.rows.append(e);del self.rows[:-200]
        return e
    def phase(self,now=None):
        if not self.anchor or self.anchor['kind'] in ('park','sleep','depot'):return None
        now=time.monotonic() if now is None else now
        return (self.anchor['phase_s']+self.anchor.get('dispatch_lag_s',0)+max(0,now-self.anchor['seen_at']))%self.anchor['cycle_s']
