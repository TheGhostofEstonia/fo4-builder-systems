"""Walk straight from the natural COC spawn to the fountain using gameplay input."""
import sys
import time
import json
from capture import Capture

t=Capture(sys.argv[1])
c=t.client
def position():
    return c.call('inspect',kind='scene')['position']
start=position()
assert abs(start['x'])<5 and abs(start['y']+2800)<15,start
c.console('cgf "Game.SetInChargen" 0 0 0')
samples=[start]
t.user.keybd_event(0,0x11,8,0)
try:
    deadline=time.monotonic()+26
    while time.monotonic()<deadline:
        time.sleep(.20)
        p=position()
        samples.append(p)
        if p['y']>=-250:break
finally:
    t.user.keybd_event(0,0x11,10,0)
end=position()
report=dict(start=start,end=end,walkedMetres=round((end['y']-start['y'])/70,2),
            maximumSidewaysError=max(abs(p['x']) for p in samples),heightRange=[min(p['z'] for p in samples),max(p['z'] for p in samples)])
(t.out/'walk.json').write_text(json.dumps(report,indent=2))
print(report)
assert end['y']>-300 and report['maximumSidewaysError']<50 and report['heightRange'][0]>-30,report

