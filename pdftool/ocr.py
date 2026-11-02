"""OCR：讓掃描檔可以搜尋、選取與複製文字。

做法與 OCRmyPDF 相同：每一頁用 pdfium 轉成影像，交給 Tesseract 產生「只有文字、沒有影像」的 PDF
（textonly_pdf），再把這層看不見的文字疊回原本的頁面。頁面外觀完全不變，檔案只會稍微變大。
"""

import glob
import os
import shutil
import tempfile

import pikepdf
import pypdfium2 as pdfium

from .pageops import open_pdf, save_pdf
from .pdfops import OperationCancelled, PasswordIncorrectError, PdfToolError, ensure_distinct
from .proc import ProcessCancelled, ProcessTimeout, run_process

EXE_NAME = "tesseract.exe"
DEFAULT_LANGS = ("chi_tra", "chi_sim", "eng")
LANG_LABELS = {"chi_tra": "繁體中文", "chi_sim": "簡體中文", "eng": "英文"}


def _app_dir():
    from .config import app_dir  # config 匯入 gsfind，這裡延後匯入避免循環

    return app_dir()


def bundled_tesseract_dir():
    return os.path.join(_app_dir(), "tesseract")


def _registry_install_dir():
    try:
        import winreg
    except ImportError:
        return None
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(hive, "SOFTWARE\\Tesseract-OCR") as key:
                value, _ = winreg.QueryValueEx(key, "InstallDir")
                return str(value)
        except OSError:
            continue
    return None


def find_tesseract(bundled=bundled_tesseract_dir, which=shutil.which, registry=_registry_install_dir,
                   env=None):
    """依序找：程式內建、PATH、登錄檔、Program Files。回傳 tesseract.exe 路徑或 None。"""
    env = os.environ if env is None else env
    candidates = [bundled() if bundled else None]
    found = which("tesseract")
    candidates.append(os.path.dirname(found) if found else None)
    candidates.append(registry() if registry else None)
    for var in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)"):
        if env.get(var):
            candidates.append(os.path.join(env[var], "Tesseract-OCR"))
    for directory in candidates:
        if directory and os.path.isfile(os.path.join(directory, EXE_NAME)):
            return os.path.join(directory, EXE_NAME)
    return None


def find_tessdata(tesseract_exe):
    """語言檔資料夾：程式內建、專案的 tessdata\\（開發用）、Tesseract 安裝目錄。

    優先取第一個有語言檔、也有 pdf.ttf（輸出 PDF 必需）的；都沒有 pdf.ttf 時取第一個有語言檔的。
    """
    candidates = [
        os.path.join(bundled_tesseract_dir(), "tessdata"),
        os.path.join(_app_dir(), "tessdata"),
    ]
    if tesseract_exe:
        candidates.append(os.path.join(os.path.dirname(tesseract_exe), "tessdata"))
    with_languages = [d for d in candidates if available_languages(d)]
    for directory in with_languages:
        if has_pdf_font(directory):
            return directory
    return with_languages[0] if with_languages else None


def has_pdf_font(tessdata_dir):
    """Tesseract 輸出 PDF 需要 tessdata 裡的 pdf.ttf。"""
    return bool(tessdata_dir) and os.path.isfile(os.path.join(tessdata_dir, "pdf.ttf"))


def available_languages(tessdata_dir):
    """可以選的語言。直書模型（*_vert）是中文模型自動載入的附屬檔，不列出來，但缺了就不能用。"""
    if not tessdata_dir or not os.path.isdir(tessdata_dir):
        return []
    names = {os.path.splitext(os.path.basename(p))[0]
             for p in glob.glob(os.path.join(tessdata_dir, "*.traineddata"))}
    usable = []
    for name in names:
        if name == "osd" or name.endswith("_vert"):
            continue
        if name.startswith("chi_") and name + "_vert" not in names:
            continue
        usable.append(name)
    return sorted(usable)


def page_has_text(pdfium_page):
    textpage = pdfium_page.get_textpage()
    try:
        return bool(textpage.get_text_range().strip())
    finally:
        textpage.close()


