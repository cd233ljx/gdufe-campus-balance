"""Balance changes are not bills; exercise the forecasting boundaries explicitly."""
import copy
from datetime import datetime, timedelta
import tempfile
import unittest

from cardsclaim.desktop.controller import default_config
from cardsclaim.desktop.electricity import Reading, analyze, load_analysis, meter_id, select_readings
from cardsclaim.desktop.history import record, recent
from cardsclaim.desktop.model import TZ, REQUIRED
from cardsclaim.desktop.store import DesktopStore


def config():
    cfg = default_config()
    cfg['items'] = ['electricity']
    cfg['params']['electricity'] = {key: 'test-' + key for key in REQUIRED['electricity']}
    cfg['room_labels'] = {'electricity': '测试宿舍'}
    return cfg


class ElectricityTests(unittest.TestCase):
    now = datetime(2026, 11, 13, 12, tzinfo=TZ)

    def points(self, hours=72):
        return [Reading(self.now - timedelta(hours=hours - i), 150 - i)
                for i in range(hours + 1)]

    def test_rate_forecast_and_threshold_use_elapsed_time(self):
        result = analyze(self.points(), now=self.now, threshold=20)
        self.assertAlmostEqual(result['rate'], 24)
        self.assertEqual(result['tomorrow'], 54)
        self.assertEqual(result['crossing'], self.now + timedelta(hours=58))
        self.assertAlmostEqual(result['coverage'], 1)
        self.assertEqual(result['reason'], '')

    def test_rise_is_excluded_without_losing_following_segment(self):
        points = self.points()
        points = [Reading(p.time, p.amount + (100 if i >= 30 else 0)) for i, p in enumerate(points)]
        result = analyze(points, now=self.now)
        self.assertAlmostEqual(result['rate'], 24)
        self.assertEqual(result['rises'], 1)
        self.assertAlmostEqual(result['coverage'], 71 / 72)
        self.assertEqual(result['tomorrow'], 154)

    def test_zeros_are_kept_and_unknown_plateau_is_not_declared_a_fault(self):
        points = self.points()
        points = [Reading(p.time, 102 if i >= 48 else p.amount) for i, p in enumerate(points)]
        result = analyze(points, now=self.now)
        self.assertAlmostEqual(result['rate'], 16)
        self.assertEqual(result['suspects'], 0)
        self.assertIn('原因未知', result['reason'])
        self.assertEqual(result['forecast'], [])

    def test_stale_insufficient_and_large_gaps_do_not_forecast(self):
        stale = analyze(self.points(), now=self.now + timedelta(hours=7))
        self.assertIsNone(stale['tomorrow'])
        self.assertIn('未更新', stale['reason'])
        few = analyze(self.points(10), now=self.now)
        self.assertIsNone(few['rate'])
        points = [self.points()[i] for i in (0, 35, 70, 71, 72)]
        sparse = analyze(points, now=self.now)
        self.assertLess(sparse['coverage'], .8)
        self.assertEqual(sparse['forecast'], [])

    def test_abrupt_drop_and_recovery_are_quarantined(self):
        points = self.points()
        points[-1] = Reading(self.now, 5)
        result = analyze(points, now=self.now)
        self.assertIn('突降', result['reason'])
        self.assertEqual(result['forecast'], [])
        points.extend([Reading(self.now + timedelta(minutes=30), 5),
                       Reading(self.now + timedelta(hours=1), 77)])
        result = analyze(points, now=points[-1].time)
        self.assertEqual(result['suspects'], 3)
        self.assertEqual(result['forecast'], [])

    def test_disabled_threshold_zero_rate_and_forecast_horizon(self):
        result = analyze(self.points(), now=self.now, threshold=None)
        self.assertIsNone(result['crossing'])
        self.assertEqual(result['tomorrow'], 54)
        result = analyze([Reading(p.time, 100) for p in self.points()], now=self.now)
        self.assertEqual(result['rate'], 0)
        self.assertEqual(result['forecast'], [])
        result = analyze([Reading(p.time, p.amount + 1000) for p in self.points()], now=self.now)
        self.assertIsNone(result['crossing'])
        self.assertTrue(result['forecast'])
        result = analyze(self.points(), now=self.now, threshold=80)
        self.assertEqual(result['crossing'], self.now)

    def test_room_identity_legacy_failure_invalid_and_future(self):
        cfg = config()
        other = copy.deepcopy(cfg)
        other['params']['electricity']['room'] = 'different'
        row = {'item': 'electricity', 'status': 'ok', 'unit': '度', 'amount': '50', 'room': '测试宿舍'}
        rows = [row, dict(row, meter_id=meter_id(other), amount='999'),
                dict(row, status='network', amount='0'), dict(row, amount='NaN')]
        entries = [{'time': self.now.isoformat(), 'rows': rows},
                   {'time': (self.now + timedelta(hours=1)).isoformat(), 'rows': [row]}]
        points = select_readings(entries, cfg, self.now)
        self.assertEqual(points, [Reading(self.now, 50)])
        renamed = dict(row, meter_id=meter_id(cfg), room='旧名称')
        points = select_readings([{'time': self.now.isoformat(), 'rows': [renamed]}], cfg, self.now)
        self.assertEqual(points, [Reading(self.now, 50)])

    def test_encrypted_storage_new_identity_and_legacy_loading(self):
        cfg = config()
        with tempfile.TemporaryDirectory() as directory:
            store = DesktopStore(directory)
            record(store, cfg, {'electricity': {'amount': '70', 'unit': '度'}})
            self.assertEqual(recent(store)[0]['rows'][0]['meter_id'], meter_id(cfg))
            for point in self.points():
                name = 'history-' + point.time.date().isoformat()
                entries = store.read(name, [])
                entries.append({'time': point.time.isoformat(), 'rows': [
                    {'item': 'electricity', 'status': 'ok', 'unit': '度',
                     'amount': str(point.amount), 'room': '测试宿舍'}]})
                store.write(name, entries)
            result = load_analysis(store, cfg, now=self.now)
            self.assertAlmostEqual(result['rate'], 24)


if __name__ == '__main__':
    unittest.main()
