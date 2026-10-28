"""[雲端] L1：圖片有效 DPI。

地端連續 3 次未通過（三參數檢查未排除 bool），依規則由雲端接手。
"""

# >>> [雲端] L1
def estimate_image_dpi(width_px, height_px, width_pt, height_pt):
    """回傳圖片在頁面上的有效 DPI（取水平／垂直較小者，四捨五入到小數 1 位）。"""
    for name, value in (
        ("width_px", width_px),
        ("height_px", height_px),
        ("width_pt", width_pt),
        ("height_pt", height_pt),
    ):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise TypeError(f"{name} 必須是 int 或 float：{value!r}")
        if value <= 0:
            raise ValueError(f"{name} 必須大於 0：{value!r}")
    horizontal = width_px / (width_pt / 72)
    vertical = height_px / (height_pt / 72)
    return round(min(horizontal, vertical), 1)
# <<< [雲端]