def _run_tesseract(tesseract_exe, tessdata_dir, image_path, out_base, langs, dpi, timeout, cancel_event=None):
    args = [
        tesseract_exe, image_path, out_base,
        "--tessdata-dir", tessdata_dir,
        "-l", "+".join(langs),
        "--dpi", str(dpi),
        # 不用 configs\pdf 設定檔，直接指定；PDF 輸出另外需要 tessdata 裡的 pdf.ttf。
        "-c", "tessedit_create_pdf=1",
        "-c", "tessedit_create_txt=0",
        "-c", "textonly_pdf=1",
    ]
    try:
        returncode, _, stderr = run_process(args, timeout, cancel_event)
    except ProcessCancelled as exc:
        raise OcrCancelled("已取消") from exc
    except ProcessTimeout as exc:
        raise PdfToolError(f"OCR 逾時（單頁 {timeout} 秒）") from exc
    except OSError as exc:
        raise PdfToolError(f"無法啟動 Tesseract：{exc}") from exc
    pdf_path = out_base + ".pdf"
    if returncode != 0 or not os.path.isfile(pdf_path):
        detail = stderr.decode("utf-8", errors="replace").strip().splitlines()
        raise PdfToolError("Tesseract 執行失敗：" + (detail[-1] if detail else f"結束碼 {returncode}"))
    return pdf_path


def ocr_pdf(src, dst, tesseract_exe, tessdata_dir, langs=DEFAULT_LANGS, dpi=300, skip_text=True,
            password=None, cancel_event=None, progress=None, page_timeout=180):
    """對 src 加上文字層並存成 dst。

    skip_text=True 時，已經有文字的頁面（例如由 Word 轉出的頁面）不做 OCR。
    progress(已處理頁數, 總頁數) 每處理一頁呼叫一次。取消時拋出 OcrCancelled，不留下輸出檔。
    回傳 {"pages": 總頁數, "ocr_pages": 做了 OCR 的頁數, "skipped_pages": 略過的頁數, "output": 輸出檔}；
    每一頁都略過（都已有文字）時不產生輸出檔，output 是 None。
    """
    ensure_distinct(src, dst)
    if not tesseract_exe or not os.path.isfile(tesseract_exe):
        raise PdfToolError("找不到 Tesseract，無法執行 OCR")
    missing = [lang for lang in langs if lang not in available_languages(tessdata_dir)]
    if not langs or missing:
        raise PdfToolError("缺少 OCR 語言檔：" + ", ".join(missing or ["（未選擇語言）"]))

    pdf = open_pdf(src, password)
    try:
        try:
            doc = pdfium.PdfDocument(os.fspath(src), password=password)
        except pdfium.PdfiumError as exc:
            raise PdfToolError(f"無法轉成影像：{exc}") from exc
        try:
            total = len(pdf.pages)
            done = skipped = 0
            with tempfile.TemporaryDirectory(prefix="pdftool_ocr_") as tmp:
                for index in range(total):
                    if cancel_event is not None and cancel_event.is_set():
                        raise OcrCancelled()
                    rendered = doc[index]
                    try:
                        if skip_text and page_has_text(rendered):
                            skipped += 1
                        else:
                            # 照畫面上看到的方向（含 /Rotate）轉影像；add_overlay 會依頁面旋轉把文字層轉回去。
                            image = rendered.render(scale=dpi / 72, grayscale=True).to_pil()
                            image_path = os.path.join(tmp, f"p{index}.png")
                            image.save(image_path, dpi=(dpi, dpi))
                            text_pdf_path = _run_tesseract(tesseract_exe, tessdata_dir, image_path,
                                                           os.path.join(tmp, f"t{index}"), langs, dpi,
                                                           page_timeout, cancel_event)
                            with pikepdf.open(text_pdf_path) as text_pdf:
                                page = pdf.pages[index]
                                page.add_overlay(text_pdf.pages[0], pikepdf.Rectangle(page.cropbox))
                            done += 1
                    finally:
                        rendered.close()
                    if progress:
                        progress(index + 1, total)
                if cancel_event is not None and cancel_event.is_set():
                    raise OcrCancelled()
                if done:
                    save_pdf(pdf, dst)
        finally:
            doc.close()
    finally:
        pdf.close()
    return {"pages": total, "ocr_pages": done, "skipped_pages": skipped, "output": dst if done else None}


class OcrCancelled(OperationCancelled):
    pass


__all__ = [
    "DEFAULT_LANGS", "LANG_LABELS", "OcrCancelled", "PasswordIncorrectError", "available_languages",
    "find_tessdata", "find_tesseract", "has_pdf_font", "ocr_pdf",
]
