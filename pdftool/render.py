"""用 pdfium 把頁面轉成縮圖。

pdfium 不是執行緒安全的：同一個 Renderer 只能在一個執行緒裡使用（介面用一條背景執行緒專門產生縮圖）。
每張縮圖畫完就關閉文件，不會一直鎖住來源 PDF（否則使用者無法刪除、改名或覆蓋那個檔案）。
"""

import os

import pypdfium2 as pdfium


class Renderer:
    def thumbnail(self, path, index, max_size=160, password=None, rotation=0):
        """回傳 PIL 影像，長邊不超過 max_size；rotation 是額外的順時針旋轉角度。"""
        doc = pdfium.PdfDocument(os.path.abspath(path), password=password)
        try:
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
        finally:
            doc.close()

    def close(self):
        """相容舊介面：文件都已在 thumbnail 內關閉，沒有需要釋放的資源。"""
