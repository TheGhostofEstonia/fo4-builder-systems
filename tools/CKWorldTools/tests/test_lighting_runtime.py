import json
import unittest
from unittest.mock import Mock, patch

from lighting_lab import GAME
from lighting_lab.runtime import MeasurementClient, _identity, _json, _LocalOnly


class RuntimeMeasurementTests(unittest.TestCase):
    def session(self, **changes):
        return dict(game='fo4', extender='F4SE', runtime='1.11.240.0', pid=42,
            instanceId='owned-test-instance', port=8930,
            exePath=str(GAME/'Fallout4.exe'),
            dllPath=str(GAME/'Data/F4SE/Plugins/devbench.dll'), **changes)

    def test_session_is_this_installation_and_exact_process(self):
        value = self.session()
        self.assertEqual(_identity(value), (42, 'owned-test-instance', 8930))
        for key, wrong in (('port', True), ('pid', True), ('extender', 'none'),
                           ('exePath', str(GAME/'CreationKit.exe'))):
            with self.subTest(key=key), self.assertRaises(ValueError):
                _identity(dict(value, **{key: wrong}))
        client = object.__new__(MeasurementClient)
        client.identity = _identity(value)
        client._request = Mock(return_value=dict(value, ok=True, instanceId='restarted'))
        with self.assertRaises(ValueError):
            client._verify()

    def test_responses_are_bounded_objects(self):
        self.assertEqual(_json(b'{"status":"ready"}'), {'status': 'ready'})
        for raw in (b'[]', b'null', b' '*(4*1024*1024+1)):
            with self.assertRaises(ValueError):
                _json(raw)

    def test_http_redirect_is_refused(self):
        with self.assertRaises(ValueError):
            _LocalOnly().redirect_request(None, None, 302, '', {}, 'https://example.invalid/')

    def test_pixel_request_is_not_repeated(self):
        client = object.__new__(MeasurementClient)
        client.inspect = Mock(side_effect=[{'status': 'queued', 'requestId': 8},
                                           {'status': 'pending', 'requestId': 8},
                                           {'status': 'ready', 'requestId': 8}])
        client._verify = Mock()
        with patch('lighting_lab.runtime.time.sleep'):
            self.assertEqual(client.pixel(1, 2)['status'], 'ready')
        self.assertEqual([c.args[0]['action'] for c in client.inspect.call_args_list], ['request', 'poll', 'poll'])
        client._verify.assert_called_once()

    def test_dropped_poll_and_wrong_result_never_retry_mutation(self):
        for outcome in (TimeoutError('dropped'), {'status': 'ready', 'requestId': 9}):
            client = object.__new__(MeasurementClient)
            client.inspect = Mock(side_effect=[{'status': 'queued', 'requestId': 8}, outcome])
            with patch('lighting_lab.runtime.time.sleep'), self.assertRaises((TimeoutError, ValueError)):
                client.pixel(1, 2)
            self.assertEqual(client.inspect.call_count, 2)

    def test_coordinates_and_budget_are_validated_before_dispatch(self):
        client = object.__new__(MeasurementClient)
        client.inspect = Mock()
        for coordinate in (-1, True, 16384, 1.2):
            with self.assertRaises(ValueError):
                client.pixel(coordinate, 0)
        for value in (float('nan'), float('inf'), -1, 0, 10001):
            with self.assertRaises(ValueError):
                client.budget('pass', value)
        client.inspect.assert_not_called()


if __name__ == '__main__':
    unittest.main()
