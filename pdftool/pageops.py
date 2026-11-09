"""頁面層級的操作：合併、拆分、移除頁面、提取頁面、旋轉與重新排列。

頁碼一律以使用者看到的 1 起算的文字輸入（例如「1-3, 5, 8-」），內部轉成 0 起算的索引。
輸出都先寫到 .part 暫存檔，成功後才改名，失敗時不會留下不完整的檔案。
"""

import os
import re

import pikepdf

from .pdfops import PasswordIncorrectError, PdfToolError, ensure_distinct, remove_quietly

_RANGE = re.compile(r"^(\d*)\s*-\s*(\d*)$")


def parse_page_ranges(text, page_count):
    """把「1-3, 5, 8-」轉成 [[0, 1, 2], [4], [7, ..., 最後一頁]]（0 起算）。

    - 逗號（半形或全形）、分號、空白分隔；「8-」到最後一頁，「-3」從第 1 頁開始。
    - 頁碼超出範圍、起訖顛倒、格式錯誤時拋出 ValueError，訊息可以直接給使用者看。
    """
    if not isinstance(text, str) or not text.strip():
        raise ValueError("請輸入頁碼，例如 1-3, 5, 8-")
    if page_count <= 0:
        raise ValueError("這份 PDF 沒有任何頁面")
    groups = []
    for part in re.split(r"[,，;；\s]+", text.strip()):
        if not part:
            continue
        match = _RANGE.match(part)
        if match:
            start = int(match.group(1)) if match.group(1) else 1
            end = int(match.group(2)) if match.group(2) else page_count
        elif part.isdigit():
            start = end = int(part)
        else:
            raise ValueError(f"看不懂的頁碼：{part}")
        if start < 1 or end > page_count:
            raise ValueError(f"頁碼 {part} 超出範圍（這份 PDF 共 {page_count} 頁）")
        if start > end:
            raise ValueError(f"頁碼 {part} 的起訖顛倒")
        groups.append(list(range(start - 1, end)))
    if not groups:
        raise ValueError("請輸入頁碼，例如 1-3, 5, 8-")
    return groups


def page_set(text, page_count):
    """parse_page_ranges 的所有頁面合併成不重複、由小到大的清單。"""
    return sorted({index for group in parse_page_ranges(text, page_count) for index in group})


def format_page_list(indexes):
    """[0, 1, 2, 4] → "1-3,5"，用在輸出檔名。"""
    parts = []
    run = []
    for index in sorted(set(indexes)):
        if run and index == run[-1] + 1:
            run.append(index)
            continue
        if run:
            parts.append(_run_text(run))
        run = [index]
    if run:
        parts.append(_run_text(run))
    return ",".join(parts)


def _run_text(run):
    return str(run[0] + 1) if len(run) == 1 else f"{run[0] + 1}-{run[-1] + 1}"


def open_pdf(path, password=None):
    path = os.fspath(path)
    if not os.path.isfile(path):
        raise FileNotFoundError(f"找不到檔案：{path}")
    try:
        return pikepdf.open(path, password="" if password is None else password)
    except pikepdf.PasswordError as exc:
        raise PasswordIncorrectError(f"開啟密碼錯誤或未提供：{os.path.basename(path)}") from exc
    except pikepdf.PdfError as exc:
        raise PdfToolError(f"無法開啟 PDF（{os.path.basename(path)}）：{exc}") from exc


def save_pdf(pdf, dst):
    """先存成 dst.part 再改名；輸出不加密（解除原檔的權限限制）。不能存回開啟的那個檔案。"""
    dst = os.fspath(dst)
    source = getattr(pdf, "filename", None)
    if source and os.path.isfile(source):
        ensure_distinct(source, dst)
    part = dst + ".part"
    try:
        pdf.save(part, fix_metadata_version=False)
        os.replace(part, dst)
    except Exception:
        remove_quietly(part)
        raise
    return dst


def _new_from(pages_with_rotation, dst):
    """pages_with_rotation：[(pikepdf.Page, 額外旋轉角度)]，依序組成新檔。"""
    out = pikepdf.new()
    for page, rotate in pages_with_rotation:
        out.pages.append(page)
        if rotate:
            out.pages[-1].rotate(rotate, relative=True)
    try:
        return save_pdf(out, dst)
    finally:
        out.close()


def merge_pdfs(sources, dst, password_provider=None):
    """依清單順序合併成一份；password_provider(path) 用在需要開啟密碼的檔案。"""
    if len(sources) < 2:
        raise ValueError("合併至少需要 2 個檔案")
    for path in sources:
        ensure_distinct(path, dst)
    opened = []
    try:
        for path in sources:
            opened.append(_open_with_provider(path, password_provider))
        pages = [(page, 0) for pdf in opened for page in pdf.pages]
        return _new_from(pages, dst)
    finally:
        for pdf in opened:
            pdf.close()


def _open_with_provider(path, password_provider):
    try:
        return open_pdf(path)
    except PasswordIncorrectError:
        password = password_provider(path) if password_provider else None
        if not password:
            raise
        return open_pdf(path, password)


def split_pdf(src, out_dir, every=None, ranges=None, password=None):
    """拆分成多個檔案：every=N 表示每 N 頁一份；ranges 是頁碼文字，每一段一份。

    輸出檔名：<原檔名>_p<頁碼>.pdf，例如 report_p1-3.pdf。回傳輸出檔路徑清單。
    """
    if (every is None) == (ranges is None):
        raise ValueError("請指定「每 N 頁一份」或「頁碼範圍」其中一種")
    stem = os.path.splitext(os.path.basename(src))[0]
    with open_pdf(src, password) as pdf:
        count = len(pdf.pages)
        if every is not None:
            if not isinstance(every, int) or every < 1:
                raise ValueError("每份頁數必須是 1 以上的整數")
            groups = [list(range(i, min(i + every, count))) for i in range(0, count, every)]
        else:
            groups = parse_page_ranges(ranges, count)
        outputs = []
        for group in groups:
            target = _unique(os.path.join(out_dir, f"{stem}_p{format_page_list(group)}.pdf"))
            _new_from([(pdf.pages[i], 0) for i in group], target)
            outputs.append(target)
        return outputs


def _unique(path):
    base, ext = os.path.splitext(path)
    candidate = path
    index = 1
    while os.path.exists(candidate):
        candidate = f"{base}({index}){ext}"
        index += 1
    return candidate


def remove_pages(src, dst, ranges, password=None):
    """移除指定頁面，其餘頁面照原順序另存。不能移除全部頁面。"""
    ensure_distinct(src, dst)
    with open_pdf(src, password) as pdf:
        count = len(pdf.pages)
        removed = set(page_set(ranges, count))
        if len(removed) >= count:
            raise ValueError("不能移除全部頁面")
        keep = [(pdf.pages[i], 0) for i in range(count) if i not in removed]
        _new_from(keep, dst)
        return {"removed": len(removed), "remaining": len(keep)}


def extract_pages(src, dst, ranges, password=None):
    """依輸入順序提取頁面成一份新檔（「3, 1」會先放第 3 頁）。重複的頁碼只取一次。"""
    ensure_distinct(src, dst)
    with open_pdf(src, password) as pdf:
        count = len(pdf.pages)
        order = []
        for group in parse_page_ranges(ranges, count):
            for index in group:
                if index not in order:
                    order.append(index)
        _new_from([(pdf.pages[i], 0) for i in order], dst)
        return {"extracted": len(order)}
