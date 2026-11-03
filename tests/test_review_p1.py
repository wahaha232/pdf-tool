"""2026-10-29 審查 P1：功能與使用體驗。介面相關的部分用假的物件測試，不建立視窗。"""

import os
import queue
import shutil
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

import pikepdf
from support import ensure_testdata
from test_pageops import make_pdf

import pdftool.batch as batch_module
from pdftool.batch import BatchRunner
from pdftool.organizer import Organizer, PageRef
from pdftool.paths import expand_pdf_paths, is_output_file
from pdftool.pdfops import OperationCancelled
from pdftool.proc import ProcessCancelled, run_process
from pdftool.render import Renderer


class _Tmp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)


# ---- 6. 縮圖不鎖檔、失敗不重試 ------------------------------------------------
class ThumbnailTests(_Tmp):
    def test_thumbnail_does_not_lock_file(self):
        path = make_pdf(os.path.join(self.tmp.name, "a.pdf"), 2)
        renderer = Renderer()
        try:
            renderer.thumbnail(path, 0, max_size=50)
            os.remove(path)  # 以前會 WinError 32（檔案仍被 pdfium 開著）
        finally:
            renderer.close()
        self.assertFalse(os.path.exists(path))

    def test_failed_thumbnail_marked_and_not_requested_again(self):
        from pdftool.ui_organizer import OrganizerTab

        page = PageRef(os.path.join(self.tmp.name, "gone.pdf"), 0)
        key = (page.source, page.index, page.rotation)
        fake = types.SimpleNamespace(
            _pending={key}, _failed=set(), _images={}, _results=queue.Queue(), _requests=queue.Queue(),
            _drag=None, _redraw=mock.Mock(), frame=types.SimpleNamespace(after=lambda ms, fn: None),
            org=Organizer(), _collect_thumbnails=None, _generation=0,
            thumb_var=mock.Mock(get=lambda: ""), _update_thumb_progress=mock.Mock(),
        )
        fake._results.put((0, key, None))
        OrganizerTab._collect_thumbnails(fake)
        self.assertIn(key, fake._failed)
        fake._redraw.assert_called()
        OrganizerTab._request(fake, page)
        self.assertTrue(fake._requests.empty())


# ---- 7. 背景執行 -------------------------------------------------------------
class _FakeWidget:
    def __init__(self):
        self.calls = []

    def after(self, ms, fn):
        self.calls.append(fn)

    def run_pending(self, limit=200):
        for _ in range(limit):
            if not self.calls:
                return
            fn = self.calls.pop(0)
            time.sleep(0.01)
            fn()


class BackgroundTaskTests(unittest.TestCase):
    def test_work_runs_off_main_thread_and_result_returns_on_main(self):
        from pdftool.ui_async import BackgroundTask

        widget = _FakeWidget()
        task = BackgroundTask(widget)
        seen = {}
        main = threading.get_ident()

        def work():
            seen["worker"] = threading.get_ident()
            seen["asked"] = task.call_in_main(lambda: threading.get_ident())
            return 42

        task.start(work, on_done=lambda r: seen.update(done=r, done_thread=threading.get_ident()),
                   on_error=lambda e: seen.update(error=e))
        self.assertTrue(task.busy)
        widget.run_pending()
        self.assertFalse(task.busy)
        self.assertEqual(seen["done"], 42)
        self.assertNotEqual(seen["worker"], main)
        self.assertEqual(seen["asked"], main)  # 密碼詢問回到主執行緒
        self.assertEqual(seen["done_thread"], main)

    def test_error_reported(self):
        from pdftool.ui_async import BackgroundTask

        widget = _FakeWidget()
        task = BackgroundTask(widget)
        errors = []
        task.start(lambda: 1 / 0, on_done=lambda r: None, on_error=errors.append)
        widget.run_pending()
        self.assertIsInstance(errors[0], ZeroDivisionError)
        self.assertFalse(task.busy)

    def test_second_start_while_busy_refused(self):
        from pdftool.ui_async import BackgroundTask

        widget = _FakeWidget()
        task = BackgroundTask(widget)
        gate = threading.Event()
        self.assertTrue(task.start(gate.wait, lambda r: None, lambda e: None))
        self.assertFalse(task.start(lambda: None, lambda r: None, lambda e: None))
        gate.set()
        widget.run_pending()

    def test_merge_runs_in_background(self):
        from pdftool.ui import PdfToolApp

        self.assertTrue(hasattr(PdfToolApp, "_merge_done"))


