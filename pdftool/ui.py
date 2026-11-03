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
from .settings import load_settings, resolve_theme, save_settings
from .signature import has_digital_signature
from .tray import TrayIcon
from .ui_async import BackgroundTask
from .ui_organizer import OrganizerTab
from .ui_pagetools import PageToolsTab
from .ui_settings import SettingsTab
from .ui_theme import apply_theme, enable_dpi_awareness, icon_path, set_window_icon, style_listbox, ui_scale

_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD

    DND_AVAILABLE = True
except Exception:
    DND_AVAILABLE = False


_UNCHANGED_LABELS = {"compress": "未變小", "ocr": "已有文字"}


def summary_text(summary, action=None):
    """批次完成時狀態列的文字；「未變小」「已有文字」另外計數，不算失敗。"""
    parts = [f"成功 {summary.get('ok', 0)}"]
    if summary.get("unchanged"):
        parts.append(f"{_UNCHANGED_LABELS.get(action, '未產生輸出')} {summary['unchanged']}")
    parts += [f"失敗 {summary.get('failed', 0)}", f"取消 {summary.get('cancelled', 0)}"]
    return "完成：" + "、".join(parts)


def create_root():
    enable_dpi_awareness()
    if DND_AVAILABLE:
        return TkinterDnD.Tk()
    return tk.Tk()


