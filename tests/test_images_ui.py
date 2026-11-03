"""圖片分頁：批次流程（不需視窗）、檔名規則，以及不顯示視窗的介面測試。"""

import os
import tempfile
import threading
import time
import tkinter as tk
import unittest
from unittest import mock

import pikepdf
from PIL import Image
from support import PROJECT  # noqa: F401
from test_imgtools import photo

import pdftool.ui as ui
from pdftool.paths import build_converted_path, build_output_path, expand_paths, is_output_file
from pdftool.settings import DEFAULTS
from pdftool.ui_images import run_images


class PathRulesTests(unittest.TestCase):
    def test_output_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "photo.png")
            open(src, "wb").close()
            self.assertEqual(build_output_path(src, "compressed", ext=".jpg"),
                             os.path.join(tmp, "photo_compressed.jpg"))
            self.assertEqual(build_converted_path(src, ".jpg"), os.path.join(tmp, "photo.jpg"))
            # 轉成同一種格式時不能蓋掉原檔
            self.assertEqual(build_converted_path(src, ".png"), os.path.join(tmp, "photo_converted.png"))
            open(os.path.join(tmp, "photo.jpg"), "wb").close()
            self.assertEqual(build_converted_path(src, ".jpg"), os.path.join(tmp, "photo(1).jpg"))

    def test_expand_images_skips_compressed_outputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("a.jpg", "b.PNG", "a_compressed.jpg", "doc.pdf", "note.txt"):
                open(os.path.join(tmp, name), "wb").close()
            found, skipped = expand_paths([tmp], (".jpg", ".png"))
            self.assertEqual([os.path.basename(p) for p in found], ["a.jpg", "b.PNG"])
            self.assertEqual(skipped, 1)
        self.assertTrue(is_output_file("x_compressed(2).webp"))
        self.assertFalse(is_output_file("x_compressed.gif"))


class RunImagesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = self.tmp.name

    def _photo(self, name, **options):
        path = os.path.join(self.dir, name)
        photo().save(path, **options)
        return path

    def test_batch_compress_mixed_and_broken(self):
        jpg = self._photo("p.jpg", quality=97)
        bmp = self._photo("scan.bmp")
        broken = os.path.join(self.dir, "broken.png")
        with open(broken, "w") as fh:
            fh.write("not an image")
        events = []
        summary = run_images([jpg, broken, bmp], "compress", "recommended", "same", None,
                             threading.Event(), events.append)
        self.assertEqual((summary["ok"], summary["failed"]), (2, 1))
        rows = [e[1] for e in events if e[0] == "row"]
        self.assertEqual(rows[0]["output"], os.path.join(self.dir, "p_compressed.jpg"))
        self.assertEqual(rows[2]["output"], os.path.join(self.dir, "scan_compressed.jpg"))  # BMP 壓縮後是 JPG
        self.assertIn("不是有效的圖片", rows[1]["message"])
        self.assertFalse(any(name.endswith(".tmp") for name in os.listdir(self.dir)))

    def test_batch_convert_to_png_and_cancel(self):
        jpg = self._photo("c.jpg", quality=90)
        cancel = threading.Event()
        events = []
        summary = run_images([jpg], "convert", None, "png", None, cancel, events.append)
        self.assertEqual(summary["ok"], 1)
        with Image.open(os.path.join(self.dir, "c.png")) as out:
            self.assertEqual(out.format, "PNG")
        cancel.set()
        summary = run_images([jpg, jpg], "convert", None, "webp", None, cancel, events.append)
        self.assertEqual(summary["cancelled"], 2)


def _config():
    return {"ghostscript_path": "", "ghostscript_available": False, "ghostscript_source": None,
            "default_level": "recommended", "timeout_seconds": 60, "config_path": None, "warnings": [],
            "tesseract_path": "", "tessdata_dir": "", "ocr_languages": [], "ocr_available": False,
            "tesseract_bundled": False}


class HeadlessImageTabTests(unittest.TestCase):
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
        cls.tab = cls.app.images

    @classmethod
    def tearDownClass(cls):
        cls.root.destroy()
        cls.tmp.cleanup()

    def _wait(self):
        deadline = time.monotonic() + 30
        while self.tab.busy and time.monotonic() < deadline:
            self.root.update()
            time.sleep(0.02)
        self.root.update()

    def test_tab_order(self):
        names = [self.app.notebook.tab(t, "text") for t in self.app.notebook.tabs()]
        self.assertEqual(names, ["批次處理", "圖片", "頁面工具", "頁面整理", "設定"])

    def test_mode_switch_enables_controls(self):
        self.tab.mode.set("convert")
        self.tab.convert_target.set("PDF")
        self.tab._sync()
        self.assertEqual(str(self.tab._merge_check.cget("state")), "normal")
        self.assertEqual(str(self.tab._compress_widgets[0].cget("state")), "disabled")
        self.tab.mode.set("compress")
        self.tab._sync()
        self.assertEqual(str(self.tab._merge_check.cget("state")), "disabled")

    def test_compress_through_ui(self):
        folder = os.path.join(self.tmp.name, "ui_in")
        os.makedirs(folder)
        photo().save(os.path.join(folder, "one.jpg"), quality=97)
        self.tab._clear()
        self.tab.add_paths([folder])
        self.tab.mode.set("compress")
        self.tab.level.set("extreme")
        self.tab._start()
        self._wait()
        self.assertTrue(os.path.exists(os.path.join(folder, "one_compressed.jpg")))
        self.assertIn("成功 1", self.tab.status_var.get())
        self.assertEqual(len(self.tab.results.tree.get_children()), 1)

    def test_merge_images_into_pdf_through_ui(self):
        folder = os.path.join(self.tmp.name, "ui_pdf")
        os.makedirs(folder)
        for i in range(3):
            photo((300 + i * 50, 200), seed=i).save(os.path.join(folder, f"s{i}.jpg"), quality=85)
        dst = os.path.join(self.tmp.name, "book.pdf")
        self.tab._clear()
        self.tab.add_paths([folder])
        self.tab.mode.set("convert")
        self.tab.convert_target.set("PDF")
        self.tab.merge_pdf.set(True)
        self.tab._sync()
        with mock.patch("pdftool.ui_images.filedialog.asksaveasfilename", return_value=dst):
            self.tab._start()
        self._wait()
        with pikepdf.open(dst) as pdf:
            self.assertEqual(len(pdf.pages), 3)
        self.assertIn("成功 1", self.tab.status_var.get())


if __name__ == "__main__":
    unittest.main()
