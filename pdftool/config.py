"""讀取與驗證設定檔。"""

import json
import os

DEFAULT_GS_PATH = r"C:\Program Files\gs\gs10.04.0\bin\gswin64c.exe"
DEFAULT_TIMEOUT = 300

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


def load_config(path):
    config = {
        "ghostscript_path": DEFAULT_GS_PATH,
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
    else:
        config["warnings"].append("找不到設定檔，使用預設值")

    gs_path = raw.get("ghostscript_path")
    if isinstance(gs_path, str) and gs_path.strip():
        config["ghostscript_path"] = gs_path.strip()
    elif gs_path is not None:
        config["warnings"].append("ghostscript_path 格式不正確，使用預設路徑")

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

    config["ghostscript_available"] = bool(config["ghostscript_path"]) and os.path.isfile(
        config["ghostscript_path"]
    )
    if not config["ghostscript_available"]:
        config["warnings"].append(
            f"找不到 Ghostscript 執行檔：{config['ghostscript_path']}，壓縮功能無法使用"
        )
    return config
