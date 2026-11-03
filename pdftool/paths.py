"""輸出檔名產生，以及把檔案／資料夾展開成 PDF 或圖片清單。"""

import os
import re

from ._local.fname import sanitize_output_name

# 本程式產生的輸出檔（xxx_compressed.pdf、xxx_unlocked(2).pdf、xxx_ocr.pdf、拆分的 xxx_p1-3,5.pdf、
# 合併的 xxx_合併.pdf、頁面整理的 xxx_整理.pdf…），加入資料夾時略過，避免重複處理。
_OUTPUT_NAME = re.compile(
    r"_(compressed|unlocked|repaired|ocr|removed|extracted|合併|整理|p\d+(-\d+)?(,\d+(-\d+)?)*)(\(\d+\))?\.pdf$",
    re.IGNORECASE,
)
# 圖片壓縮的輸出檔（xxx_compressed.jpg）。格式轉換的輸出沿用原檔名，無法和一般圖片區分，所以不略過。
_IMAGE_OUTPUT_NAME = re.compile(r"_compressed(\(\d+\))?\.(jpe?g|png|webp)$", re.IGNORECASE)
PDF_EXTS = (".pdf",)


def unique_path(path):
    """path 已存在時依序改成 名稱(1).副檔名、名稱(2).副檔名…"""
    base, ext = os.path.splitext(path)
    candidate = path
    index = 1
    while os.path.exists(candidate):
        candidate = f"{base}({index}){ext}"
        index += 1
    return candidate


def build_output_path(src, suffix, out_dir=None, ext=".pdf"):
    """產生輸出檔路徑；out_dir 沒指定就放在原檔旁邊。同名檔存在時依序加上 (1)、(2)。"""
    suffix = (suffix or "").strip().strip("_")
    if not suffix:
        raise ValueError("輸出檔名後綴不可為空")
    directory = out_dir or os.path.dirname(src)
    stem = os.path.splitext(os.path.basename(src))[0]
    base = os.path.join(directory, sanitize_output_name(f"{stem}_{suffix}"))
    return unique_path(base + ext)


def build_converted_path(src, ext, out_dir=None):
    """格式轉換的輸出：沿用原檔名、換副檔名（photo.png → photo.jpg）；和來源同名時加上 _converted。"""
    directory = out_dir or os.path.dirname(src)
    stem = sanitize_output_name(os.path.splitext(os.path.basename(src))[0])
    candidate = os.path.join(directory, stem + ext)
    if os.path.normcase(os.path.abspath(candidate)) == os.path.normcase(os.path.abspath(src)):
        candidate = os.path.join(directory, f"{stem}_converted{ext}")
    return unique_path(candidate)


def is_output_file(path):
    name = os.path.basename(path)
    return bool(_OUTPUT_NAME.search(name) or _IMAGE_OUTPUT_NAME.search(name))


def expand_paths(paths, exts=PDF_EXTS):
    """把檔案與資料夾展開成指定副檔名的檔案清單。

    資料夾會連同子資料夾一起搜尋，依路徑排序。回傳 (檔案清單, 略過的輸出檔數)；
    直接指定的檔案即使是輸出檔也會保留，只有資料夾展開時才略過。
    """
    exts = tuple(e.lower() for e in exts)
    found = []
    skipped = 0
    for raw in paths:
        path = os.path.normpath(str(raw))
        if os.path.isdir(path):
            for folder, dirs, files in os.walk(path):
                dirs.sort()
                for name in sorted(files):
                    if not name.lower().endswith(exts):
                        continue
                    full = os.path.join(folder, name)
                    if is_output_file(full):
                        skipped += 1
                        continue
                    found.append(full)
        elif os.path.isfile(path) and path.lower().endswith(exts):
            found.append(path)
    return found, skipped


def expand_pdf_paths(paths):
    return expand_paths(paths, PDF_EXTS)
