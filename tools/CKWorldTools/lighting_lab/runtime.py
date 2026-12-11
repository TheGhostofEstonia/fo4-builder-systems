"""Bounded measurement requests to this installation's local DevBench process."""
import json
import math
import os
from pathlib import Path
import time
import urllib.request
import uuid

from . import GAME, ROOT


class _LocalOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError('The local game endpoint attempted to redirect the request.')


class MeasurementResult(dict):
    def __str__(self):
        return 'Measurement saved: ' + self['path']


def _json(raw):
    if len(raw) > 4 * 1024 * 1024:
        raise ValueError('The local measurement response is too large.')
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError('The local measurement response is incomplete.')
    return value


def _identity(value):
    if (value.get('game') != 'fo4' or value.get('extender') != 'F4SE'
            or value.get('runtime') != '1.11.240.0'
            or type(value.get('pid')) is not int or value['pid'] <= 0
            or not isinstance(value.get('instanceId'), str) or not value['instanceId']
            or type(value.get('port')) is not int or not 1 <= value['port'] <= 65535
            or Path(value.get('exePath', '')).resolve() != (GAME / 'Fallout4.exe').resolve()
            or Path(value.get('dllPath', '')).resolve() != (GAME / 'Data/F4SE/Plugins/devbench.dll').resolve()):
        raise ValueError('DevBench does not identify this Fallout 4/F4SE installation.')
    return value['pid'], value['instanceId'], value['port']


class MeasurementClient:
    def __init__(self):
        runtime = Path(os.environ.get('LOCALAPPDATA', Path.home() / 'AppData/Local')) / 'devbench/fo4/runtime.json'
        if not runtime.is_file() or runtime.stat().st_size > 65536:
            raise ValueError('Launch Fallout 4 through F4SE with DevBench and Remote Control loaded first.')
        with runtime.open('rb') as source:
            raw = source.read(65537)
        if len(raw) > 65536:
            raise ValueError('The local game session file is too large.')
        self.session = _json(raw)
        self.identity = _identity(self.session)
        self.url = f'http://127.0.0.1:{self.identity[2]}'
        self._verify()

    def _request(self, path, arguments=None):
        data = None if arguments is None else json.dumps(arguments, allow_nan=False).encode()
        request = urllib.request.Request(self.url + path, data, {'Content-Type': 'application/json'})
        # No system proxy may redirect this local-only API request.
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _LocalOnly())
        with opener.open(request, timeout=3) as response:
            return _json(response.read(4 * 1024 * 1024 + 1))

    def _verify(self):
        health = self._request('/api/health')
        if health.get('ok') is not True or _identity(health) != self.identity:
            raise ValueError('The game process changed. Start a fresh measurement.')

    def inspect(self, arguments):
        return self._request('/api/tool/communityshaders.inspect', arguments)

    def pixel(self, x, y):
        if any(type(v) is not int or not 0 <= v <= 16383 for v in (x, y)):
            raise ValueError('Enter integer render-target coordinates in 0..16383.')
        result = self.inspect({'kind': 'pixel', 'action': 'request', 'x': x, 'y': y, 'units': 'rawSceneRgb'})
        if result.get('status') not in ('queued', 'pending'):
            return result
        request_id = result.get('requestId')
        if type(request_id) is not int or request_id <= 0:
            raise ValueError('The game did not identify its HDR request; refresh before retrying.')
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            time.sleep(.08)
            result = self.inspect({'kind': 'pixel', 'action': 'poll', 'requestId': request_id})
            if result.get('status') in ('queued', 'pending', 'ready') and result.get('requestId') != request_id:
                raise ValueError('The HDR result belongs to a different request. Start a fresh measurement.')
            if result.get('status') not in ('queued', 'pending'):
                self._verify()
                return result
        raise TimeoutError('HDR sampling did not finish. The request was not repeated.')

    def budget(self, name, milliseconds):
        if not isinstance(name, str) or not 1 <= len(name) <= 160:
            raise ValueError('Read the profiler and choose an exact pass name first.')
        if not math.isfinite(milliseconds) or not 0 < milliseconds <= 10000:
            raise ValueError('The GPU budget must be greater than zero and at most 10000 ms.')
        return self.inspect({'kind': 'budget', 'metric': 'p95', 'minimumSamples': 30, 'maxAgeFrames': 12,
                             'budgets': [{'name': name, 'gpuMs': milliseconds}]})


def measure(kind, **arguments):
    client = MeasurementClient()
    if kind == 'pixel':
        result = client.pixel(arguments['x'], arguments['y'])
    elif kind == 'profiler':
        result = client.inspect({'kind': 'profiler'})
    elif kind == 'budget':
        result = client.budget(arguments['name'], arguments['milliseconds'])
    else:
        raise ValueError('Choose pixel, profiler or budget measurement.')
    client._verify()
    folder = ROOT / 'runs' / ('measurement-' + time.strftime('%Y%m%d-%H%M%S') + '-' + uuid.uuid4().hex[:6])
    folder.mkdir(parents=True)
    path = folder / 'measurement.json'
    path.write_text(json.dumps({'schema': 1, 'kind': kind, 'arguments': arguments,
        'session': client.session, 'result': result}, indent=2), encoding='utf-8')
    return MeasurementResult(path=str(path), result=result)
