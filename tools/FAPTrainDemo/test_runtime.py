"""Launch the isolated test profile in FAPtraintest, then check the train from the Papyrus log.

The shared harness restores plugin lists and INIs after Fallout 4 exits. Let the train
pass at least two stations (about 30 seconds after loading) before quitting the game.
The controller script logs each station arrival with the car's position and heading;
this script compares them with the route and writes runtime-verification.json.
"""
from pathlib import Path
import argparse,json,math,sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[0]/'FalloutAnimationPipeline'))
import route

CENTER=(-65.0,5000.0)


def parse_arrivals(text):
    """FAP_TRAIN|arrive|n|x|y|z|angleZ|time lines -> list of dicts."""
    arrivals=[];events=[]
    for line in text.splitlines():
        if 'FAP_TRAIN|' not in line:continue
        parts=line[line.index('FAP_TRAIN|'):].strip().split('|')
        events.append('|'.join(parts[1:3]))
        if parts[1]=='arrive' and len(parts)>=8:
            n,x,y,z,angle,t=int(parts[2]),*map(float,parts[3:8])
            arrivals.append({'n':n,'x':x,'y':y,'z':z,'angle_z_degrees':angle,'time':t})
    return arrivals,events


def check(arrivals):
    """Distance of each arrival from its station, heading error and the measured leg times."""
    u=route.UNITS_PER_METER;results=[]
    for a in arrivals:
        station=a['n']%len(route.STATIONS);theta=route.STATIONS[station]/route.RADIUS
        expected=(CENTER[0]+route.RADIUS*u*math.cos(theta),CENTER[1]+route.RADIUS*u*math.sin(theta))
        heading=(-math.degrees(theta))%360
        results.append({'station':station+1,'position_error_units':math.dist((a['x'],a['y']),expected),
                        'heading_error_degrees':abs((a['angle_z_degrees']-heading+180)%360-180)})
    legs=[b['time']-a['time'] for a,b in zip(arrivals,arrivals[1:])]
    return results,legs


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--recover',action='store_true');parser.add_argument('--log',type=Path,help='Check an existing Papyrus log only')
    args=parser.parse_args()
    from test_session import run,restore
    if args.recover:print(restore());return
    if args.log:log=args.log
    else:
        session=run('FAPtraintest',['FAPTrainDemo.esp'])
        log=Path(session['settings'])/'Logs/Script/Papyrus.0.log'
    arrivals,events=parse_arrivals(log.read_text(errors='replace') if log.exists() else '')
    results,legs=check(arrivals)
    report={'log':str(log),'events':events,'arrivals':results,'leg_seconds':legs,
            'moved':len(arrivals)>=2,'max_position_error_units':max((r['position_error_units'] for r in results),default=None),
            'visual_playback_verified':False,
            'note':'Positions come from the script; door, wheel and collision behaviour still need a look in game.'}
    (HERE/'runtime-verification.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2))

if __name__=='__main__':main()
