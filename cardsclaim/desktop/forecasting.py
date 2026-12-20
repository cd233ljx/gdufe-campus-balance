"""Retained simple baseline: recent one-day rate, with coverage-based fallback."""
from datetime import timedelta


def valid_window(pairs, origin, days):
    rows = [row for row in pairs if row.kind == 'normal'
            and origin - timedelta(days=days) <= row.start.time and row.end.time <= origin]
    hours = sum(row.hours for row in rows)
    return rows if len(rows) >= 2 and hours >= .8 * days * 24 else None


def predict_rates(pairs, origin):
    """Use the shortest supported window; don't infer usage across balance rises."""
    for days in (1, 3, 7):
        rows = valid_window(pairs, origin, days)
        if rows is not None:
            rate = max(0, sum(row.drop for row in rows) / sum(row.hours for row in rows) * 24)
            return [rate] * 4, f'mean_{days}d', '' if days == 1 else 'short_history'
    return None, 'unavailable', 'history_coverage'
