"""「設定」分頁：外觀、視窗行為（縮到圖示區）、外部程式狀態、關於。"""

import os
import tkinter as tk
from tkinter import ttk

from . import __version__
from .settings import settings_path


class SettingsTab:
    def __init__(self, notebook, settings, on_change, status_text):
        """on_change(新設定) 在任何選項改變時呼叫；status_text 是外部程式狀態的多行文字。"""
        self.frame = ttk.Frame(notebook, padding=16)
        notebook.add(self.frame, text="設定")
        self.on_change = on_change
        self.theme_var = tk.StringVar(value=settings["theme"])
        self.minimize_var = tk.BooleanVar(value=settings["minimize_to_tray"])
        self.close_var = tk.BooleanVar(value=settings["close_to_tray"])
        self.notify_var = tk.BooleanVar(value=settings["notify_when_done"])
        self.status_var = tk.StringVar(value=status_text)
        self._build()

    def _section(self, row, title):
        ttk.Label(self.frame, text=title, style="Section.TLabel").grid(
            row=row, column=0, sticky="w", pady=(0 if row == 0 else 18, 6))
        box = ttk.Frame(self.frame)
        box.grid(row=row + 1, column=0, sticky="ew", padx=(4, 0))
        return box

    def _build(self):
        self.frame.columnconfigure(0, weight=1)

        box = self._section(0, "外觀")
        for text, value in (("跟隨 Windows", "system"), ("淺色", "light"), ("深色", "dark")):
            ttk.Radiobutton(box, text=text, value=value, variable=self.theme_var,
                            command=self._changed).pack(side="left", padx=(0, 18))

        box = self._section(2, "視窗")
        ttk.Checkbutton(box, text="按「最小化」時縮到右下角的通知區域圖示", variable=self.minimize_var,
                        command=self._changed, style="Switch.TCheckbutton").pack(anchor="w", pady=2)
        ttk.Checkbutton(box, text="按「✕」關閉視窗時縮到通知區域，不結束程式（要結束請在圖示上按右鍵 →「結束」）",
                        variable=self.close_var, command=self._changed,
                        style="Switch.TCheckbutton").pack(anchor="w", pady=2)
        ttk.Checkbutton(box, text="視窗縮在通知區域時，處理完成跳出通知", variable=self.notify_var,
                        command=self._changed, style="Switch.TCheckbutton").pack(anchor="w", pady=2)

        box = self._section(4, "外部程式")
        ttk.Label(box, textvariable=self.status_var, justify="left").pack(anchor="w")

        box = self._section(6, "關於")
        ttk.Label(box, text=f"PDF 工具 {__version__}", justify="left").pack(anchor="w")
        ttk.Label(box, text=f"偏好設定檔：{settings_path()}", style="Muted.TLabel").pack(anchor="w", pady=(2, 0))
        credits = "\n".join((
            "介面：Sun Valley 主題（sv-ttk，MIT）",
            "通知區域圖示：pystray（LGPL-3.0）",
            "PDF 處理：pikepdf（MPL-2.0）、pdfium（Apache-2.0）",
            "外部程式：Ghostscript（AGPL）、Tesseract OCR（Apache-2.0）",
        ))
        ttk.Label(box, text=credits, justify="left", style="Muted.TLabel").pack(anchor="w", pady=(6, 0))
        open_button = ttk.Button(box, text="開啟偏好設定資料夾", command=self._open_settings_folder)
        open_button.pack(anchor="w", pady=(8, 0))

    def values(self):
        return {
            "theme": self.theme_var.get(),
            "minimize_to_tray": self.minimize_var.get(),
            "close_to_tray": self.close_var.get(),
            "notify_when_done": self.notify_var.get(),
        }

    def _changed(self):
        self.on_change(self.values())

    def _open_settings_folder(self):
        folder = os.path.dirname(settings_path())
        os.makedirs(folder, exist_ok=True)
        os.startfile(folder)
