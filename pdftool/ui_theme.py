"""外觀：Sun Valley 主題（sv-ttk，Windows 11 風格）、高 DPI 支援、字型與非 ttk 元件的配色。"""

import ctypes
import os
import sys
import tkinter as tk
from tkinter import font as tkfont

FONT_FAMILY = "Microsoft JhengHei UI"

# 非 ttk 元件（Listbox、Canvas）與結果表格的文字顏色，sv-ttk 不會幫它們換色。
PALETTES = {
    "light": {
        "list_bg": "#fbfbfb", "list_fg": "#1c1c1c", "select_bg": "#0067c0", "select_fg": "#ffffff",
        "canvas_bg": "#f3f3f3", "card_bg": "#ffffff", "card_border": "#d0d0d0", "text": "#1c1c1c",
        "muted": "#5f5f5f", "ok": "#0f7b0f", "fail": "#c42b1c", "cancel": "#8a5a00",
        "selected_cell": "#cce4f7", "accent": "#0067c0", "drop": "#c42b1c",
    },
    "dark": {
        "list_bg": "#2b2b2b", "list_fg": "#f0f0f0", "select_bg": "#4cc2ff", "select_fg": "#000000",
        "canvas_bg": "#202020", "card_bg": "#2b2b2b", "card_border": "#3d3d3d", "text": "#f0f0f0",
        "muted": "#a8a8a8", "ok": "#6ccb5f", "fail": "#ff99a4", "cancel": "#fce100",
        "selected_cell": "#16486a", "accent": "#4cc2ff", "drop": "#ff99a4",
    },
}


def enable_dpi_awareness():
    """在建立視窗前呼叫：讓 Windows 不再把整個視窗點陣放大，文字在 125%／150% 縮放下才清楚。"""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            pass


def ui_scale(widget):
    """目前螢幕相對於 96 DPI 的倍率；像素寫死的尺寸（視窗大小、縮圖）都要乘上它。"""
    return max(1.0, widget.winfo_fpixels("1i") / 96.0)


def apply_theme(root, mode):
    """mode 是 light 或 dark。回傳對應的配色表。"""
    import sv_ttk

    sv_ttk.set_theme(mode, root)
    # sv-ttk 靠主視窗類別的 <<ThemeChanged>> 事件設定底色；tkinterdnd2 的主視窗類別不同收不到，
    # 標籤與選項就會保留系統灰底，所以這裡直接呼叫它的配色程序。
    root.tk.call("configure_colors")
    # Sun Valley 預設用 Segoe UI，中文會退回細明體；統一改成微軟正黑體。
    for name in tkfont.names(root):
        if name.startswith(("Tk", "SunValley")):
            try:
                named = tkfont.nametofont(name, root)
                named.configure(family=FONT_FAMILY)
                # 內文、按鈕、清單統一 10 點（Sun Valley 預設偏小，中文更明顯）。
                if name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "SunValleyBodyFont",
                            "SunValleyCaptionFont"):
                    named.configure(size=10 if name != "SunValleyCaptionFont" else 9)
            except tk.TclError:
                pass
    from tkinter import ttk

    palette = PALETTES[mode]
    style = ttk.Style(root)
    style.configure("Muted.TLabel", foreground=palette["muted"])
    style.configure("Ok.TLabel", foreground=palette["ok"])
    style.configure("Fail.TLabel", foreground=palette["fail"])
    style.configure("Title.TLabel", font=(FONT_FAMILY, 16, "bold"))
    style.configure("Section.TLabel", font=(FONT_FAMILY, 12, "bold"))
    style.configure("TLabelframe.Label", font=(FONT_FAMILY, 10, "bold"))
    style.configure("Treeview", rowheight=int(26 * ui_scale(root)))
    _title_bar(root, mode)
    return PALETTES[mode]


def _title_bar(root, mode):
    """Windows 10 1809+／11：標題列跟著深色模式變色（不支援的系統直接略過）。"""
    if sys.platform != "win32":
        return
    try:
        root.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
        value = ctypes.c_int(1 if mode == "dark" else 0)
        for attribute in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE（新、舊編號）
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(value),
                                                          ctypes.sizeof(value)) == 0:
                break
    except (AttributeError, OSError):
        pass


def icon_path(name="app.ico"):
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", name)


def set_window_icon(root):
    path = icon_path()
    if os.path.isfile(path):
        try:
            root.iconbitmap(default=path)
        except tk.TclError:
            pass


def style_listbox(listbox, palette):
    listbox.configure(background=palette["list_bg"], foreground=palette["list_fg"],
                      selectbackground=palette["select_bg"], selectforeground=palette["select_fg"],
                      highlightthickness=1, highlightbackground=palette["card_border"],
                      highlightcolor=palette["accent"], relief="flat", borderwidth=0)
