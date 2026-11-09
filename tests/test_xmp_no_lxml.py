"""2026-11-09：打包版排除 lxml 後，含 XMP 中繼資料的 PDF 解除限制失敗
（PdfError: While trying to update XMP metadata, an error occurred）。

pikepdf 的 save() 預設 fix_metadata_version=True，會用 lxml 更新 XMP 的 PDF 版本；
這裡把 lxml 擋掉模擬打包環境，確認存檔不再依賴 lxml。
"""

import os
import sys
import tempfile
import unittest
from unittest import mock

import pikepdf

from pdftool.pageops import extract_pages
from pdftool.pdfops import inspect_pdf, unlock_pdf

XMP = (
    b'<?xpacket begin="\xef\xbb\xbf" id="W5M0MpCehiHzreSzNTczkc9d"?>'
    b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
    b'<rdf:Description rdf:about="" xmlns:pdf="http://ns.adobe.com/pdf/1.3/" pdf:Producer="test"/>'
    b'</rdf:RDF></x:xmpmeta><?xpacket end="w"?>'
)

NO_LXML = {"lxml": None, "lxml.etree": None}


def make_locked_with_xmp(path):
    pdf = pikepdf.new()
    pdf.add_blank_page()
    pdf.add_blank_page()
    pdf.Root.Metadata = pdf.make_stream(XMP, Type=pikepdf.Name.Metadata, Subtype=pikepdf.Name.XML)
    pdf.save(path, encryption=pikepdf.Encryption(owner="owner", user="", R=4, aes=False, metadata=False,
                                                 allow=pikepdf.Permissions(extract=False)))


class XmpWithoutLxmlTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.src = os.path.join(self.tmp.name, "locked_xmp.pdf")
        make_locked_with_xmp(self.src)

    def tearDown(self):
        self.tmp.cleanup()

    def test_unlock_without_lxml(self):
        dst = os.path.join(self.tmp.name, "out.pdf")
        with mock.patch.dict(sys.modules, NO_LXML):
            unlock_pdf(self.src, dst)
        info = inspect_pdf(dst)
        self.assertFalse(info["encrypted"])
        self.assertTrue(info["can_copy"])
        with pikepdf.open(dst) as pdf:
            self.assertIn("/Metadata", pdf.Root)  # XMP 原樣保留

    def test_page_tools_save_without_lxml(self):
        dst = os.path.join(self.tmp.name, "extracted.pdf")
        with mock.patch.dict(sys.modules, NO_LXML):
            extract_pages(self.src, dst, "1")
        with pikepdf.open(dst) as pdf:
            self.assertEqual(len(pdf.pages), 1)
            self.assertFalse(pdf.is_encrypted)


if __name__ == "__main__":
    unittest.main()
