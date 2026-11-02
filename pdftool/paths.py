"""輸出檔名產生，以及把檔案／資料夾展開成 PDF 清單。"""

import os
import re

from ._local.fname import sanitize_output_name

# 本程式產生的輸出檔（xxx_compressed.pdf、xxx_unlocked(2).pdf、xxx_ocr.pdf、拆分的 xxx_p1-3,5.pdf、
# 合併的 xxx_合併.pdf、頁面整理的 xxx_整理.pdf…），加入資料夾時略過，避免重複處理。
_OUTPUT_NAME = re.compile(
    r"_(compressed|unlocked|repaired|ocr|removed|extracted|合併|整理|p\d+(-\d+)?(,\d+(-\d+)?)*)(\(\d+\))?\.pdf$",
    re.IGNORECASE,
)


def build_output_path(src, suffix, out_dir=None):
    """產生輸出檔路徑；out_dir 沒指定就放在原檔旁邊。同名檔存在時依序加上 (1)、(2)。"""
    suffix = (suffix or "").strip().strip("_")
    if not suffix:
        raise ValueError("輸出檔名後綴不可為空")
    directory = out_dir or os.path.dirname(src)
    stem = os.path.splitext(os.path.basename(src))[0]
    # >>> [雲端] L4 以地端函式清理輸出檔名
    base = os.path.join(directory, sanitize_output_name(f"{stem}_{suffix}"))
    # <<< [雲端]
    candidate = base + ".pdf"
    index = 1
    while os.path.exists(candidate):
        candidate = f"{base}({index}).pdf"
        index += 1
    return candidate


def is_output_file(path):
    return bool(_OUTPUT_NAME.search(os.path.basename(path)))


def expand_pdf_paths(paths):
    """把檔案與資料夾展開成 PDF 檔案清單。

    資料夾會連同子資料夾一起搜尋，依路徑排序。回傳 (pdf 清單, 略過的輸出檔數)；
    直接指定的檔案即使是輸出檔也會保留，只有資料夾展開時才略過。
    """
    found = []
    skipped = 0
    for raw in paths:
        path = os.path.normpath(str(raw))
        if os.path.isdir(path):
            for folder, dirs, files in os.walk(path):
                dirs.sort()
                for name in sorted(files):
                    if not name.lower().endswith(".pdf"):
                        continue
                    full = os.path.join(folder, name)
                    if is_output_file(full):
                        skipped += 1
                        continue
                    found.append(full)
        elif os.path.isfile(path) and path.lower().endswith(".pdf"):
            found.append(path)
    return found, skipped