# ---- 8. 取消 OCR／修復 --------------------------------------------------------
class CancelTests(_Tmp):
    def test_run_process_cancel_kills_child_quickly(self):
        cancel = threading.Event()
        threading.Timer(0.3, cancel.set).start()
        started = time.monotonic()
        with self.assertRaises(ProcessCancelled):
            run_process([sys.executable, "-c", "import time; time.sleep(30)"], 60, cancel)
        self.assertLess(time.monotonic() - started, 5)

    def test_tesseract_uses_cancellable_process(self):
        import pdftool.ocr as ocr

        with mock.patch.object(ocr, "run_process", side_effect=ProcessCancelled()) as run:
            with self.assertRaises(ocr.OcrCancelled):
                ocr._run_tesseract("t.exe", "td", "img.png", os.path.join(self.tmp.name, "o"), ("eng",), 300, 180,
                                   cancel_event=threading.Event())
        self.assertIsNotNone(run.call_args.args[2] if len(run.call_args.args) > 2
                             else run.call_args.kwargs.get("cancel_event"))

    def test_repair_ghostscript_cancel(self):
        import pdftool.repair as repair

        src = os.path.join(self.tmp.name, "junk.pdf")
        with open(src, "wb") as fh:
            fh.write(b"%PDF-1.7\n" + b"junk" * 100)
        dst = os.path.join(self.tmp.name, "fixed.pdf")
        with mock.patch.object(repair, "run_process", side_effect=ProcessCancelled()):
            with self.assertRaises(OperationCancelled):
                repair.repair_pdf(src, dst, gs_exe=sys.executable, cancel_event=threading.Event())
        self.assertFalse(os.path.exists(dst))

    def test_batch_repair_passes_cancel_and_reports_cancelled(self):
        ensure_testdata()
        seen = {}

        def fake_repair(src, dst, **kwargs):
            seen.update(kwargs)
            raise OperationCancelled("已取消")

        rows = []
        cancel = threading.Event()
        runner = BatchRunner({}, cancel, lambda m: rows.append(m[1]) if m[0] == "row" else None)
        with mock.patch.object(batch_module, "repair_pdf", fake_repair):
            summary = runner.run("repair", [os.path.join(ensure_testdata(), "plain.pdf")])
        self.assertIs(seen["cancel_event"], cancel)
        self.assertEqual(summary["cancelled"], 1)


# ---- 9. 縮在通知區域時詢問密碼 -------------------------------------------------
class PasswordWhileHiddenTests(unittest.TestCase):
    def test_window_restored_before_dialog(self):
        import pdftool.ui as ui

        order = []
        fake = types.SimpleNamespace(
            root=types.SimpleNamespace(state=lambda: "withdrawn"),
            _show_from_tray=lambda: order.append("show"),
            _cancel=threading.Event(),
        )
        fake._ensure_visible = lambda: ui.PdfToolApp._ensure_visible(fake)
        event = threading.Event()
        holder = {}
        with mock.patch.object(ui.simpledialog, "askstring", side_effect=lambda *a, **k: order.append("ask") or "pw"):
            ui.PdfToolApp._handle(fake, ("password", "C:/a.pdf", holder, event))
        self.assertEqual(order, ["show", "ask"])
        self.assertEqual(holder["password"], "pw")
        self.assertTrue(event.is_set())


