from datetime import datetime, timedelta
import unittest
from unittest.mock import patch

from cardsclaim.desktop.electricity import Reading, analyze, intervals_for
from cardsclaim.desktop.forecasting import predict_rates
from cardsclaim.desktop.model import TZ


class ForecastingTests(unittest.TestCase):
    now = datetime(2026, 11, 13, 12, tzinfo=TZ)

    def points(self, hours=72):
        return [Reading(self.now - timedelta(hours=hours - i), 150 - i)
                for i in range(hours + 1)]

    def test_retained_one_day_mean_and_insufficient_history(self):
        rates, method, reason = predict_rates(intervals_for(self.points()), self.now)
        self.assertEqual(rates, [24] * 4)
        self.assertEqual((method, reason), ('mean_1d', ''))
        self.assertIsNone(predict_rates(intervals_for(self.points(10)), self.now)[0])

    def test_statistics_window_does_not_change_selected_forecast(self):
        one = analyze(self.points(), now=self.now, window_days=1)
        seven = analyze(self.points(), now=self.now, window_days=7)
        self.assertEqual(one['tomorrow'], seven['tomorrow'])
        self.assertEqual(one['three_day'], seven['three_day'])
        self.assertIsNone(seven['rate'])
        self.assertTrue(seven['forecast'])

    def test_recent_recharge_uses_three_day_fallback(self):
        points = [p for i, p in enumerate(self.points()) if not 60 < i < 72]
        points[-1] = Reading(self.now, points[-1].amount + 50)
        rates, method, reason = predict_rates(intervals_for(points), self.now)
        self.assertEqual(rates, [24] * 4)
        self.assertEqual((method, reason), ('mean_3d', 'short_history'))

    def test_seven_day_fallback_uses_duration_and_does_not_include_future(self):
        points = [Reading(self.now - timedelta(hours=168 - i), 300 - i) for i in range(169)
                  if not 143 < i < 168]
        points[-1] = Reading(self.now, points[-1].amount + 100)
        pairs = intervals_for(points)
        rates, method, reason = predict_rates(pairs, self.now)
        self.assertEqual(rates, [24] * 4)
        self.assertEqual(method, 'mean_7d')
        future = points + [Reading(self.now + timedelta(hours=1), 1000)]
        self.assertEqual(predict_rates(intervals_for(future), self.now), (rates, method, reason))

    def test_multistep_forecast_and_threshold_crossing(self):
        result = analyze(self.points(), now=self.now, threshold=30)
        self.assertEqual(result['tomorrow'], 54)
        self.assertEqual(result['three_day'], 6)
        self.assertEqual([p.amount for p in result['forecast']], [78, 54, 30, 6])
        self.assertEqual(result['crossing'], self.now + timedelta(days=2))

    def test_no_exact_threshold_date_outside_three_days_and_stop_at_zero(self):
        with patch('cardsclaim.desktop.electricity.predict_rates', return_value=([10] * 4, 'mean_1d', '')):
            result = analyze(self.points(), now=self.now, threshold=20)
        self.assertIsNone(result['crossing'])
        with patch('cardsclaim.desktop.electricity.predict_rates', return_value=([100] * 4, 'mean_1d', '')):
            result = analyze(self.points(), now=self.now, threshold=20)
        self.assertEqual(result['three_day'], 0)
        self.assertEqual(result['forecast'][-1].time, self.now + timedelta(days=.78))
        self.assertEqual(result['forecast'][-1].amount, 0)
