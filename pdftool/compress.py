"""Ghostscript 壓縮。"""

import os

import pikepdf

from .config import LEVELS, normalize_level
from .pdfops import count_pages, ensure_distinct, ensure_pdf_file, has_visible_content, remove_quietly
from .proc import ProcessCancelled, ProcessTimeout, run_process


def gs_output_path(path):
    """Ghostscript 會把輸出檔名裡的 %d 之類當成頁碼格式；% 要寫成 %% 才是字面上的 %。"""
    return str(path).replace("%", "%%")


def build_gs_args(gs_exe, src, dst, level, password=None):
    key = normalize_level(level)
    if not gs_exe or not str(gs_exe).strip():
        raise ValueError("Ghostscript 執行檔路徑不可為空")
    if not src or not dst:
        raise ValueError("來源與輸出檔路徑不可為空")
    args = [
        str(gs_exe),
        "-dBATCH",
        "-dNOPAUSE",
        "-dQUIET",
        "-dSAFER",
        "-sDEVICE=pdfwrite",
        "-dCompatibilityLevel=1.5",
        f"-dPDFSETTINGS={LEVELS[key]}",
        f"-sOutputFile={gs_output_path(dst)}",
    ]
    if password:
        args.append(f"-sPDFPassword={password}")
    args.append(str(src))
    return args


def _output_info(path):
    """回傳 (頁數, 是否有可見內容)；打不開時回傳 (None, False)。"""
    try:
        with pikepdf.open(path) as pdf:
            return len(pdf.pages), has_visible_content(pdf)
    except pikepdf.PdfError:
        return None, False


def compress_pdf(src, dst, level, gs_exe, timeout=300, cancel_event=None, password=None):
    """壓縮成 dst。需要開啟密碼而沒給或給錯時拋 PasswordIncorrectError，不會執行 Ghostscript。

    Ghostscript 讀不到內容時仍可能回傳 0 並輸出空白頁，所以完成後會比對頁數，不一致就判定失敗。
    """
    result = {
        "ok": False,
        "cancelled": False,
        "timeout": False,
        "bigger": False,
        "before": None,
        "after": None,
        "output": None,
        "message": "",
    }
    if not gs_exe or not os.path.isfile(gs_exe):
        raise FileNotFoundError(f"找不到 Ghostscript 執行檔：{gs_exe}")
    if not os.path.isfile(src):
        raise FileNotFoundError(f"找不到來源檔案：{src}")
    ensure_distinct(src, dst)
    ensure_pdf_file(src)
    args = build_gs_args(gs_exe, src, dst + ".part", level, password)
    # pikepdf 打不開（損壞）時仍交給 Ghostscript 試試，只是無法比對頁數。
    pages = count_pages(src, password)
    before = os.path.getsize(src)
    result["before"] = before
    part = dst + ".part"
    remove_quietly(part)
    try:
        returncode, _, stderr = run_process(args, timeout, cancel_event)
    except OSError as exc:
        result["message"] = f"無法啟動 Ghostscript：{exc}"
        return result
    except ProcessCancelled:
        remove_quietly(part)
        result["cancelled"] = True
        result["message"] = "已取消"
        return result
    except ProcessTimeout:
        remove_quietly(part)
        result["timeout"] = True
        result["message"] = f"壓縮逾時（{timeout} 秒）"
        return result

    if returncode != 0:
        detail = stderr.decode("utf-8", errors="replace").strip().splitlines()
        tail = detail[-1][:300] if detail else f"結束碼 {returncode}"
        remove_quietly(part)
        result["message"] = f"Ghostscript 失敗：{tail}"
        return result
    if not os.path.isfile(part):
        result["message"] = "Ghostscript 未產生輸出檔"
        return result

    out_pages, visible = _output_info(part)
    # 來源 pikepdf 打不開（頁數未知）時無法比對頁數，至少要確認輸出不是只有空白頁。
    if pages is None and out_pages and not visible:
        remove_quietly(part)
        result["message"] = "Ghostscript 讀不到來源內容（輸出只有空白頁），未產生輸出檔"
        return result
    if out_pages is None or out_pages == 0 or (pages is not None and out_pages != pages):
        remove_quietly(part)
        found = "無法開啟" if out_pages is None else f"{out_pages} 頁"
        result["message"] = f"壓縮結果頁數不符（原檔 {pages if pages is not None else '?'} 頁，輸出 {found}），未產生輸出檔"
        return result

    after = os.path.getsize(part)
    result["after"] = after
    if after >= before:
        remove_quietly(part)
        result["bigger"] = True
        result["message"] = "壓縮後沒有變小，已保留原檔"
        return result
    os.replace(part, dst)
    result["ok"] = True
    result["output"] = dst
    result["message"] = "壓縮完成"
    return result
