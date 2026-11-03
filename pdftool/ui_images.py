"""「圖片」分頁：圖片壓縮與格式轉換（可一次處理多張，也可把多張圖片合併成一個 PDF）。"""

import os
import queue
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from ._local.duration import format_duration
from .format import format_change_ratio, format_size
from .imgtools import (
    COMPRESS_TARGETS,
    CONVERT_TARGETS,
    FORMATS,
    INPUT_EXTS,
    compress_image,
    convert_image,
    images_to_pdf,
)
from .config import LEVEL_LABELS
from .paths import build_converted_path, build_output_path, expand_paths
from .pdfops import OperationCancelled, PdfToolError
from .ui_results import ResultTable
from .ui_theme import style_listbox, ui_scale

COMPRESS_TARGET_LABELS = {"same": "維持原格式", **{k: FORMATS[k][2] for k in COMPRESS_TARGETS if k != "same"}}
CONVERT_TARGET_LABELS = {k: FORMATS[k][2] for k in CONVERT_TARGETS}


def run_images(files, mode, level, target, out_dir, cancel_event, emit):
    """背景執行：逐一壓縮或轉換，每完成一張用 emit(("row", 結果)) 回報。單張失敗不影響其他張。

    回傳 {"total", "ok", "failed", "cancelled", "unchanged"}。
    """
    summary = {"total": len(files), "ok": 0, "failed": 0, "cancelled": 0, "unchanged": 0}
    for done, path in enumerate(files):
        if cancel_event.is_set():
            summary["cancelled"] += len(files) - done
            break
        started = time.monotonic()
        row = {"file": os.path.basename(path), "path": path, "action": "壓縮" if mode == "compress" else "轉換",
               "before": "", "after": "", "change": "", "status": "", "ok": False, "cancelled": False,
               "output": None, "message": "", "duration": ""}
        try:
            before = os.path.getsize(path)
            row["before"] = format_size(before)
            if mode == "compress":
                fmt = None if target == "same" else target
                ext = FORMATS[fmt][1] if fmt else os.path.splitext(path)[1].lower()
                if ext not in (".jpg", ".jpeg", ".png", ".webp"):
                    ext = None  # BMP／TIFF 維持原格式時會轉成 JPG 或 PNG，副檔名等結果出來再決定
                dst = build_output_path(path, "compressed", out_dir, ext=ext or ".tmp")
                result = compress_image(path, dst, level, target)
                if result["ok"] and ext is None:
                    final = build_output_path(path, "compressed", out_dir, ext=FORMATS[result["format"]][1])
                    os.replace(dst, final)
                    result["output"] = final
            else:
                dst = build_converted_path(path, FORMATS[target][1], out_dir)
                result = convert_image(path, dst, target)
                result.setdefault("unchanged", False)
            if result.get("after") is not None:
                row["after"] = format_size(result["after"])
                row["change"] = format_change_ratio(before, result["after"])
            row["message"] = result["message"]
            if result["ok"]:
                row.update(ok=True, status="成功", output=result["output"])
                summary["ok"] += 1
            elif result.get("unchanged"):
                row["status"] = "未變小，保留原檔"
                summary["unchanged"] += 1
            else:
                row["status"] = "失敗"
                summary["failed"] += 1
        except Exception as exc:  # 單張失敗（壞檔、權限、記憶體不足…）只影響這一張
            row["status"] = "失敗"
            row["message"] = str(exc) if isinstance(exc, (PdfToolError, OSError, ValueError)) else \
                f"{type(exc).__name__}: {exc}"
            summary["failed"] += 1
        row["duration"] = format_duration(time.monotonic() - started)
        emit(("row", row))
        emit(("progress", done + 1, len(files)))
    return summary


