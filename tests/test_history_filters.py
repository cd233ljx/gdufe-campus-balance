"""History filters apply before counting and pagination, including failed queries."""
import tempfile
import unittest

from cardsclaim.desktop.history import query_range
from cardsclaim.desktop.store import DesktopStore


class HistoryFilterTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = DesktopStore(temp.name, lambda data, decrypt=False: data)
        self.records = [
            {'id': i, 'rows': [{'item': 'electricity', 'status': 'network'},
                              {'item': 'tap_water', 'status': 'ok'}]}
            if i % 2 == 0 else {'id': i, 'rows': [{'item': 'liwang', 'status': 'ok'}]}
            for i in range(205)]
        self.store.write('history-2026-11-13', self.records)

    def query(self, **kwargs):
        return query_range(self.store, '2026-11-13', '2026-11-13', **kwargs)

    def test_filter_precedes_pagination_and_keeps_failures(self):
        first, total = self.query(item='electricity')
        second, second_total = self.query(item='electricity', page=1)
        self.assertEqual((total, second_total, len(first), len(second)), (103, 103, 100, 3))
        self.assertEqual([entry['id'] for entry in first + second], list(range(204, -1, -2)))
        self.assertTrue(all(entry['rows'] == [{'item': 'electricity', 'status': 'network'}]
                            for entry in first + second))
        self.assertEqual(self.store.read('history-2026-11-13'), self.records)

    def test_all_items_restores_rows_and_count(self):
        self.query(item='tap_water')
        rows, total = self.query()
        self.assertEqual(total, 205)
        self.assertEqual(rows[0], self.records[-1])

    def test_missing_item_empty_range_and_invalid_item(self):
        self.assertEqual(self.query(item='electricity', page=2), ([], 103))
        self.store.write('history-2026-11-13', [{'rows': [{'item': 'tap_water'}]}])
        self.assertEqual(self.query(item='liwang'), ([], 0))
        with self.assertRaises(ValueError):
            self.query(item='unknown')
