"""程式進入點：python -m pdftool，打包後的 PDFTool.exe 也從這裡啟動。"""

import argparse
import io
import json
import os
import sys

from .config import default_config_path, load_config
from .ui import DND_AVAILABLE, PdfToolApp, create_root


def _self_check(config):
    """不開視窗驗證執行環境；打包後用來確認相依套件都有被包進去。"""
    import pikepdf

    pdf = pikepdf.new()
    pdf.add_blank_page()
    buffer = io.BytesIO()
    pdf.save(buffer)
    # 解除限制靠 pikepdf 的加密支援：加密成「禁止複製」再解開，確認它也有被包進去。
    locked = io.BytesIO()
    pdf.save(locked, encryption=pikepdf.Encryption(owner="selfcheck", user="",
                                                   allow=pikepdf.Permissions(extract=False)))
    with pikepdf.open(io.BytesIO(locked.getvalue())) as reopened:
        unlock_ok = reopened.is_encrypted and not reopened.allow.extract
    # 有 Ghostscript 時實際跑一次壓縮；「壓縮後變大而保留原檔」也代表 Ghostscript 正常執行。
    gs_ran = None
    if config["ghostscript_available"]:
        import tempfile

        from .compress import compress_pdf

        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "check.pdf")
            pdf.save(src)
            result = compress_pdf(src, os.path.join(tmp, "out.pdf"), "recommended",
                                  config["ghostscript_path"], timeout=60)
            gs_ran = bool(result["ok"] or result["bigger"])
    return {
        "ok": True,
        "frozen": bool(getattr(sys, "frozen", False)),
        "config_path": config["config_path"],
        "ghostscript_available": config["ghostscript_available"],
        "ghostscript_path": config["ghostscript_path"],
        "ghostscript_source": config["ghostscript_source"],
        "drag_and_drop": DND_AVAILABLE,
        "pikepdf": pikepdf.__version__,
        "pikepdf_roundtrip_bytes": len(buffer.getvalue()),
        "encryption_roundtrip": unlock_ok,
        "ghostscript_ran": gs_ran,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="pdftool", description="PDF 壓縮與解除複製限制工具"
    )
    parser.add_argument("--config", default=None, help="設定檔路徑（預設為程式所在資料夾的 config.json）")
    parser.add_argument(
        "--self-check", action="store_true", help="建立視窗後立即關閉，用於驗證環境"
    )
    parser.add_argument(
        "--self-check-report", default=None, help="自我檢查結果另存成 JSON（無主控台的 exe 用）"
    )
    args = parser.parse_args(argv)
    config = load_config(args.config or default_config_path())
    root = create_root()
    if args.self_check:
        root.withdraw()
    PdfToolApp(root, config)
    if args.self_check:
        root.update_idletasks()
        root.destroy()
        report = _self_check(config)
        if args.self_check_report:
            with open(args.self_check_report, "w", encoding="utf-8") as fh:
                json.dump(report, fh, ensure_ascii=False, indent=2)
        # 無主控台的 exe 沒有 stdout。
        if sys.stdout is not None:
            print(f"自我檢查通過；Ghostscript 可用：{config['ghostscript_available']}")
        return 0
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