class ImageTab:
    def __init__(self, notebook, dnd_files=None):
        self.frame = ttk.Frame(notebook, padding=14)
        notebook.add(self.frame, text="圖片")
        self.mode = tk.StringVar(value="compress")
        self.level = tk.StringVar(value="recommended")
        self.compress_target = tk.StringVar(value=COMPRESS_TARGET_LABELS["same"])
        self.convert_target = tk.StringVar(value=CONVERT_TARGET_LABELS["jpg"])
        self.merge_pdf = tk.BooleanVar(value=False)
        self.output_mode = tk.StringVar(value="beside")
        self.output_dir = None
        self.output_dir_var = tk.StringVar(value="（尚未選擇）")
        self.status_var = tk.StringVar(value="")
        self._queue = queue.Queue()
        self._cancel = threading.Event()
        self.busy = False
        self._build(dnd_files)
        self._sync()
        self.frame.after(100, self._pump)

    # ---- 介面 ---------------------------------------------------------------
    def _build(self, dnd_files):
        f = self.frame
        f.columnconfigure(0, weight=1)
        f.rowconfigure(0, weight=2)
        f.rowconfigure(4, weight=3)
        scale = ui_scale(f)

        files = ttk.LabelFrame(f, text="圖片", padding=10)
        files.grid(row=0, column=0, sticky="nsew")
        files.columnconfigure(0, weight=1)
        files.rowconfigure(1, weight=1)
        bar = ttk.Frame(files)
        bar.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        ttk.Button(bar, text="＋ 選擇圖片", command=self._choose_files).pack(side="left")
        ttk.Button(bar, text="＋ 加入資料夾", command=self._choose_folder).pack(side="left", padx=(6, 0))
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=10)
        ttk.Button(bar, text="▲", width=3, command=lambda: self._move(-1)).pack(side="left")
        ttk.Button(bar, text="▼", width=3, command=lambda: self._move(1)).pack(side="left", padx=(4, 0))
        ttk.Button(bar, text="清空清單", command=self._clear).pack(side="right")
        ttk.Button(bar, text="移除所選", command=self._remove).pack(side="right", padx=(0, 6))
        ttk.Label(bar, text="支援 JPG、PNG、WebP、BMP、TIFF；可拖放圖片或資料夾", style="Muted.TLabel").pack(
            side="left", padx=(12, 0))
        self.file_list = tk.Listbox(files, selectmode="extended", height=6, activestyle="none")
        scroll = ttk.Scrollbar(files, orient="vertical", command=self.file_list.yview)
        self.file_list.configure(yscrollcommand=scroll.set)
        self.file_list.grid(row=1, column=0, sticky="nsew")
        scroll.grid(row=1, column=1, sticky="ns")
        if dnd_files:
            self.file_list.drop_target_register(dnd_files)
            self.file_list.dnd_bind("<<Drop>>", self._on_drop)

        options = ttk.Frame(f)
        options.grid(row=1, column=0, sticky="ew", pady=(12, 0))
        options.columnconfigure(0, weight=1)
        options.columnconfigure(1, weight=1)

        compress_box = ttk.LabelFrame(options, text="壓縮", padding=10)
        compress_box.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        ttk.Radiobutton(compress_box, text="壓縮圖片", value="compress", variable=self.mode,
                        command=self._sync).grid(row=0, column=0, columnspan=4, sticky="w")
        self._compress_widgets = []
        for column, key in enumerate(("extreme", "recommended", "low")):
            widget = ttk.Radiobutton(compress_box, text=LEVEL_LABELS[key], value=key, variable=self.level)
            widget.grid(row=1, column=column, sticky="w", padx=(18 if column == 0 else 0, 12), pady=(6, 0))
            self._compress_widgets.append(widget)
        ttk.Label(compress_box, text="輸出格式：").grid(row=2, column=0, sticky="w", padx=(18, 0), pady=(8, 0))
        combo = ttk.Combobox(compress_box, textvariable=self.compress_target, state="readonly", width=12,
                             values=list(COMPRESS_TARGET_LABELS.values()))
        combo.grid(row=2, column=1, columnspan=2, sticky="w", pady=(8, 0))
        self._compress_widgets.append(combo)

        convert_box = ttk.LabelFrame(options, text="格式轉換", padding=10)
        convert_box.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        ttk.Radiobutton(convert_box, text="轉換格式（高品質）", value="convert", variable=self.mode,
                        command=self._sync).grid(row=0, column=0, columnspan=3, sticky="w")
        ttk.Label(convert_box, text="轉成：").grid(row=1, column=0, sticky="w", padx=(18, 0), pady=(6, 0))
        self._convert_combo = ttk.Combobox(convert_box, textvariable=self.convert_target, state="readonly", width=10,
                                           values=list(CONVERT_TARGET_LABELS.values()))
        self._convert_combo.grid(row=1, column=1, sticky="w", pady=(6, 0))
        self._convert_combo.bind("<<ComboboxSelected>>", lambda e: self._sync())
        self._merge_check = ttk.Checkbutton(convert_box, text="轉 PDF 時，全部合併成一個 PDF（依清單順序）",
                                            variable=self.merge_pdf)
        self._merge_check.grid(row=2, column=0, columnspan=3, sticky="w", padx=(18, 0), pady=(8, 0))

        output_box = ttk.LabelFrame(options, text="輸出位置", padding=10)
        output_box.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        ttk.Radiobutton(output_box, text="原檔旁邊", value="beside", variable=self.output_mode).pack(side="left")
        ttk.Radiobutton(output_box, text="指定資料夾", value="folder", variable=self.output_mode,
                        command=self._ensure_output_dir).pack(side="left", padx=(14, 0))
        ttk.Button(output_box, text="選擇…", command=self._choose_output_dir).pack(side="left", padx=(8, 10))
        ttk.Label(output_box, textvariable=self.output_dir_var, style="Muted.TLabel").pack(side="left")

        actions = ttk.Frame(f)
        actions.grid(row=2, column=0, sticky="ew", pady=(14, 0))
        self.start_button = ttk.Button(actions, text="開始", style="Accent.TButton", command=self._start)
        self.start_button.pack(side="left")
        self.cancel_button = ttk.Button(actions, text="取消", state="disabled", command=self._cancel_clicked)
        self.cancel_button.pack(side="right")

        progress_row = ttk.Frame(f)
        progress_row.grid(row=3, column=0, sticky="ew", pady=(12, 0))
        progress_row.columnconfigure(0, weight=1)
        self.progress = ttk.Progressbar(progress_row, mode="determinate", maximum=1)
        self.progress.grid(row=0, column=0, sticky="ew")
        ttk.Label(progress_row, textvariable=self.status_var, style="Muted.TLabel").grid(
            row=1, column=0, sticky="w", pady=(4, 0))

        results = ttk.LabelFrame(f, text="處理結果（按兩下開啟輸出檔，右鍵可開啟所在資料夾）", padding=10)
        results.grid(row=4, column=0, sticky="nsew", pady=(10, 0))
        results.columnconfigure(0, weight=1)
        results.rowconfigure(0, weight=1)
        self.results = ResultTable(results, scale, self.status_var.set, height=6)

    def apply_palette(self, palette):
        style_listbox(self.file_list, palette)
        self.results.apply_palette(palette)

    def _sync(self):
        compressing = self.mode.get() == "compress"
        for widget in self._compress_widgets:
            if isinstance(widget, ttk.Combobox):
                widget.configure(state="readonly" if compressing else "disabled")
            else:
                widget.configure(state="normal" if compressing else "disabled")
        self._convert_combo.configure(state="disabled" if compressing else "readonly")
        to_pdf = not compressing and self._convert_key() == "pdf"
        self._merge_check.configure(state="normal" if to_pdf else "disabled")

    def _compress_key(self):
        return next(k for k, v in COMPRESS_TARGET_LABELS.items() if v == self.compress_target.get())

    def _convert_key(self):
        return next(k for k, v in CONVERT_TARGET_LABELS.items() if v == self.convert_target.get())

    # ---- 清單 ---------------------------------------------------------------
    def add_paths(self, paths):
        existing = set(self.file_list.get(0, "end"))
        found, skipped = expand_paths(paths, INPUT_EXTS)
        added = 0
        for path in found:
            if path not in existing:
                self.file_list.insert("end", path)
                existing.add(path)
                added += 1
        message = f"已加入 {added} 張圖片"
        if skipped:
            message += f"；略過 {skipped} 個本程式產生的壓縮檔"
        self.status_var.set(message)

    def _choose_files(self):
        patterns = " ".join(f"*{ext}" for ext in INPUT_EXTS)
        paths = filedialog.askopenfilenames(parent=self.frame, title="選擇圖片",
                                            filetypes=[("圖片", patterns), ("所有檔案", "*.*")])
        if paths:
            self.add_paths(paths)

    def _choose_folder(self):
        folder = filedialog.askdirectory(parent=self.frame, title="選擇要加入的資料夾（含子資料夾）")
        if folder:
            self.add_paths([folder])

    def _on_drop(self, event):
        self.add_paths(self.frame.tk.splitlist(event.data))

    def _move(self, step):
        selected = list(self.file_list.curselection())
        if not selected:
            return
        if (step < 0 and selected[0] == 0) or (step > 0 and selected[-1] == self.file_list.size() - 1):
            return
        for index in (selected if step < 0 else reversed(selected)):
            text = self.file_list.get(index)
            self.file_list.delete(index)
            self.file_list.insert(index + step, text)
        self.file_list.selection_clear(0, "end")
        for index in selected:
            self.file_list.selection_set(index + step)

    def _remove(self):
        for index in reversed(self.file_list.curselection()):
            self.file_list.delete(index)

    def _clear(self):
        self.file_list.delete(0, "end")
        self.status_var.set("")

    def _choose_output_dir(self):
        folder = filedialog.askdirectory(parent=self.frame, title="選擇輸出資料夾")
        if folder:
            self.output_dir = os.path.normpath(folder)
            self.output_dir_var.set(self.output_dir)
            self.output_mode.set("folder")
        elif self.output_dir is None:
            self.output_mode.set("beside")

    def _ensure_output_dir(self):
        if self.output_dir is None:
            self._choose_output_dir()

    # ---- 執行 ---------------------------------------------------------------
    def _target_files(self):
        selected = [self.file_list.get(i) for i in self.file_list.curselection()]
        return selected or list(self.file_list.get(0, "end"))

    def _start(self):
        if self.busy:
            return
        files = self._target_files()
        if not files:
            messagebox.showinfo("沒有圖片", "請先加入圖片。", parent=self.frame)
            return
        out_dir = None
        if self.output_mode.get() == "folder":
            if not self.output_dir or not os.path.isdir(self.output_dir):
                messagebox.showerror("輸出資料夾", "請先選擇一個存在的輸出資料夾，或改成「原檔旁邊」。",
                                     parent=self.frame)
                return
            out_dir = self.output_dir
        mode = self.mode.get()
        if mode == "convert" and self._convert_key() == "pdf" and self.merge_pdf.get():
            first = files[0]
            dst = filedialog.asksaveasfilename(
                parent=self.frame, title="合併後存成", defaultextension=".pdf",
                initialdir=out_dir or os.path.dirname(first),
                initialfile=os.path.splitext(os.path.basename(first))[0] + "_合併.pdf",
                filetypes=[("PDF 檔案", "*.pdf")])
            if not dst:
                return
            self._run_in_background(lambda: self._merge_work(files, dst), len(files))
            return
        level = self.level.get()
        target = self._compress_key() if mode == "compress" else self._convert_key()
        self._run_in_background(
            lambda: run_images(files, mode, level, target, out_dir, self._cancel, self._queue.put), len(files))

    def _merge_work(self, files, dst):
        started = time.monotonic()
        before = sum(os.path.getsize(p) for p in files)
        pages = images_to_pdf(files, dst, self._cancel,
                              progress=lambda done, total: self._queue.put(("progress", done, total)))
        after = os.path.getsize(dst)
        self._queue.put(("row", {
            "file": os.path.basename(dst), "path": files[0], "action": "轉 PDF", "before": format_size(before),
            "after": format_size(after), "change": "", "status": "成功", "ok": True, "cancelled": False,
            "output": dst, "message": f"{pages} 張圖片依清單順序合併成一個 PDF",
            "duration": format_duration(time.monotonic() - started)}))
        return {"total": len(files), "ok": 1, "failed": 0, "cancelled": 0, "unchanged": 0}

    def _run_in_background(self, work, total):
        self.busy = True
        self._cancel.clear()
        self.start_button.configure(state="disabled")
        self.cancel_button.configure(state="normal")
        self.progress.configure(maximum=max(total, 1), value=0)
        self.status_var.set(f"處理中（0/{total}）…")

        def target():
            try:
                summary = work()
            except OperationCancelled:
                summary = {"total": total, "ok": 0, "failed": 0, "cancelled": total, "unchanged": 0}
            except Exception as exc:
                self._queue.put(("error", str(exc) if isinstance(exc, (PdfToolError, OSError, ValueError))
                                 else f"{type(exc).__name__}: {exc}"))
                summary = None
            self._queue.put(("done", summary))

        threading.Thread(target=target, daemon=True).start()

    def _cancel_clicked(self):
        self._cancel.set()
        self.status_var.set("正在取消…")

    def _pump(self):
        try:
            while True:
                try:
                    message = self._queue.get_nowait()
                except queue.Empty:
                    break
                self._handle(message)
        finally:
            self.frame.after(100, self._pump)

    def _handle(self, message):
        kind = message[0]
        if kind == "row":
            self.results.add_row(message[1])
        elif kind == "progress":
            done, total = message[1], message[2]
            self.progress.configure(maximum=max(total, 1), value=done)
            self.status_var.set(f"處理中（{done}/{total}）…")
        elif kind == "error":
            self._error = message[1]
            messagebox.showerror("處理失敗", message[1], parent=self.frame)
        elif kind == "done":
            self.busy = False
            self.start_button.configure(state="normal")
            self.cancel_button.configure(state="disabled")
            summary = message[1]
            if summary is None:
                self.status_var.set(f"處理失敗：{getattr(self, '_error', '')}")
                return
            parts = [f"成功 {summary['ok']}", f"失敗 {summary['failed']}"]
            if summary.get("unchanged"):
                parts.append(f"未變小 {summary['unchanged']}")
            if summary.get("cancelled"):
                parts.append(f"取消 {summary['cancelled']}")
            self.status_var.set("完成：" + "、".join(parts))
