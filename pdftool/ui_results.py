"""處理結果表格：每一列記住輸出檔與來源檔；按兩下開啟輸出檔，右鍵可開啟檔案、所在資料夾或複製路徑。

批次處理與圖片分頁共用。
"""

import os
import subprocess
import tkinter as tk
from tkinter import messagebox, ttk

COLUMNS = ("file", "action", "before", "after", "change", "duration", "status")
HEADINGS = {
    "file": ("檔案", 220), "action": ("動作", 80), "before": ("處理前", 90), "after": ("處理後", 90),
    "change": ("變化", 70), "duration": ("耗時", 90), "status": ("結果", 240),
}


class ResultTable:
    def __init__(self, parent, scale, set_status, height=7):
        """parent 裡用 grid 放表格與捲軸；set_status(文字) 用來在狀態列顯示提示。"""
        self.set_status = set_status
        self.tree = ttk.Treeview(parent, columns=COLUMNS, show="headings", height=height)
        for column in COLUMNS:
            text, width = HEADINGS[column]
            self.tree.heading(column, text=text, anchor="w")
            self.tree.column(column, width=int(width * scale), anchor="w", stretch=column == "status")
        scroll = ttk.Scrollbar(parent, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        self._paths = {}  # 表格列 → (輸出檔, 來源檔)
        self._menu_item = ""
        self.menu = tk.Menu(parent, tearoff=0)
        self.menu.add_command(label="開啟輸出檔", command=lambda: self.menu_action("open"))
        self.menu.add_command(label="開啟所在資料夾", command=lambda: self.menu_action("folder"))
        self.menu.add_command(label="複製路徑", command=lambda: self.menu_action("copy"))
        self.tree.bind("<Double-1>", self._on_double)
        self.tree.bind("<Button-3>", self._on_menu)

    def apply_palette(self, palette):
        for tag in ("ok", "fail", "cancel"):
            self.tree.tag_configure(tag, foreground=palette[tag])

    def add(self, values, tag, output=None, source=None):
        item = self.tree.insert("", "end", values=values, tags=(tag,))
        self._paths[item] = (output, source)
        self.tree.yview_moveto(1.0)
        return item

    def add_row(self, row):
        """批次處理的列（BatchRunner／圖片工作產生的 dict）。"""
        tag = "ok" if row["ok"] else ("cancel" if row["cancelled"] else "fail")
        status = row["status"] if not row["message"] else f"{row['status']}｜{row['message']}"
        return self.add((row["file"], row["action"], row["before"], row["after"], row["change"],
                         row.get("duration", ""), status), tag, output=row.get("output"), source=row.get("path"))

    def target(self, item):
        """這一列要開啟的檔案：有輸出檔就用輸出檔，否則用來源檔（失敗、取消、未變小的列）。"""
        output, source = self._paths.get(item, (None, None))
        if output and os.path.exists(output):
            return output, True
        if source and os.path.exists(source):
            return source, False
        return None, False

    def _on_double(self, event):
        item = self.tree.identify_row(event.y)
        if not item:
            return
        path, is_output = self.target(item)
        if path and is_output:
            self.open_path(path)
        elif path:
            self.set_status("這一列沒有產生輸出檔；可以按右鍵開啟來源檔或所在資料夾。")
        else:
            self.set_status("找不到這一列的檔案，可能已被移動或刪除。")

    def _on_menu(self, event):
        item = self.tree.identify_row(event.y)
        if not item:
            return
        self.tree.selection_set(item)
        path, is_output = self.target(item)
        self.menu.entryconfigure(0, label="開啟輸出檔" if is_output else "開啟來源檔",
                                 state="normal" if path else "disabled")
        for index in (1, 2):
            self.menu.entryconfigure(index, state="normal" if path else "disabled")
        self._menu_item = item
        try:
            self.menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.menu.grab_release()

    def menu_action(self, action, item=None):
        path, _ = self.target(item if item is not None else self._menu_item)
        if not path:
            return
        if action == "open":
            self.open_path(path)
        elif action == "folder":
            # explorer 的 /select 會開啟資料夾並選取該檔案。
            subprocess.Popen(f'explorer /select,"{os.path.normpath(path)}"')
        elif action == "copy":
            self.tree.clipboard_clear()
            self.tree.clipboard_append(os.path.normpath(path))
            self.set_status(f"已複製路徑：{path}")

    def open_path(self, path):
        try:
            os.startfile(path)
        except OSError as exc:
            messagebox.showerror("無法開啟", f"{path}\n{exc}", parent=self.tree)
