"""Native history flow using isolated synthetic records, without school requests."""
from datetime import datetime, timedelta, date
import tempfile
import threading
import time
import tkinter as tk
import unittest
from unittest.mock import patch

from cardsclaim.desktop.gui import DesktopWindow
from cardsclaim.desktop.history_view import HistoryWindow
from cardsclaim.desktop.model import TZ
from cardsclaim.desktop.store import DesktopStore
from gui_test_support import requires_gui


@requires_gui
class HistoryGuiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = DesktopStore(self.temp.name)
        self.root = tk.Tk()
        self.app = DesktopWindow(self.root, self.store, autostart=False, tray=False)
        now = datetime.now(TZ)
        self.store.write('history-' + now.date().isoformat(), [
            {'time': now.isoformat(), 'source': 'manual', 'rows': [
                {'item': 'electricity', 'status': 'ok', 'amount': str(i), 'unit': '度', 'room': '测试房间'},
                {'item': 'tap_water', 'status': 'network', 'room': '测试房间'}]}
            for i in range(205)])

    def tearDown(self):
        self.app.closing = True
        self.app.network.close()
        for timer in self.root.tk.call('after', 'info'):
            self.root.tk.call('after', 'cancel', timer)
        self.root.destroy()
        self.temp.cleanup()

    def wait(self, window):
        deadline = time.monotonic() + 5
        while window.loading and time.monotonic() < deadline:
            self.root.update()
            time.sleep(.01)
        self.assertFalse(window.loading)
        self.root.update()

    def test_filter_paginate_reset_empty_and_reuse(self):
        self.app.history()
        window = self.app.history_window
        self.wait(window)
        self.assertEqual(len(window.tree.get_children()), 200)
        self.app.history()
        self.assertIs(self.app.history_window, window)
        window.selected_item.set('宿舍电量')
        window.item_filter.event_generate('<<ComboboxSelected>>')
        self.wait(window)
        self.assertEqual(len(window.tree.get_children()), 100)
        self.assertEqual(window.total, 205)
        window.following.invoke()
        self.wait(window)
        self.assertEqual(window.page, 1)
        # Editing controls must not alter the already-applied pagination range.
        window.start_date.set(date(2000, 1, 1))
        window.following.invoke()
        self.wait(window)
        self.assertEqual(window.page, 2)
        self.assertEqual(len(window.tree.get_children()), 5)
        window.selected_item.set('力王热水')
        window.item_filter.event_generate('<<ComboboxSelected>>')
        self.wait(window)
        self.assertEqual((window.page, window.total), (0, 0))
        self.assertTrue(window.empty.winfo_ismapped())
        window.selected_item.set('全部项目')
        window.quick(1)
        self.wait(window)
        self.assertEqual(window.total, 205)
        window.start_date.set(datetime.now(TZ).date() + timedelta(days=1))
        window.load()
        self.wait(window)
        self.assertIn('开始日期不能晚于结束日期', window.summary.get())
        self.assertEqual(len(window.tree.get_children()), 200)

    def test_loading_does_not_block_tk_and_close_cancels_poll(self):
        release = threading.Event()
        with patch('cardsclaim.desktop.history_view.query_range', side_effect=lambda *a, **kw: (release.wait(3) and [], 0)):
            window = HistoryWindow(self.root, self.store)
            heartbeat = []
            self.root.after(0, lambda: heartbeat.append(True))
            self.root.update()
            self.assertTrue(heartbeat)
            self.assertTrue(window.loading)
            window.destroy()
            self.assertIsNone(window.poll_id)
            release.set()

    def test_history_controls_fit_small_window(self):
        self.app.history()
        window = self.app.history_window
        self.wait(window)
        window.geometry('480x640')
        self.root.update()
        for control in window.controls + [window.item_filter, window.previous, window.following]:
            self.assertTrue(control.winfo_ismapped())
            self.assertLessEqual(control.winfo_rootx() + control.winfo_width(), window.winfo_rootx() + window.winfo_width())
            self.assertLessEqual(control.winfo_rooty() + control.winfo_height(), window.winfo_rooty() + window.winfo_height())

    def test_library_date_picker_applies_selection_and_preserves_cancel(self):
        self.app.history()
        window = self.app.history_window
        self.wait(window)
        with patch('cardsclaim.desktop.date_picker.DatePickerDialog') as dialog:
            dialog.return_value.result = date(2024, 2, 29)
            window.start_date.open_calendar()
            self.assertEqual(window.start_date.get(), '2024-02-29')
            dialog.return_value.result = None
            window.start_date.open_calendar()
            self.assertEqual(window.start_date.get(), '2024-02-29')
