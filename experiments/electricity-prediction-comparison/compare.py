"""Reproducible, local-only forecasting comparison. Product files are never written."""
import argparse
from collections import Counter
from datetime import datetime, timedelta
import hashlib
import importlib.metadata
import json
import math
from pathlib import Path
import statistics
import sys
import time
import warnings

ROOT = Path(__file__).resolve().parent
PROJECT = ROOT.parents[1]
sys.path.insert(0, str(PROJECT))
from cardsclaim.desktop.electricity import Reading, intervals_for, select_readings
from cardsclaim.desktop.model import TZ
from cardsclaim.desktop.store import crypt

PROTOCOL = json.loads((ROOT / 'protocol.json').read_text(encoding='utf-8'))
MODELS = PROTOCOL['candidates']
COMPLEXITY = {name: (0 if name == 'no_change' else 1 if name.startswith('mean_') else
                     2 if name.startswith(('ols_', 'ewma_', 'seasonal_')) else
                     3 if name.startswith('theilsen_') else 4 if name.startswith('ses_') else 5)
              for name in MODELS}


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8')


def snapshot(source):
    cfg = json.loads(crypt((source / 'account').read_bytes(), decrypt=True))['config']
    records, hashes = [], {}
    for path in sorted(source.glob('history-????-??-??')):
        raw = path.read_bytes()
        records.extend(json.loads(crypt(raw, decrypt=True)))
        hashes[path.name] = hashlib.sha256(raw).hexdigest()
    points = select_readings(records, cfg, datetime.now(TZ))
    payload = {'points': [{'time': p.time.isoformat(), 'amount': p.amount} for p in points],
               'captured_at': datetime.now(TZ).isoformat(), 'source_hashes': hashes}
    save(ROOT / 'data/snapshot.json', payload)
    print(json.dumps({'observations': len(points), 'first': points[0].time.isoformat(),
                      'last': points[-1].time.isoformat()}, ensure_ascii=False))


def window(pairs, origin, days):
    rows = [r for r in pairs if r.start.time >= origin - timedelta(days=days)
            and r.end.time <= origin and r.kind == 'normal']
    hours = sum(r.hours for r in rows)
    return rows if len(rows) >= 2 and hours >= .8 * days * 24 else None


def mean_rate(rows):
    return max(0, sum(r.drop for r in rows) / sum(r.hours for r in rows) * 24)


def segments(rows):
    result = []
    for row in rows:
        if not result or result[-1][-1] != row.start:
            result.append([row.start])
        result[-1].append(row.end)
    return result


def regression(rows, origin, robust=False):
    numerator = denominator = 0.0
    slopes = []
    for group in segments(rows):
        xs = [(p.time - origin).total_seconds() / 3600 for p in group]
        ys = [p.amount for p in group]
        if robust:
            for j in range(1, len(group)):
                for i in range(j):
                    if xs[j] - xs[i] >= 6:
                        slopes.append((ys[j] - ys[i]) / (xs[j] - xs[i]))
        else:
            xbar, ybar = statistics.mean(xs), statistics.mean(ys)
            numerator += sum((x - xbar) * (y - ybar) for x, y in zip(xs, ys))
            denominator += sum((x - xbar) ** 2 for x in xs)
    if robust:
        return max(0, -statistics.median(slopes) * 24) if slopes else None
    return max(0, -numerator / denominator * 24) if denominator > 0 else None


def exponential_rate(rows, origin, half_days):
    decay = math.log(2) / (half_days * 24)
    weighted_drop = weights = 0.0
    for row in rows:
        left = (origin - row.start.time).total_seconds() / 3600
        right = (origin - row.end.time).total_seconds() / 3600
        weight = (math.exp(-decay * right) - math.exp(-decay * left)) / decay
        weights += weight
        weighted_drop += row.drop / row.hours * weight
    return max(0, weighted_drop / weights * 24)


def daily_rates(pairs, origin, days=28):
    """Past-only allocation; NaN keeps calendar gaps for state-space models."""
    values = []
    for day in range(days, 0, -1):
        left, right = origin - timedelta(days=day), origin - timedelta(days=day - 1)
        hours = drop = 0.0
        for row in pairs:
            if row.kind != 'normal' or row.end.time > origin:
                continue
            overlap = (min(right, row.end.time) - max(left, row.start.time)).total_seconds() / 3600
            if overlap > 0:
                hours += overlap
                drop += row.drop / row.hours * overlap
        values.append(drop / hours * 24 if hours >= 19.2 else float('nan'))
    return values


