"""Native chart integration with isolated history; never contacts the school."""
from datetime import datetime, timedelta
import tempfile
import threading
import time
import tkinter as tk
import unittest
from unittest.mock import patch

from cardsclaim.desktop.gui import DesktopWindow
from cardsclaim.desktop.electricity import load_analysis
from cardsclaim.desktop.model import TZ
from cardsclaim.desktop.store import DesktopStore
from test_electricity import config
from gui_test_support import requires_gui


@requires_gui
class ElectricityGuiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = DesktopStore(self.temp.name)
        self.cfg = config()
        self.store.write('account', {'token': 'synthetic', 'config': self.cfg})
        now = datetime.now(TZ)
        for i in range(169):
            stamp = now - timedelta(hours=168 - i)
            name = 'history-' + stamp.date().isoformat()
            entries = self.store.read(name, [])
            entries.append({'time': stamp.isoformat(), 'source': 'automatic', 'rows': [
                {'item': 'electricity', 'status': 'ok', 'unit': '度',
                 'amount': str(220 - i * .8 + (80 if i >= 100 else 0)), 'room': '测试宿舍'}]})
            self.store.write(name, entries)
        self.store.write('state', {'status': 'ok', 'last_success': now.isoformat(),
                                  'balances': {'electricity': {'amount': '165.6', 'unit': '度'}}})
        self.root = tk.Tk()
        self.errors = []
        self.app = DesktopWindow(self.root, self.store, autostart=False, tray=False)
        self.root.report_callback_exception = lambda *args: self.errors.append(args)

    def tearDown(self):
        self.app.closing = True
        self.app.network.close()
        for timer in self.root.tk.call('after', 'info'):
            self.root.tk.call('after', 'cancel', timer)
        self.root.destroy()
        self.assertEqual(self.errors, [])
        self.temp.cleanup()

    def wait(self):
        deadline = time.monotonic() + 8
        while self.app.electricity_panel.loading and time.monotonic() < deadline:
            self.root.update()
            time.sleep(.01)
        self.assertFalse(self.app.electricity_panel.loading)
        self.root.update()

    def test_home_chart_controls_refresh_hover_and_narrow_layout(self):
        self.wait()
        panel = self.app.electricity_panel
        self.assertAlmostEqual(panel.data['rate'], 19.2)
        self.assertTrue(panel.data['forecast'])
        self.assertTrue(panel.ax.has_data())
        panel.range_var.set('近 30 天')
        panel.range_box.event_generate('<<ComboboxSelected>>')
        self.wait()
        self.assertEqual(panel.data['days'], 30)
        panel.window_var.set('统计近 1 天')
        panel.window_box.event_generate('<<ComboboxSelected>>')
        self.wait()
        self.assertEqual(panel.data['window_days'], 1)
        for width in (480, 800, 1100):
            self.root.geometry(f'{width}x720')
            self.root.update()
            self.assertEqual(self.app.body_scroll.canvas.xview(), (0, 1))
        from matplotlib.backend_bases import MouseEvent
        point = panel.visible_points[-10]
        from matplotlib.dates import date2num
        x, y = panel.ax.transData.transform((date2num(point.time), point.amount))
        panel.hover(MouseEvent('motion_notify_event', panel.canvas, x, y))
        self.assertIn(f'{point.amount:g}', panel.hint.get())
        # A changed reminder threshold is immediately reflected in the chart.
        self.cfg['thresholds']['electricity'] = '30'
        self.store.write('account', {'token': 'synthetic', 'config': self.cfg})
        self.app.render_state()
        self.wait()
        self.assertEqual(panel.data['threshold'], 30)

    def test_close_while_worker_runs_and_reopen(self):
        self.wait()
        release = threading.Event()

        def delayed(*args, **kwargs):
            release.wait(3)
            return load_analysis(*args, **kwargs)

        with patch('cardsclaim.desktop.electricity_view.load_analysis', side_effect=delayed):
            old = self.app.electricity_panel
            old.refresh(self.cfg, {}, force=True)
            self.root.update()
            self.assertTrue(old.loading)
            self.app.setup()
            self.assertTrue(old.closed)
            self.assertIsNone(old.poll_id)
            release.set()
        self.app.dashboard()
        self.wait()
        self.assertTrue(self.app.electricity_panel.ax.has_data())

    def test_read_error_clears_old_forecast(self):
        self.wait()
        panel = self.app.electricity_panel
        with patch('cardsclaim.desktop.electricity_view.load_analysis', side_effect=OSError):
            panel.refresh(self.cfg, {}, force=True)
            self.wait()
        self.assertIsNone(panel.data)
        self.assertEqual([value.get() for value in panel.values], ['—', '—', '—'])
        self.assertIn('无法读取', panel.hint.get())
