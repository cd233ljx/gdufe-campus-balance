from datetime import datetime, timedelta
import math
import unittest

from compare import (MODELS, Reading, TZ, daily_rates, exponential_rate, integrate,
                     intervals_for, predict_all, regression, state_space, window)


class MethodsTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 11, 13, 12, tzinfo=TZ)
        self.points = [Reading(self.now - timedelta(hours=672 - i), 1000 - i * .5)
                       for i in range(673)]
        self.pairs = intervals_for(self.points)

    def test_constant_rate_all_sixteen_methods_and_real_horizon(self):
        forecasts, reason = predict_all(self.pairs, self.now)
        self.assertEqual(reason, '')
        self.assertEqual(len(forecasts), 16)
        for name, forecast in forecasts.items():
            with self.subTest(name=name):
                self.assertTrue(forecast['native'])
                self.assertAlmostEqual(forecast['rates'][0], 0 if name == 'no_change' else 12, places=6)
        self.assertAlmostEqual(integrate([12] * 4, 73, 100), 36.5)
        self.assertEqual(integrate([100] * 4, 72, 7), 7)

    def test_recharge_does_not_change_underlying_regression_rate(self):
        points = [Reading(p.time, p.amount + (80 if i >= 640 else 0)) for i, p in enumerate(self.points)]
        pairs = intervals_for(points)
        rows = window(pairs, self.now, 7)
        self.assertEqual(sum(row.kind == 'rise' for row in pairs), 1)
        self.assertAlmostEqual(regression(rows, self.now), 12)
        self.assertAlmostEqual(regression(rows, self.now, robust=True), 12)
        self.assertAlmostEqual(exponential_rate(rows, self.now, 1), 12)

    def test_daily_rates_use_past_only_and_preserve_missing_bin(self):
        future = self.points + [Reading(self.now + timedelta(hours=1), 663)]
        daily = daily_rates(intervals_for(future), self.now)
        self.assertEqual(daily, [12] * 28)
        missing = [p for p in self.points if not self.now - timedelta(hours=72) < p.time < self.now - timedelta(hours=24)]
        rates = daily_rates(intervals_for(missing), self.now)
        self.assertTrue(math.isnan(rates[-2]))
        self.assertEqual(rates[-1], 12)

    def test_causal_anomaly_flags_do_not_change_when_future_is_added(self):
        prefix = self.points[:-10]
        self.assertEqual(intervals_for(prefix), self.pairs[:len(prefix) - 1])
        bad = prefix + [Reading(prefix[-1].time + timedelta(minutes=10), 5)]
        self.assertEqual(intervals_for(bad)[:-1], intervals_for(prefix))

    def test_long_window_failure_keeps_short_window_and_records_fallback(self):
        forecasts, reason = predict_all(self.pairs[-48:], self.now)
        self.assertEqual(reason, '')
        self.assertTrue(forecasts['mean_1d']['native'])
        self.assertFalse(forecasts['mean_7d']['native'])
        self.assertEqual(forecasts['mean_7d']['note'], 'window_coverage')
        self.assertEqual(forecasts['mean_7d']['rates'], forecasts['mean_1d']['rates'])

    def test_state_space_handles_nan_and_reports_model_status(self):
        daily = [10 + .1 * i + .5 * math.sin(i) for i in range(28)]
        daily[12] = float('nan')
        for name in ('ses_28d', 'holt_damped28d', 'arima100_28d', 'arima011_28d', 'arima110_28d'):
            with self.subTest(name=name):
                rates, status = state_space(name, daily)
                if rates is None:
                    self.assertEqual(status, 'nonconvergence')
                else:
                    self.assertEqual(len(rates), 4)
                    self.assertTrue(all(math.isfinite(value) and value >= 0 for value in rates))
        self.assertIsNone(state_space('ses_28d', daily[:5])[0])


if __name__ == '__main__':
    unittest.main()
