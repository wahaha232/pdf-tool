"""PDF 資訊檢查與解除權限限制。"""

import os

import pikepdf


class PdfToolError(RuntimeError):
    pass


class PasswordIncorrectError(PdfToolError):
    pass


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
    except pikepdf.PasswordError as exc:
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
    src = os.fspath(src)
    if not os.path.isfile(src):
        raise FileNotFoundError(f"找不到檔案：{src}")
    try:
        pdf = pikepdf.open(src, password="" if password is None else password)
    except pikepdf.PasswordError as exc:
        raise PasswordIncorrectError("開啟密碼錯誤或未提供") from exc
    except pikepdf.PdfError as exc:
        raise PdfToolError(f"無法開啟 PDF：{exc}") from exc
    try:
        pdf.save(dst)
    except Exception:
        pdf.close()
        try:
            if os.path.exists(dst):
                os.remove(dst)
        except OSError:
            pass
        raise
    pdf.close()
    return dst
