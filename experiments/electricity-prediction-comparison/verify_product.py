"""Check deployed calculations against the frozen independently run comparison."""
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parents[1]))
from cardsclaim.desktop.electricity import Reading, analyze
from compare import integrate

snapshot = json.loads((ROOT / 'data/snapshot.json').read_text(encoding='utf-8'))
frozen = json.loads((ROOT / 'outputs/results.json').read_text(encoding='utf-8'))
decision = json.loads((ROOT / 'deployment.json').read_text(encoding='utf-8'))
points = [Reading(datetime.fromisoformat(p['time']), p['amount']) for p in snapshot['points']]
checked, worst, predictions, additional = 0, 0, {}, []
for run in frozen['runs']:
    origin = datetime.fromisoformat(run['origin'])
    history = [point for point in points if point.time <= origin]
    result = analyze(history, now=origin)
    if run['gate']:
        if run['gate'] != 'history_coverage':
            assert not result['forecast'], run['origin']
        elif result['forecast']:
            assert result['prediction_method'] in ('mean_3d', 'mean_7d')
            additional.append({'origin': run['origin'], 'method': result['prediction_method']})
        continue
    expected = run['forecasts'][decision['method']]['rates']
    actual = result['predicted_rates']
    delta = max(abs(a - b) for a, b in zip(actual, expected))
    assert delta < 1e-6, (run['origin'], delta)
    predictions[run['origin']] = (actual, history[-1].amount)
    worst = max(worst, delta)
    checked += 1
for case in frozen['cases']:
    rates, balance = predictions[case['origin']]
    expected = case['predictions'][decision['method']]['decline']
    actual = integrate(rates, case['hours'], balance)
    assert abs(actual - expected) < 1e-6
report = {'origins': checked, 'evaluated_targets': len(frozen['cases']), 'max_rate_difference': worst,
          'additional_origins_outside_common_baseline_cohort': additional,
          'passed': True, 'comparison_sha256': hashlib.sha256((ROOT / 'outputs/results.json').read_bytes()).hexdigest()}
(ROOT / 'outputs/product-parity.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
print(json.dumps(report))
