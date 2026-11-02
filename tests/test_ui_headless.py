"""不顯示視窗的介面測試：主視窗一建立就 withdraw()，對話框全部用 mock 代替。"""

import os
import tempfile
import time
import tkinter as tk
import unittest
from unittest import mock

import pikepdf
from support import PROJECT  # noqa: F401
from test_pageops import make_pdf

import pdftool.ui as ui
import pdftool.ui_organizer as ui_organizer
from pdftool.settings import DEFAULTS


def _config():
    return {"ghostscript_path": "", "ghostscript_available": False, "ghostscript_source": None,
            "default_level": "recommended", "timeout_seconds": 60, "config_path": None, "warnings": [],
            "tesseract_path": "", "tessdata_dir": "", "ocr_languages": [], "ocr_available": False,
            "tesseract_bundled": False}


class HeadlessUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.root = ui.create_root()
        except tk.TclError as exc:
            raise unittest.SkipTest(f"沒有可用的 Tk：{exc}")
        cls.root.withdraw()
        cls.tmp = tempfile.TemporaryDirectory()
        cls.app = ui.PdfToolApp(cls.root, _config(), settings=dict(DEFAULTS),
                                settings_file=os.path.join(cls.tmp.name, "settings.json"))

    @classmethod
    def tearDownClass(cls):
        cls.root.destroy()
        cls.tmp.cleanup()

    def wait(self, busy, timeout=20):
        deadline = time.monotonic() + timeout
        while busy() and time.monotonic() < deadline:
            self.root.update()
            time.sleep(0.02)
        self.root.update()
        self.assertFalse(busy(), "背景工作逾時")

    def pdf(self, name, pages, start=1):
        return make_pdf(os.path.join(self.tmp.name, name), pages, start=start)

    def test_window_stays_hidden(self):
        self.assertEqual(self.root.state(), "withdrawn")

    def test_organizer_save_in_background(self):
        tab = self.app.organizer
        src = self.pdf("org.pdf", 3)
        tab.open_path(src)
        tab.selected = {0}
        tab._rotate(90)
        self.assertTrue(tab.dirty)
        dst = os.path.join(self.tmp.name, "org_整理.pdf")
        with mock.patch.object(ui_organizer.filedialog, "asksaveasfilename", return_value=dst):
            tab._save()
        self.assertTrue(tab._task.busy)
        self.assertEqual(str(tab._buttons["另存新檔…"].cget("state")), "disabled")
        self.wait(lambda: tab._task.busy)
        self.assertFalse(tab.dirty)
        self.assertTrue(tab.status_var.get().startswith("已儲存"))
        with pikepdf.open(dst) as pdf:
            self.assertEqual(len(pdf.pages), 3)
        tab._undo()
        self.assertTrue(tab.dirty)

    def test_organizer_save_error_shown(self):
        tab = self.app.organizer
        src = self.pdf("org2.pdf", 2)
        tab.open_path(src)
        dst = os.path.join(self.tmp.name, "missing_dir", "x.pdf")
        with mock.patch.object(ui_organizer.filedialog, "asksaveasfilename", return_value=dst), \
                mock.patch.object(ui_organizer.messagebox, "showerror") as showerror:
            tab._save()
            self.wait(lambda: tab._task.busy)
        showerror.assert_called_once()
        self.assertTrue(tab.status_var.get().startswith("無法儲存"))

    def test_page_tools_in_background(self):
        tab = self.app.page_tools
        src = self.pdf("tools.pdf", 4)
        tab.set_file(src)
        tab.op_var.set("remove")
        tab.pages_var.set("1-2")
        tab._sync_state()
        tab._run()
        self.assertEqual(str(tab.run_button.cget("state")), "disabled")
        self.wait(lambda: tab._task.busy)
        self.assertIn("已移除 2 頁", tab.result_var.get())
        self.assertEqual(str(tab.run_button.cget("state")), "normal")

    def test_page_tools_error_dialog(self):
        tab = self.app.page_tools
        tab.set_file(self.pdf("tools2.pdf", 2))
        tab.op_var.set("extract")
        tab.pages_var.set("9")
        with mock.patch("pdftool.ui_pagetools.messagebox.showerror") as showerror:
            tab._run()
            self.wait(lambda: tab._task.busy)
        showerror.assert_called_once()

    def test_merge_in_background_with_password(self):
        a = self.pdf("m1.pdf", 2)
        b = make_pdf(os.path.join(self.tmp.name, "m2.pdf"), 1, start=5, password="pw")
        self.app.file_list.delete(0, "end")
        self.app.file_list.insert("end", a, b)
        dst = os.path.join(self.tmp.name, "m_合併.pdf")
        asked = []
        with mock.patch.object(ui.filedialog, "asksaveasfilename", return_value=dst), \
                mock.patch.object(ui.simpledialog, "askstring", side_effect=lambda *a, **k: asked.append(1) or "pw"):
            self.app._start_merge()
            self.assertTrue(self.app._busy)
            self.wait(lambda: self.app._busy)
        self.assertEqual(asked, [1])
        with pikepdf.open(dst) as pdf:
            self.assertEqual(len(pdf.pages), 3)
        self.assertIn("已合併", self.app.status_var.get())


if __name__ == "__main__":
    unittest.main()
