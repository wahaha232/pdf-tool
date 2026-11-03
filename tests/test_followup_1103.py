"""11-03 追加修正：無效 PDF、只剩空白頁、結果表格操作、縮圖進度與資源回收、等待密碼。"""

import os
import tempfile
import threading
import time
import tkinter as tk
import unittest
from unittest import mock

import pikepdf
from support import PROJECT  # noqa: F401
from test_pageops import make_pdf

import pdftool.ui as ui
import pdftool.ui_results as ui_results
from pdftool.batch import BatchRunner
from pdftool.compress import compress_pdf
from pdftool.gsfind import find_ghostscript
from pdftool.pdfops import PdfToolError, ensure_pdf_file, has_visible_content
from pdftool.repair import _repair_with_ghostscript, repair_pdf
from pdftool.settings import DEFAULTS

GS = find_ghostscript()


def _write(folder, name, data):
    path = os.path.join(folder, name)
    with open(path, "wb") as fh:
        fh.write(data)
    return path


class InvalidPdfTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = self.tmp.name

    def test_ensure_pdf_file(self):
        with self.assertRaisesRegex(PdfToolError, "空的"):
            ensure_pdf_file(_write(self.dir, "zero.pdf", b""))
        with self.assertRaisesRegex(PdfToolError, "檔頭"):
            ensure_pdf_file(_write(self.dir, "text.pdf", b"hello, not a pdf"))
        ensure_pdf_file(make_pdf(os.path.join(self.dir, "ok.pdf"), 1))  # 不拋例外

    def test_has_visible_content(self):
        blank = pikepdf.new()
        blank.add_blank_page()
        self.assertFalse(has_visible_content(blank))
        with pikepdf.open(os.path.join(PROJECT, "testdata", "plain.pdf")) as pdf:
            self.assertTrue(has_visible_content(pdf))

    def test_repair_empty_file_fails_without_output(self):
        # 以前：Ghostscript 把 0 位元組的檔案「修復」成一頁空白並回報成功
        src = _write(self.dir, "zero.pdf", b"")
        dst = os.path.join(self.dir, "out.pdf")
        with self.assertRaisesRegex(PdfToolError, "空的"):
            repair_pdf(src, dst, gs_exe=GS)
        self.assertFalse(os.path.exists(dst))

    @unittest.skipUnless(GS, "需要 Ghostscript")
    def test_ghostscript_blank_output_is_failure(self):
        blank = pikepdf.new()
        blank.add_blank_page()
        src = os.path.join(self.dir, "blank.pdf")
        blank.save(src)
        dst = os.path.join(self.dir, "out.pdf")
        with self.assertRaisesRegex(PdfToolError, "空白頁"):
            _repair_with_ghostscript(src, dst, GS, 60, "qpdf 無法開啟")
        self.assertFalse(os.path.exists(dst))
        self.assertFalse(os.path.exists(dst + ".part"))

    @unittest.skipUnless(GS, "需要 Ghostscript")
    def test_compress_empty_file_reports_invalid(self):
        src = _write(self.dir, "zero.pdf", b"")
        with self.assertRaisesRegex(PdfToolError, "不是有效的 PDF"):
            compress_pdf(src, os.path.join(self.dir, "out.pdf"), "recommended", GS, timeout=60)
        events = []
        summary = BatchRunner({"ghostscript_path": GS, "timeout_seconds": 60}, threading.Event(),
                              events.append).run("compress", [src], level="recommended")
        self.assertEqual(summary["failed"], 1)
        self.assertEqual(summary.get("unchanged", 0), 0)  # 以前誤報成「未變小，保留原檔」
        row = [e[1] for e in events if e[0] == "row"][0]
        self.assertIn("不是有效的 PDF", row["message"])


def _config():
    return {"ghostscript_path": "", "ghostscript_available": False, "ghostscript_source": None,
            "default_level": "recommended", "timeout_seconds": 60, "config_path": None, "warnings": [],
            "tesseract_path": "", "tessdata_dir": "", "ocr_languages": [], "ocr_available": False,
            "tesseract_bundled": False}


