"""程式進入點：python -m pdftool，打包後的 PDFTool.exe 也從這裡啟動。"""

import argparse
import io
import json
import os
import sys

from .config import default_config_path, load_config
from .ui import DND_AVAILABLE, PdfToolApp, create_root


_REQUIRED_CHECKS = ("encryption_roundtrip", "unlock_xmp_ok", "render_ok", "thumbnail_ok", "theme_ok", "tray_ok")
_OPTIONAL_CHECKS = ("ghostscript_ran", "ocr_ran")  # None 表示沒有這項外部程式，不算失敗


def all_checks_passed(report):
    """自我檢查的 ok：必要項目都成功，而且有執行的外部程式（Ghostscript、OCR）也都成功。"""
    return (all(report.get(key) is True for key in _REQUIRED_CHECKS)
            and all(report.get(key) is not False for key in _OPTIONAL_CHECKS))


def _check_unlock_with_xmp():
    """含 XMP（有 pdf:PDFVersion）的加密檔要能解除限制。

    exe 沒有打包 lxml，pikepdf 存檔若去更新 XMP 版本就會失敗（1.2.1 的 BUG）。
    """
    import tempfile

    import pikepdf

    from .pdfops import inspect_pdf, unlock_pdf

    xmp = (b'<?xpacket begin="\xef\xbb\xbf" id="W5M0MpCehiHzreSzNTczkc9d"?>'
           b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
           b'<rdf:Description rdf:about="" xmlns:pdf="http://ns.adobe.com/pdf/1.3/" pdf:PDFVersion="1.4"/>'
           b'</rdf:RDF></x:xmpmeta><?xpacket end="w"?>')
    try:
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = os.path.join(tmp, "xmp.pdf"), os.path.join(tmp, "xmp_out.pdf")
            with pikepdf.new() as pdf:
                pdf.add_blank_page()
                pdf.Root.Metadata = pdf.make_stream(xmp, Type=pikepdf.Name.Metadata, Subtype=pikepdf.Name.XML)
                pdf.save(src, fix_metadata_version=False,
                         encryption=pikepdf.Encryption(owner="selfcheck", user="", R=4, aes=False, metadata=False,
                                                       allow=pikepdf.Permissions(extract=False)))
            unlock_pdf(src, dst)
            info = inspect_pdf(dst)
            return not info["encrypted"] and info["can_copy"]
    except Exception:
        return False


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
    unlock_xmp_ok = _check_unlock_with_xmp()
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
    render_ok, ocr_ran = _check_render_and_ocr(config)
    image_formats = _check_image_formats()
    from .config import app_dir
    from .settings import settings_path

    prefs = settings_path()
    return {
        "frozen": bool(getattr(sys, "frozen", False)),
        "config_path": config["config_path"],
        "settings_path": prefs,
        "settings_portable": os.path.normcase(os.path.dirname(prefs)) == os.path.normcase(app_dir()),
        "ghostscript_available": config["ghostscript_available"],
        "ghostscript_path": config["ghostscript_path"],
        "ghostscript_source": config["ghostscript_source"],
        "drag_and_drop": DND_AVAILABLE,
        "pikepdf": pikepdf.__version__,
        "pikepdf_roundtrip_bytes": len(buffer.getvalue()),
        "encryption_roundtrip": unlock_ok,
        "unlock_xmp_ok": unlock_xmp_ok,
        "ghostscript_ran": gs_ran,
        "render_ok": render_ok,
        "image_formats": image_formats,
        "image_ok": all(image_formats.values()),
        "ocr_available": config["ocr_available"],
        "ocr_languages": config["ocr_languages"],
        "tesseract_path": config["tesseract_path"],
        "tesseract_bundled": config["tesseract_bundled"],
        "ocr_ran": ocr_ran,
    }


def _check_image_formats():
    """圖片分頁用到的編碼器（JPG、PNG、WebP、BMP、TIFF、PDF）都要能用；打包時漏掉外掛就會失敗。"""
    from PIL import Image

    from .imgtools import CONVERT_TARGETS, encode

    image = Image.new("RGB", (16, 16), "red")
    results = {}
    for fmt in CONVERT_TARGETS:
        try:
            results[fmt] = len(encode(image, {}, fmt, None)) > 0
        except Exception:
            results[fmt] = False
    return results


def _check_render_and_ocr(config):
    """縮圖靠 pdfium；有 OCR 時把一張寫著 OCR 2026 的影像做成 PDF，確認辨識得出文字。"""
    import tempfile

    import pypdfium2 as pdfium
    from PIL import Image, ImageDraw, ImageFont

    from .ocr import ocr_pdf

    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "ocr_check.pdf")
        image = Image.new("L", (1200, 400), 255)
        ImageDraw.Draw(image).text((60, 120), "OCR 2026", font=ImageFont.load_default(size=120), fill=0)
        image.save(src, resolution=300)
        doc = pdfium.PdfDocument(src)
        try:
            render_ok = doc[0].render(scale=0.5).to_pil().size[0] > 0
        finally:
            doc.close()
        if not config["ocr_available"] or "eng" not in config["ocr_languages"]:
            return render_ok, None
        dst = os.path.join(tmp, "ocr_out.pdf")
        ocr_pdf(src, dst, config["tesseract_path"], config["tessdata_dir"], langs=("eng",))
        doc = pdfium.PdfDocument(dst)
        try:
            textpage = doc[0].get_textpage()
            text = textpage.get_text_range()
            textpage.close()
        finally:
            doc.close()
        return render_ok, "2026" in text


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
    app = PdfToolApp(root, config)
    if args.self_check:
        root.update_idletasks()
        # 頁面整理的縮圖要靠 PIL.ImageTk 顯示，必須在視窗還在時檢查。
        from tkinter import ttk

        from PIL import Image, ImageTk

        thumbnail_ok = ImageTk.PhotoImage(Image.new("RGB", (8, 8), "white")).width() == 8
        theme = ttk.Style(root).theme_use()
        tray_ok = app.tray._build() is not None  # 只建立圖示物件，不顯示
        root.destroy()
        report = _self_check(config)
        report.update(thumbnail_ok=thumbnail_ok, theme=theme, theme_ok=theme.startswith("sun-valley"),
                      tray_ok=tray_ok)
        report["ok"] = all_checks_passed(report)
        if args.self_check_report:
            with open(args.self_check_report, "w", encoding="utf-8") as fh:
                json.dump(report, fh, ensure_ascii=False, indent=2)
        # 無主控台的 exe 沒有 stdout。
        if sys.stdout is not None:
            print(f"自我檢查{'通過' if report['ok'] else '失敗'}；Ghostscript 可用：{config['ghostscript_available']}")
        return 0 if report["ok"] else 1
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
