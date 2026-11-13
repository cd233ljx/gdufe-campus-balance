"""Application date value backed by ttkbootstrap's calendar popup."""
from ttkbootstrap import Button
from ttkbootstrap.dialogs import DatePickerDialog


class DatePicker(Button):
    def __init__(self, parent, value):
        super().__init__(parent, width=17, command=self.open_calendar, bootstyle='secondary-outline')
        self.set(value)

    def set(self, value):
        self.value = value
        self.configure(text=value.strftime('%Y年%m月%d日') + ' ▾')

    def get(self):
        return self.value.isoformat()

    def open_calendar(self):
        picker = DatePickerDialog(parent=self, title='选择日期', first_weekday=0,
                                  start_date=self.value, bootstyle='primary')
        if picker.result is not None:
            self.set(picker.result)
