"""Native windows are opt-in so routine tests do not interrupt the desktop."""
import os
import unittest

requires_gui = unittest.skipUnless(
    os.environ.get('CARDSCLAIM_RUN_GUI_TESTS') == '1',
    '原生界面测试默认关闭；仅手动设置 CARDSCLAIM_RUN_GUI_TESTS=1 后运行',
)