# ---- 10. 頁面整理的 dirty 與密碼 -----------------------------------------------
class OrganizerDirtyTests(_Tmp):
    def setUp(self):
        super().setUp()
        self.a = make_pdf(os.path.join(self.tmp.name, "a.pdf"), 3)
        self.org = Organizer()
        self.org.open_file(self.a)

    def test_undo_back_to_saved_state_is_clean(self):
        self.assertFalse(self.org.dirty)
        self.org.rotate([0], 90)
        self.assertTrue(self.org.dirty)
        self.org.undo()
        self.assertFalse(self.org.dirty)

    def test_saved_state_tracked(self):
        self.org.delete([0])
        dst = os.path.join(self.tmp.name, "out.pdf")
        self.org.save(dst)
        self.assertFalse(self.org.dirty)
        self.org.undo()
        self.assertTrue(self.org.dirty)  # 回到開啟時的狀態，但和存檔時不同

    def test_open_file_clears_old_passwords(self):
        locked = make_pdf(os.path.join(self.tmp.name, "locked.pdf"), 1, password="pw")
        self.org.open_file(locked, lambda p: "pw")
        self.assertIn(os.path.abspath(locked), self.org.passwords)
        self.org.open_file(self.a)
        self.assertEqual(self.org.passwords, {})

    def test_tab_dirty_follows_organizer(self):
        from pdftool.ui_organizer import OrganizerTab

        fake = types.SimpleNamespace(org=self.org)
        self.assertFalse(OrganizerTab.dirty.fget(fake))
        self.org.rotate([1], 90)
        self.assertTrue(OrganizerTab.dirty.fget(fake))


# ---- 11. 批次統計 -------------------------------------------------------------
class BatchSummaryTests(_Tmp):
    def test_not_smaller_counted_separately(self):
        src = make_pdf(os.path.join(self.tmp.name, "a.pdf"), 1)

        def fake_compress(path, dst, *args, **kwargs):
            return {"ok": False, "cancelled": False, "timeout": False, "bigger": True, "before": 10,
                    "after": 20, "output": None, "message": "壓縮後沒有變小，已保留原檔"}

        with mock.patch.object(batch_module, "compress_pdf", fake_compress):
            summary = BatchRunner({"ghostscript_path": "gs"}, threading.Event(), lambda m: None).run(
                "compress", [src], level="ebook")
        self.assertEqual(summary["failed"], 0)
        self.assertEqual(summary["unchanged"], 1)

    def test_summary_text(self):
        from pdftool.ui import summary_text

        text = summary_text({"total": 3, "ok": 1, "failed": 0, "cancelled": 0, "unchanged": 2}, "compress")
        self.assertIn("未變小 2", text)
        self.assertIn("失敗 0", text)
        text = summary_text({"total": 1, "ok": 0, "failed": 0, "cancelled": 0, "unchanged": 1}, "ocr")
        self.assertIn("已有文字 1", text)

    def test_error_not_overwritten_by_done(self):
        import pdftool.ui as ui

        q = queue.Queue()
        fake = types.SimpleNamespace(config={}, _cancel=threading.Event(), _queue=q, _ask_password=None)
        with mock.patch.object(ui, "BatchRunner", side_effect=RuntimeError("壞掉了")):
            ui.PdfToolApp._run(fake, "compress", ["a.pdf"], "ebook")
        messages = []
        while not q.empty():
            messages.append(q.get())
        done = [m for m in messages if m[0] == "done"][0]
        status = []
        fake2 = types.SimpleNamespace(
            cancel_button=mock.Mock(), _enable_actions=lambda: None,
            tray=types.SimpleNamespace(visible=False), settings={"notify_when_done": False},
            status_var=types.SimpleNamespace(set=status.append), _busy=True, _action="compress",
        )
        ui.PdfToolApp._handle(fake2, done)
        self.assertIn("壞掉了", status[-1])


