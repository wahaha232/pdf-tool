"""把秒數格式化為 ASCII 字串。"""


def format_duration(seconds):
    """回傳 "<值> s"、"<分> min <秒> s" 或 "<時> h <分> min"。

    先四捨五入再決定單位：59.996 秒是「1 min 00 s」，3599.6 秒是「1 h 00 min」。
    """
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
        raise TypeError(f"seconds 必須是 int 或 float：{seconds!r}")
    if seconds < 0:
        raise ValueError(f"seconds 不可為負數：{seconds!r}")
    rounded = round(seconds, 2)
    if rounded < 60:
        text = f"{rounded:.2f}".rstrip("0").rstrip(".")
        return f"{text} s"
    total = int(round(seconds))
    if total < 3600:
        return f"{total // 60} min {total % 60:02d} s"
    total_minutes = int(round(seconds / 60.0))
    return f"{total_minutes // 60} h {total_minutes % 60:02d} min"
