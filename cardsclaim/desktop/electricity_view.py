"""Home-page electricity chart backed by the local encrypted history."""
from bisect import bisect_left
import copy
from datetime import datetime
import queue
import threading
import tkinter as tk

import ttkbootstrap as ttk
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.dates import AutoDateLocator, DateFormatter, date2num
from matplotlib.figure import Figure
from matplotlib.font_manager import FontProperties
from matplotlib.ticker import MaxNLocator

from .electricity import load_analysis
from .history import HistoryReader
from .layout import FlowFrame
from .model import TZ
from .theme import ACCENT, INK, MUTED


class ElectricityPanel(tk.Frame):
    def __init__(self, parent, store):
        super().__init__(parent, bg='white', padx=16, pady=16)
        self.store, self.reader = store, HistoryReader(store)
        self.results = queue.Queue()
        self.loading, self.closed = False, False
        self.poll_id = None
        self.request = self.applied = None
        self.data = None
        self.cfg = {}
        self.state = {}
        self.font = FontProperties(family='Microsoft YaHei', size=9)
        scale = float(self.tk.call('tk', 'scaling')) / (96 / 72)
        title = tk.Frame(self, bg='white')
        title.pack(fill='x')
        tk.Label(title, text='用电趋势', bg='white', fg=INK,
                 font=('Microsoft YaHei UI', 15, 'bold')).pack(side='left')
        self.progress = ttk.Progressbar(title, mode='indeterminate', length=65)
        options = FlowFrame(self, bg='white')
        options.pack(fill='x', pady=(10, 12))
        self.range_var = tk.StringVar(value='近 7 天')
        self.range_box = ttk.Combobox(options, textvariable=self.range_var, state='readonly',
                                      values=['近 7 天', '近 30 天', '近 90 天'], width=10)
        options.add(self.range_box)
        self.window_var = tk.StringVar(value='统计近 3 天')
        self.window_box = ttk.Combobox(options, textvariable=self.window_var, state='readonly',
                                       values=['统计近 1 天', '统计近 3 天', '统计近 7 天'], width=17)
        options.add(self.window_box)
        for control in (self.range_box, self.window_box):
            control.bind('<<ComboboxSelected>>', lambda _: self.refresh(self.cfg, self.state, force=True))
        stats = FlowFrame(self, bg='white')
        stats.pack(fill='x', pady=(0, 10))
        self.values, self.titles = [], []
        for title_text in ('日均下降', '24 小时后预计', '3 天后预计'):
            group = tk.Frame(stats, bg='white', padx=0, pady=4)
            name = tk.StringVar(value=title_text)
            value = tk.StringVar(value='—')
            tk.Label(group, textvariable=name, fg=MUTED, bg='white',
                     font=('Microsoft YaHei UI', 9)).pack(anchor='w')
            tk.Label(group, textvariable=value, fg=INK, bg='white', width=12, anchor='w',
                     font=('Microsoft YaHei UI', 16, 'bold')).pack(anchor='w', pady=(4, 0))
            stats.add(group)
            self.values.append(value)
            self.titles.append(name)
        self.chart_frame = tk.Frame(self, bg='white', height=round(225 * scale))
        self.chart_frame.pack(fill='x')
        self.chart_frame.pack_propagate(False)
        self.figure = Figure(figsize=(6, 2.25), dpi=96 * scale, facecolor='white')
        self.ax = self.figure.add_subplot(111)
        self.canvas = FigureCanvasTkAgg(self.figure, master=self.chart_frame)
        self.canvas.get_tk_widget().configure(width=1, highlightthickness=0)
        self.canvas.get_tk_widget().pack(fill='both', expand=True)
        stats.pack_forget()
        stats.pack(fill='x', pady=(6, 0), after=self.chart_frame)
        self.hover_id = self.canvas.mpl_connect('motion_notify_event', self.hover)
        self.resize_id = self.canvas.mpl_connect('resize_event', self.resize_chart)
        self.hint = tk.StringVar(value='正在读取本机历史…')
        self.note = tk.StringVar()
        for variable in (self.hint, self.note):
            label = tk.Label(self, textvariable=variable, bg='white', fg=MUTED,
                             font=('Microsoft YaHei UI', 9), anchor='w', justify='left')
            label.pack(fill='x', pady=(5, 0))
            self.bind('<Configure>', lambda event, label=label:
                      label.configure(wraplength=max(100, event.width - 32)), add='+')
        self.bind('<Destroy>', self.cleanup, add='+')
        self.draw_empty('正在读取…')

    def refresh(self, cfg, state, *, force=False):
        if self.closed:
            return
        self.cfg, self.state = copy.deepcopy(cfg), copy.deepcopy(state)
        days = int(self.range_var.get().split()[1])
        window = int(self.window_var.get().split()[1])
        # Minute refresh also expires a forecast when a stopped monitor goes stale.
        now = datetime.now(TZ)
        self.request = (cfg, state.get('last_attempt'), state.get('last_success'),
                        now.strftime('%Y-%m-%d %H:%M'), days, window)
        if force:
            self.applied = None
        if self.loading or self.request == self.applied:
            return
        self.loading = True
        self.progress.pack(side='right')
        self.progress.start(20)
        selected = copy.deepcopy(self.request)
        store, reader, results = self.store, self.reader, self.results

        def worker():
            try:
                result = load_analysis(store, selected[0], now=now, days=days,
                                       window_days=window, reader=reader)
                results.put((selected, result, None))
            except Exception:
                results.put((selected, None, '历史暂时无法读取，请稍后刷新。'))

        threading.Thread(target=worker, daemon=True).start()
        self.poll_id = self.after(30, self.poll)

    def poll(self):
        self.poll_id = None
        try:
            selected, result, error = self.results.get_nowait()
        except queue.Empty:
            self.poll_id = self.after(30, self.poll)
            return
        self.loading = False
        self.progress.stop()
        self.progress.pack_forget()
        self.applied = selected
        if selected != self.request:
            self.refresh(self.cfg, self.state)
            return
        if error:
            self.data = None
            for value in self.values:
                value.set('—')
            self.draw_empty('暂时无法绘图')
            self.hint.set(error)
            self.note.set('')
        else:
            self.data = result
            self.render()

    def style_axes(self):
        self.ax.set_facecolor('white')
        for side in ('top', 'right', 'left'):
            self.ax.spines[side].set_visible(False)
        self.ax.spines['bottom'].set_color('#DBE5E6')
        self.ax.grid(axis='y', color='#EBF0F1', linewidth=.8)
        self.ax.set_axisbelow(True)
        self.ax.tick_params(axis='both', colors=MUTED, labelsize=8, length=0, pad=7)
        self.ax.yaxis.set_major_locator(MaxNLocator(nbins=4, min_n_ticks=2))
        self.ax.xaxis.set_major_locator(AutoDateLocator(tz=TZ, minticks=3, maxticks=5))
        self.ax.xaxis.set_major_formatter(DateFormatter('%m/%d', tz=TZ))
        self.resize_chart()

    def resize_chart(self, _event=None):
        width = max(1, self.figure.get_figwidth())
        columns = 4 if width > 5.5 else 2
        for legend in self.figure.legends[:]:
            legend.remove()
        handles, labels = self.ax.get_legend_handles_labels()
        rows = max(1, (len(labels) + columns - 1) // columns)
        if labels:
            self.figure.legend(handles, labels, loc='upper center', ncols=columns,
                               prop=self.font, frameon=False, labelcolor=MUTED,
                               handlelength=1.4, columnspacing=1)
        self.figure.subplots_adjust(left=min(.25, .55 / width), right=.98, bottom=.21,
                                    top=.89 - .10 * rows)

    def draw_empty(self, text):
        for legend in self.figure.legends[:]:
            legend.remove()
        self.ax.clear()
        self.ax.set_axis_off()
        self.ax.text(.5, .5, text, transform=self.ax.transAxes, ha='center',
                     va='center', fontproperties=self.font, color=MUTED)
        self.canvas.draw_idle()

    def render(self):
        data = self.data
        rate, latest = data['rate'], data['latest']
        self.titles[0].set(f"近 {data['window_days']} 天日均下降")
        self.values[0].set('—' if rate is None else f'{rate:.1f} 度 / 天')
        self.values[1].set('—' if data['tomorrow'] is None else f"{data['tomorrow']:.1f} 度")
        threshold = data['threshold']
        crossing = data['crossing']
        self.values[2].set('—' if data['three_day'] is None else f"{data['three_day']:.1f} 度")
        points = [point for point in data['points'] if point.time >= data['display_start']]
        self.visible_points = points
        self.point_times = [date2num(point.time) for point in points]
        if not points:
            self.draw_empty('这段时间暂无电量记录')
        else:
            for legend in self.figure.legends[:]:
                legend.remove()
            self.ax.clear()
            self.ax.set_axis_on()
            self.style_axes()
            xs, ys, suspect_x, suspect_y, rise_x, rise_y = [], [], [], [], [], []
            for pair in data['intervals']:
                if pair.start.time < data['display_start']:
                    continue
                if pair.kind == 'normal' and pair.hours <= 6:
                    xs.extend([date2num(pair.start.time), date2num(pair.end.time), float('nan')])
                    ys.extend([pair.start.amount, pair.end.amount, float('nan')])
                elif pair.kind == 'suspect':
                    suspect_x.append(date2num(pair.end.time))
                    suspect_y.append(pair.end.amount)
                elif pair.kind == 'rise':
                    rise_x.append(date2num(pair.end.time))
                    rise_y.append(pair.end.amount)
            self.ax.plot(xs, ys, color=ACCENT, linewidth=1.6)
            self.ax.scatter(self.point_times, [p.amount for p in points], color=ACCENT,
                            s=7, alpha=.65, linewidths=0, label='历史余额')
            if rise_x:
                self.ax.scatter(rise_x, rise_y, s=26, color='#3876AA', marker='^', label='余额上涨')
            if suspect_x:
                self.ax.scatter(suspect_x, suspect_y, s=18, color='#B67B24', marker='x', label='待确认')
            if data['forecast']:
                left, right = data['forecast'][0], data['forecast'][-1]
                self.ax.axvspan(date2num(left.time), date2num(right.time), color=ACCENT, alpha=.04)
                self.ax.plot([point.time for point in data['forecast']],
                             [point.amount for point in data['forecast']],
                             color=ACCENT, linestyle=(0, (4, 3)), linewidth=1.6, label='趋势估计')
            if threshold is not None:
                self.ax.axhline(threshold, color='#B67B24', linewidth=1, linestyle=':', label='提醒线')
            self.ax.set_ylim(bottom=0)
            end = max(data['now'], data['forecast'][-1].time) if data['forecast'] else data['now']
            self.ax.set_xlim(data['display_start'], end)
            self.resize_chart()
            self.canvas.draw_idle()
        self.default_hint = (f'最近记录 {latest.time:%m/%d %H:%M} · {latest.amount:g} 度'
                             if latest else '查询电量后，曲线会出现在这里。')
        self.hint.set(self.default_hint)
        if data['reason']:
            self.note.set(data['reason'])
        else:
            days = {'mean_1d': 1, 'mean_3d': 3, 'mean_7d': 7}[data['prediction_method']]
            basis = (f'近 1 天记录不足，按近 {days} 天均速估计。' if data['forecast_fallback']
                     else '按近 1 天平均下降速度估计。')
            safety = (' 已到提醒线。' if crossing and crossing <= latest.time else
                      f' 预计 {crossing:%m/%d} 到达 {threshold:g} 度提醒线。' if crossing else
                      f' 未来 3 天预计高于 {threshold:g} 度提醒线。' if threshold is not None else '')
            self.note.set(basis + '以最近记录为起点，假设不再充值。' + safety)

    def hover(self, event):
        if not self.data or not getattr(self, 'point_times', []):
            return
        if event.inaxes is not self.ax or event.xdata is None:
            self.hint.set(self.default_hint)
            return
        index = bisect_left(self.point_times, event.xdata)
        candidates = [i for i in (index - 1, index) if 0 <= i < len(self.point_times)]
        index = min(candidates, key=lambda i: abs(self.point_times[i] - event.xdata))
        point = self.visible_points[index]
        pixel = self.ax.transData.transform((self.point_times[index], point.amount))[0]
        self.hint.set(f'{point.time:%m/%d %H:%M} · {point.amount:g} 度'
                      if abs(pixel - event.x) < 18 else self.default_hint)

    def cleanup(self, event):
        if event.widget is not self:
            return
        self.closed = True
        if self.poll_id is not None:
            self.after_cancel(self.poll_id)
            self.poll_id = None
        if self.progress.winfo_exists():
            self.progress.stop()
        self.canvas.mpl_disconnect(self.hover_id)
        self.canvas.mpl_disconnect(self.resize_id)
        # TkAgg schedules idle draws; cancel them before the Tcl commands vanish.
        for attribute in ('_idle_draw_id', '_event_loop_id'):
            pending = getattr(self.canvas, attribute, None)
            if pending:
                try:
                    self.after_cancel(pending)
                except tk.TclError:
                    pass
                setattr(self.canvas, attribute, None)
        self.figure.clear()
