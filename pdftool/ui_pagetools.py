"""「頁面工具」分頁：拆分 PDF、移除頁面、提取頁面（單一檔案，依頁碼操作）。"""

import os
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from .pageops import extract_pages, remove_pages, split_pdf
from .paths import build_output_path
from .pdfops import PasswordIncorrectError, PdfToolError, inspect_pdf
from .ui_async import BackgroundTask


class PageToolsTab:
    def __init__(self, notebook, dnd_files=None):
        self.frame = ttk.Frame(notebook, padding=10)
        notebook.add(self.frame, text="頁面工具")
        self.path = None
        self.page_count = 0
        self.password = None
        self.file_var = tk.StringVar(value="（尚未選擇檔案）")
        self.info_var = tk.StringVar(value="")
        self.op_var = tk.StringVar(value="split")
        self.split_mode = tk.StringVar(value="every")
        self.every_var = tk.StringVar(value="1")
        self.pages_var = tk.StringVar(value="")
        self.out_dir = None
        self.out_var = tk.StringVar(value="（與原檔相同的資料夾）")
        self.result_var = tk.StringVar(value="")
        self._last_output_dir = None
        self._task = BackgroundTask(self.frame)
        self._build(dnd_files)
        self._sync_state()

    def _build(self, dnd_files):
        f = self.frame
        f.columnconfigure(1, weight=1)

        ttk.Label(f, text="檔案：").grid(row=0, column=0, sticky="w")
        file_label = ttk.Label(f, textvariable=self.file_var, relief="sunken", padding=(6, 3))
        file_label.grid(row=0, column=1, sticky="ew")
        ttk.Button(f, text="選擇…", command=self._choose_file).grid(row=0, column=2, padx=(6, 0))
        ttk.Label(f, textvariable=self.info_var, style="Muted.TLabel").grid(
            row=1, column=1, sticky="w", pady=(2, 10))
        if dnd_files:
            file_label.drop_target_register(dnd_files)
            file_label.dnd_bind("<<Drop>>", self._on_drop)

        ops = ttk.LabelFrame(f, text="要做什麼", padding=8)
        ops.grid(row=2, column=0, columnspan=3, sticky="ew")
        ops.columnconfigure(2, weight=1)
        ttk.Radiobutton(ops, text="拆分 PDF", value="split", variable=self.op_var,
                        command=self._sync_state).grid(row=0, column=0, sticky="w")
        self.every_radio = ttk.Radiobutton(ops, text="每", value="every", variable=self.split_mode,
                                           command=self._sync_state)
        self.every_radio.grid(row=0, column=1, sticky="w", padx=(18, 0))
        every_box = ttk.Frame(ops)
        every_box.grid(row=0, column=2, sticky="w")
        self.every_entry = ttk.Spinbox(every_box, from_=1, to=9999, width=5, textvariable=self.every_var)
        self.every_entry.pack(side="left")
        ttk.Label(every_box, text="頁存成一個檔案").pack(side="left", padx=(4, 0))
        self.ranges_radio = ttk.Radiobutton(ops, text="依下方頁碼，每一段存成一個檔案", value="ranges",
                                            variable=self.split_mode, command=self._sync_state)
        self.ranges_radio.grid(row=1, column=1, columnspan=2, sticky="w", padx=(18, 0))
        ttk.Radiobutton(ops, text="移除頁面（刪掉下方頁碼，其餘另存）", value="remove", variable=self.op_var,
                        command=self._sync_state).grid(row=2, column=0, columnspan=3, sticky="w", pady=(8, 0))
        ttk.Radiobutton(ops, text="提取頁面（只保留下方頁碼，依輸入順序另存成一個檔案）", value="extract",
                        variable=self.op_var, command=self._sync_state).grid(
            row=3, column=0, columnspan=3, sticky="w", pady=(4, 0))

        pages = ttk.Frame(f)
        pages.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(10, 0))
        pages.columnconfigure(1, weight=1)
        ttk.Label(pages, text="頁碼：").grid(row=0, column=0, sticky="w")
        self.pages_entry = ttk.Entry(pages, textvariable=self.pages_var)
        self.pages_entry.grid(row=0, column=1, sticky="ew")
        ttk.Label(pages, text="例如 1-3, 5, 8-（「8-」表示第 8 頁到最後一頁）", style="Muted.TLabel").grid(
            row=1, column=1, sticky="w")

        out = ttk.Frame(f)
        out.grid(row=4, column=0, columnspan=3, sticky="ew", pady=(10, 0))
        out.columnconfigure(1, weight=1)
        ttk.Label(out, text="輸出到：").grid(row=0, column=0, sticky="w")
        ttk.Label(out, textvariable=self.out_var, style="Muted.TLabel").grid(row=0, column=1, sticky="w")
        ttk.Button(out, text="選擇…", command=self._choose_out_dir).grid(row=0, column=2, padx=(6, 0))
        ttk.Button(out, text="原檔資料夾", command=self._reset_out_dir).grid(row=0, column=3, padx=(6, 0))

        actions = ttk.Frame(f)
        actions.grid(row=5, column=0, columnspan=3, sticky="w", pady=(14, 0))
        self.run_button = ttk.Button(actions, text="執行", command=self._run)
        self.run_button.pack(side="left")
        self.open_button = ttk.Button(actions, text="開啟輸出資料夾", command=self._open_output, state="disabled")
        self.open_button.pack(side="left", padx=(6, 0))
        ttk.Label(f, textvariable=self.result_var, wraplength=1200).grid(
            row=6, column=0, columnspan=3, sticky="w", pady=(10, 0))

    # ---- 狀態 ---------------------------------------------------------------
    def _sync_state(self):
        splitting = self.op_var.get() == "split"
        for widget in (self.every_radio, self.ranges_radio):
            widget.configure(state="normal" if splitting else "disabled")
        self.every_entry.configure(state="normal" if splitting and self.split_mode.get() == "every" else "disabled")
        needs_pages = not splitting or self.split_mode.get() == "ranges"
        self.pages_entry.configure(state="normal" if needs_pages else "disabled")
        self.run_button.configure(state="normal" if self.path and not self._task.busy else "disabled")

    def _choose_file(self):
        path = filedialog.askopenfilename(parent=self.frame, title="選擇 PDF",
                                          filetypes=[("PDF 檔案", "*.pdf"), ("所有檔案", "*.*")])
        if path:
            self.set_file(path)

    def _on_drop(self, event):
        for path in self.frame.tk.splitlist(event.data):
            if path.lower().endswith(".pdf") and os.path.isfile(path):
                self.set_file(path)
                return

    def set_file(self, path):
        if self._task.busy:
            return
        path = os.path.normpath(path)
        try:
            info = inspect_pdf(path)
        except (OSError, PdfToolError) as exc:
            messagebox.showerror("無法開啟", str(exc), parent=self.frame)
            return
        password = None
        if info["needs_password"]:
            password = simpledialog.askstring("需要開啟密碼", f"{os.path.basename(path)} 設有開啟密碼，請輸入：",
                                              show="*", parent=self.frame)
            if not password:
                return
            try:
                import pikepdf

                with pikepdf.open(path, password=password) as pdf:
                    info["pages"] = len(pdf.pages)
            except Exception:
                messagebox.showerror("密碼錯誤", "開啟密碼錯誤。", parent=self.frame)
                return
        self.path, self.password, self.page_count = path, password, info["pages"]
        self.file_var.set(path)
        self.info_var.set(f"共 {self.page_count} 頁" + ("（已輸入開啟密碼）" if password else ""))
        self.result_var.set("")
        self._sync_state()

    def _choose_out_dir(self):
        folder = filedialog.askdirectory(parent=self.frame, title="選擇輸出資料夾")
        if folder:
            self.out_dir = os.path.normpath(folder)
            self.out_var.set(self.out_dir)

    def _reset_out_dir(self):
        self.out_dir = None
        self.out_var.set("（與原檔相同的資料夾）")

    # ---- 執行 ---------------------------------------------------------------
    def _run(self):
        if not self.path:
            return
        out_dir = self.out_dir or os.path.dirname(self.path)
        if not os.path.isdir(out_dir):
            messagebox.showerror("輸出資料夾", "輸出資料夾不存在，請重新選擇。", parent=self.frame)
            return
        if self._task.busy:
            return
        op = self.op_var.get()
        # 介面上的值在主執行緒讀好，背景執行緒只做檔案處理。
        path, password, pages = self.path, self.password, self.pages_var.get()
        every = None
        if op == "split" and self.split_mode.get() == "every":
            try:
                every = int(self.every_var.get())
            except ValueError:
                messagebox.showerror("無法執行", "每份頁數必須是整數", parent=self.frame)
                return

        def work():
            if op == "split":
                if every is not None:
                    outputs = split_pdf(path, out_dir, every=every, password=password)
                else:
                    outputs = split_pdf(path, out_dir, ranges=pages, password=password)
                names = "、".join(os.path.basename(p) for p in outputs[:5])
                more = f" 等 {len(outputs)} 個檔案" if len(outputs) > 5 else ""
                return f"拆分完成：{names}{more}"
            if op == "remove":
                dst = build_output_path(path, "removed", out_dir)
                result = remove_pages(path, dst, pages, password=password)
                return f"已移除 {result['removed']} 頁，剩 {result['remaining']} 頁：{os.path.basename(dst)}"
            dst = build_output_path(path, "extracted", out_dir)
            result = extract_pages(path, dst, pages, password=password)
            return f"已提取 {result['extracted']} 頁：{os.path.basename(dst)}"

        self.result_var.set("處理中…")
        self._task.start(work, on_done=lambda text: self._run_done(text, out_dir), on_error=self._run_failed)
        self._sync_state()

    def _run_done(self, text, out_dir):
        self.result_var.set(text)
        self._last_output_dir = out_dir
        self.open_button.configure(state="normal")
        self._sync_state()

    def _run_failed(self, exc):
        known = (ValueError, OSError, PdfToolError, PasswordIncorrectError)
        text = str(exc) if isinstance(exc, known) else f"{type(exc).__name__}: {exc}"
        self.result_var.set(f"無法執行：{text}")
        self._sync_state()
        messagebox.showerror("無法執行", text, parent=self.frame)

    def _open_output(self):
        if self._last_output_dir and os.path.isdir(self._last_output_dir):
            os.startfile(self._last_output_dir)
