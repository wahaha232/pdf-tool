"""批次處理流程（不依賴圖形介面）。"""

import os
import time

from ._local.duration import format_duration
from .compress import compress_pdf
from .format import format_change_ratio, format_size
from .ocr import ocr_pdf
from .paths import build_output_path
from .pdfops import OperationCancelled, PasswordIncorrectError, PdfToolError, inspect_pdf, unlock_pdf
from .repair import repair_pdf


_ACTION_LABELS = {"compress": "壓縮", "unlock": "解除限制", "repair": "修復", "ocr": "OCR"}


class BatchRunner:
    def __init__(self, config, cancel_event, emit, output_dir=None, overwrite=False):
        self.config = config
        self.cancel = cancel_event
        self.emit = emit
        # None：輸出檔放在原檔旁邊；否則全部輸出到這個資料夾。
        self.output_dir = output_dir
        # True：壓縮／解除限制成功後，用結果取代原檔（先輸出到暫存檔，成功才取代）。
        self.overwrite = overwrite

    def run(self, action, files, level=None, password_provider=None, options=None):
        """action：compress、unlock、repair、ocr。options 目前只有 OCR 用：langs、skip_text。

        summary 的 unchanged 是「不需要產生輸出檔」的檔案（壓縮後沒有變小、每一頁都已有文字），不算失敗。
        """
        total = len(files)
        summary = {"total": total, "ok": 0, "failed": 0, "cancelled": 0, "unchanged": 0}
        done = 0
        for path in files:
            if self.cancel.is_set():
                summary["cancelled"] += total - done
                break
            try:
                row = self._one(action, path, level, password_provider, options or {}, done, total)
            except Exception as exc:  # 任何未預期的錯誤只讓這個檔案失敗，繼續處理下一個
                row = self._row(path, _ACTION_LABELS.get(action, action), status="失敗",
                                message=f"未預期的錯誤：{type(exc).__name__}: {exc}")
            done += 1
            if row["ok"]:
                summary["ok"] += 1
            elif row.get("unchanged"):
                summary["unchanged"] += 1
            elif row["cancelled"]:
                summary["cancelled"] += 1
            else:
                summary["failed"] += 1
            self.emit(("row", row))
            self.emit(("progress", done, total))
        self.emit(("progress", done if done else 0, total))
        return summary

    def _one(self, action, path, level, password_provider, options, done, total):
        if action == "compress":
            return self._compress_one(path, level, password_provider)
        if action == "repair":
            return self._repair_one(path, password_provider)
        if action == "ocr":
            return self._ocr_one(path, password_provider, options, done, total)
        return self._unlock_one(path, password_provider)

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
            "unchanged": False,
            "output": None,
            "message": "",
            "duration": "",
        }
        row.update(kw)
        return row

    def _target(self, path, suffix):
        """輸出路徑；覆蓋模式先寫到原檔旁邊的暫存檔，成功後才由 _commit 取代原檔。"""
        if self.overwrite:
            return build_output_path(path, "pdftool-tmp", os.path.dirname(path))
        return build_output_path(path, suffix, self.output_dir)

    def _commit(self, path, dst):
        """覆蓋模式：用 dst 取代原檔並回傳原檔路徑；取代失敗（例如檔案被開啟中）時刪掉暫存檔並拋出 OSError。"""
        if not self.overwrite or not dst:
            return dst
        try:
            os.replace(dst, path)
        except OSError as exc:
            try:
                os.remove(dst)
            except OSError:
                pass
            raise OSError(f"無法覆蓋原始檔案（可能被其他程式開啟中），原檔未變動：{exc}") from exc
        return path

    def _compress_one(self, path, level, password_provider=None):
        started = time.monotonic()
        try:
            before = os.path.getsize(path)
            dst = self._target(path, "compressed")
            result, failed = self._with_password(
                path, "壓縮",
                lambda pw: compress_pdf(path, dst, level, self.config["ghostscript_path"],
                                        timeout=self.config.get("timeout_seconds", 300),
                                        cancel_event=self.cancel, password=pw),
                password_provider,
            )
        except (OSError, ValueError, PdfToolError) as exc:
            return self._row(path, "壓縮", status="失敗", message=str(exc))
        if failed:
            return failed
        if result["ok"]:
            try:
                result["output"] = self._commit(path, dst)
            except OSError as exc:
                return self._row(path, "壓縮", before=format_size(before), status="失敗", message=str(exc))
            if self.overwrite:
                result["message"] = "壓縮完成，已覆蓋原始檔案"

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
            row["unchanged"] = True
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
        dst = self._target(path, "unlocked")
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
        try:
            out = self._commit(path, dst)
        except OSError as exc:
            return self._row(path, "解除限制", before=format_size(before), status="失敗", message=str(exc))
        return self._row(
            path,
            "解除限制",
            before=format_size(before),
            after=format_size(after),
            change=format_change_ratio(before, after),
            status="成功，已移除限制",
            ok=True,
            output=out,
            message="已覆蓋原始檔案（已移除限制）" if self.overwrite else "已另存為未加密檔案",
            duration=format_duration(time.monotonic() - started),
        )

    def _with_password(self, path, action, work, password_provider):
        """執行 work(password)；遇到開啟密碼就詢問一次。回傳 (結果, 失敗時的 row)。"""
        try:
            return work(None), None
        except PasswordIncorrectError:
            try:
                password = password_provider(path) if password_provider else None
            except Exception as exc:
                return None, self._row(path, action, status="失敗", message=f"無法詢問開啟密碼：{exc}")
            if not password:
                return None, self._row(path, action, cancelled=True, status="已取消", message="未提供開啟密碼")
            try:
                return work(password), None
            except PasswordIncorrectError:
                return None, self._row(path, action, status="失敗", message="開啟密碼錯誤，未產生輸出檔")

    def _repair_one(self, path, password_provider):
        started = time.monotonic()
        try:
            before = os.path.getsize(path)
            dst = build_output_path(path, "repaired", self.output_dir)
            result, failed = self._with_password(
                path, "修復",
                lambda pw: repair_pdf(path, dst, gs_exe=self.config.get("ghostscript_path"), password=pw,
                                      timeout=self.config.get("timeout_seconds", 300), cancel_event=self.cancel),
                password_provider,
            )
        except OperationCancelled:
            return self._row(path, "修復", cancelled=True, status="已取消", message="未產生輸出檔")
        except (OSError, PdfToolError, ValueError) as exc:
            return self._row(path, "修復", status="失敗", message=str(exc))
        if failed:
            return failed
        method = "Ghostscript 重建" if result["method"] == "ghostscript" else "重建交叉參照表"
        if result["warnings"]:
            status = f"已修復（{method}）"
            message = f"發現 {len(result['warnings'])} 個問題，共 {result['pages']} 頁"
        else:
            status = "檔案正常，已重新存檔"
            message = f"共 {result['pages']} 頁"
        return self._row(
            path, "修復", before=format_size(before), after=format_size(os.path.getsize(dst)),
            status=status, ok=True, output=dst, message=message,
            duration=format_duration(time.monotonic() - started),
        )

    def _ocr_one(self, path, password_provider, options, done, total):
        started = time.monotonic()

        def progress(page, pages):
            self.emit(("status", f"OCR 第 {done + 1}/{total} 個檔案：第 {page}/{pages} 頁…"))

        try:
            before = os.path.getsize(path)
            dst = build_output_path(path, "ocr", self.output_dir)
            result, failed = self._with_password(
                path, "OCR",
                lambda pw: ocr_pdf(path, dst, self.config.get("tesseract_path"), self.config.get("tessdata_dir"),
                                   langs=tuple(options.get("langs") or ()), skip_text=options.get("skip_text", True),
                                   password=pw, cancel_event=self.cancel, progress=progress),
                password_provider,
            )
        except OperationCancelled:
            return self._row(path, "OCR", cancelled=True, status="已取消", message="未產生輸出檔")
        except (OSError, PdfToolError, ValueError) as exc:
            return self._row(path, "OCR", status="失敗", message=str(exc))
        if failed:
            return failed
        if not result.get("output"):
            return self._row(
                path, "OCR", before=format_size(before), status="每一頁都已有文字，未產生輸出檔", unchanged=True,
                duration=format_duration(time.monotonic() - started),
            )
        status = f"已加上文字層（{result['ocr_pages']} 頁）"
        message = f"略過 {result['skipped_pages']} 頁已有文字" if result["skipped_pages"] else ""
        return self._row(
            path, "OCR", before=format_size(before), after=format_size(os.path.getsize(dst)),
            change=format_change_ratio(before, os.path.getsize(dst)), status=status, ok=True,
            output=dst, message=message, duration=format_duration(time.monotonic() - started),
        )