# ---- 12. OCR 可用性與全部略過 -------------------------------------------------
class OcrAvailabilityTests(_Tmp):
    def _config(self, files):
        import pdftool.ocr as ocr
        from pdftool.config import load_config

        tessdata = os.path.join(self.tmp.name, "tessdata")
        os.makedirs(tessdata, exist_ok=True)
        for name in files:
            open(os.path.join(tessdata, name), "wb").close()
        with mock.patch.object(ocr, "find_tessdata", return_value=tessdata):
            return load_config(None, finder=lambda: None, ocr_finder=lambda: sys.executable)

    def test_requires_pdf_ttf(self):
        self.assertFalse(self._config(["eng.traineddata"])["ocr_available"])

    def test_requires_ui_language(self):
        self.assertFalse(self._config(["kor.traineddata", "pdf.ttf"])["ocr_available"])

    def test_available(self):
        self.assertTrue(self._config(["eng.traineddata", "pdf.ttf"])["ocr_available"])

    def test_all_pages_skipped_writes_nothing(self):
        from pdftool.ocr import ocr_pdf

        src = os.path.join(ensure_testdata(), "plain.pdf")  # 每一頁都有文字
        tessdata = os.path.join(self.tmp.name, "td")
        os.makedirs(tessdata)
        for name in ("eng.traineddata", "pdf.ttf"):
            open(os.path.join(tessdata, name), "wb").close()
        dst = os.path.join(self.tmp.name, "out.pdf")
        result = ocr_pdf(src, dst, sys.executable, tessdata, langs=("eng",))
        self.assertEqual(result["ocr_pages"], 0)
        self.assertIsNone(result["output"])
        self.assertFalse(os.path.exists(dst))

    def test_batch_reports_all_text(self):
        src = os.path.join(ensure_testdata(), "plain.pdf")
        rows = []
        with mock.patch.object(batch_module, "ocr_pdf",
                               return_value={"pages": 3, "ocr_pages": 0, "skipped_pages": 3, "output": None}):
            summary = BatchRunner({}, threading.Event(), lambda m: rows.append(m[1]) if m[0] == "row" else None
                                  ).run("ocr", [src], options={"langs": ["eng"]})
        self.assertIn("每一頁都已有文字", rows[0]["status"])
        self.assertIsNone(rows[0]["output"])
        self.assertEqual(summary["unchanged"], 1)
        self.assertEqual(summary["failed"], 0)


# ---- 13. 輸出檔名 -------------------------------------------------------------
class OutputNameTests(_Tmp):
    def test_new_output_names_recognised(self):
        for name in ("report_p1-3.pdf", "report_p5.pdf", "report_p1-3,5.pdf", "report_p2(1).pdf",
                     "report_合併.pdf", "report_整理.pdf", "report_整理(2).pdf"):
            with self.subTest(name=name):
                self.assertTrue(is_output_file(name))
        for name in ("report.pdf", "report_p.pdf", "合併.pdf", "map_plan.pdf"):
            with self.subTest(name=name):
                self.assertFalse(is_output_file(name))

    def test_folder_skips_them(self):
        for name in ("a.pdf", "a_p1-2.pdf", "a_合併.pdf", "a_整理.pdf"):
            open(os.path.join(self.tmp.name, name), "wb").close()
        found, skipped = expand_pdf_paths([self.tmp.name])
        self.assertEqual([os.path.basename(p) for p in found], ["a.pdf"])
        self.assertEqual(skipped, 3)


# ---- 14. 簽章提醒 -------------------------------------------------------------
class SignatureReminderTests(unittest.TestCase):
    def _fake(self, confirm):
        return types.SimpleNamespace(
            _target_files=lambda: ["a.pdf", "b.pdf"], _confirm_signature=mock.Mock(return_value=confirm),
            _start=mock.Mock(), root=None, file_list=types.SimpleNamespace(
                get=lambda *a: ("a.pdf", "b.pdf"), curselection=lambda: ()),
            _target_output_dir=lambda: None,
        )

    def test_repair_asks(self):
        import pdftool.ui as ui

        fake = self._fake(False)
        ui.PdfToolApp._start_repair(fake)
        fake._confirm_signature.assert_called_once()
        fake._start.assert_not_called()

    def test_merge_asks(self):
        import pdftool.ui as ui

        fake = self._fake(False)
        with mock.patch.object(ui.filedialog, "asksaveasfilename") as ask:
            ui.PdfToolApp._start_merge(fake)
        fake._confirm_signature.assert_called_once()
        ask.assert_not_called()

    def test_wording_says_detected(self):
        import pdftool.ui as ui

        captured = {}
        fake = types.SimpleNamespace(root=None)
        with mock.patch.object(ui, "has_digital_signature", return_value=True), \
                mock.patch.object(ui.messagebox, "askyesno", side_effect=lambda t, m, **k: captured.update(m=m)):
            ui.PdfToolApp._confirm_signature(fake, ["a.pdf"])
        self.assertIn("偵測到", captured["m"])


if __name__ == "__main__":
    unittest.main()
