"""Film a natural release and the same gust's touchdown from close to the blossom and water."""
import csv
import subprocess


BOUGH = (479, -679, 38, 322, 0)
WATER = (566, -409, -63, 206, 39)


def current_phase(path):
    with path.open('rb') as f:
        header = f.readline().decode('utf-8-sig')
        data_start=f.tell()
        length=f.seek(0,2)
        f.seek(max(data_start,length-1024))
        latest = f.read().splitlines()
    for line in reversed(latest):
        try:
            row = next(csv.DictReader([header, line.decode()]))
            return int(row['gustEvent']), float(row['burstSeconds']), row['mode'], int(row['uptimeMs'])
        except (ValueError, KeyError, TypeError, UnicodeDecodeError):
            continue
    return None


class Showcase:
    def __init__(self, tool, trace, stem, water=WATER):
        self.tool = tool
        self.trace = trace
        self.stem = stem
        self.water = water
        self.event = None
        self.onWater = False
        self.photos = {}
        self.releaseUptime = None
        self.waterUptime = None

    def tick(self):
        state = current_phase(self.trace)
        if not state:
            return
        event, age, mode, uptime = state
        if mode != 'natural':
            raise RuntimeError('A natural gust is required for the paired camera.')
        if self.event is None and 0 <= age < 1:
            self.event = event
            self.releaseUptime = round(uptime-1000*age)
        if event != self.event or age < 0:
            return
        if not self.onWater and age >= 3.08:
            self.tool.face(*self.water)
            self.onWater = True
            return
        if self.onWater and self.waterUptime is None:
            self.waterUptime = uptime
        moments = [('bough', .45), ('drift', 1.05), ('fall', 1.65), ('flutter', 2.45)]
        if self.onWater:
            moments = [('contact', 4.65), ('surface', 5.28), ('wake', 5.85), ('current', 6.65),
                       ('water', 7.4), ('float', 8.3), ('river', 9.35), ('downstream', 11.6)]
        for label, desired in moments:
            if label not in self.photos and desired <= age <= desired+.45:
                self.tool.frame(self.stem+'-'+label)
                self.photos[label] = {'gustEvent': event, 'burstSeconds': age, 'uptimeMs': uptime}

    def result(self):
        return dict(event=self.event, releaseUptime=self.releaseUptime, waterUptime=self.waterUptime,
                    waterCamera=self.water, photos=self.photos)


def cut_showcase(executable, observation, stem, timing):
    info = timing['showcase']
    if not info['releaseUptime'] or not info['waterUptime']:
        raise RuntimeError('The gust was not observed on both cameras.')
    origin = (info['releaseUptime']-timing['videoStartMs'])/1000
    water_ready = max(4.5, (info['waterUptime']-info['releaseUptime'])/1000)
    segments = [('bough', max(0, origin-.3), 3.25),
                ('water', origin+water_ready, 13.2-water_ready)]
    base = [executable,'-hide_banner','-loglevel','error','-y']
    paths = []
    for name,start,length in segments:
        path=observation.parent/(stem+'-'+name+'.mp4')
        subprocess.run(base+['-ss',str(start),'-i',str(observation),'-t',str(length),
            '-an','-c:v','libx264','-preset','veryfast','-crf','16','-pix_fmt','yuv420p',
            '-movflags','+faststart',str(path)],check=True)
        paths.append(path)
    manifest=observation.parent/(stem+'-cuts.txt')
    manifest.write_text(''.join(f"file '{p.name}'\n" for p in paths),encoding='utf-8')
    subprocess.run(base+['-f','concat','-safe','1','-i',str(manifest),'-c','copy',
                         '-movflags','+faststart',str(observation.parent/(stem+'-paired.mp4'))],check=True)
    manifest.unlink()