def state_space(name, daily):
    import numpy as np
    from statsmodels.tsa.statespace.exponential_smoothing import ExponentialSmoothing
    from statsmodels.tsa.statespace.sarimax import SARIMAX
    valid = np.flatnonzero(np.isfinite(daily))
    if len(valid) < 10:
        return None, 'insufficient_daily_history'
    values = np.asarray(daily[valid[0]:], dtype=float)
    if np.nanmax(values) - np.nanmin(values) < 1e-8:
        return [max(0, float(values[0]))] * 4, 'constant_series'
    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            if name.startswith(('ses_', 'holt_')):
                trend = name.startswith('holt_')
                model = ExponentialSmoothing(values, trend=trend, damped_trend=trend,
                    initialization_method='known', initial_level=float(values[0]),
                    initial_trend=0 if trend else None)
            else:
                order = {'arima100_28d': (1, 0, 0), 'arima011_28d': (0, 1, 1),
                         'arima110_28d': (1, 1, 0)}[name]
                model = SARIMAX(values, order=order, trend='c' if order[1] == 0 else 'n',
                                enforce_stationarity=True, enforce_invertibility=True)
            fitted = model.fit(disp=False, maxiter=200)
            forecast = fitted.forecast(4)
        if not fitted.mle_retvals.get('converged', False):
            return None, 'nonconvergence'
        if not np.isfinite(forecast).all():
            return None, 'nonfinite_forecast'
        note = ','.join(sorted({type(w.message).__name__ for w in caught}))
        return [max(0, float(value)) for value in forecast], note or 'ok'
    except (ValueError, ArithmeticError, np.linalg.LinAlgError) as error:
        return None, type(error).__name__


def predict_all(pairs, origin):
    windows = {days: window(pairs, origin, days) for days in (1, 3, 7)}
    if windows[1] is None:
        return None, 'history_coverage'
    if pairs[-1].kind == 'suspect':
        return None, 'recent_suspicious_drop'
    flat = 0.0
    for row in reversed(pairs):
        if abs(row.drop) > 1e-8:
            break
        flat += row.hours
    if flat >= 24:
        return None, 'unknown_plateau'
    daily = daily_rates(pairs, origin)
    forecasts = {}
    for name in MODELS:
        start = time.perf_counter()
        rate, values, note = None, None, 'ok'
        needed = (int(name[5]) if name.startswith('mean_') else int(name[4]) if name.startswith('ols_')
                  else 7 if name.startswith(('ewma_', 'theilsen_')) else None)
        if needed and windows[needed] is None:
            forecasts[name] = {'rates': None, 'native': False, 'note': 'window_coverage', 'fit_ms': 0.0}
            continue
        if name == 'no_change':
            rate = 0
        elif name.startswith('mean_'):
            rate = mean_rate(windows[int(name[5])])
        elif name.startswith('ols_'):
            rate = regression(windows[int(name[4])], origin)
        elif name.startswith('ewma_'):
            rate = exponential_rate(windows[7], origin, int(name[9]))
        elif name == 'theilsen_7d':
            rate = regression(windows[7], origin, robust=True)
        elif name == 'seasonal_naive7':
            values = daily[-7:-3]
            if not all(math.isfinite(value) for value in values):
                values, note = None, 'missing_previous_week'
        else:
            values, note = state_space(name, daily)
        if rate is not None:
            values = [rate] * 4
        elapsed = (time.perf_counter() - start) * 1000
        forecasts[name] = {'rates': values, 'native': values is not None, 'note': note,
                           'fit_ms': elapsed}
    fallback = forecasts['mean_1d']['rates']
    for forecast in forecasts.values():
        if not forecast['native']:
            forecast['rates'] = fallback
    return forecasts, ''


def integrate(rates, hours, balance):
    days = hours / 24
    whole = int(days)
    total = sum(rates[:whole]) + (rates[whole] * (days - whole) if whole < len(rates) else 0)
    return min(balance, max(0, total))


def metrics(errors):
    if not errors:
        return {'n': 0, 'mae': None, 'rmse': None, 'bias': None, 'p90_abs': None}
    absolute = sorted(map(abs, errors))
    return {'n': len(errors), 'mae': statistics.mean(absolute),
            'rmse': math.sqrt(statistics.mean(e * e for e in errors)),
            'bias': statistics.mean(errors), 'p90_abs': absolute[math.ceil(.9 * len(errors)) - 1]}


