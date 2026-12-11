"""Photograph key views in one owned F4SE session and measure clock rate."""
from pathlib import Path
from datetime import datetime
import json
import sys
import time
from capture import Capture

out=Path(sys.argv[1])
t=Capture(out);c=t.client
assert (out/'walk.json').is_file()
scene=c.call('inspect',kind='scene')
assert scene['cell']['name']=='Garden of the Moon'
c.console('tcl')
time.sleep(.4)
def overhead(name):
    t.face(0,-95,242,0,73)
    t.frame(name)
    return t.hands()

begin=time.monotonic()
samples=[overhead('Fountain-clock')]
t.face(0,-175,8,0,5);t.frame('Sanctuary')
t.face(-3,-107,47,0,7);t.frame('Offering')
t.face(-700,-1470,8,0,8);t.frame('Moon-on-the-river')
t.face(770,-910,16,0,13);t.frame('East-river')
t.face(-150,-2140,74,312,-26);t.frame('Blossom-canopy')
c.console('cgf "Game.ForceThirdPerson"');time.sleep(.5)
t.face(-120,-950,8,195,0);t.frame('Petals-third-person')
c.console('cgf "Game.ForceFirstPerson"');time.sleep(.5)
c.console('tll')
t.face(1850,1480,125,225,-5);t.frame('Petals-far-bank')
c.console('tll')
t.face(0,-2800,0,0,0);time.sleep(.5)
t.frame('Moonlit-walk')
# Matched-camera frames also show the holograms drifting across still scenery.
for i in range(10):
    t.frame(f'petal-motion-{i:02}');time.sleep(.24)
remaining=64-(time.monotonic()-begin)
if remaining>0:time.sleep(remaining)
samples.append(overhead('Fountain-clock-later'))
def diff(a,b):
    return (a-b+180)%360-180
elapsed=(datetime.fromisoformat(samples[1]['local'])-datetime.fromisoformat(samples[0]['local'])).total_seconds()
rates={k:round(diff(samples[1]['observed'][k],samples[0]['observed'][k]),3) for k in ('minute','hour')}
assert abs(rates['minute']-elapsed/10)<.22 and abs(rates['hour']-elapsed/120)<.05,(rates,elapsed)
for sample in samples:
    assert all(abs(diff(sample['observed'][key],sample['expected'][key]))<.23 for key in rates),sample
record={'session':c.instance,'cell':scene['cell']['name'],'wallSeconds':elapsed,'movementDegrees':rates,'clock':samples}
(out/'clock-test.json').write_text(json.dumps(record,indent=2))
# Reset the owned camera and prove that the screen effect leaves with the visitor.
t.face(0,-2800,0,0,0);c.console('tcl')
c.console('coc QASmoke')
time.sleep(3)
outside=c.call('inspect',kind='scene')['cell']
c.console('coc MoonGarden')
time.sleep(4)
inside=c.call('inspect',kind='scene')['cell']
log=Path('Data/F4SE/Plugins/MoonGardenRuntime.log').read_text()
assert 'garden 0' in log and log.rfind('garden 1')>log.rfind('garden 0')
assert outside['name']!=inside['name'] and inside['name']=='Garden of the Moon'
(out/'runtime-log.txt').write_text(log)
(out/'return.json').write_text(json.dumps({'outside':outside,'returned':inside},indent=2))
print(json.dumps(record))

