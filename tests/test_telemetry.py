import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cardsclaim.desktop.store import DesktopStore
from cardsclaim.desktop.telemetry import Telemetry
from cardsclaim.desktop.install_counts import InstallationCounter


class TelemetryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.store = DesktopStore(self.root, codec=lambda data, decrypt=False: data)
        self.sent = []

    def sender(self, path, data):
        self.sent.append((path, data))

    def test_installer_opt_in_applies_once_and_existing_choice_wins(self):
        with patch('cardsclaim.desktop.telemetry.installation', return_value={'telemetryoptin': 'yes'}):
            metrics = Telemetry(self.store, sender=self.sender, auto_flush=False)
            self.assertTrue(metrics.status()['enabled'])
            first_id = self.store.read('telemetry')['device_id']
            Telemetry(self.store, sender=self.sender, auto_flush=False)
            self.assertEqual(self.store.read('telemetry')['device_id'], first_id)
            metrics.choose(False)
            Telemetry(self.store, sender=self.sender, auto_flush=False)
            self.assertFalse(self.store.read('telemetry')['enabled'])

    def test_consent_queue_retry_and_delete(self):
        metrics = Telemetry(self.store, sender=self.sender, auto_flush=False)
        self.assertFalse(metrics.record('active_open'))
        self.assertFalse(self.store.read('telemetry', {}).get('device_id'))
        metrics.choose(True)
        metrics.record('active_open')
        metrics.record('query_success_automatic')
        self.assertEqual(len(self.store.read('telemetry')['queue']), 3)
        self.assertTrue(metrics.flush())
        self.assertEqual(self.sent[0][0], '/v1/events')
        self.assertEqual(len(self.sent[0][1]['events']), 3)
        self.assertEqual(self.store.read('telemetry')['queue'], [])
        device = self.sent[0][1]['events'][0]['device_id']
        metrics.choose(False)
        self.assertFalse(metrics.record('active_open'))
        self.assertTrue(metrics.flush())
        self.assertIn(('/v1/delete', {'device_id': device}), self.sent)
        self.assertFalse(self.store.read('telemetry')['pending_delete'])

    def test_install_completion_offline_retry(self):
        def offline(path, data):
            raise OSError('offline')
        counter = InstallationCounter(self.store, sender=offline)
        self.assertTrue(counter.record_completion())
        event = self.store.read('install-counts')['queue'][0]
        self.assertEqual(set(event), {'event_id', 'day', 'version'})
        self.assertIsNone(self.store.read('telemetry'))
        self.assertFalse(counter.flush())
        self.assertEqual(self.store.read('install-counts')['queue'], [event])
        def receive(path, data):
            self.assertEqual(path, '/v1/install')
            self.sent.append((path, data))
        counter.sender = receive
        self.assertTrue(counter.flush())
        self.assertEqual(self.store.read('install-counts')['queue'], [])

    def test_installer_command_records_and_flushes(self):
        from cardsclaim.desktop import app
        with (patch('sys.argv', ['gdufe-campus-balance.exe', '--install-count']),
              patch.object(app, 'DesktopStore', return_value=self.store),
              patch.object(app, 'InstallationCounter') as counter):
            counter.return_value.record_completion.return_value = True
            app.main()
            counter.return_value.record_completion.assert_called_once_with()
            counter.return_value.flush.assert_called_once_with()

    def test_network_failure_preserves_queue_and_field_whitelist(self):
        def fail(path, data):
            raise OSError('offline')
        self.store.write('account', {'config': {'items': ['electricity'],
                          'params': {'electricity': {'room': 'private-room'}}},
                          'token': 'private-token'})
        metrics = Telemetry(self.store, sender=fail, auto_flush=False)
        metrics.choose(True)
        self.assertFalse(metrics.flush())
        queue = self.store.read('telemetry')['queue']
        self.assertEqual(len(queue), 2)
        self.assertEqual(set(queue[0]), {'event_id', 'device_id', 'day', 'version', 'kind', 'feature'})
        self.assertFalse(metrics.record('unknown', 'room-123'))
        self.assertEqual(len(self.store.read('telemetry')['queue']), 2)
        self.assertNotIn('private-room', json.dumps(queue))
        self.assertNotIn('private-token', json.dumps(queue))


if __name__ == '__main__':
    unittest.main()
