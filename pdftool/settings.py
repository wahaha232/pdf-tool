"""使用者偏好設定（外觀主題、縮到圖示區），由「設定」分頁修改，存在 %APPDATA%\\PDFTool\\settings.json。

和 config.json 分開：config.json 是放在程式旁邊、手動編輯的進階設定（外部程式路徑等），
settings.json 是介面上按一按就會改的偏好，存在使用者資料夾，換版本或重新打包都會保留。
"""

import json
import os

THEMES = ("system", "light", "dark")
DEFAULTS = {
    "theme": "system",            # system：跟隨 Windows 的淺色／深色模式
    "minimize_to_tray": True,     # 按「最小化」時縮到右下角圖示區
    "close_to_tray": False,       # 按 ✕ 時縮到圖示區，而不是結束程式
    "notify_when_done": True,     # 視窗藏在圖示區時，處理完成跳出通知
}


def settings_path():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "PDFTool", "settings.json")


def load_settings(path=None):
    """讀取設定；檔案不存在、損壞或欄位不正確時，該欄位使用預設值。"""
    path = path or settings_path()
    settings = dict(DEFAULTS)
    try:
        with open(path, encoding="utf-8") as fh:
            raw = json.load(fh)
    except (OSError, ValueError):
        return settings
    if not isinstance(raw, dict):
        return settings
    if raw.get("theme") in THEMES:
        settings["theme"] = raw["theme"]
    for key in ("minimize_to_tray", "close_to_tray", "notify_when_done"):
        if isinstance(raw.get(key), bool):
            settings[key] = raw[key]
    return settings


def save_settings(settings, path=None):
    path = path or settings_path()
    folder = os.path.dirname(path)
    if folder:  # 只給檔名時存在目前的資料夾，os.makedirs("") 會出錯
        os.makedirs(folder, exist_ok=True)
    data = {key: settings.get(key, value) for key, value in DEFAULTS.items()}
    part = path + ".part"
    with open(part, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    os.replace(part, path)
    return path


def resolve_theme(theme, detector=None):
    """把 system 轉成實際的 light／dark；偵測不到時用 light。"""
    if theme in ("light", "dark"):
        return theme
    if detector is None:
        try:
            import darkdetect

            detector = darkdetect.theme
        except ImportError:
            return "light"
    try:
        return "dark" if (detector() or "").lower() == "dark" else "light"
    except Exception:
        return "light"
