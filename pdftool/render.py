"""用 pdfium 把頁面轉成縮圖。

pdfium 不是執行緒安全的：同一個 Renderer 只能在一個執行緒裡使用（介面用一條背景執行緒專門產生縮圖）。
"""

import os

import pypdfium2 as pdfium


class Renderer:
    def __init__(self):
        self._docs = {}

    def thumbnail(self, path, index, max_size=160, password=None, rotation=0):
        """回傳 PIL 影像，長邊不超過 max_size；rotation 是額外的順時針旋轉角度。"""
        doc = self._doc(path, password)
        page = doc[index]
        try:
            width, height = page.get_size()
            if page.get_rotation() % 180:
                width, height = height, width
            scale = max_size / max(width, height, 1)
            # pdfium 的 rotation 參數是在頁面原本的 /Rotate 之外再轉。
            bitmap = page.render(scale=scale, rotation=rotation % 360)
            return bitmap.to_pil()
        finally:
            page.close()

    def _doc(self, path, password):
        key = os.path.abspath(path)
        doc = self._docs.get(key)
        if doc is None:
            doc = pdfium.PdfDocument(key, password=password)
            self._docs[key] = doc
        return doc

    def close(self):
        for doc in self._docs.values():
            doc.close()
        self._docs.clear()
