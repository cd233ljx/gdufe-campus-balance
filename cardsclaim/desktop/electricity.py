"""Local balance statistics. No network calls, model downloads or ledger guesses."""
from dataclasses import dataclass
from datetime import datetime, timedelta
import hashlib
import json
import math

from .history import HistoryReader
from .model import TZ, REQUIRED
from .forecasting import predict_rates


def meter_id(cfg, item='electricity'):
    """Stable across label edits, distinct across actual room/fee parameters."""
    params = cfg.get('params', {}).get(item, {})
    if not all(params.get(key) for key in REQUIRED[item]):
        return None
    raw = [item, [str(params[key]) for key in REQUIRED[item]]]
    return hashlib.sha256(json.dumps(raw, ensure_ascii=False).encode()).hexdigest()


def room_label(cfg):
    params = cfg.get('params', {}).get('electricity', {})
    return cfg.get('room_labels', {}).get('electricity') or ' / '.join(
        str(params.get(key, '')) for key in ('campus', 'building', 'room'))


@dataclass(frozen=True)
class Reading:
    time: datetime
    amount: float


@dataclass(frozen=True)
class Interval:
    start: Reading
    end: Reading
    kind: str  # normal, rise, gap, suspect

    @property
    def hours(self):
        return (self.end.time - self.start.time).total_seconds() / 3600

    @property
    def drop(self):
        return self.start.amount - self.end.amount


def select_readings(records, cfg, now):
    """Old files use exact room labels; new files carry a parameter fingerprint."""
    identity, label = meter_id(cfg), room_label(cfg)
    by_time = {}
    for entry in records:
        try:
            stamp = datetime.fromisoformat(entry['time'])
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=TZ)
            stamp = stamp.astimezone(TZ)
            if stamp > now:
                continue
        except (ValueError, TypeError, KeyError):
            continue
        for row in entry.get('rows', []):
            if row.get('item') != 'electricity' or row.get('status') != 'ok' or row.get('unit') != '度':
                continue
            if row.get('meter_id'):
                matches = identity is not None and row['meter_id'] == identity
            else:
                matches = bool(label.strip(' /')) and row.get('room') == label
            if not matches:
                continue
            try:
                amount = float(row['amount'])
                if math.isfinite(amount) and amount >= 0:
                    by_time[stamp] = Reading(stamp, amount)
            except (ValueError, TypeError, KeyError):
                pass
    return sorted(by_time.values(), key=lambda point: point.time)


def intervals_for(points):
    result, quarantine = [], None
    for left, right in zip(points, points[1:]):
        hours = (right.time - left.time).total_seconds() / 3600
        drop = left.amount - right.amount
        # Conservative display guard, not a claim to identify school faults.
        abrupt = (drop >= 10 and drop / hours > 20) or (
            hours <= 6 and drop >= 50 and drop > left.amount * .5)
        if abrupt:
            quarantine = right.time + timedelta(hours=24)
        if quarantine and left.time < quarantine:
            kind = 'suspect'
        elif drop < -1e-8:
            kind = 'rise'
        elif hours > 24:
            kind = 'gap'
        else:
            kind = 'normal'
        result.append(Interval(left, right, kind))
    return result


def analyze(points, *, now, window_days=3, threshold=20):
    """Descriptive mean plus independently selected short-horizon forecast."""
    if window_days not in (1, 3, 7):
        raise ValueError('预测窗口必须是 1、3 或 7 天')
    intervals = intervals_for(points)
    result = dict(points=points, intervals=intervals, latest=points[-1] if points else None,
                  rate=None, coverage=0.0, window_days=window_days, threshold=threshold,
                  tomorrow=None, three_day=None, crossing=None, forecast=[], reason='', flat_hours=0,
                  prediction_method=None, forecast_fallback='', predicted_rates=None,
                  rises=0, suspects=0)
    if not points:
        result['reason'] = '暂无当前宿舍的电量记录，查询后会自动积累。'
        return result
    latest = points[-1]
    cutoff = latest.time - timedelta(days=window_days)
    candidates = [pair for pair in intervals if pair.start.time >= cutoff]
    valid = [pair for pair in candidates if pair.kind == 'normal']
    hours = sum(pair.hours for pair in valid)
    result['coverage'] = min(1, hours / (24 * window_days))
    result['rises'] = sum(pair.kind == 'rise' for pair in candidates)
    result['suspects'] = sum(pair.kind == 'suspect' for pair in candidates)
    flat_start = latest.time
    for point in reversed(points[:-1]):
        if abs(point.amount - latest.amount) > 1e-8:
            break
        flat_start = point.time
    result['flat_hours'] = (latest.time - flat_start).total_seconds() / 3600
    if len(valid) >= 2 and result['coverage'] >= .8:
        result['rate'] = max(0, sum(pair.drop for pair in valid) / hours * 24)
    if (now - latest.time).total_seconds() > 6 * 3600:
        result['reason'] = '最近电量已超过 6 小时未更新，请先刷新余额。'
    elif intervals and intervals[-1].kind == 'suspect':
        result['reason'] = '近期余额突降，暂缓预测，等待后续记录确认。'
    elif result['flat_hours'] >= 24:
        result['reason'] = '余额已连续 24 小时未变化，原因未知，暂缓预测。'
    if result['reason']:
        return result
    rates, method, fallback = predict_rates(intervals, latest.time)
    result.update(prediction_method=method, forecast_fallback=fallback, predicted_rates=rates)
    if rates is None:
        result['reason'] = '有效记录不足，积累更多记录后再估计。'
        return result
    if max(rates) <= 1e-8:
        result['reason'] = '暂时无法估计后续电量下降。'
        return result
    result['tomorrow'] = max(0, latest.amount - rates[0])
    result['three_day'] = max(0, latest.amount - sum(rates[:3]))
    result['forecast'] = [latest]
    if threshold is not None and latest.amount <= threshold:
        result['crossing'] = latest.time
    # Match the validated horizons; do not extrapolate a precise date 30 days out.
    for rate in rates[:3]:
        start = result['forecast'][-1]
        amount = max(0, start.amount - rate)
        duration = min(1, start.amount / rate) if rate > 0 else 1
        end = Reading(start.time + timedelta(days=duration), amount)
        if (threshold is not None and result['crossing'] is None
                and amount <= threshold < start.amount and rate > 0):
            result['crossing'] = start.time + timedelta(days=(start.amount - threshold) / rate)
        result['forecast'].append(end)
        if amount <= 0:
            break
    return result


def load_analysis(store, cfg, *, now=None, days=7, window_days=3, reader=None):
    now = now or datetime.now(TZ)
    reader = reader or HistoryReader(store)
    records = []
    # A day of context identifies suspicious jumps at the visible left edge.
    start = (now - timedelta(days=max(days, 7) + 1)).date().isoformat()
    for path, (signature, _, _) in reader.days(start, now.date().isoformat()):
        records.extend(reader.records(path, signature))
    points = select_readings(records, cfg, now)
    raw_threshold = cfg.get('thresholds', {}).get('electricity')
    try:
        threshold = float(raw_threshold)
        if not math.isfinite(threshold) or threshold < 0:
            threshold = None
    except (TypeError, ValueError):
        threshold = None
    result = analyze(points, now=now, window_days=window_days, threshold=threshold)
    result.update(display_start=now - timedelta(days=days), now=now, days=days)
    return result
