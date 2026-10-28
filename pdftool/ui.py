"""tkinter 圖形介面。"""

import os
import queue
import subprocess
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from ._local.gsver import parse_gs_version
from .batch import BatchRunner
from .config import LEVELS, LEVEL_LABELS, default_config_path, load_config
from .format import format_size
from .ocr import LANG_LABELS as OCR_LANG_LABELS
from .pageops import merge_pdfs
from .paths import expand_pdf_paths
from .pdfops import PasswordIncorrectError, PdfToolError
from .ui_organizer import OrganizerTab
from .ui_pagetools import PageToolsTab
from .signature import has_digital_signature

_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD

    DND_AVAILABLE = True
except Exception:
    DND_AVAILABLE = False


def create_root():
    if DND_AVAILABLE:
        return TkinterDnD.Tk()
    return tk.Tk()


class PdfToolApp:
    def __init__(self, root, config):
        self.root = root
        self.config = config
        self._queue = queue.Queue()
        self._cancel = threading.Event()
        self._worker = None
        self._busy = False
        self.level_var = tk.StringVar(value=config.get("default_level", "recommended"))
        self.status_var = tk.StringVar(value="")
        # "beside"：輸出放在原檔旁邊；"folder"：全部輸出到 self._output_dir。
        self.output_mode = tk.StringVar(value="beside")
        self._output_dir = None
        self.output_dir_var = tk.StringVar(value="（尚未選擇）")
        self._build()
        self._refresh_gs_state()
        self.root.after(100, self._pump)

    def _build(self):
        root = self.root
        root.title("PDF 工具")
        root.geometry("1000x760")
        root.minsize(820, 600)

        notebook = ttk.Notebook(root)
        notebook.pack(fill="both", expand=True, padx=6, pady=6)
        main = ttk.Frame(notebook, padding=10)
        notebook.add(main, text="批次處理")
        main.columnconfigure(0, weight=1)
        main.rowconfigure(0, weight=2)

        files_frame = ttk.LabelFrame(main, text="檔案清單", padding=8)
        files_frame.grid(row=0, column=0, sticky="nsew", pady=(0, 8))
        files_frame.columnconfigure(0, weight=1)

        toolbar = ttk.Frame(files_frame)
        toolbar.grid(row=0, column=0, sticky="ew")
        ttk.Button(toolbar, text="選擇檔案", command=self._choose_files).pack(side="left")
        ttk.Button(toolbar, text="加入資料夾", command=self._choose_folder).pack(
            side="left", padx=(6, 0)
        )
        ttk.Button(toolbar, text="移除所選", command=self._remove_selected).pack(
            side="left", padx=(6, 0)
        )
        ttk.Button(toolbar, text="清空清單", command=self._clear_files).pack(
            side="left", padx=(6, 0)
        )
        ttk.Button(toolbar, text="▲ 上移", command=lambda: self._move_selected(-1)).pack(
            side="left", padx=(12, 0)
        )
        ttk.Button(toolbar, text="▼ 下移", command=lambda: self._move_selected(1)).pack(
            side="left", padx=(6, 0)
        )
        hint = (
            "（可拖放 PDF 或資料夾；合併依清單順序）"
            if DND_AVAILABLE
            else "（此環境不支援拖放，請使用「選擇檔案」或「加入資料夾」）"
        )
        ttk.Label(toolbar, text=hint, foreground="#666666").pack(side="left", padx=(10, 0))

        list_frame = ttk.Frame(files_frame)
        list_frame.grid(row=1, column=0, sticky="nsew", pady=(6, 0))
        list_frame.columnconfigure(0, weight=1)
        list_frame.rowconfigure(0, weight=1)
        self.file_list = tk.Listbox(
            list_frame, selectmode="extended", height=7, activestyle="dotbox"
        )
        scroll = ttk.Scrollbar(list_frame, orient="vertical", command=self.file_list.yview)
        self.file_list.configure(yscrollcommand=scroll.set)
        self.file_list.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        if DND_AVAILABLE:
            self.file_list.drop_target_register(DND_FILES)
            self.file_list.dnd_bind("<<Drop>>", self._on_drop)

        level_frame = ttk.LabelFrame(main, text="選項", padding=8)
        level_frame.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        for index, key in enumerate(("extreme", "recommended", "low")):
            ttk.Radiobutton(
                level_frame,
                text=f"{LEVEL_LABELS[key]}（{LEVELS[key]}）",
                value=key,
                variable=self.level_var,
            ).grid(row=0, column=index, padx=(0, 18), sticky="w")
        ttk.Label(
            level_frame,
            text="等級越低，畫質越好、檔案越大",
            foreground="#666666",
        ).grid(row=0, column=3, sticky="w")

        output_frame = ttk.Frame(level_frame)
        output_frame.grid(row=1, column=0, columnspan=4, sticky="ew", pady=(8, 0))
        output_frame.columnconfigure(4, weight=1)
        ttk.Label(output_frame, text="輸出位置：").grid(row=0, column=0, sticky="w")
        ttk.Radiobutton(
            output_frame, text="原檔旁邊", value="beside", variable=self.output_mode
        ).grid(row=0, column=1, padx=(0, 12), sticky="w")
        ttk.Radiobutton(
            output_frame,
            text="指定資料夾",
            value="folder",
            variable=self.output_mode,
            command=self._ensure_output_dir,
        ).grid(row=0, column=2, sticky="w")
        ttk.Button(output_frame, text="選擇…", command=self._choose_output_dir).grid(
            row=0, column=3, padx=(6, 8), sticky="w"
        )
        ttk.Label(output_frame, textvariable=self.output_dir_var, foreground="#666666").grid(
            row=0, column=4, sticky="w"
        )

        ocr_frame = ttk.Frame(level_frame)
        ocr_frame.grid(row=2, column=0, columnspan=4, sticky="ew", pady=(8, 0))
        ttk.Label(ocr_frame, text="OCR 語言：").pack(side="left")
        self.ocr_lang_vars = {}
        for lang in ("chi_tra", "chi_sim", "eng"):
            var = tk.BooleanVar(value=lang in ("chi_tra", "eng"))
            available = lang in self.config.get("ocr_languages", [])
            ttk.Checkbutton(ocr_frame, text=OCR_LANG_LABELS[lang], variable=var,
                            state="normal" if available else "disabled").pack(side="left", padx=(0, 10))
            if available:
                self.ocr_lang_vars[lang] = var
        self.ocr_skip_text = tk.BooleanVar(value=True)
        ttk.Checkbutton(ocr_frame, text="略過已有文字的頁面", variable=self.ocr_skip_text).pack(
            side="left", padx=(10, 0)
        )

        action_frame = ttk.Frame(main)
        action_frame.grid(row=2, column=0, sticky="ew", pady=(0, 6))
        self.compress_button = ttk.Button(
            action_frame, text="壓縮所選檔案", command=self._start_compress
        )
        self.compress_button.pack(side="left")
        self.unlock_button = ttk.Button(
            action_frame, text="解除複製限制", command=self._start_unlock
        )
        self.unlock_button.pack(side="left", padx=(6, 0))
        self.repair_button = ttk.Button(action_frame, text="修復 PDF", command=self._start_repair)
        self.repair_button.pack(side="left", padx=(6, 0))
        self.ocr_button = ttk.Button(action_frame, text="OCR（加上文字層）", command=self._start_ocr)
        self.ocr_button.pack(side="left", padx=(6, 0))
        self.merge_button = ttk.Button(action_frame, text="合併成一個 PDF…", command=self._start_merge)
        self.merge_button.pack(side="left", padx=(6, 0))
        self.cancel_button = ttk.Button(
            action_frame, text="取消", command=self._cancel_clicked, state="disabled"
        )
        self.cancel_button.pack(side="left", padx=(12, 0))
        self._action_buttons = [self.compress_button, self.unlock_button, self.repair_button,
                                self.ocr_button, self.merge_button]

        self.gs_label = ttk.Label(main, text="", wraplength=850)
        self.gs_label.grid(row=3, column=0, sticky="ew", pady=(0, 6))
        self.progress = ttk.Progressbar(main, mode="determinate", maximum=1)
        self.progress.grid(row=4, column=0, sticky="ew")

        results_frame = ttk.LabelFrame(main, text="處理結果", padding=8)
        results_frame.grid(row=5, column=0, sticky="nsew", pady=(8, 0))
        results_frame.columnconfigure(0, weight=1)
        results_frame.rowconfigure(0, weight=1)
        main.rowconfigure(5, weight=3)
        dnd = DND_FILES if DND_AVAILABLE else None
        self.page_tools = PageToolsTab(notebook, dnd)
        self.organizer = OrganizerTab(notebook, dnd)
        columns = ("file", "action", "before", "after", "change", "duration", "status")
        headings = {
            "file": ("檔案", 210),
            "action": ("動作", 80),
            "before": ("處理前", 90),
            "after": ("處理後", 90),
            "change": ("變化", 70),
            "duration": ("耗時", 90),
            "status": ("結果", 210),
        }
        self.tree = ttk.Treeview(results_frame, columns=columns, show="headings", height=8)
        for column in columns:
            text, width = headings[column]
            self.tree.heading(column, text=text)
            self.tree.column(column, width=width, anchor="w", stretch=column == "status")
        tree_scroll = ttk.Scrollbar(
            results_frame, orient="vertical", command=self.tree.yview
        )
        self.tree.configure(yscrollcommand=tree_scroll.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        tree_scroll.grid(row=0, column=1, sticky="ns")
        self.tree.tag_configure("ok", foreground="#1b5e20")
        self.tree.tag_configure("fail", foreground="#b71c1c")
        self.tree.tag_configure("cancel", foreground="#8d6e63")

        ttk.Label(main, textvariable=self.status_var, wraplength=850).grid(
            row=6, column=0, sticky="ew", pady=(6, 0)
        )

    # >>> [雲端] L3 狀態列顯示 Ghostscript 版本
    def _gs_version_text(self):
        exe = self.config.get("ghostscript_path") or ""
        try:
            proc = subprocess.run(
                [exe, "-version"],
                capture_output=True,
                timeout=10,
                creationflags=_CREATE_NO_WINDOW,
            )
            text = (proc.stdout or b"").decode("utf-8", errors="replace")
            major, minor, patch = parse_gs_version(text)
            return f"Ghostscript {major}.{minor:02d}.{patch}（{exe}）"
        except Exception:
            return f"Ghostscript（{exe}）"
    # <<< [雲端]

    def _refresh_gs_state(self):
        if self.config.get("ghostscript_available"):
            found_by = {"bundled": "程式內建", "auto": "自動偵測"}.get(
                self.config.get("ghostscript_source"), "設定檔"
            )
            gs_text = f"{self._gs_version_text()}，{found_by}"
        else:
            gs_text = (
                "找不到 Ghostscript，壓縮功能已停用（其他功能不受影響）。"
                f"請安裝 Ghostscript，或在 {self.config.get('config_path') or 'config.json'} 設定 ghostscript_path。"
            )
        if self.config.get("ocr_available"):
            where = "程式內建" if self.config.get("tesseract_bundled") else "自動偵測"
            order = ["chi_tra", "chi_sim", "eng"]
            langs = sorted(self.config.get("ocr_languages", []), key=lambda l: order.index(l) if l in order else 9)
            names = "、".join(OCR_LANG_LABELS.get(l, l) for l in langs)
            ocr_text = f"OCR：Tesseract（{where}），語言：{names}"
        else:
            ocr_text = "OCR：找不到 Tesseract 或語言檔，OCR 功能已停用"
        ok = self.config.get("ghostscript_available") and self.config.get("ocr_available")
        self.gs_label.configure(text=f"{gs_text}\n{ocr_text}", foreground="#1b5e20" if ok else "#b71c1c")
        self._enable_actions()
        warnings = self.config.get("warnings") or []
        if warnings:
            self.status_var.set("；".join(warnings))

    def _enable_actions(self):
        for button in self._action_buttons:
            button.configure(state="normal")
        if not self.config.get("ghostscript_available"):
            self.compress_button.configure(state="disabled")
        if not self.config.get("ocr_available"):
            self.ocr_button.configure(state="disabled")

    def _move_selected(self, step):
        """上移／下移選取的檔案（合併依清單順序）。"""
        selected = list(self.file_list.curselection())
        if not selected:
            return
        size = self.file_list.size()
        if (step < 0 and selected[0] == 0) or (step > 0 and selected[-1] == size - 1):
            return
        order = selected if step < 0 else reversed(selected)
        for index in order:
            text = self.file_list.get(index)
            self.file_list.delete(index)
            self.file_list.insert(index + step, text)
        self.file_list.selection_clear(0, "end")
        for index in selected:
            self.file_list.selection_set(index + step)

    def _choose_files(self):
        paths = filedialog.askopenfilenames(
            parent=self.root,
            title="選擇 PDF 檔案",
            filetypes=[("PDF 檔案", "*.pdf"), ("所有檔案", "*.*")],
        )
        self._add_paths(paths)

    def _choose_folder(self):
        folder = filedialog.askdirectory(parent=self.root, title="選擇要加入的資料夾（含子資料夾）")
        if folder:
            self._add_paths([folder])

    def _choose_output_dir(self):
        folder = filedialog.askdirectory(parent=self.root, title="選擇輸出資料夾")
        if folder:
            self._output_dir = os.path.normpath(folder)
            self.output_dir_var.set(self._output_dir)
            self.output_mode.set("folder")
        elif self._output_dir is None:
            self.output_mode.set("beside")

    def _ensure_output_dir(self):
        if self._output_dir is None:
            self._choose_output_dir()

    def _target_output_dir(self):
        """回傳輸出資料夾；選了「指定資料夾」但資料夾不能用時回傳 False。"""
        if self.output_mode.get() != "folder":
            return None
        if not self._output_dir or not os.path.isdir(self._output_dir):
            messagebox.showerror(
                "輸出資料夾",
                "請先選擇一個存在的輸出資料夾，或改成「原檔旁邊」。",
                parent=self.root,
            )
            return False
        return self._output_dir

    def _on_drop(self, event):
        paths = self.root.tk.splitlist(event.data)
        self._add_paths(paths)

    def _add_paths(self, paths):
        existing = set(self.file_list.get(0, "end"))
        found, skipped = expand_pdf_paths(paths)
        added = 0
        for path in found:
            if path in existing:
                continue
            self.file_list.insert("end", path)
            existing.add(path)
            added += 1
        message = f"已加入 {added} 個檔案"
        if skipped:
            message += f"；略過 {skipped} 個本程式產生的輸出檔（_compressed／_unlocked）"
        if added or skipped:
            self.status_var.set(message)

    def _remove_selected(self):
        for index in reversed(self.file_list.curselection()):
            self.file_list.delete(index)

    def _clear_files(self):
        self.file_list.delete(0, "end")
        self.status_var.set("")

    def _target_files(self):
        selected = [self.file_list.get(i) for i in self.file_list.curselection()]
        if selected:
            return selected
        return list(self.file_list.get(0, "end"))

    def _confirm_signature(self, files):
        signed = []
        for path in files:
            try:
                if has_digital_signature(path):
                    signed.append(os.path.basename(path))
            except OSError:
                continue
        if not signed:
            return True
        names = "\n".join(f"・{name}" for name in signed[:10])
        if len(signed) > 10:
            names += f"\n…另有 {len(signed) - 10} 個"
        return messagebox.askyesno(
            "數位簽章提醒",
            f"下列檔案含數位簽章（/ByteRange），處理後簽章會失效：\n{names}\n\n是否繼續？",
            parent=self.root,
        )

    def _start_compress(self):
        if not self.config.get("ghostscript_available"):
            messagebox.showerror(
                "無法壓縮",
                "找不到 Ghostscript。請安裝 Ghostscript，或在 config.json 設定 ghostscript_path，然後重新啟動程式。",
                parent=self.root,
            )
            return
        files = self._target_files()
        if not files:
            messagebox.showinfo("沒有檔案", "請先加入 PDF 檔案。", parent=self.root)
            return
        if not self._confirm_signature(files):
            return
        self._start("compress", files, self.level_var.get())

    def _start_unlock(self):
        files = self._target_files()
        if not files:
            messagebox.showinfo("沒有檔案", "請先加入 PDF 檔案。", parent=self.root)
            return
        if not self._confirm_signature(files):
            return
        self._start("unlock", files, None)

    def _start_repair(self):
        files = self._target_files()
        if not files:
            messagebox.showinfo("沒有檔案", "請先加入 PDF 檔案。", parent=self.root)
            return
        self._start("repair", files, None)

    def _start_ocr(self):
        files = self._target_files()
        if not files:
            messagebox.showinfo("沒有檔案", "請先加入 PDF 檔案。", parent=self.root)
            return
        langs = [lang for lang, var in self.ocr_lang_vars.items() if var.get()]
        if not langs:
            messagebox.showinfo("OCR 語言", "請至少勾選一種 OCR 語言。", parent=self.root)
            return
        if not self._confirm_signature(files):
            return
        # 中文放前面：Tesseract 依語言順序優先判讀。
        langs.sort(key=["chi_tra", "chi_sim", "eng"].index)
        self._start("ocr", files, None, {"langs": langs, "skip_text": self.ocr_skip_text.get()})

    def _start_merge(self):
        files = list(self.file_list.get(0, "end"))
        selected = [self.file_list.get(i) for i in self.file_list.curselection()]
        if len(selected) >= 2:
            files = selected
        if len(files) < 2:
            messagebox.showinfo("合併", "請在清單加入至少 2 個 PDF；合併順序就是清單順序。", parent=self.root)
            return
        output_dir = self._target_output_dir()
        if output_dir is False:
            return
        first = files[0]
        dst = filedialog.asksaveasfilename(
            parent=self.root, title="合併後存成", defaultextension=".pdf",
            initialdir=output_dir or os.path.dirname(first),
            initialfile=os.path.splitext(os.path.basename(first))[0] + "_合併.pdf",
            filetypes=[("PDF 檔案", "*.pdf")],
        )
        if not dst:
            return
        if os.path.normcase(os.path.abspath(dst)) in {os.path.normcase(os.path.abspath(f)) for f in files}:
            messagebox.showerror("合併", "不能覆蓋要合併的來源檔案，請換一個檔名。", parent=self.root)
            return
        self.root.configure(cursor="watch")
        self.root.update_idletasks()
        try:
            merge_pdfs(files, dst, password_provider=lambda path: simpledialog.askstring(
                "需要開啟密碼", f"{os.path.basename(path)} 設有開啟密碼，請輸入：", show="*", parent=self.root))
        except (ValueError, OSError, PdfToolError, PasswordIncorrectError) as exc:
            messagebox.showerror("合併失敗", str(exc), parent=self.root)
            return
        finally:
            self.root.configure(cursor="")
        size = os.path.getsize(dst)
        self.tree.insert("", "end", tags=("ok",), values=(
            os.path.basename(dst), "合併", f"{len(files)} 個檔案", format_size(size), "", "",
            f"成功｜依清單順序合併 {len(files)} 個檔案"))
        self.status_var.set(f"已合併 {len(files)} 個檔案：{dst}")

    def _start(self, action, files, level, options=None):
        if self._busy:
            return
        output_dir = self._target_output_dir()
        if output_dir is False:
            return
        self._busy = True
        self._cancel.clear()
        for button in self._action_buttons:
            button.configure(state="disabled")
        self.cancel_button.configure(state="normal")
        self.progress.configure(maximum=len(files), value=0)
        self.status_var.set(f"處理中（0/{len(files)}）…")
        self._worker = threading.Thread(
            target=self._run, args=(action, files, level, output_dir, options), daemon=True
        )
        self._worker.start()

    def _run(self, action, files, level, output_dir=None, options=None):
        try:
            runner = BatchRunner(self.config, self._cancel, self._queue.put, output_dir)
            summary = runner.run(
                action, files, level=level, password_provider=self._ask_password, options=options
            )
        except Exception as exc:
            self._queue.put(("error", f"處理失敗：{exc}"))
            summary = {
                "total": len(files),
                "ok": 0,
                "failed": len(files),
                "cancelled": 0,
            }
        self._queue.put(("done", summary))

    def _ask_password(self, path):
        holder = {}
        event = threading.Event()
        self._queue.put(("password", path, holder, event))
        if not event.wait(timeout=300):
            return None
        return holder.get("password")

    def _cancel_clicked(self):
        self._cancel.set()
        self.status_var.set("正在取消…")

    def _pump(self):
        try:
            while True:
                message = self._queue.get_nowait()
                self._handle(message)
        except queue.Empty:
            pass
        self.root.after(100, self._pump)

    def _handle(self, message):
        kind = message[0]
        if kind == "row":
            row = message[1]
            tag = "ok" if row["ok"] else ("cancel" if row["cancelled"] else "fail")
            self.tree.insert(
                "",
                "end",
                values=(
                    row["file"],
                    row["action"],
                    row["before"],
                    row["after"],
                    row["change"],
                    row.get("duration", ""),
                    row["status"] if not row["message"] else f"{row['status']}｜{row['message']}",
                ),
                tags=(tag,),
            )
            self.tree.yview_moveto(1.0)
        elif kind == "progress":
            done, total = message[1], message[2]
            self.progress.configure(maximum=max(total, 1), value=done)
            self.status_var.set(f"處理中（{done}/{total}）…")
        elif kind == "password":
            path, holder, event = message[1], message[2], message[3]
            password = simpledialog.askstring(
                "需要開啟密碼",
                f"{os.path.basename(path)} 設有開啟密碼，請輸入：",
                show="*",
                parent=self.root,
            )
            holder["password"] = password
            if not password:
                holder["cancelled"] = True
            event.set()
        elif kind == "status":
            self.status_var.set(message[1])
        elif kind == "error":
            self.status_var.set(message[1])
        elif kind == "done":
            summary = message[1]
            self._busy = False
            self.cancel_button.configure(state="disabled")
            self._enable_actions()
            self.status_var.set(
                "完成：成功 {ok}、失敗 {failed}、取消 {cancelled}".format(**summary)
            )


def main():
    config = load_config(default_config_path())
    root = create_root()
    PdfToolApp(root, config)
    root.mainloop()
