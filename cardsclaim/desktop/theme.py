"""Shared ttkbootstrap palette and library-managed interaction states."""
import tkinter as tk
import calendar

from ttkbootstrap import Style
from ttkbootstrap.localization import MessageCatalog
from ttkbootstrap.style import ThemeDefinition
from ttkbootstrap.themes.standard import STANDARD_THEMES

BG = '#F3F6F8'
INK = '#19332F'
MUTED = '#576D73'
ACCENT = '#007B65'


def apply_theme(root):
    # The library singleton outlives a destroyed Tcl interpreter. Reset only
    # that stale instance so sequential native GUI tests can create fresh roots.
    previous = Style.get_instance()
    if previous is not None and previous.master is not root:
        try:
            previous.master.winfo_exists()
        except tk.TclError:
            Style.instance = None
    style = Style()
    colors = dict(STANDARD_THEMES['flatly']['colors'])
    colors.update(primary=ACCENT, success='#15803D', secondary=MUTED,
                  fg=INK, selectbg=ACCENT, border='#DCE5E5', active='#E7F0ED')
    style.register_theme(ThemeDefinition(name='campus', colors=colors, mode='light'))
    style.theme_use('campus')
    root.option_add('*Font', ('Microsoft YaHei UI', 10))
    style.configure('TButton', font=('Microsoft YaHei UI', 10), padding=(16, 9))
    style.configure('TCheckbutton', font=('Microsoft YaHei UI', 10), padding=5)
    style.configure('Treeview', font=('Microsoft YaHei UI', 10),
                    rowheight=round(32 * float(root.tk.call('tk', 'scaling')) / (96 / 72)))
    style.configure('Treeview.Heading', font=('Microsoft YaHei UI', 10, 'bold'), padding=(10, 10))
    MessageCatalog.locale('zh_cn')
    # The bundled Chinese catalog omits the calendar's month/day labels.
    translations = [(calendar.month_name[month], f'{month}月') for month in range(1, 13)]
    translations.extend(zip(('Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa', 'Su'), '一二三四五六日'))
    MessageCatalog.set_many('zh_cn', *(text for pair in translations for text in pair))
    return style
