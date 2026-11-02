"""頁面整理的資料模型（不依賴圖形介面）。

清單裡每一項是「某個檔案的第幾頁＋額外旋轉角度」，所以可以混合多份 PDF 的頁面。
所有修改都只改這份清單，按「另存新檔」時才真正組出 PDF，原檔永遠不動。
"""

import os
from dataclasses import dataclass, replace

from .pageops import _new_from, open_pdf
from .pdfops import PasswordIncorrectError, ensure_distinct


@dataclass(frozen=True)
class PageRef:
    source: str      # 來源檔案的完整路徑
    index: int       # 來源檔案中的頁碼（0 起算）
    rotation: int = 0  # 額外旋轉（0、90、180、270，順時針）

    def label(self):
        return f"{os.path.basename(self.source)} 第 {self.index + 1} 頁"


class Organizer:
    MAX_UNDO = 50

    def __init__(self):
        self.pages = []
        self.passwords = {}  # 來源檔案 → 開啟密碼（需要時才有）
        self._undo = []
        self._saved = []     # 開啟或最後一次存檔時的清單；和目前不同就是「尚未儲存」

    # ---- 讀入 ---------------------------------------------------------------
    def page_count_of(self, path, password_provider=None):
        """開啟來源檔，必要時詢問密碼並記住；回傳頁數。"""
        path = os.path.abspath(path)
        password = self.passwords.get(path)
        try:
            pdf = open_pdf(path, password)
        except PasswordIncorrectError:
            password = password_provider(path) if password_provider else None
            if not password:
                raise
            pdf = open_pdf(path, password)
            self.passwords[path] = password
        with pdf:
            return len(pdf.pages)

    def insert_file(self, path, at=None, password_provider=None):
        """把一份 PDF 的全部頁面插入到 at（預設是最後面）；回傳插入的頁數。"""
        path = os.path.abspath(path)
        count = self.page_count_of(path, password_provider)
        at = len(self.pages) if at is None else max(0, min(at, len(self.pages)))
        self._remember()
        self.pages[at:at] = [PageRef(path, i) for i in range(count)]
        return count

    def open_file(self, path, password_provider=None):
        """清空後開啟一份 PDF；之前記住的密碼一併清掉（開啟失敗時保留原本的狀態）。"""
        path = os.path.abspath(path)
        previous, self.passwords = self.passwords, {}
        try:
            count = self.page_count_of(path, password_provider)
        except Exception:
            self.passwords = previous
            raise
        self.pages = [PageRef(path, i) for i in range(count)]
        self._saved = list(self.pages)
        self._undo.clear()
        return count

    @property
    def dirty(self):
        return self.pages != self._saved

    def mark_saved(self, pages=None):
        self._saved = list(self.pages if pages is None else pages)

    # ---- 編輯 ---------------------------------------------------------------
    def rotate(self, positions, degrees):
        if degrees % 90:
            raise ValueError("只能旋轉 90 度的倍數")
        positions = self._valid(positions)
        if not positions:
            return
        self._remember()
        for pos in positions:
            page = self.pages[pos]
            self.pages[pos] = replace(page, rotation=(page.rotation + degrees) % 360)

    def delete(self, positions):
        positions = self._valid(positions)
        if not positions:
            return
        if len(positions) >= len(self.pages):
            raise ValueError("不能刪除全部頁面")
        self._remember()
        for pos in sorted(positions, reverse=True):
            del self.pages[pos]

    def move(self, positions, target):
        """把選取的頁面（保持原本相對順序）移到 target 之前；target 是移動前的清單位置。

        回傳移動後這些頁面的新位置，讓介面可以維持選取。
        """
        positions = self._valid(positions)
        if not positions:
            return []
        target = max(0, min(target, len(self.pages)))
        moving = [self.pages[pos] for pos in positions]
        before_target = sum(1 for pos in positions if pos < target)
        rest = [page for pos, page in enumerate(self.pages) if pos not in set(positions)]
        insert_at = target - before_target
        new_pages = rest[:insert_at] + moving + rest[insert_at:]
        if new_pages == self.pages:
            return positions
        self._remember()
        self.pages = new_pages
        return list(range(insert_at, insert_at + len(moving)))

    def undo(self):
        if not self._undo:
            return False
        self.pages = self._undo.pop()
        return True

    @property
    def can_undo(self):
        return bool(self._undo)

    def _remember(self):
        self._undo.append(list(self.pages))
        del self._undo[:-self.MAX_UNDO]

    def _valid(self, positions):
        return sorted({pos for pos in positions if 0 <= pos < len(self.pages)})

    # ---- 輸出 ---------------------------------------------------------------
    def save(self, dst, pages=None, passwords=None):
        """組出 PDF 存成 dst。pages／passwords 可以傳入快照，讓背景執行緒存檔時不受介面修改影響；
        沒有傳入 pages 時，存檔成功後就記錄為已儲存的狀態（傳入時由呼叫端呼叫 mark_saved）。"""
        snapshot = list(self.pages if pages is None else pages)
        passwords = dict(self.passwords if passwords is None else passwords)
        if not snapshot:
            raise ValueError("沒有任何頁面可以儲存")
        for source in {page.source for page in snapshot}:
            ensure_distinct(source, dst)
        opened = {}
        try:
            for page in snapshot:
                if page.source not in opened:
                    opened[page.source] = open_pdf(page.source, passwords.get(page.source))
            items = [(opened[p.source].pages[p.index], p.rotation) for p in snapshot]
            result = _new_from(items, dst)
        finally:
            for pdf in opened.values():
                pdf.close()
        if pages is None:
            self.mark_saved(snapshot)
        return result
