"""Encrypted daily query records, independent of account/room changes."""
import copy
import json
from collections import Counter, OrderedDict
from datetime import date, datetime, timedelta

from .model import TZ
from ..common import number
from ..common import ITEMS


RETENTION_DAYS = 365


def prune(store, today):
    """Keep 365 days of dated history, including today."""
    cutoff = today - timedelta(days=RETENTION_DAYS - 1)
    for path in store.root.glob('history-????-??-??'):
        try:
            day = date.fromisoformat(path.name[8:])
        except ValueError:
            continue
        if day < cutoff and path.is_file():
            path.unlink()
    return cutoff


def record(store, cfg, balances, status='ok', source='manual', failed_item=None):
    from .electricity import meter_id
    now = datetime.now(TZ)
    stamp = now.isoformat()
    cutoff = prune(store, now.date()).isoformat()
    name = 'history-' + stamp[:10]
    records = store.read(name, [])
    previous = {key: value for key, value in store.read('history-last', {}).items()
                if value.get('time', '')[:10] >= cutoff}
    rows = []
    for item in cfg['items']:
        identity = json.dumps([item, cfg['params'].get(item), cfg.get('liwang_basis')], sort_keys=True)
        value = balances.get(item)
        params = cfg['params'].get(item, {})
        room = ('手机号尾号 ' + str(params.get('telPhone', ''))[-4:] if item == 'liwang' else
                ' / '.join(str(params.get(k, '')) for k in ('campus', 'building', 'room')))
        row = {'item': item, 'room': cfg.get('room_labels', {}).get(item, room),
            'status': 'ok' if value else status if item == failed_item or not failed_item else 'not_queried'}
        identity_hash = meter_id(cfg, item)
        if identity_hash:
            row['meter_id'] = identity_hash
        if value:
            row.update(copy.deepcopy(value))
            last = previous.get(identity)
            if last and last['unit'] == value['unit']:
                row['change'] = str(number(value['amount']) - number(last['amount']))
                row['previous_time'] = last['time']
            previous[identity] = dict(value, time=stamp)
        rows.append(row)
    records.append({'time': stamp, 'source': source, 'rows': rows})
    store.write(name, records)
    store.write('history-last', previous)


def recent(store, day='', limit=1000):
    if day:
        try:
            if datetime.strptime(day, '%Y-%m-%d').strftime('%Y-%m-%d') != day:
                raise ValueError()
        except ValueError:
            raise ValueError('日期请填 YYYY-MM-DD，例如 2026-09-21') from None
    paths = sorted(store.root.glob('history-????-??-??'), reverse=True)
    result = []
    for path in paths:
        if day and path.name != 'history-' + day:
            continue
        result.extend(reversed(store.read(path.name, [])))
        if len(result) >= limit:
            break
    return result[:limit]


class HistoryReader:
    """Window-local index; re-read changed days and bound decrypted data to 8 MiB.

    Counts survive LRU eviction, so paging never decrypts unrelated days again.
    Nothing is written outside the existing encrypted history files.
    """
    def __init__(self, store, max_bytes=8 * 1024 * 1024):
        self.store = store
        self.max_bytes = max_bytes
        self.index = {}
        self.cache = OrderedDict()
        self.cache_bytes = 0

    def _read(self, path, signature):
        records = self.store.read(path.name, [])
        counts = Counter()
        for entry in records:
            counts.update({row['item'] for row in entry.get('rows', [])})
        self.index[path.name] = (signature, len(records), counts)
        if path.name in self.cache:
            self.cache_bytes -= self.cache.pop(path.name)[1]
        # JSON is held as Python objects; use serialized size as a conservative
        # cache budget multiplier rather than counting only encrypted bytes.
        cost = signature[1] * 8
        if cost <= self.max_bytes:
            while self.cache and self.cache_bytes + cost > self.max_bytes:
                _, (_, size) = self.cache.popitem(last=False)
                self.cache_bytes -= size
            self.cache[path.name] = (records, cost)
            self.cache_bytes += cost
        return records

    def days(self, start, end):
        paths = sorted(self.store.root.glob('history-????-??-??'), reverse=True)
        existing = {path.name for path in paths}
        for name in self.index.keys() - existing:
            del self.index[name]
            if name in self.cache:
                self.cache_bytes -= self.cache.pop(name)[1]
        for path in paths:
            if not start <= path.name[8:] <= end:
                continue
            try:
                stat = path.stat()
            except FileNotFoundError:  # retention cleanup may run concurrently
                continue
            signature = (stat.st_mtime_ns, stat.st_size, stat.st_ctime_ns)
            if self.index.get(path.name, (None,))[0] != signature:
                self._read(path, signature)
            yield path, self.index[path.name]

    def records(self, path, signature):
        if path.name in self.cache:
            self.cache.move_to_end(path.name)
            return self.cache[path.name][0]
        return self._read(path, signature)


def query_range(store, start, end, page=0, page_size=100, item=None, *, reader=None):
    """Inclusive day range, newest first; paginate without truncating matches."""
    try:
        first = datetime.strptime(start, '%Y-%m-%d').date()
        last = datetime.strptime(end, '%Y-%m-%d').date()
    except ValueError:
        raise ValueError('请选择开始日期和结束日期') from None
    if first > last:
        raise ValueError('开始日期不能晚于结束日期，请重新选择。')
    if page < 0 or page_size < 1:
        raise ValueError('分页参数无效')
    if item is not None and item not in ITEMS:
        raise ValueError('请选择有效的查询项目')
    start, end = first.isoformat(), last.isoformat()
    offset, total, result = page * page_size, 0, []
    reader = reader or HistoryReader(store)
    for path, (signature, all_count, counts) in reader.days(start, end):
        count = all_count if item is None else counts[item]
        if total + count > offset and len(result) < page_size:
            records = reader.records(path, signature)
            if item is not None:
                records = [dict(entry, rows=rows) for entry in records
                           if (rows := [row for row in entry.get('rows', []) if row['item'] == item])]
            skip = max(0, offset - total)
            stop = len(records) - skip
            begin = max(0, stop - (page_size - len(result)))
            result.extend(copy.deepcopy(records[begin:stop][::-1]))
        total += count
    return result, total
