"""圖片壓縮與格式轉換（使用 Pillow，不需要外部程式）。

- 壓縮：極限／建議／低三個等級。輸出可以維持原格式，或轉成 JPG、PNG、WebP。
  維持原格式而壓縮後沒有變小時，保留原檔、不產生輸出檔。
- 轉換格式：以高品質轉成 JPG、PNG、WebP、BMP、TIFF 或 PDF；一定會產生輸出檔。
  轉 PDF 時可以每張圖一個 PDF，或依清單順序合併成一個 PDF。
- EXIF（拍攝時間、方向等）與色彩描述檔（ICC）會盡量保留；JPG、BMP、PDF 不支援透明，
  透明部分會填成白色。動畫圖片只處理第一格太容易誤導，所以直接拒絕。
"""

import io
import os

from PIL import Image, UnidentifiedImageError

from .pdfops import OperationCancelled, PdfToolError, ensure_distinct, remove_quietly

INPUT_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff")
# 格式代碼 → (Pillow 格式名稱, 副檔名, 介面顯示名稱)
FORMATS = {
    "jpg": ("JPEG", ".jpg", "JPG"),
    "png": ("PNG", ".png", "PNG"),
    "webp": ("WEBP", ".webp", "WebP"),
    "bmp": ("BMP", ".bmp", "BMP"),
    "tiff": ("TIFF", ".tif", "TIFF"),
    "pdf": ("PDF", ".pdf", "PDF"),
}
COMPRESS_TARGETS = ("same", "jpg", "png", "webp")
CONVERT_TARGETS = ("jpg", "png", "webp", "bmp", "tiff", "pdf")
LEVEL_KEYS = ("extreme", "recommended", "low")
# 壓縮等級：JPG／WebP 的品質，以及 PNG 減色後的顏色數（None 表示不減色、只做無損最佳化）。
QUALITY = {
    "extreme": {"jpg": 60, "webp": 55, "png_colors": 128},
    "recommended": {"jpg": 78, "webp": 75, "png_colors": 256},
    "low": {"jpg": 90, "webp": 88, "png_colors": None},
}
CONVERT_QUALITY = {"jpg": 92, "webp": 90}
PDF_DPI = 150  # 圖片沒有 DPI 資訊時，轉 PDF 用這個解析度換算頁面大小
_ALPHA_MODES = ("RGBA", "LA", "PA")


class ImageToolError(PdfToolError):
    pass


def is_image_file(path):
    return os.path.splitext(path)[1].lower() in INPUT_EXTS


def format_of(path):
    """依副檔名判斷原本的格式代碼。"""
    ext = os.path.splitext(path)[1].lower()
    return {".jpg": "jpg", ".jpeg": "jpg", ".png": "png", ".webp": "webp", ".bmp": "bmp",
            ".tif": "tiff", ".tiff": "tiff"}.get(ext)


def open_image(path):
    """讀進圖片，回傳 (影像, 資訊)；資訊含 EXIF、ICC、DPI。無法處理時拋 ImageToolError。

    不轉正方向：EXIF 會一起保留，看圖軟體會依其中的方向標記顯示，結果與原圖一致。
    """
    if os.path.getsize(path) == 0:
        raise ImageToolError("不是有效的圖片：檔案是空的（0 位元組）")
    try:
        with Image.open(path) as im:
            if getattr(im, "is_animated", False) and getattr(im, "n_frames", 1) > 1:
                raise ImageToolError("動畫圖片（多格）不支援")
            im.load()
            exif = im.info.get("exif")
            if not exif:
                tags = im.getexif()
                exif = tags.tobytes() if len(tags) else None
            info = {"exif": exif, "icc_profile": im.info.get("icc_profile"), "dpi": im.info.get("dpi")}
            image = im.copy()
    except Image.DecompressionBombError as exc:
        raise ImageToolError("圖片像素太多，為了安全不處理") from exc
    except (UnidentifiedImageError, OSError, SyntaxError) as exc:
        raise ImageToolError(f"不是有效的圖片或格式不支援：{exc}") from exc
    return image, info


