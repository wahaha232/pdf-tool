"""檔案大小格式化。"""

_UNITS = ("B", "KB", "MB", "GB", "TB")


def format_size(size):
    if size is None:
        raise ValueError("檔案大小不可為 None")
    value = float(size)
    if value < 0:
        raise ValueError(f"檔案大小不可為負數：{size}")
    index = 0
    while value >= 1024 and index < len(_UNITS) - 1:
        value /= 1024.0
        index += 1
    if index == 0:
        return f"{int(value)} {_UNITS[index]}"
    if value >= 10:
        return f"{int(round(value))} {_UNITS[index]}"
    text = f"{value:.1f}".rstrip("0").rstrip(".")
    return f"{text} {_UNITS[index]}"


def format_change_ratio(before, after):
    if before is None or after is None:
        raise ValueError("前後大小不可為 None")
    if before < 0 or after < 0:
        raise ValueError("檔案大小不可為負數")
    if before == 0:
        return "—"
    percent = round((after - before) * 100.0 / before)
    return f"+{percent}%" if percent > 0 else f"{percent}%"


def format_size_change(before, after):
    change = format_change_ratio(before, after)
    return f"{format_size(before)} → {format_size(after)}（{change}）"
