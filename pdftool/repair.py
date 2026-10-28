"""修復損壞的 PDF。

第一步用 pikepdf（qpdf）開啟：qpdf 會自動重建損壞的 xref 交叉參照表，重新存檔即可修好大部分問題。
qpdf 也打不開時，如果有 Ghostscript，就讓它把能讀到的內容重新輸出成新的 PDF。
"""

import os
import subprocess

import pikepdf

from .pageops import save_pdf
from .pdfops import PasswordIncorrectError, PdfToolError

_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def repair_pdf(src, dst, gs_exe=None, password=None, timeout=300):
    """回傳 {"method": "qpdf" | "ghostscript", "warnings": [...], "pages": n}。"""
    src = os.fspath(src)
    if not os.path.isfile(src):
        raise FileNotFoundError(f"找不到檔案：{src}")
    try:
        pdf = pikepdf.open(src, password="" if password is None else password)
    except pikepdf.PasswordError as exc:
        raise PasswordIncorrectError("開啟密碼錯誤或未提供") from exc
    except pikepdf.PdfError as exc:
        if not gs_exe or not os.path.isfile(gs_exe):
            raise PdfToolError(f"無法修復（需要 Ghostscript 才能處理這種損壞）：{exc}") from exc
        return _repair_with_ghostscript(src, dst, gs_exe, timeout, str(exc))
    try:
        warnings = list(pdf.get_warnings())
        pages = len(pdf.pages)
        if pages == 0:
            raise PdfToolError("修復後沒有任何頁面")
        # 尾端被截斷時，重建的 trailer 只有 /Root；qpdf 存檔不會自動補 /Size，輸出仍會被判定損壞。
        if "/Size" not in pdf.trailer:
            pdf.trailer.Size = len(pdf.objects) + 1
        save_pdf(pdf, dst)
    finally:
        pdf.close()
    return {"method": "qpdf", "warnings": warnings, "pages": pages}


def _repair_with_ghostscript(src, dst, gs_exe, timeout, reason):
    part = dst + ".part"
    args = [gs_exe, "-dBATCH", "-dNOPAUSE", "-dQUIET", "-dSAFER", "-sDEVICE=pdfwrite",
            f"-sOutputFile={part}", src]
    try:
        completed = subprocess.run(args, capture_output=True, timeout=timeout,
                                   creationflags=_CREATE_NO_WINDOW)
        # Ghostscript 讀不到任何頁面時，仍可能回傳 0 並輸出一頁空白，所以要看它的訊息。
        output = (completed.stdout + completed.stderr).decode("utf-8", errors="replace")
        lines = [line.strip() for line in output.splitlines() if line.strip()]
        unreadable = "No pages will be processed" in output or "Couldn't initialise file" in output
        if completed.returncode != 0 or unreadable or not os.path.isfile(part):
            detail = next((line for line in lines if "Error" in line), lines[-1] if lines else "")
            raise PdfToolError("Ghostscript 也無法修復：" + (detail or f"結束碼 {completed.returncode}"))
        with pikepdf.open(part) as fixed:
            pages = len(fixed.pages)
        if pages == 0:
            raise PdfToolError("修復後沒有任何頁面")
        os.replace(part, dst)
        warnings = [reason] + [line for line in lines if line.startswith("****")]
    except subprocess.TimeoutExpired as exc:
        raise PdfToolError(f"修復逾時（{timeout} 秒）") from exc
    except pikepdf.PdfError as exc:
        raise PdfToolError(f"Ghostscript 修復後的檔案仍無法開啟：{exc}") from exc
    finally:
        if os.path.exists(part):
            try:
                os.remove(part)
            except OSError:
                pass
    return {"method": "ghostscript", "warnings": warnings, "pages": pages}
