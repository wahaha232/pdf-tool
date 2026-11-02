"""讀取與驗證設定檔。"""

import json
import os
import sys

from .gsfind import bundled_dir, find_ghostscript

DEFAULT_TIMEOUT = 300
CONFIG_NAME = "config.json"

LEVELS = {
    "extreme": "/screen",
    "recommended": "/ebook",
    "low": "/printer",
}

LEVEL_LABELS = {
    "extreme": "極限",
    "recommended": "建議",
    "low": "低",
}

_ALIASES = {
    "extreme": "extreme",
    "screen": "extreme",
    "極限": "extreme",
    "recommended": "recommended",
    "recommend": "recommended",
    "ebook": "recommended",
    "建議": "recommended",
    "low": "low",
    "printer": "low",
    "低": "low",
}


def normalize_level(level):
    if not isinstance(level, str):
        raise ValueError(f"壓縮等級必須是字串：{level!r}")
    key = _ALIASES.get(level.strip().lower())
    if key is None:
        raise ValueError(f"不支援的壓縮等級：{level}")
    return key


def app_dir():
    """設定檔所在的資料夾：打包成 exe 時是 exe 旁邊，原始碼執行時是專案根目錄。"""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def default_config_path():
    return os.path.join(app_dir(), CONFIG_NAME)


def load_config(path, finder=find_ghostscript, ocr_finder="auto"):
    """讀取設定檔。ghostscript_path 沒有設定或路徑無效時，用 finder 自動尋找。

    ocr_finder 用來尋找 Tesseract；"auto" 表示用 ocr.find_tesseract，None 表示不找（測試用）。
    """
    if ocr_finder == "auto":
        from .ocr import find_tesseract as ocr_finder
    config = {
        "ghostscript_path": "",
        "ghostscript_source": None,
        "default_level": "recommended",
        "timeout_seconds": DEFAULT_TIMEOUT,
        "ghostscript_available": False,
        "config_path": os.path.abspath(path) if path else None,
        "warnings": [],
    }
    raw = {}
    if path and os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                raw = json.load(fh)
            if not isinstance(raw, dict):
                config["warnings"].append("設定檔內容不是物件，已全部改用預設值")
                raw = {}
        except (OSError, ValueError) as exc:
            config["warnings"].append(f"無法讀取設定檔，改用預設值：{exc}")
    # 沒有設定檔是正常的：Ghostscript 會自動尋找，其他項目用預設值。

    configured = raw.get("ghostscript_path")
    if configured is not None and not isinstance(configured, str):
        config["warnings"].append("ghostscript_path 格式不正確，改為自動尋找")
        configured = None
    configured = (configured or "").strip()

    level = raw.get("default_level")
    if level is not None:
        try:
            config["default_level"] = normalize_level(level)
        except ValueError:
            config["warnings"].append(f"default_level 不正確（{level}），改用建議等級")

    timeout = raw.get("timeout_seconds")
    if timeout is not None:
        try:
            value = int(timeout)
            if value <= 0:
                raise ValueError(timeout)
            config["timeout_seconds"] = value
        except (TypeError, ValueError):
            config["warnings"].append(f"timeout_seconds 不正確（{timeout}），改用 {DEFAULT_TIMEOUT} 秒")

    if configured and os.path.isfile(configured):
        config["ghostscript_path"] = configured
        config["ghostscript_source"] = "config"
    else:
        found = finder() if finder else None
        if found:
            config["ghostscript_path"] = found
            in_bundle = os.path.normcase(os.path.dirname(found)) == os.path.normcase(bundled_dir())
            config["ghostscript_source"] = "bundled" if in_bundle else "auto"
            if configured:
                config["warnings"].append(f"設定的 Ghostscript 路徑不存在（{configured}），已自動改用 {found}")
        else:
            config["ghostscript_path"] = configured
            config["warnings"].append(
                "找不到 Ghostscript，壓縮功能無法使用"
                + (f"（設定的路徑不存在：{configured}）" if configured else "")
            )
    config["ghostscript_available"] = config["ghostscript_source"] is not None
    _load_ocr(config, raw, ocr_finder)
    return config


def _load_ocr(config, raw, ocr_finder):
    """OCR 用的 Tesseract 與語言檔。缺少時只停用 OCR，不加警告（多數使用者不需要 OCR）。"""
    from . import ocr  # ocr 會匯入本模組，延後匯入避免循環

    configured = raw.get("tesseract_path")
    exe = configured if isinstance(configured, str) and os.path.isfile(configured) else None
    if exe is None and ocr_finder:
        exe = ocr_finder()
    tessdata = ocr.find_tessdata(exe) if exe else None
    config["tesseract_path"] = exe or ""
    config["tessdata_dir"] = tessdata or ""
    config["ocr_languages"] = ocr.available_languages(tessdata)
    # 至少要有介面上能選的一種語言，而且有 pdf.ttf（Tesseract 輸出 PDF 必需），才算可以用。
    config["ocr_available"] = bool(exe and ocr.has_pdf_font(tessdata)
                                   and set(config["ocr_languages"]) & set(ocr.DEFAULT_LANGS))
    config["tesseract_bundled"] = bool(
        exe and os.path.normcase(os.path.dirname(exe)) == os.path.normcase(ocr.bundled_tesseract_dir())
    )
