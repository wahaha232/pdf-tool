"""輸出檔名產生。"""

import os

from ._local.fname import sanitize_output_name


def build_output_path(src, suffix):
    suffix = (suffix or "").strip().strip("_")
    if not suffix:
        raise ValueError("輸出檔名後綴不可為空")
    directory = os.path.dirname(src)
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
