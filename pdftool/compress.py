"""Ghostscript 壓縮。"""

import os
import subprocess
import time

from .config import LEVELS, normalize_level

_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def build_gs_args(gs_exe, src, dst, level):
    key = normalize_level(level)
    if not gs_exe or not str(gs_exe).strip():
        raise ValueError("Ghostscript 執行檔路徑不可為空")
    if not src or not dst:
        raise ValueError("來源與輸出檔路徑不可為空")
    return [
        str(gs_exe),
        "-dBATCH",
        "-dNOPAUSE",
        "-dQUIET",
        "-dSAFER",
        "-sDEVICE=pdfwrite",
        "-dCompatibilityLevel=1.5",
        f"-dPDFSETTINGS={LEVELS[key]}",
        f"-sOutputFile={dst}",
        str(src),
    ]


def _remove(path):
    try:
        if os.path.exists(path):
            os.remove(path)
    except OSError:
        pass


def compress_pdf(src, dst, level, gs_exe, timeout=300, cancel_event=None):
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
    before = os.path.getsize(src)
    result["before"] = before
    part = dst + ".part"
    _remove(part)
    args = build_gs_args(gs_exe, src, part, level)
    try:
        proc = subprocess.Popen(
            args,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=_CREATE_NO_WINDOW,
        )
    except OSError as exc:
        result["message"] = f"無法啟動 Ghostscript：{exc}"
        return result

    start = time.monotonic()
    stderr = b""
    try:
        while True:
            try:
                _, stderr = proc.communicate(timeout=0.25)
                break
            except subprocess.TimeoutExpired:
                pass
            if cancel_event is not None and cancel_event.is_set():
                proc.kill()
                proc.communicate()
                _remove(part)
                result["cancelled"] = True
                result["message"] = "已取消"
                return result
            if time.monotonic() - start > timeout:
                proc.kill()
                proc.communicate()
                _remove(part)
                result["timeout"] = True
                result["message"] = f"壓縮逾時（{timeout} 秒）"
                return result
    finally:
        if proc.poll() is None:
            proc.kill()

    if proc.returncode != 0:
        detail = stderr.decode("utf-8", errors="replace").strip().splitlines()
        tail = detail[-1][:300] if detail else f"結束碼 {proc.returncode}"
        _remove(part)
        result["message"] = f"Ghostscript 失敗：{tail}"
        return result
    if not os.path.isfile(part):
        result["message"] = "Ghostscript 未產生輸出檔"
        return result

    after = os.path.getsize(part)
    result["after"] = after
    if after >= before:
        _remove(part)
        result["bigger"] = True
        result["message"] = "壓縮後沒有變小，已保留原檔"
        return result
    os.replace(part, dst)
    result["ok"] = True
    result["output"] = dst
    result["message"] = "壓縮完成"
    return result
