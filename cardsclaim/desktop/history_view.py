"""Responsive history table with library widgets and non-blocking disk reads."""
from datetime import datetime, timedelta
import queue
import threading
import tkinter as tk

import ttkbootstrap as ttk

from ..common import ITEMS
from .date_picker import DatePicker
from .history import HistoryReader, query_range
from .layout import FlowFrame, fit_window
from .model import TZ
from .theme import MUTED

NAMES = {'electricity': '宿舍电量', 'tap_water': '自来水', 'liwang': '力王热水'}
STATUSES = {'ok': '成功', 'auth': '登录失效', 'network': '网络失败',
            'business': '查询被拒绝', 'parse': '格式异常', 'not_queried': '未查询'}


class HistoryWindow(tk.Toplevel):
    def __init__(self, parent, store):
        super().__init__(parent)
        self.title('查询历史 · 广财校园工具箱')
        self.store, self.reader = store, HistoryReader(store)
        self.results = queue.Queue()
        self.loading = False
        self.poll_id = None
        self.page, self.total = 0, 0
        self.applied = None
        self.controls = []
        self.bind('<Destroy>', self.cleanup, add='+')
        self.bind('<Escape>', lambda _: self.destroy())
        panel = ttk.Frame(self, padding=20)
        panel.pack(fill='both', expand=True)
        ttk.Label(panel, text='查询历史', font=('Microsoft YaHei UI', 20, 'bold')).pack(anchor='w')
        filters = FlowFrame(panel, bg='white')
        filters.pack(fill='x', pady=(18, 12))
        today = datetime.now(TZ).date()
        for label, value, name in [('开始日期', today - timedelta(days=6), 'start_date'),
                                   ('结束日期', today, 'end_date')]:
            group = ttk.Frame(filters)
            ttk.Label(group, text=label, foreground=MUTED).pack(anchor='w', pady=(0, 6))
            picker = DatePicker(group, value)
            picker.pack()
            setattr(self, name, picker)
            self.controls.append(picker)
            filters.add(group)
        group = ttk.Frame(filters)
        ttk.Label(group, text='查询项目', foreground=MUTED).pack(anchor='w', pady=(0, 6))
        self.selected_item = tk.StringVar(value='全部项目')
        self.options = {'全部项目': None, **{NAMES[item]: item for item in ITEMS}}
        self.item_filter = ttk.Combobox(group, textvariable=self.selected_item, state='readonly',
                                       values=list(self.options), width=16)
        self.item_filter.pack(ipady=3)
        self.item_filter.bind('<<ComboboxSelected>>', lambda _: self.load())
        filters.add(group)
        shortcuts = FlowFrame(panel, bg='white')
        shortcuts.pack(fill='x', pady=(0, 12))
        for label, days in [('今天', 1), ('近 7 天', 7), ('近 30 天', 30)]:
            button = ttk.Button(shortcuts, text=label, bootstyle='secondary-outline',
                                command=lambda days=days: self.quick(days))
            shortcuts.add(button)
            self.controls.append(button)
        search = ttk.Button(shortcuts, text='查询范围', command=self.load, bootstyle='primary')
        shortcuts.add(search)
        self.controls.append(search)
        progress_slot = ttk.Frame(panel, height=4)
        progress_slot.pack(fill='x', pady=(0, 10))
        progress_slot.pack_propagate(False)
        self.progress = ttk.Progressbar(progress_slot, mode='indeterminate', bootstyle='primary')
        bottom = ttk.Frame(panel)
        bottom.pack(side='bottom', fill='x', pady=(12, 0))
        self.summary = tk.StringVar(value='正在读取…')
        ttk.Label(bottom, textvariable=self.summary).pack(anchor='w')
        pagination = ttk.Frame(bottom)
        pagination.pack(fill='x', pady=(8, 0))
        self.previous = ttk.Button(pagination, text='上一页', bootstyle='secondary-outline',
                                   command=lambda: self.load(self.page - 1, True))
        self.previous.pack(side='left')
        self.following = ttk.Button(pagination, text='下一页', bootstyle='secondary-outline',
                                    command=lambda: self.load(self.page + 1, True))
        self.following.pack(side='left', padx=8)
        note = ttk.Label(bottom, text='北京时间 · 余额变化含充值，不等同于消费账单。', foreground=MUTED)
        note.pack(anchor='w', pady=(10, 0))
        bottom.bind('<Configure>', lambda event: note.configure(wraplength=max(120, event.width)))
        frame = ttk.Frame(panel)
        frame.pack(fill='both', expand=True)
        columns = ('time', 'source', 'item', 'room', 'status', 'amount', 'change', 'previous')
        self.tree = ttk.Treeview(frame, columns=columns, show='headings', height=8, bootstyle='primary')
        scale = float(self.tk.call('tk', 'scaling')) / (96 / 72)
        for key, title, width in zip(columns,
                ['查询时间', '来源', '项目', '房间 / 账户', '结果', '余额', '余额变化', '对比查询时间'],
                [190, 90, 110, 180, 110, 110, 110, 190]):
            self.tree.heading(key, text=title)
            self.tree.column(key, width=round(width * scale), minwidth=60, stretch=False,
                             anchor='e' if key in ('amount', 'change') else 'w')
        self.tree.tag_configure('alternate', background='#F3F7F6')
        self.tree.tag_configure('failed', foreground='#A33627')
        vertical = ttk.Scrollbar(frame, orient='vertical', command=self.tree.yview)
        horizontal = ttk.Scrollbar(frame, orient='horizontal', command=self.tree.xview)
        self.tree.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        self.tree.grid(row=0, column=0, sticky='nsew')
        vertical.grid(row=0, column=1, sticky='ns')
        horizontal.grid(row=1, column=0, sticky='ew')
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        self.empty = ttk.Label(self.tree, text='暂无匹配记录', foreground=MUTED)
        fit_window(self, 1080, 700)
        self.load()

    def quick(self, days):
        today = datetime.now(TZ).date()
        self.start_date.set(today - timedelta(days=days - 1))
        self.end_date.set(today)
        self.load()

    def load(self, page=0, paginate=False):
        if self.loading:
            return
        selected = self.applied if paginate else (
            self.start_date.get(), self.end_date.get(), self.options[self.selected_item.get()])
        self.loading = True
        self.summary.set('正在读取…')
        self.progress.pack(fill='both', expand=True)
        self.progress.start(20)
        self.empty.place_forget()
        for control in self.controls + [self.item_filter, self.previous, self.following]:
            control.configure(state='disabled')
        store, reader, results = self.store, self.reader, self.results

        def worker():
            try:
                start, end, item = selected
                records, total = query_range(store, start, end, page=page, item=item, reader=reader)
                actual_page = min(page, max(0, (total - 1) // 100))
                if actual_page != page:
                    records, total = query_range(store, start, end, page=actual_page,
                                                item=item, reader=reader)
                results.put((selected, actual_page, records, total, None))
            except ValueError as error:
                results.put((selected, page, [], 0, str(error)))
            except Exception:
                results.put((selected, page, [], 0, '历史记录读取失败，请稍后重试。'))

        threading.Thread(target=worker, daemon=True).start()
        self.poll_id = self.after(25, self.poll)

    def poll(self):
        self.poll_id = None
        try:
            selected, page, records, total, error = self.results.get_nowait()
        except queue.Empty:
            self.poll_id = self.after(25, self.poll)
            return
        self.loading = False
        self.progress.stop()
        self.progress.pack_forget()
        for control in self.controls:
            control.configure(state='normal')
        self.item_filter.configure(state='readonly')
        if error:
            self.summary.set(error)
        else:
            self.applied, self.page, self.total = selected, page, total
            self.tree.delete(*self.tree.get_children())
            index = 0
            for entry in records:
                for row in entry['rows']:
                    change = row.get('change')
                    tags = (('alternate',) if index % 2 else ()) + (('failed',) if row['status'] != 'ok' else ())
                    self.tree.insert('', 'end', tags=tags, values=(entry['time'][:19].replace('T', ' '),
                        {'manual': '手动', 'automatic': '自动', 'login': '登录验证'}.get(entry['source'], entry['source']),
                        NAMES[row['item']], row['room'], STATUSES.get(row['status'], row['status']),
                        f"{row['amount']} {row['unit']}" if 'amount' in row else '—',
                        f"{change} {row['unit']}" if change is not None else '—',
                        row.get('previous_time', '')[:19].replace('T', ' ') or '—'))
                    index += 1
            self.tree.yview_moveto(0)
            self.summary.set(f'共 {total} 次查询 · 第 {page + 1} / {max(1, (total + 99) // 100)} 页')
            if not total:
                self.empty.place(relx=.5, rely=.5, anchor='center')
        self.previous.configure(state='normal' if self.page > 0 else 'disabled')
        self.following.configure(state='normal' if (self.page + 1) * 100 < self.total else 'disabled')

    def cleanup(self, event):
        if event.widget is self and self.poll_id is not None:
            self.after_cancel(self.poll_id)
            self.poll_id = None

    def destroy(self):
        self.progress.stop()
        super().destroy()