def evaluate(points):
    all_pairs = intervals_for(points)
    origins = {}
    for index, point in enumerate(points):
        if point.time >= points[0].time + timedelta(days=PROTOCOL['warmup_days']) and point.time.hour >= 12:
            origins.setdefault(point.time.date(), index)
    dates = sorted(origins)
    split = datetime.combine(dates[math.floor(.7 * len(dates))], datetime.min.time(), TZ)
    skipped = Counter()
    runs, cases = [], []
    for date, index in origins.items():
        point = points[index]
        history = all_pairs[:index]
        forecasts, failure = predict_all(history, point.time)
        runs.append({'origin': point.time.isoformat(), 'gate': failure,
                     'forecasts': forecasts})
        if failure:
            skipped['gate_' + failure] += 1
        for horizon in PROTOCOL['horizons_hours']:
            due = point.time + timedelta(hours=horizon)
            end = next((i for i in range(index + 1, len(points)) if points[i].time >= due), None)
            if end is None or points[end].time > due + timedelta(hours=1):
                skipped[f'{horizon}h_no_actual_target'] += 1
                continue
            if any(row.kind != 'normal' for row in all_pairs[index:end]):
                skipped[f'{horizon}h_target_change_or_anomaly'] += 1
                continue
            partition = 'test' if point.time >= split else 'dev' if points[end].time < split else 'purged'
            if partition == 'purged':
                skipped[f'{horizon}h_split_overlap'] += 1
                continue
            if failure:
                continue
            hours = (points[end].time - point.time).total_seconds() / 3600
            actual = point.amount - points[end].amount
            predictions = {name: {**forecast,
                'decline': integrate(forecast['rates'], hours, point.amount),
                'error': integrate(forecast['rates'], hours, point.amount) - actual}
                for name, forecast in forecasts.items()}
            cases.append({'origin': point.time.isoformat(), 'target': points[end].time.isoformat(),
                          'horizon': horizon, 'hours': hours, 'partition': partition,
                          'actual_decline': actual, 'predictions': predictions})
        print(point.time.date(), 'skipped: ' + failure if failure else 'models fitted', flush=True)
    summary = {}
    for name in MODELS:
        eligible = [r['forecasts'][name] for r in runs if r['forecasts']]
        summary[name] = {'complexity': COMPLEXITY[name],
            'native_available': sum(f['native'] for f in eligible), 'eligible_origins': len(eligible),
            'total_origins': len(runs), 'fallback_reasons': dict(Counter(f['note'] for f in eligible if not f['native'])),
            'median_fit_ms': statistics.median(f['fit_ms'] for f in eligible),
            'max_fit_ms': max(f['fit_ms'] for f in eligible), 'metrics': {}}
        for partition in ('dev', 'test'):
            summary[name]['metrics'][partition] = {}
            for horizon in PROTOCOL['horizons_hours']:
                subset = [c for c in cases if c['partition'] == partition and c['horizon'] == horizon]
                result = metrics([c['predictions'][name]['error'] for c in subset])
                result['fallback_n'] = sum(not c['predictions'][name]['native'] for c in subset)
                summary[name]['metrics'][partition][str(horizon)] = result
    for name in MODELS:
        for partition in ('dev', 'test'):
            numerators = [summary[name]['metrics'][partition][str(h)]['mae'] for h in PROTOCOL['horizons_hours']]
            denominators = [summary['mean_1d']['metrics'][partition][str(h)]['mae'] for h in PROTOCOL['horizons_hours']]
            summary[name][partition + '_score'] = (statistics.mean(a / b for a, b in zip(numerators, denominators))
                                                   if all(x is not None and x > 0 for x in denominators) else None)
    best_score = min(s['dev_score'] for s in summary.values())
    shortlist = [name for name in MODELS if summary[name]['dev_score'] <= best_score * 1.05]
    selected = min(shortlist, key=lambda name: (COMPLEXITY[name], summary[name]['dev_score']))
    champion, incumbent = summary[selected], summary['mean_3d']
    promote = champion['test_score'] is not None and champion['test_score'] <= incumbent['test_score'] and all(
        champion['metrics']['test'][str(h)]['n'] >= 5 and
        champion['metrics']['test'][str(h)]['mae'] <= incumbent['metrics']['test'][str(h)]['mae'] * 1.10
        for h in PROTOCOL['horizons_hours'])
    return {'split': split.isoformat(), 'skipped': dict(skipped), 'summary': summary,
            'selected_on_dev': selected, 'promote': promote,
            'deployment': selected if promote else 'mean_3d', 'cases': cases, 'runs': runs}


