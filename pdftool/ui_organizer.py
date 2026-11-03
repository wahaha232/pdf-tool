"""「頁面整理」分頁：以縮圖顯示每一頁，拖曳調整順序、旋轉、刪除、插入其他 PDF，最後另存新檔。"""

import os
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from .organizer import Organizer
from .pdfops import PasswordIncorrectError, PdfToolError
from .ui_async import BackgroundTask

THUMB = 150           # 縮圖長邊（96 DPI 下的像素，實際會乘上螢幕縮放倍率）
CELL_W, CELL_H = 176, 206
PAD = 10


class OrganizerTab:
    def __init__(self, notebook, dnd_files=None):
        self.frame = ttk.Frame(notebook, padding=10)
        notebook.add(self.frame, text="頁面整理")
        self.org = Organizer()
        self.selected = set()
        self.anchor = None
        self._images = {}       # (source, index, rotation) → PhotoImage
        self._pending = set()
        self._failed = set()    # 畫不出來的縮圖（例如檔案已被刪除），不再重試
        # 每次開新檔加 1；背景執行緒遇到舊世代的請求直接略過，不再白畫已經關掉的檔案。
        self._generation = 0
        self.thumb_var = tk.StringVar(value="")
        self._task = BackgroundTask(self.frame)
        self._requests = queue.Queue()
        self._results = queue.Queue()
        self._drag = None
        self.status_var = tk.StringVar(value="按「開啟 PDF」或把 PDF 拖進來開始。")
        from .ui_theme import PALETTES, ui_scale

        scale = ui_scale(self.frame)
        self.thumb = int(THUMB * scale)
        self.cell_w, self.cell_h, self.pad = int(CELL_W * scale), int(CELL_H * scale), int(PAD * scale)
        self.palette = PALETTES["light"]
        self._build(dnd_files)
        threading.Thread(target=self._render_worker, daemon=True).start()
        self.frame.after(80, self._collect_thumbnails)

    @property
    def dirty(self):
        """和開啟或最後一次存檔時的頁面清單不同，才算尚未儲存（復原到原狀就不算）。"""
        return self.org.dirty

    # ---- 介面 ---------------------------------------------------------------
    def _build(self, dnd_files):
        bar = ttk.Frame(self.frame)
        bar.pack(fill="x")
        buttons = [
            ("開啟 PDF…", self._open),
            ("插入 PDF…", self._insert),
            None,
            ("↺ 向左轉", lambda: self._rotate(-90)),
            ("↻ 向右轉", lambda: self._rotate(90)),
            ("刪除", self._delete),
            None,
            ("復原", self._undo),
            None,
            ("另存新檔…", self._save),
        ]
        self._buttons = {}
        for item in buttons:
            if item is None:
                ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=6)
                continue
            text, command = item
            button = ttk.Button(bar, text=text, command=command)
            button.pack(side="left", padx=(0, 4))
            self._buttons[text] = button
        ttk.Label(self.frame, text="拖曳縮圖可以調整順序；Ctrl／Shift 可多選；Delete 刪除、Ctrl+Z 復原、Ctrl+A 全選。"
                                   "「插入」會放在選取的頁面後面。", style="Muted.TLabel").pack(fill="x", pady=(6, 4))

        holder = ttk.Frame(self.frame)
        holder.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(holder, background=self.palette["canvas_bg"], highlightthickness=0, takefocus=True)
        scroll = ttk.Scrollbar(holder, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=scroll.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        status_bar = ttk.Frame(self.frame)
        status_bar.pack(fill="x", pady=(6, 0))
        ttk.Label(status_bar, textvariable=self.status_var).pack(side="left")
        ttk.Label(status_bar, textvariable=self.thumb_var, style="Muted.TLabel").pack(side="right")

        c = self.canvas
        c.bind("<Configure>", lambda e: self._redraw())
        c.bind("<ButtonPress-1>", self._on_press)
        c.bind("<B1-Motion>", self._on_motion)
        c.bind("<ButtonRelease-1>", self._on_release)
        c.bind("<MouseWheel>", lambda e: c.yview_scroll(int(-e.delta / 120), "units"))
        for key, handler in (("<Delete>", lambda e: self._delete()), ("<Control-z>", lambda e: self._undo()),
                             ("<Control-a>", lambda e: self._select_all())):
            c.bind(key, handler)
        if dnd_files:
            c.drop_target_register(dnd_files)
            c.dnd_bind("<<Drop>>", self._on_drop)
        self._sync_buttons()

    def apply_palette(self, palette):
        self.palette = palette
        self.canvas.configure(background=palette["canvas_bg"])
        self._redraw()

    def _columns(self):
        return max(1, (self.canvas.winfo_width() - self.pad) // self.cell_w)

    def _cell_origin(self, position):
        cols = self._columns()
        row, col = divmod(position, cols)
        return self.pad + col * self.cell_w, self.pad + row * self.cell_h

    def _redraw(self, drop_at=None):
        c = self.canvas
        c.delete("all")
        sources = {page.source for page in self.org.pages}
        for pos, page in enumerate(self.org.pages):
            x, y = self._cell_origin(pos)
            if pos in self.selected:
                c.create_rectangle(x - 4, y - 4, x + self.cell_w - 12, y + self.cell_h - 12, outline=self.palette["accent"],
                                   width=3, fill=self.palette["selected_cell"])
            key = (page.source, page.index, page.rotation)
            image = self._images.get(key)
            cx = x + (self.cell_w - 16) // 2
            if image is not None:
                c.create_image(cx, y + self.thumb // 2 + 4, image=image)
            elif key in self._failed:
                c.create_rectangle(cx - 50, y + 10, cx + 50, y + self.thumb, fill=self.palette["card_bg"], outline=self.palette["card_border"])
                c.create_text(cx, y + self.thumb // 2, text="無法顯示", fill=self.palette["muted"])
            else:
                c.create_rectangle(cx - 50, y + 10, cx + 50, y + self.thumb, fill=self.palette["card_bg"], outline=self.palette["card_border"])
                c.create_text(cx, y + self.thumb // 2, text="載入中…", fill=self.palette["muted"])
                self._request(page)
            label = str(pos + 1)
            if len(sources) > 1:
                label += f"｜{os.path.splitext(os.path.basename(page.source))[0][:10]} p{page.index + 1}"
            if page.rotation:
                label += f"｜{page.rotation}°"
            c.create_text(cx, y + self.thumb + 22, text=label, fill=self.palette["text"])
        if drop_at is not None:
            if drop_at < len(self.org.pages):
                x, y = self._cell_origin(drop_at)
            else:
                x, y = self._cell_origin(len(self.org.pages) - 1)
                x += self.cell_w - 8
            c.create_line(x - 7, y - 4, x - 7, y + self.cell_h - 12, fill=self.palette["drop"], width=4)
        rows = (len(self.org.pages) + self._columns() - 1) // self._columns()
        c.configure(scrollregion=(0, 0, c.winfo_width(), self.pad * 2 + rows * self.cell_h))

    # ---- 縮圖（背景執行緒；pdfium 只在這條執行緒使用） -------------------------
    def _request(self, page):
        key = (page.source, page.index, page.rotation)
        if key not in self._pending and key not in self._failed:
            self._pending.add(key)
            self._requests.put((self._generation, key, self.org.passwords.get(page.source)))

    def _render_worker(self):
        from .render import Renderer

        renderer = Renderer()
        while True:
            generation, key, password = self._requests.get()
            if generation != self._generation:
                continue  # 已經開了別的檔案，這張不用畫
            try:
                image = renderer.thumbnail(key[0], key[1], self.thumb, password=password, rotation=key[2])
            except Exception:
                image = None
            self._results.put((generation, key, image))

    def _collect_thumbnails(self):
        from PIL import ImageTk

        changed = False
        try:
            while True:
                generation, key, image = self._results.get_nowait()
                if generation != self._generation:
                    continue
                self._pending.discard(key)
                if image is not None:
                    self._images[key] = ImageTk.PhotoImage(image)
                else:
                    self._failed.add(key)
                changed = True
        except queue.Empty:
            pass
        if changed and self._drag is None:
            self._redraw()
        if changed or (not self._pending and self.thumb_var.get()):
            self._update_thumb_progress()
        self.frame.after(80, self._collect_thumbnails)

    def _update_thumb_progress(self):
        """狀態列右側顯示縮圖進度，全部完成後清空。"""
        keys = {(p.source, p.index, p.rotation) for p in self.org.pages}
        done = sum(1 for key in keys if key in self._images or key in self._failed)
        if keys and done < len(keys):
            self.thumb_var.set(f"正在產生縮圖（{done}/{len(keys)}）…")
        else:
            failed = sum(1 for key in keys if key in self._failed)
            self.thumb_var.set(f"{failed} 頁的縮圖無法產生" if failed else "")

    def _reset_thumbnails(self):
        """開新檔時：丟掉舊檔的縮圖與還沒畫的請求，釋放記憶體。"""
        self._generation += 1
        try:
            while True:
                self._requests.get_nowait()
        except queue.Empty:
            pass
        self._pending.clear()
        self._images.clear()
        self._failed.clear()

    def _prune_thumbnails(self):
        """只保留目前清單用得到的縮圖（刪除頁面、旋轉後，舊的縮圖不再佔記憶體）。"""
        if len(self._images) <= len(self.org.pages) * 2:
            return
        keys = {(p.source, p.index, p.rotation) for p in self.org.pages}
        for key in [key for key in self._images if key not in keys]:
            del self._images[key]

    # ---- 滑鼠：選取與拖曳 ---------------------------------------------------
    def _position_at(self, event):
        x, y = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
        col, row = int((x - self.pad) // self.cell_w), int((y - self.pad) // self.cell_h)
        if x < self.pad or y < self.pad or col >= self._columns():
            return None
        pos = row * self._columns() + col
        return pos if pos < len(self.org.pages) else None

    def _drop_index_at(self, event):
        x, y = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
        cols = self._columns()
        row = max(0, int((y - self.pad) // self.cell_h))
        col = max(0, min(cols, int((x - self.pad + self.cell_w / 2) // self.cell_w)))
        return max(0, min(len(self.org.pages), row * cols + col))

    def _on_press(self, event):
        if self._task.busy:
            return
        self.canvas.focus_set()
        pos = self._position_at(event)
        ctrl, shift = event.state & 0x4, event.state & 0x1
        if pos is None:
            if not ctrl:
                self.selected.clear()
        elif shift and self.anchor is not None:
            low, high = sorted((self.anchor, pos))
            self.selected = set(range(low, high + 1))
        elif ctrl:
            self.selected ^= {pos}
            self.anchor = pos
        else:
            if pos not in self.selected:
                self.selected = {pos}
            self.anchor = pos
        self._drag = {"start": (event.x, event.y), "active": False, "pos": pos}
        self._redraw()
        self._sync_buttons()

    def _on_motion(self, event):
        if not self._drag or self._drag["pos"] is None or not self.selected:
            return
        sx, sy = self._drag["start"]
        if not self._drag["active"] and abs(event.x - sx) + abs(event.y - sy) < 8:
            return
        self._drag["active"] = True
        height = self.canvas.winfo_height()
        if event.y > height - 20:
            self.canvas.yview_scroll(1, "units")
        elif event.y < 20:
            self.canvas.yview_scroll(-1, "units")
        self._redraw(drop_at=self._drop_index_at(event))

    def _on_release(self, event):
        drag, self._drag = self._drag, None
        if drag and drag["active"]:
            new_positions = self.org.move(sorted(self.selected), self._drop_index_at(event))
            self.selected = set(new_positions)
            self._changed()
        else:
            self._redraw()

    def _select_all(self):
        self.selected = set(range(len(self.org.pages)))
        self._redraw()
        self._sync_buttons()
        return "break"

    # ---- 指令 ---------------------------------------------------------------
    def _ask_password(self, path):
        return simpledialog.askstring("需要開啟密碼", f"{os.path.basename(path)} 設有開啟密碼，請輸入：",
                                      show="*", parent=self.frame)

    def _confirm_discard(self):
        return not self.dirty or messagebox.askyesno("尚未儲存", "目前的整理結果還沒有儲存，確定要放棄嗎？",
                                                      parent=self.frame)

    def _open(self):
        path = filedialog.askopenfilename(parent=self.frame, title="開啟 PDF",
                                          filetypes=[("PDF 檔案", "*.pdf"), ("所有檔案", "*.*")])
        if path and self._confirm_discard():
            self.open_path(path)

    def open_path(self, path):
        if self._task.busy:
            return
        try:
            self.org.open_file(path, self._ask_password)
        except (PasswordIncorrectError, PdfToolError, OSError) as exc:
            messagebox.showerror("無法開啟", str(exc), parent=self.frame)
            return
        self.selected.clear()
        self.anchor = None
        self._reset_thumbnails()  # 重新開啟時，之前畫不出來的縮圖也再試一次
        self.status_var.set("")
        self.canvas.yview_moveto(0)
        self._changed()

    def _insert(self, paths=None):
        if self._task.busy:
            return
        if not self.org.pages:
            return self._open()
        paths = paths or filedialog.askopenfilenames(parent=self.frame, title="插入 PDF",
                                                     filetypes=[("PDF 檔案", "*.pdf"), ("所有檔案", "*.*")])
        at = max(self.selected) + 1 if self.selected else len(self.org.pages)
        inserted = 0
        for path in paths:
            try:
                count = self.org.insert_file(path, at=at, password_provider=self._ask_password)
            except (PasswordIncorrectError, PdfToolError, OSError) as exc:
                messagebox.showerror("無法插入", str(exc), parent=self.frame)
                continue
            at += count
            inserted += count
        if inserted:
            self.selected = set(range(at - inserted, at))
            self._changed()

    def _on_drop(self, event):
        if self._task.busy:
            return
        paths = [p for p in self.canvas.tk.splitlist(event.data) if p.lower().endswith(".pdf") and os.path.isfile(p)]
        if not paths:
            return
        if not self.org.pages:
            self.open_path(paths[0])
            paths = paths[1:]
        if paths:
            self._insert(paths)

    def _rotate(self, degrees):
        if self.selected and not self._task.busy:
            self.org.rotate(self.selected, degrees)
            self._changed()

    def _delete(self):
        if not self.selected or self._task.busy:
            return
        try:
            self.org.delete(self.selected)
        except ValueError as exc:
            messagebox.showwarning("無法刪除", str(exc), parent=self.frame)
            return
        self.selected.clear()
        self._changed()

    def _undo(self):
        if not self._task.busy and self.org.undo():
            self.selected.clear()
            self._changed()
        return "break"

    def _save(self):
        if not self.org.pages or self._task.busy:
            return
        first = self.org.pages[0].source
        dst = filedialog.asksaveasfilename(
            parent=self.frame, title="另存新檔", defaultextension=".pdf",
            initialdir=os.path.dirname(first),
            initialfile=os.path.splitext(os.path.basename(first))[0] + "_整理.pdf",
            filetypes=[("PDF 檔案", "*.pdf")],
        )
        if not dst:
            return
        if os.path.normcase(os.path.abspath(dst)) in {os.path.normcase(p.source) for p in self.org.pages}:
            messagebox.showerror("無法儲存", "不能覆蓋正在使用的來源檔案，請換一個檔名。", parent=self.frame)
            return
        # 在背景執行緒存檔；用目前清單的快照，存檔期間停用所有編輯。
        pages, passwords = list(self.org.pages), dict(self.org.passwords)
        self.status_var.set(f"儲存中（{len(pages)} 頁）…")
        self._task.start(lambda: self.org.save(dst, pages=pages, passwords=passwords),
                         on_done=lambda _: self._save_done(dst, pages), on_error=self._save_failed)
        self._sync_buttons()

    def _save_done(self, dst, pages):
        self.org.mark_saved(pages)
        self._sync_buttons()
        self.status_var.set(f"已儲存：{dst}（{len(pages)} 頁）")

    def _save_failed(self, exc):
        known = (ValueError, OSError, PdfToolError)
        text = str(exc) if isinstance(exc, known) else f"{type(exc).__name__}: {exc}"
        self._sync_buttons()
        self.status_var.set(f"無法儲存：{text}")
        messagebox.showerror("無法儲存", text, parent=self.frame)

    def _changed(self):
        self._prune_thumbnails()
        self._redraw()
        self._sync_buttons()
        self._update_thumb_progress()

    def _sync_buttons(self):
        has_pages = bool(self.org.pages)
        has_sel = bool(self.selected)
        idle = not self._task.busy
        states = {
            "開啟 PDF…": True, "插入 PDF…": has_pages, "↺ 向左轉": has_sel, "↻ 向右轉": has_sel, "刪除": has_sel,
            "復原": self.org.can_undo, "另存新檔…": has_pages,
        }
        for text, enabled in states.items():
            self._buttons[text].configure(state="normal" if enabled and idle else "disabled")
        if not idle:
            return
        if has_pages and not self.status_var.get().startswith(("已儲存", "無法儲存")):
            sources = len({p.source for p in self.org.pages})
            text = f"共 {len(self.org.pages)} 頁，選取 {len(self.selected)} 頁"
            if sources > 1:
                text += f"，來自 {sources} 個檔案"
            if self.dirty:
                text += "（尚未儲存）"
            self.status_var.set(text)
        elif has_pages and self.dirty:
            self.status_var.set(f"共 {len(self.org.pages)} 頁，選取 {len(self.selected)} 頁（尚未儲存）")
