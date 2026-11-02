"""依壓縮後大小排出等級順序。"""

_KNOWN_ORDER = {"screen": 0, "ebook": 1, "printer": 2}
_UNKNOWN_ORDER = len(_KNOWN_ORDER)


def rank_levels_by_size(results):
    """回傳等級名稱 list：依大小由小到大，None 置於最後，同值依固定順序。

    大小只能是 None 或 int／float（不接受 bool），否則拋 TypeError；負數拋 ValueError。
    """
    if not isinstance(results, dict):
        raise TypeError(f"results 必須是 dict：{type(results).__name__}")
    for name, value in results.items():
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise TypeError(f"{name} 的壓縮後大小必須是 None、int 或 float：{value!r}")
        if value < 0:
            raise ValueError(f"壓縮後大小不可為負數：{value!r}")

    def sort_key(item):
        name, size = item
        is_none = size is None
        return (
            1 if is_none else 0,
            0 if is_none else size,
            _KNOWN_ORDER.get(name, _UNKNOWN_ORDER),
            name,
        )

    return [name for name, _ in sorted(results.items(), key=sort_key)]