def write_report(result):
    rows = ['# 预测方案横向比较', '',
            f"时间分界：{result['split']}。开发段首选：`{result['selected_on_dev']}`。"
            f"最初相对三天均速的验收结果：`{result['deployment']}`。", '',
            '最终部署另经过简单基线与依赖成本复核：保留近 1 天均速，覆盖不足时回退近 3 / 7 天。'
            '理由和决策边界见 [DEPLOYMENT.md](DEPLOYMENT.md)；不改写上面的冻结选型结果。', '',
            '| 方案 | 开发 1 天 MAE | 开发 3 天 MAE | 测试 1 天 MAE | 测试 3 天 MAE | 原生可预测 / 合格起点 | 拟合中位数 ms |',
            '|---|---:|---:|---:|---:|---:|---:|']
    for name, row in sorted(result['summary'].items(), key=lambda item: item[1]['dev_score']):
        m = row['metrics']
        values = [m[p][str(h)]['mae'] for p in ('dev', 'test') for h in (24, 72)]
        rows.append('| ' + name + ' | ' + ' | '.join(f'{x:.3f}' if x is not None else '无可评价样本' for x in values) +
                    f" | {row['native_available']}/{row['eligible_origins']} | {row['median_fit_ms']:.3f} |")
    baseline = result['summary']['mean_1d']
    rows += ['', '## 样本与解释', '',
             '各方法在相同起点和实测目标上比较；不收敛或数据不足时统一退回近 1 天均速，表中错误包含回退。',
             '可用比例的分母包含目标端发生充值等情况的起点；误差指标只使用没有观测到上涨或异常的条件目标。',
             f"各段有效目标数：{json.dumps({p: {h: v['n'] for h, v in baseline['metrics'][p].items()} for p in ('dev', 'test')}, ensure_ascii=False)}。",
             f"所有起点 {baseline['total_origins']}；通过统一质量与历史覆盖门槛 {baseline['eligible_origins']}。",
             '日序列仅对过去有效区间按均匀速度分配到 24 小时格；这是假设，不是学校逐日消费明细。',
             '测试段保留真实时间顺序，但它的一部分可能在之前的探索中已被观察过；不是前瞻盲测。',
             '3 天目标互相重叠，不能当成独立样本；单宿舍短记录不足以证明普遍最优。',
             '本实验没有验证跨过提醒线日期的准确度，不能把 3 天表现外推成 30 天已验证。',
             '', '## 复现', '',
             '`python compare.py --snapshot <本机加密数据目录>` 固定快照，然后 `python compare.py`。',
             '运行前的候选和验收规则见 protocol.json；输入、协议、实现哈希与依赖版本见 outputs/results.json。',
             '', '## 方法依据', '',
             '- [滚动预测起点与交叉验证](https://otexts.com/fpp3/tscv.html)',
             '- [指数平滑](https://otexts.com/fpp3/exponential-smoothing.html)',
             '- [Statsmodels 状态空间模型及缺失值](https://www.statsmodels.org/stable/examples/notebooks/generated/statespace_sarimax_internet.html)',
             '- [线性指数平滑状态空间接口](https://www.statsmodels.org/stable/generated/statsmodels.tsa.statespace.exponential_smoothing.ExponentialSmoothing.html)']
    (ROOT / 'REPORT.md').write_text('\n'.join(rows) + '\n', encoding='utf-8')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--snapshot', type=Path)
    args = parser.parse_args()
    if args.snapshot:
        snapshot(args.snapshot.resolve())
        return
    raw = (ROOT / 'data/snapshot.json').read_bytes()
    payload = json.loads(raw)
    points = [Reading(datetime.fromisoformat(row['time']), row['amount']) for row in payload['points']]
    result = evaluate(points)
    result['provenance'] = {'snapshot_sha256': hashlib.sha256(raw).hexdigest(),
        'protocol_sha256': hashlib.sha256((ROOT / 'protocol.json').read_bytes()).hexdigest(),
        'code_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'product_core_sha256': hashlib.sha256((PROJECT / 'cardsclaim/desktop/electricity.py').read_bytes()).hexdigest(),
        'observations': len(points), 'first': points[0].time.isoformat(), 'last': points[-1].time.isoformat(),
        'versions': {name: importlib.metadata.version(name) for name in ('statsmodels', 'numpy', 'scipy', 'pandas')}}
    save(ROOT / 'outputs/results.json', result)
    write_report(result)
    print(json.dumps({key: result[key] for key in ('split', 'selected_on_dev', 'promote', 'deployment')}, ensure_ascii=False))


if __name__ == '__main__':
    main()
