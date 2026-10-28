"""[雲端] L5：把秒數格式化為 ASCII 字串。

地端連續 3 次未通過（未去掉小數尾端的 0，`5.0` 變成 `"5.0 s"`），依規則由雲端接手。
"""

# >>> [雲端] L5
def format_duration(seconds):
    """回傳 "<值> s"、"<分> min <秒> s" 或 "<時> h <分> min"。"""
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
        raise TypeError(f"seconds 必須是 int 或 float：{seconds!r}")
    if seconds < 0:
        raise ValueError(f"seconds 不可為負數：{seconds!r}")
    if seconds < 60:
        text = f"{round(seconds, 2):.2f}".rstrip("0").rstrip(".")
        return f"{text} s"
    if seconds < 3600:
        total = int(round(seconds))
        return f"{total // 60} min {total % 60:02d} s"
    total_minutes = int(round(seconds / 60.0))
    return f"{total_minutes // 60} h {total_minutes % 60:02d} min"
# <<< [雲端]