def _flatten(image):
    """去掉透明：透明部分填白色，轉成 RGB（JPG、BMP、PDF 用）。"""
    if image.mode == "P" and "transparency" in image.info:
        image = image.convert("RGBA")
    if image.mode in _ALPHA_MODES:
        background = Image.new("RGB", image.size, "white")
        background.paste(image.convert("RGBA"), mask=image.convert("RGBA").getchannel("A"))
        return background
    if image.mode in ("1", "L", "RGB"):
        return image
    return image.convert("RGB")


def _prepare(image, fmt):
    if fmt in ("jpg", "bmp", "pdf"):
        image = _flatten(image)
        if fmt == "jpg" and image.mode == "1":
            image = image.convert("L")
        return image
    if fmt == "webp" and image.mode not in ("RGB", "RGBA"):
        return image.convert("RGBA" if image.mode in _ALPHA_MODES or "transparency" in image.info else "RGB")
    if fmt == "png" and image.mode == "CMYK":
        return image.convert("RGB")
    if fmt == "tiff" and image.mode == "P":
        return image.convert("RGBA" if "transparency" in image.info else "RGB")
    return image


def _save_options(fmt, level, info):
    """Pillow save() 的參數。level 為 None 表示「轉換格式」（高品質）。"""
    options = {}
    if info.get("icc_profile") and fmt in ("jpg", "png", "webp", "tiff"):
        options["icc_profile"] = info["icc_profile"]
    if info.get("exif") and fmt in ("jpg", "png", "webp", "tiff"):
        options["exif"] = info["exif"]
    if fmt == "jpg":
        quality = CONVERT_QUALITY["jpg"] if level is None else QUALITY[level]["jpg"]
        options.update(quality=quality, optimize=True, progressive=True)
    elif fmt == "webp":
        quality = CONVERT_QUALITY["webp"] if level is None else QUALITY[level]["webp"]
        options.update(quality=quality, method=6)
    elif fmt == "png":
        options.update(optimize=True)
    elif fmt == "tiff":
        options.update(compression="tiff_lzw")
    if info.get("dpi") and fmt in ("jpg", "png", "tiff", "bmp"):
        options["dpi"] = info["dpi"]
    return options


def _reduce_png_colors(image, colors):
    """PNG 有損壓縮：減成指定顏色數的調色盤（保留透明度）。已經是調色盤圖就不再處理。"""
    if colors is None or image.mode in ("P", "1"):
        return image
    if image.mode in _ALPHA_MODES or "transparency" in image.info:
        return image.convert("RGBA").quantize(colors=colors, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.FLOYDSTEINBERG)
    return image.convert("RGB").quantize(colors=colors, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.FLOYDSTEINBERG)


def encode(image, info, fmt, level=None):
    """把影像編碼成指定格式，回傳位元組。"""
    prepared = _prepare(image, fmt)
    if fmt == "png" and level is not None:
        prepared = _reduce_png_colors(prepared, QUALITY[level]["png_colors"])
    buffer = io.BytesIO()
    if fmt == "pdf":
        dpi = (info.get("dpi") or (PDF_DPI, PDF_DPI))[0] or PDF_DPI
        prepared.save(buffer, "PDF", resolution=float(dpi))
    else:
        prepared.save(buffer, FORMATS[fmt][0], **_save_options(fmt, level, info))
    return buffer.getvalue()


# libjpeg 標準亮度量化表（品質 50），用來從檔案的量化表反推原本的品質。
_STD_LUMA = (16, 11, 10, 16, 24, 40, 51, 61, 12, 12, 14, 19, 26, 58, 60, 55, 14, 13, 16, 24, 40, 57, 69, 56,
             14, 17, 22, 29, 51, 87, 80, 62, 18, 22, 37, 56, 68, 109, 103, 77, 24, 35, 55, 64, 81, 104, 113, 92,
             49, 64, 78, 87, 103, 121, 120, 101, 72, 92, 95, 98, 112, 100, 103, 99)