class HeadlessFollowupTests(unittest.TestCase):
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

    def setUp(self):
        self.app._cancel.clear()

    # ---- C：結果表格 ----
    def test_result_row_open_folder_and_copy(self):
        out = make_pdf(os.path.join(self.tmp.name, "a_compressed.pdf"), 1)
        src = make_pdf(os.path.join(self.tmp.name, "a.pdf"), 1)
        item = self.app.results.add(("a.pdf", "壓縮", "", "", "", "", "成功"), "ok", output=out, source=src)
        self.assertEqual(self.app.results.target(item), (out, True))
        with mock.patch.object(ui_results.os, "startfile", create=True) as startfile:
            self.app.results.menu_action("open", item)
        startfile.assert_called_once_with(out)
        with mock.patch.object(ui_results.subprocess, "Popen") as popen:
            self.app.results.menu_action("folder", item)
        self.assertIn("/select,", popen.call_args[0][0])
        self.assertIn(os.path.normpath(out), popen.call_args[0][0])
        self.app.results.menu_action("copy", item)
        self.assertEqual(self.root.clipboard_get(), os.path.normpath(out))

    def test_failed_row_falls_back_to_source(self):
        src = make_pdf(os.path.join(self.tmp.name, "b.pdf"), 1)
        item = self.app.results.add(("b.pdf", "壓縮", "", "", "", "", "失敗"), "fail", output=None, source=src)
        self.assertEqual(self.app.results.target(item), (src, False))
        gone = self.app.results.add(("x.pdf",) + ("",) * 6, "fail", output=None,
                                        source=os.path.join(self.tmp.name, "missing.pdf"))
        self.assertEqual(self.app.results.target(gone), (None, False))

    # ---- D、E：頁面整理的縮圖 ----
    def test_open_new_file_resets_thumbnails(self):
        org = self.app.organizer
        first = make_pdf(os.path.join(self.tmp.name, "first.pdf"), 3)
        second = make_pdf(os.path.join(self.tmp.name, "second.pdf"), 2)
        org.open_path(first)
        generation = org._generation
        org._images[("stale", 0, 0)] = object()
        org._requests.put((generation, ("stale", 1, 0), None))
        org.open_path(second)
        self.assertEqual(org._generation, generation + 1)
        self.assertNotIn(("stale", 0, 0), org._images)
        # 舊世代的請求都被清掉，剩下的都是新檔的
        leftovers = []
        while not org._requests.empty():
            leftovers.append(org._requests.get_nowait())
        self.assertTrue(all(g == org._generation for g, _, _ in leftovers))

    def test_thumbnail_progress_text(self):
        org = self.app.organizer
        path = make_pdf(os.path.join(self.tmp.name, "progress.pdf"), 4)
        org.open_path(path)
        keys = [(p.source, p.index, p.rotation) for p in org.org.pages]
        org._images = {keys[0]: object()}
        org._failed = {keys[1]}
        org._update_thumb_progress()
        self.assertEqual(org.thumb_var.get(), "正在產生縮圖（2/4）…")
        org._images = {k: object() for k in (keys[0], keys[2], keys[3])}  # 第 2 頁畫不出來，其餘完成
        org._update_thumb_progress()
        self.assertEqual(org.thumb_var.get(), "1 頁的縮圖無法產生")
        org._images = {k: object() for k in keys}
        org._failed = set()
        org._update_thumb_progress()
        self.assertEqual(org.thumb_var.get(), "")

    def test_prune_keeps_only_current_pages(self):
        org = self.app.organizer
        path = make_pdf(os.path.join(self.tmp.name, "prune.pdf"), 1)
        org.open_path(path)
        current = (org.org.pages[0].source, 0, 0)
        org._images = {current: object(), **{(f"old{i}", 0, 0): object() for i in range(5)}}
        org._prune_thumbnails()
        self.assertEqual(set(org._images), {current})

    # ---- F：等待密碼 ----
    def test_ask_password_returns_when_cancelled(self):
        self.app._cancel.set()
        started = time.monotonic()
        result = []
        worker = threading.Thread(target=lambda: result.append(self.app._ask_password("x.pdf")))
        worker.start()
        worker.join(timeout=5)
        self.assertFalse(worker.is_alive())
        self.assertEqual(result, [None])
        self.assertLess(time.monotonic() - started, 3)
        # 佇列裡那個過期的請求：主執行緒處理時直接放行，不跳對話框
        with mock.patch.object(ui.simpledialog, "askstring") as ask:
            while not self.app._queue.empty():
                self.app._handle(self.app._queue.get_nowait())
        ask.assert_not_called()

    def test_ask_password_has_no_fixed_timeout(self):
        result = []
        worker = threading.Thread(target=lambda: result.append(self.app._ask_password("y.pdf")))
        worker.start()
        message = self.app._queue.get(timeout=5)
        self.assertEqual(message[0], "password")
        time.sleep(0.5)  # 使用者還在輸入：背景工作要繼續等，不能自己放棄
        self.assertTrue(worker.is_alive())
        message[2]["password"] = "secret"
        message[3].set()
        worker.join(timeout=5)
        self.assertEqual(result, ["secret"])


if __name__ == "__main__":
    unittest.main()
