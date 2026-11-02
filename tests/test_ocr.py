import os
import tempfile
import threading
import unittest

import pikepdf
import pypdfium2 as pdfium
from support import PROJECT  # noqa: F401

from pdftool.ocr import available_languages, find_tessdata, find_tesseract, ocr_pdf
from pdftool.pdfops import PdfToolError

TESSERACT = find_tesseract()
TESSDATA = find_tessdata(TESSERACT)
FONT = r"C:\Windows\Fonts\msjh.ttc"
CAN_OCR = bool(TESSERACT and {"chi_tra", "eng"} <= set(available_languages(TESSDATA))
               and os.path.isfile(FONT))


def _touch(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "wb").close()
    return path


def make_scan(path, rotate_second=False):
    """一頁 A4、300 DPI 的「掃描」影像，內含中英文字；可選擇加一頁旋轉 90 度的同內容頁。"""
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("L", (2480, 3508), 255)
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(FONT, 90)
    draw.text((200, 300), "PDF 工具測試報告", font=font, fill=0)
    draw.text((200, 500), "Hello OCR 2026", font=font, fill=0)
    image.save(path, resolution=300)
    if rotate_second:
        with pikepdf.open(path, allow_overwriting_input=True) as pdf:
            pdf.pages.append(pdf.pages[0])
            pdf.pages[1].rotate(90, relative=True)
            pdf.save(path)
    return path


def page_texts(path):
    doc = pdfium.PdfDocument(path)
    try:
        result = []
        for page in doc:
            textpage = page.get_textpage()
            result.append((textpage.get_text_range(), textpage.get_charbox(0) if textpage.count_chars() else None))
            textpage.close()
        return result
    finally:
        doc.close()


class LanguageTests(unittest.TestCase):
    def test_vertical_models_required_for_chinese_and_hidden(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("eng", "osd", "chi_tra", "chi_sim", "chi_sim_vert"):
                _touch(os.path.join(tmp, name + ".traineddata"))
            self.assertEqual(available_languages(tmp), ["chi_sim", "eng"])

    def test_missing_dir(self):
        self.assertEqual(available_languages(None), [])

    def test_find_tesseract_prefers_bundled(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundled = _touch(os.path.join(tmp, "app", "tesseract", "tesseract.exe"))
            other = _touch(os.path.join(tmp, "other", "tesseract.exe"))
            found = find_tesseract(bundled=lambda: os.path.dirname(bundled),
                                   which=lambda name: other, registry=None, env={})
            self.assertEqual(found, bundled)

    def test_find_tesseract_registry_then_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            reg = _touch(os.path.join(tmp, "Tesseract-OCR", "tesseract.exe"))
            self.assertEqual(find_tesseract(bundled=None, which=lambda n: None,
                                            registry=lambda: os.path.dirname(reg), env={}), reg)
            self.assertIsNone(find_tesseract(bundled=None, which=lambda n: None, registry=None, env={}))


@unittest.skipUnless(CAN_OCR, "需要 Tesseract、繁中／英文語言檔與微軟正黑體")
class OcrTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.src = make_scan(os.path.join(self.tmp.name, "scan.pdf"), rotate_second=True)
        self.dst = os.path.join(self.tmp.name, "ocr.pdf")

    def test_text_layer_added_and_rotated_page_aligned(self):
        result = ocr_pdf(self.src, self.dst, TESSERACT, TESSDATA, langs=("chi_tra", "eng"))
        self.assertEqual(result, {"pages": 2, "ocr_pages": 2, "skipped_pages": 0, "output": self.dst})
        (text0, box0), (text1, box1) = page_texts(self.dst)
        for text in (text0, text1):
            self.assertIn("Hello OCR 2026", text)
            self.assertIn("測試", text)
        # 旋轉頁與未旋轉頁內容相同，文字層在頁面座標中的位置應該一樣（容許幾點的誤差）。
        for a, b in zip(box0, box1):
            self.assertAlmostEqual(a, b, delta=4)
        self.assertEqual(page_texts(self.src)[0][0].strip(), "")  # 原檔不變

    def test_pages_with_text_are_skipped(self):
        ocr_pdf(self.src, self.dst, TESSERACT, TESSDATA, langs=("eng",))
        again = os.path.join(self.tmp.name, "again.pdf")
        result = ocr_pdf(self.dst, again, TESSERACT, TESSDATA, langs=("eng",))
        self.assertEqual(result["skipped_pages"], 2)
        self.assertEqual(result["ocr_pages"], 0)

    def test_cancel_leaves_no_output(self):
        cancel = threading.Event()
        cancel.set()
        with self.assertRaises(PdfToolError):
            ocr_pdf(self.src, self.dst, TESSERACT, TESSDATA, langs=("eng",), cancel_event=cancel)
        self.assertFalse(os.path.exists(self.dst))

    def test_missing_language(self):
        with self.assertRaisesRegex(PdfToolError, "kor"):
            ocr_pdf(self.src, self.dst, TESSERACT, TESSDATA, langs=("eng", "kor"))

    def test_progress_reported(self):
        seen = []
        ocr_pdf(self.src, self.dst, TESSERACT, TESSDATA, langs=("eng",),
                progress=lambda done, total: seen.append((done, total)))
        self.assertEqual(seen, [(1, 2), (2, 2)])


if __name__ == "__main__":
    unittest.main()