def estimate_jpeg_quality(path):
    """估計 JPG 的壓縮品質（1～100）；不是 JPG 或沒有量化表時回傳 None。"""
    try:
        with Image.open(path) as im:
            tables = getattr(im, "quantization", None)
            if im.format != "JPEG" or not tables:
                return None
            luma = list(tables[0])
    except (OSError, UnidentifiedImageError):
        return None
    # Pillow 的量化表是 zigzag 順序；比較總和就不受順序影響。
    scale = sum(luma) * 100.0 / sum(_STD_LUMA)
    quality = (200 - scale) / 2 if scale <= 100 else 5000 / scale
    return max(1, min(100, round(quality)))


def _write(data, dst):
    part = dst + ".part"
    try:
        with open(part, "wb") as fh:
            fh.write(data)
        os.replace(part, dst)
    finally:
        remove_quietly(part)


def compress_image(src, dst, level, target="same"):
    """壓縮一張圖片。target：same（維持原格式）或 jpg／png／webp。

    回傳 {"ok", "unchanged", "before", "after", "output", "message"}；
    維持原格式而壓縮後沒有變小時 unchanged=True、不產生輸出檔。
    """
    if level not in LEVEL_KEYS:
        raise ValueError(f"不支援的壓縮等級：{level}")
    fmt = format_of(src) if target == "same" else target
    if fmt not in ("jpg", "png", "webp"):
        # BMP、TIFF 維持原格式沒有壓縮效果：有透明就轉 PNG，否則轉 JPG。
        fmt = None
    ensure_distinct(src, dst)
    image, info = open_image(src)
    if fmt is None:
        fmt = "png" if image.mode in _ALPHA_MODES or "transparency" in image.info else "jpg"
    before = os.path.getsize(src)
    same_format = format_of(src) == fmt
    if same_format and fmt == "jpg":
        # 原檔品質已經不高於這個等級：再壓一次只會多損失畫質，檔案也不會明顯變小。
        source_quality = estimate_jpeg_quality(src)
        if source_quality is not None and source_quality <= QUALITY[level]["jpg"]:
            return {"ok": False, "unchanged": True, "before": before, "after": None, "output": None, "format": fmt,
                    "message": f"原檔品質（約 {source_quality}）已不高於這個等級，已保留原檔"}
    data = encode(image, info, fmt, level)
    result = {"ok": False, "unchanged": False, "before": before, "after": len(data), "output": None,
              "format": fmt, "message": ""}
    if same_format and len(data) >= before:
        result["unchanged"] = True
        result["message"] = "壓縮後沒有變小，已保留原檔"
        return result
    _write(data, dst)
    result.update(ok=True, output=dst, message="壓縮完成" if same_format else f"已壓縮並轉成 {FORMATS[fmt][2]}")
    return result


def convert_image(src, dst, target):
    """以高品質把圖片轉成 target（jpg／png／webp／bmp／tiff／pdf），一定會產生輸出檔。"""
    if target not in CONVERT_TARGETS:
        raise ValueError(f"不支援的輸出格式：{target}")
    ensure_distinct(src, dst)
    image, info = open_image(src)
    data = encode(image, info, target)
    _write(data, dst)
    return {"ok": True, "before": os.path.getsize(src), "after": len(data), "output": dst,
            "message": f"已轉成 {FORMATS[target][2]}"}


def images_to_pdf(sources, dst, cancel_event=None, progress=None):
    """依順序把多張圖片合併成一個 PDF（每張一頁）。回傳頁數。"""
    if not sources:
        raise ValueError("沒有圖片")
    for src in sources:
        ensure_distinct(src, dst)
    pages = []
    for index, src in enumerate(sources):
        if cancel_event is not None and cancel_event.is_set():
            raise OperationCancelled("已取消")
        image, info = open_image(src)
        page = _prepare(image, "pdf")
        dpi = (info.get("dpi") or (PDF_DPI, PDF_DPI))[0] or PDF_DPI
        pages.append((page, float(dpi)))
        if progress:
            progress(index + 1, len(sources))
    buffer = io.BytesIO()
    # Pillow 的多頁 PDF 只能用同一個解析度：取第一張的 DPI。
    first, dpi = pages[0]
    first.save(buffer, "PDF", resolution=dpi, save_all=True, append_images=[p for p, _ in pages[1:]])
    _write(buffer.getvalue(), dst)
    return len(pages)
