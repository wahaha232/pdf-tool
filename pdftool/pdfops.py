"""PDF 資訊檢查與解除權限限制。"""

import os

import pikepdf


class PdfToolError(RuntimeError):
    pass


class PasswordIncorrectError(PdfToolError):
    pass


class SameFileError(PdfToolError):
    pass


class OperationCancelled(PdfToolError):
    pass


def ensure_distinct(src, dst):
    """輸出檔不能就是來源檔（包括大小寫不同、相對路徑、捷徑等不同寫法指向同一個檔案）。"""
    src, dst = os.fspath(src), os.fspath(dst)
    try:
        same = os.path.samefile(src, dst)
    except OSError:
        same = os.path.normcase(os.path.abspath(src)) == os.path.normcase(os.path.abspath(dst))
    if same:
        raise SameFileError(f"輸出檔不能和來源檔是同一個檔案：{os.path.basename(dst)}")


def remove_quietly(path):
    try:
        if os.path.exists(path):
            os.remove(path)
    except OSError:
        pass


def ensure_pdf_file(path):
    """空檔案或開頭 1 MB 內找不到 %PDF- 檔頭時拋 PdfToolError。

    這種檔案交給 Ghostscript 也只會得到一頁空白卻回報成功，所以在一開始就擋下來。
    """
    if os.path.getsize(path) == 0:
        raise PdfToolError("不是有效的 PDF：檔案是空的（0 位元組）")
    with open(path, "rb") as fh:
        head = fh.read(1024 * 1024)
    if b"%PDF-" not in head:
        raise PdfToolError("不是有效的 PDF：找不到 PDF 檔頭")


# 會在頁面上畫出東西的內容串流指令（路徑填色／描邊、文字、外部物件、漸層、內嵌影像）。
_PAINT_OPERATORS = {"f", "F", "f*", "S", "s", "B", "B*", "b", "b*", "Tj", "TJ", "'", '"', "Do", "sh", "BI", "INLINE IMAGE"}


def has_visible_content(pdf):
    """至少有一頁會畫出東西時回傳 True。

    Ghostscript 讀不到來源內容時，常輸出一頁只有座標設定（q … cm Q）的空白頁並回傳成功；
    用這個檢查分辨「真的修好」和「只剩空白頁」。
    """
    for page in pdf.pages:
        try:
            operators = pikepdf.parse_content_stream(page)
        except pikepdf.PdfError:
            return True  # 解析不了就不要誤判成空白
        for item in operators:
            if str(item.operator) in _PAINT_OPERATORS:
                return True
    return False


def count_pages(path, password=None):
    """回傳頁數；需要開啟密碼而沒給或給錯時拋 PasswordIncorrectError；pikepdf 打不開（損壞）時回傳 None。"""
    try:
        with pikepdf.open(path, password="" if password is None else password) as pdf:
            return len(pdf.pages)
    except pikepdf.PasswordError as exc:
        raise PasswordIncorrectError("開啟密碼錯誤或未提供") from exc
    except pikepdf.PdfError:
        return None


def inspect_pdf(path):
    path = os.fspath(path)
    if not os.path.isfile(path):
        raise FileNotFoundError(f"找不到檔案：{path}")
    info = {
        "encrypted": False,
        "can_copy": True,
        "needs_password": False,
        "pages": 0,
    }
    try:
        pdf = pikepdf.open(path)
    except pikepdf.PasswordError:
        info.update({"encrypted": True, "can_copy": False, "needs_password": True})
        return info
    except pikepdf.PdfError as exc:
        raise PdfToolError(f"無法開啟 PDF：{exc}") from exc
    try:
        info["encrypted"] = bool(pdf.is_encrypted)
        info["pages"] = len(pdf.pages)
        if info["encrypted"]:
            info["can_copy"] = bool(pdf.allow.extract)
    finally:
        pdf.close()
    return info


def unlock_pdf(src, dst, password=None):
    """另存成不加密的檔案。先寫到 dst.part 再改名，失敗時只刪掉本次建立的暫存檔。"""
    src, dst = os.fspath(src), os.fspath(dst)
    if not os.path.isfile(src):
        raise FileNotFoundError(f"找不到檔案：{src}")
    ensure_distinct(src, dst)
    try:
        pdf = pikepdf.open(src, password="" if password is None else password)
    except pikepdf.PasswordError as exc:
        raise PasswordIncorrectError("開啟密碼錯誤或未提供") from exc
    except pikepdf.PdfError as exc:
        raise PdfToolError(f"無法開啟 PDF：{exc}") from exc
    part = dst + ".part"
    try:
        pdf.save(part, fix_metadata_version=False)
        pdf.close()
        os.replace(part, dst)
    except Exception:
        pdf.close()
        remove_quietly(part)
        raise
    return dst
