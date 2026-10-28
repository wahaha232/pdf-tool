"""批次處理流程（不依賴圖形介面）。"""

import os
import time

from ._local.duration import format_duration
from .compress import compress_pdf
from .format import format_change_ratio, format_size
from .paths import build_output_path
from .pdfops import PasswordIncorrectError, PdfToolError, inspect_pdf, unlock_pdf


class BatchRunner:
    def __init__(self, config, cancel_event, emit, output_dir=None):
        self.config = config
        self.cancel = cancel_event
        self.emit = emit
        # None：輸出檔放在原檔旁邊；否則全部輸出到這個資料夾。
        self.output_dir = output_dir

    def run(self, action, files, level=None, password_provider=None):
        total = len(files)
        summary = {"total": total, "ok": 0, "failed": 0, "cancelled": 0}
        done = 0
        for path in files:
            if self.cancel.is_set():
                summary["cancelled"] += total - done
                break
            if action == "compress":
                row = self._compress_one(path, level)
            else:
                row = self._unlock_one(path, password_provider)
            done += 1
            if row["ok"]:
                summary["ok"] += 1
            elif row["cancelled"]:
                summary["cancelled"] += 1
            else:
                summary["failed"] += 1
            self.emit(("row", row))
            self.emit(("progress", done, total))
        self.emit(("progress", done if done else 0, total))
        return summary

    def _row(self, path, action, **kw):
        row = {
            "file": os.path.basename(path),
            "path": path,
            "action": action,
            "before": "",
            "after": "",
            "change": "",
            "status": "",
            "ok": False,
            "cancelled": False,
            "output": None,
            "message": "",
            "duration": "",
        }
        row.update(kw)
        return row

    def _compress_one(self, path, level):
        started = time.monotonic()
        try:
            before = os.path.getsize(path)
            dst = build_output_path(path, "compressed", self.output_dir)
            result = compress_pdf(
                path,
                dst,
                level,
                self.config["ghostscript_path"],
                timeout=self.config.get("timeout_seconds", 300),
                cancel_event=self.cancel,
            )
        except (OSError, ValueError) as exc:
            return self._row(path, "壓縮", status="失敗", message=str(exc))

        row = self._row(
            path,
            "壓縮",
            before=format_size(before),
            after=format_size(result["after"]) if result["after"] is not None else "",
            output=result["output"],
            message=result["message"],
            duration=format_duration(time.monotonic() - started),
        )
        if result["ok"]:
            row["ok"] = True
            row["status"] = "成功"
            row["change"] = format_change_ratio(before, result["after"])
        elif result["bigger"]:
            row["status"] = "未變小，保留原檔"
            row["change"] = format_change_ratio(before, result["after"])
        elif result["cancelled"]:
            row["cancelled"] = True
            row["status"] = "已取消"
        elif result["timeout"]:
            row["status"] = "逾時"
        else:
            row["status"] = "失敗"
        return row

    def _unlock_one(self, path, password_provider):
        try:
            info = inspect_pdf(path)
            before = os.path.getsize(path)
        except (OSError, PdfToolError) as exc:
            return self._row(path, "解除限制", status="失敗", message=str(exc))
        if not info["encrypted"]:
            return self._row(
                path,
                "解除限制",
                before=format_size(before),
                after=format_size(before),
                status="未加密，無需解除",
                ok=True,
            )
        password = None
        if info["needs_password"]:
            try:
                password = password_provider(path) if password_provider else None
            except Exception as exc:
                return self._row(path, "解除限制", status="失敗", message=str(exc))
            if not password:
                return self._row(
                    path,
                    "解除限制",
                    cancelled=True,
                    status="已取消",
                    message="未提供開啟密碼",
                )
        dst = build_output_path(path, "unlocked", self.output_dir)
        started = time.monotonic()
        try:
            unlock_pdf(path, dst, password)
        except PasswordIncorrectError:
            return self._row(
                path,
                "解除限制",
                before=format_size(before),
                status="失敗",
                message="開啟密碼錯誤，未產生輸出檔",
            )
        except (OSError, PdfToolError) as exc:
            return self._row(path, "解除限制", status="失敗", message=str(exc))
        after = os.path.getsize(dst)
        return self._row(
            path,
            "解除限制",
            before=format_size(before),
            after=format_size(after),
            change=format_change_ratio(before, after),
            status="成功，已移除限制",
            ok=True,
            output=dst,
            message="已另存為未加密檔案",
            duration=format_duration(time.monotonic() - started),
        )
