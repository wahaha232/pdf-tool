"""使用者偏好設定（外觀主題、縮到圖示區），由「設定」分頁修改。

和 config.json 分開：config.json 是手動編輯的進階設定（外部程式路徑等），
settings.json 是介面上按一按就會改的偏好。

存放位置：
- 打包成 exe：存在 exe 旁邊，整個資料夾複製到別台電腦或 USB 時偏好會一起帶走；
  資料夾不能寫入（例如放在 Program Files）時才改存 %APPDATA%\\PDFTool\\settings.json。
- 原始碼執行：存在 %APPDATA%\\PDFTool\\settings.json。
"""

import functools
import json
import os
import sys
import tempfile

SETTINGS_NAME = "settings.json"
THEMES = ("system", "light", "dark")
DEFAULTS = {
    "theme": "system",            # system：跟隨 Windows 的淺色／深色模式
    "minimize_to_tray": True,     # 按「最小化」時縮到右下角圖示區
    "close_to_tray": False,       # 按 ✕ 時縮到圖示區，而不是結束程式
    "notify_when_done": True,     # 視窗藏在圖示區時，處理完成跳出通知
}


def appdata_settings_path():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "PDFTool", SETTINGS_NAME)


@functools.lru_cache(maxsize=None)
def _writable(folder):
    """實際建立一個暫存檔測試；os.access 在 Windows 上看不出 Program Files 這類權限限制。"""
    try:
        fd, probe = tempfile.mkstemp(prefix=".write-test-", dir=folder)
    except OSError:
        return False
    os.close(fd)
    try:
        os.remove(probe)
    except OSError:
        pass
    return True


def settings_path(frozen=None, folder=None):
    """frozen、folder 給測試用；預設依目前是否為打包後的 exe 判斷。"""
    if frozen is None:
        frozen = bool(getattr(sys, "frozen", False))
    if frozen:
        if folder is None:
            from .config import app_dir  # config 匯入 gsfind，延後匯入讓本模組保持輕量

            folder = app_dir()
        if _writable(folder):
            return os.path.join(folder, SETTINGS_NAME)
    return appdata_settings_path()


def load_settings(path=None, fallback=None):
    """讀取設定；檔案不存在、損壞或欄位不正確時，該欄位使用預設值。

    沒有指定 path 且 exe 旁邊還沒有設定檔時，沿用舊版存在 %APPDATA% 的設定（fallback），
    之後儲存就會寫到 exe 旁邊。
    """
    if path is None:
        path = settings_path()
        if fallback is None and path != appdata_settings_path():
            fallback = appdata_settings_path()
    if fallback and not os.path.isfile(path) and os.path.isfile(fallback):
        path = fallback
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