class PdfToolApp:
    def __init__(self, root, config, settings=None, settings_file=None):
        self.root = root
        self.config = config
        self.settings_file = settings_file
        self.settings = settings or load_settings(settings_file)
        self._queue = queue.Queue()
        self._cancel = threading.Event()
        self._worker = None
        self._busy = False
        self._action = None
        self._task = BackgroundTask(root)
        self._tray_hint_shown = False
        self._closing = False  # 結束程式時設為 True，讓等待密碼的背景工作立刻放棄
        self.level_var = tk.StringVar(value=config.get("default_level", "recommended"))
        self.status_var = tk.StringVar(value="")
        # "beside"：輸出放在原檔旁邊；"folder"：全部輸出到 self._output_dir。
        self.output_mode = tk.StringVar(value="beside")
        self._output_dir = None
        self.output_dir_var = tk.StringVar(value="（尚未選擇）")
        self.palette = apply_theme(root, resolve_theme(self.settings["theme"]))
        self._build()
        self._apply_palette()
        self._refresh_gs_state()
        self.tray = TrayIcon(icon_path("app.ico"), "PDF 工具",
                             on_show=lambda: self._queue.put(("tray", "show")),
                             on_quit=lambda: self._queue.put(("tray", "quit")))
        root.protocol("WM_DELETE_WINDOW", self._on_close)
        root.bind("<Unmap>", self._on_unmap, add="+")
        self.root.after(100, self._pump)

    # ---- 外觀與偏好設定 ------------------------------------------------------
    def _apply_palette(self):
        style_listbox(self.file_list, self.palette)
        for tag, key in (("ok", "ok"), ("fail", "fail"), ("cancel", "cancel")):
            self.tree.tag_configure(tag, foreground=self.palette[key])
        self.organizer.apply_palette(self.palette)

    def _settings_changed(self, values):
        theme_changed = values["theme"] != self.settings["theme"]
        self.settings.update(values)
        try:
            save_settings(self.settings, self.settings_file)
        except OSError as exc:
            self.status_var.set(f"無法儲存偏好設定：{exc}")
        if theme_changed:
            self.palette = apply_theme(self.root, resolve_theme(self.settings["theme"]))
            self._apply_palette()

    # ---- 通知區域圖示 --------------------------------------------------------
    def _on_unmap(self, event):
        if (event.widget is self.root and self.settings["minimize_to_tray"]
                and self.root.state() == "iconic"):
            self.root.after(10, self._hide_to_tray)

    def _hide_to_tray(self):
        self.root.withdraw()
        self.tray.show()
        if not self._tray_hint_shown:
            self._tray_hint_shown = True
            self.root.after(600, lambda: self.tray.notify(
                "PDF 工具仍在執行。按一下圖示即可開啟，在圖示上按右鍵可以結束。"))

    def _ensure_visible(self):
        """要跳出對話框前，先把縮在通知區域（或最小化）的視窗叫回來，否則對話框會看不到。"""
        if self.root.state() in ("withdrawn", "iconic"):
            self._show_from_tray()

    def _show_from_tray(self):
        self.tray.hide()
        self.root.deiconify()
        self.root.state("normal")
        self.root.lift()
        self.root.focus_force()

    def _on_close(self):
        if self.settings["close_to_tray"]:
            self._hide_to_tray()
        else:
            self._quit()

    def _quit(self):
        reasons = []
        if self._busy:
            reasons.append("還有檔案正在處理")
        if getattr(self.organizer, "dirty", False):
            reasons.append("「頁面整理」的結果還沒有儲存")
        if reasons:
            if self.root.state() == "withdrawn":
                self._show_from_tray()
            if not messagebox.askyesno("確定要結束？", "、".join(reasons) + "。確定要結束嗎？", parent=self.root):
                return
        self._closing = True
        self._cancel.set()
        self.tray.hide()
        self.root.destroy()

    def _build(self):
        root = self.root
        root.title("PDF 工具")
        scale = ui_scale(root)
        # 高縮放（例如 1080p＋150%）時，設計尺寸會超出螢幕，所以不超過螢幕的 90%。
        screen_w, screen_h = root.winfo_screenwidth(), root.winfo_screenheight()
        width, height = min(int(1060 * scale), int(screen_w * 0.9)), min(int(800 * scale), int(screen_h * 0.88))
        root.geometry(f"{width}x{height}+{(screen_w - width) // 2}+{max(0, (screen_h - height) // 3)}")
        root.minsize(min(int(880 * scale), width), min(int(600 * scale), height))
        set_window_icon(root)

        header = ttk.Frame(root, padding=(18, 14, 18, 6))
        header.pack(fill="x")
        logo = tk.PhotoImage(file=icon_path("app.png"))
        factor = max(1, round(256 / (36 * scale)))
        self._logo = logo.subsample(factor, factor)
        ttk.Label(header, image=self._logo).pack(side="left")
        titles = ttk.Frame(header)
        titles.pack(side="left", padx=(12, 0))
        ttk.Label(titles, text="PDF 工具", style="Title.TLabel").pack(anchor="w")
        ttk.Label(titles, text="壓縮・解除限制・修復・OCR・合併・拆分・頁面整理", style="Muted.TLabel").pack(anchor="w")
        self.tools_label = ttk.Label(header, text="", style="Muted.TLabel", justify="right")
        self.tools_label.pack(side="right")

        notebook = ttk.Notebook(root)
        notebook.pack(fill="both", expand=True, padx=14, pady=(4, 0))
        self.notebook = notebook
        main = ttk.Frame(notebook, padding=14)
        notebook.add(main, text="批次處理")
        main.columnconfigure(0, weight=1)
        main.rowconfigure(0, weight=2)
        main.rowconfigure(4, weight=3)

        # ---- 檔案清單 ----
        files = ttk.LabelFrame(main, text="檔案", padding=10)
        files.grid(row=0, column=0, sticky="nsew")
        files.columnconfigure(0, weight=1)
        files.rowconfigure(1, weight=1)
        bar = ttk.Frame(files)
        bar.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        ttk.Button(bar, text="＋ 選擇檔案", command=self._choose_files).pack(side="left")
        ttk.Button(bar, text="＋ 加入資料夾", command=self._choose_folder).pack(side="left", padx=(6, 0))
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=10)
        ttk.Button(bar, text="▲", width=3, command=lambda: self._move_selected(-1)).pack(side="left")
        ttk.Button(bar, text="▼", width=3, command=lambda: self._move_selected(1)).pack(side="left", padx=(4, 0))
        ttk.Button(bar, text="清空清單", command=self._clear_files).pack(side="right")
        ttk.Button(bar, text="移除所選", command=self._remove_selected).pack(side="right", padx=(0, 6))
        hint = ("可直接拖放 PDF 或資料夾；▲▼ 調整合併順序" if DND_AVAILABLE
                else "此環境不支援拖放，請用「選擇檔案」或「加入資料夾」")
        ttk.Label(bar, text=hint, style="Muted.TLabel").pack(side="left", padx=(12, 0))
        self.file_list = tk.Listbox(files, selectmode="extended", height=7, activestyle="none")
        scroll = ttk.Scrollbar(files, orient="vertical", command=self.file_list.yview)
        self.file_list.configure(yscrollcommand=scroll.set)
        self.file_list.grid(row=1, column=0, sticky="nsew")
        scroll.grid(row=1, column=1, sticky="ns")
        if DND_AVAILABLE:
            self.file_list.drop_target_register(DND_FILES)
            self.file_list.dnd_bind("<<Drop>>", self._on_drop)

        # ---- 選項：壓縮等級、OCR、輸出位置 ----
        options = ttk.Frame(main)
        options.grid(row=1, column=0, sticky="ew", pady=(12, 0))
        options.columnconfigure(0, weight=1)
        options.columnconfigure(1, weight=1)

        level_box = ttk.LabelFrame(options, text="壓縮等級", padding=10)
        level_box.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        for key in ("extreme", "recommended", "low"):
            ttk.Radiobutton(level_box, text=f"{LEVEL_LABELS[key]}（{LEVELS[key]}）", value=key,
                            variable=self.level_var).pack(side="left", padx=(0, 14))
        ttk.Label(level_box, text="越低畫質越好", style="Muted.TLabel").pack(side="right")

        ocr_box = ttk.LabelFrame(options, text="OCR 語言", padding=10)
        ocr_box.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        self.ocr_lang_vars = {}
        for lang in ("chi_tra", "chi_sim", "eng"):
            var = tk.BooleanVar(value=lang in ("chi_tra", "eng"))
            available = lang in self.config.get("ocr_languages", [])
            ttk.Checkbutton(ocr_box, text=OCR_LANG_LABELS[lang], variable=var,
                            state="normal" if available else "disabled").pack(side="left", padx=(0, 10))
            if available:
                self.ocr_lang_vars[lang] = var
        self.ocr_skip_text = tk.BooleanVar(value=True)
        ttk.Checkbutton(ocr_box, text="略過已有文字的頁面", variable=self.ocr_skip_text).pack(side="right")

        output_box = ttk.LabelFrame(options, text="輸出位置", padding=10)
        output_box.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        ttk.Radiobutton(output_box, text="原檔旁邊", value="beside", variable=self.output_mode).pack(side="left")
        ttk.Radiobutton(output_box, text="指定資料夾", value="folder", variable=self.output_mode,
                        command=self._ensure_output_dir).pack(side="left", padx=(14, 0))
        ttk.Button(output_box, text="選擇…", command=self._choose_output_dir).pack(side="left", padx=(8, 10))
        ttk.Label(output_box, textvariable=self.output_dir_var, style="Muted.TLabel").pack(side="left")

        # ---- 動作 ----
        actions = ttk.Frame(main)
        actions.grid(row=2, column=0, sticky="ew", pady=(14, 0))
        self.compress_button = ttk.Button(actions, text="壓縮", style="Accent.TButton", command=self._start_compress)
        self.unlock_button = ttk.Button(actions, text="解除複製限制", command=self._start_unlock)
        self.repair_button = ttk.Button(actions, text="修復", command=self._start_repair)
        self.ocr_button = ttk.Button(actions, text="OCR 加上文字層", command=self._start_ocr)
        self.merge_button = ttk.Button(actions, text="合併成一個 PDF…", command=self._start_merge)
        for index, button in enumerate((self.compress_button, self.unlock_button, self.repair_button,
                                        self.ocr_button, self.merge_button)):
            button.pack(side="left", padx=(0 if index == 0 else 6, 0))
        self.cancel_button = ttk.Button(actions, text="取消", command=self._cancel_clicked, state="disabled")
        self.cancel_button.pack(side="right")
        self._action_buttons = [self.compress_button, self.unlock_button, self.repair_button,
                                self.ocr_button, self.merge_button]

        progress_row = ttk.Frame(main)
        progress_row.grid(row=3, column=0, sticky="ew", pady=(12, 0))
        progress_row.columnconfigure(0, weight=1)
        self.progress = ttk.Progressbar(progress_row, mode="determinate", maximum=1)
        self.progress.grid(row=0, column=0, sticky="ew")
        ttk.Label(progress_row, textvariable=self.status_var, style="Muted.TLabel").grid(
            row=1, column=0, sticky="w", pady=(4, 0))

        # ---- 結果 ----
        results = ttk.LabelFrame(main, text="處理結果（按兩下開啟輸出檔，右鍵可開啟所在資料夾）", padding=10)
        results.grid(row=4, column=0, sticky="nsew", pady=(10, 0))
        results.columnconfigure(0, weight=1)
        results.rowconfigure(0, weight=1)
        columns = ("file", "action", "before", "after", "change", "duration", "status")
        headings = {
            "file": ("檔案", 220), "action": ("動作", 80), "before": ("處理前", 90), "after": ("處理後", 90),
            "change": ("變化", 70), "duration": ("耗時", 90), "status": ("結果", 240),
        }
        self.tree = ttk.Treeview(results, columns=columns, show="headings", height=7)
        for column in columns:
            text, width = headings[column]
            self.tree.heading(column, text=text, anchor="w")
            self.tree.column(column, width=int(width * scale), anchor="w", stretch=column == "status")
        tree_scroll = ttk.Scrollbar(results, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=tree_scroll.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        tree_scroll.grid(row=0, column=1, sticky="ns")
        self._row_paths = {}  # 表格列 → (輸出檔, 來源檔)
        self._result_menu = tk.Menu(root, tearoff=0)
        self._result_menu.add_command(label="開啟輸出檔", command=lambda: self._menu_action("open"))
        self._result_menu.add_command(label="開啟所在資料夾", command=lambda: self._menu_action("folder"))
        self._result_menu.add_command(label="複製路徑", command=lambda: self._menu_action("copy"))
        self.tree.bind("<Double-1>", self._on_result_double)
        self.tree.bind("<Button-3>", self._on_result_menu)

        dnd = DND_FILES if DND_AVAILABLE else None
        self.page_tools = PageToolsTab(notebook, dnd)
        self.organizer = OrganizerTab(notebook, dnd)
        self.settings_tab = SettingsTab(notebook, self.settings, self._settings_changed, "")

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
        self.settings_tab.status_var.set(f"{gs_text}\n{ocr_text}")
        marks = [("壓縮", self.config.get("ghostscript_available")), ("OCR", self.config.get("ocr_available"))]
        self.tools_label.configure(text="　".join(f"{'✓' if ok else '✕'} {name}" for name, ok in marks))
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
            message += (f"；略過 {skipped} 個本程式產生的輸出檔"
                        "（_compressed／_unlocked／_repaired／_ocr／_removed／_extracted／_p1-3／_合併／_整理）")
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
            f"下列檔案偵測到數位簽章（/ByteRange），處理後簽章會失效：\n{names}\n\n"
            "（本程式只偵測是否有簽章，不驗證簽章是否有效。）是否繼續？",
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
        if not self._confirm_signature(files):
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
        if not self._confirm_signature(files):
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
        if self._busy:
            return
        # 合併在背景執行緒進行；密碼對話框經 call_in_main 回到主執行緒。
        self._busy = True
        for button in self._action_buttons:
            button.configure(state="disabled")
        self.status_var.set(f"合併中（{len(files)} 個檔案）…")

        def ask(path):
            return self._task.call_in_main(lambda: simpledialog.askstring(
                "需要開啟密碼", f"{os.path.basename(path)} 設有開啟密碼，請輸入：", show="*", parent=self.root))

        self._task.start(lambda: merge_pdfs(files, dst, password_provider=ask),
                         on_done=lambda _: self._merge_done(files, dst), on_error=self._merge_failed)

    def _merge_failed(self, exc):
        self._busy = False
        self._enable_actions()
        known = (ValueError, OSError, PdfToolError, PasswordIncorrectError)
        text = str(exc) if isinstance(exc, known) else f"{type(exc).__name__}: {exc}"
        self.status_var.set(f"合併失敗：{text}")
        messagebox.showerror("合併失敗", text, parent=self.root)

    def _merge_done(self, files, dst):
        self._busy = False
        self._enable_actions()
        size = os.path.getsize(dst)
        self._add_result_row(
            (os.path.basename(dst), "合併", f"{len(files)} 個檔案", format_size(size), "", "",
             f"成功｜依清單順序合併 {len(files)} 個檔案"),
            "ok", output=dst, source=files[0])
        self.status_var.set(f"已合併 {len(files)} 個檔案：{dst}")

    # ---- 處理結果表格：按兩下開啟、右鍵選單 ------------------------------------
    def _add_result_row(self, values, tag, output=None, source=None):
        item = self.tree.insert("", "end", values=values, tags=(tag,))
        self._row_paths[item] = (output, source)
        self.tree.yview_moveto(1.0)
        return item

    def _row_target(self, item):
        """這一列要開啟的檔案：有輸出檔就用輸出檔，否則用來源檔（失敗、取消、未變小的列）。"""
        output, source = self._row_paths.get(item, (None, None))
        if output and os.path.exists(output):
            return output, True
        if source and os.path.exists(source):
            return source, False
        return None, False

    def _on_result_double(self, event):
        item = self.tree.identify_row(event.y)
        if not item:
            return
        path, is_output = self._row_target(item)
        if path and is_output:
            self._open_path(path)
        elif path:
            self.status_var.set("這一列沒有產生輸出檔；可以按右鍵開啟來源檔或所在資料夾。")
        else:
            self.status_var.set("找不到這一列的檔案，可能已被移動或刪除。")

    def _on_result_menu(self, event):
        item = self.tree.identify_row(event.y)
        if not item:
            return
        self.tree.selection_set(item)
        path, is_output = self._row_target(item)
        menu = self._result_menu
        menu.entryconfigure(0, label="開啟輸出檔" if is_output else "開啟來源檔",
                            state="normal" if path else "disabled")
        for index in (1, 2):
            menu.entryconfigure(index, state="normal" if path else "disabled")
        self._menu_item = item
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def _menu_action(self, action):
        path, _ = self._row_target(getattr(self, "_menu_item", ""))
        if not path:
            return
        if action == "open":
            self._open_path(path)
        elif action == "folder":
            # explorer 的 /select 會開啟資料夾並選取該檔案。
            subprocess.Popen(f'explorer /select,"{os.path.normpath(path)}"')
        elif action == "copy":
            self.root.clipboard_clear()
            self.root.clipboard_append(os.path.normpath(path))
            self.status_var.set(f"已複製路徑：{path}")

    def _open_path(self, path):
        try:
            os.startfile(path)
        except OSError as exc:
            messagebox.showerror("無法開啟", f"{path}\n{exc}", parent=self.root)

    def _start(self, action, files, level, options=None):
        if self._busy:
            return
        output_dir = self._target_output_dir()
        if output_dir is False:
            return
        self._busy = True
        self._action = action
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
            error = f"處理失敗：{type(exc).__name__}: {exc}"
            self._queue.put(("error", error))
            summary = {
                "total": len(files),
                "ok": 0,
                "failed": len(files),
                "cancelled": 0,
                "unchanged": 0,
                "error": error,  # 完成時一併顯示，不要被「完成：…」蓋掉
            }
        self._queue.put(("done", summary))

    def _ask_password(self, path):
        """背景執行緒呼叫：等到使用者回答為止，不設時限（以前 300 秒一到就放棄，使用者還在輸入也一樣）。

        按「取消」或結束程式時立刻放棄，不會讓背景工作一直卡在這裡。
        """
        holder = {}
        event = threading.Event()
        self._queue.put(("password", path, holder, event))
        while not event.wait(timeout=0.2):
            if self._cancel.is_set() or self._closing:
                return None
        return holder.get("password")

    def _cancel_clicked(self):
        self._cancel.set()
        self.status_var.set("正在取消…")

    def _pump(self):
        # 不論處理訊息時發生什麼錯誤，都要重新排程，否則之後的進度、密碼詢問都不會再處理。
        try:
            while True:
                try:
                    message = self._queue.get_nowait()
                except queue.Empty:
                    break
                try:
                    self._handle(message)
                except Exception as exc:
                    self.status_var.set(f"介面處理訊息時發生錯誤：{type(exc).__name__}: {exc}")
        finally:
            self.root.after(100, self._pump)

    def _handle(self, message):
        kind = message[0]
        if kind == "row":
            row = message[1]
            tag = "ok" if row["ok"] else ("cancel" if row["cancelled"] else "fail")
            self._add_result_row(
                (
                    row["file"],
                    row["action"],
                    row["before"],
                    row["after"],
                    row["change"],
                    row.get("duration", ""),
                    row["status"] if not row["message"] else f"{row['status']}｜{row['message']}",
                ),
                tag, output=row.get("output"), source=row.get("path"))
        elif kind == "progress":
            done, total = message[1], message[2]
            self.progress.configure(maximum=max(total, 1), value=done)
            self.status_var.set(f"處理中（{done}/{total}）…")
        elif kind == "password":
            path, holder, event = message[1], message[2], message[3]
            if self._cancel.is_set():
                event.set()  # 使用者已經按了取消，不必再問密碼
                return
            self._ensure_visible()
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
            text = summary_text(summary, self._action)
            if summary.get("error"):
                text = f"{summary['error']}｜{text}"
            self.status_var.set(text)
            if self.tray.visible and self.settings["notify_when_done"]:
                self.tray.notify(text)
        elif kind == "tray":
            if message[1] == "show":
                self._show_from_tray()
            elif message[1] == "quit":
                self._quit()


def main():
    config = load_config(default_config_path())
    root = create_root()
    PdfToolApp(root, config)
    root.mainloop()
