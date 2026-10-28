"""[雲端] L2：依壓縮後大小排出等級順序。

地端連續 3 次未通過（同大小／同為 None 時未使用 screen、ebook、printer 的固定順序），
依規則由雲端接手。
"""

# >>> [雲端] L2
_KNOWN_ORDER = {"screen": 0, "ebook": 1, "printer": 2}
_UNKNOWN_ORDER = len(_KNOWN_ORDER)


def rank_levels_by_size(results):
    """回傳等級名稱 list：依大小由小到大，None 置於最後，同值依固定順序。"""
    if not isinstance(results, dict):
        raise TypeError(f"results 必須是 dict：{type(results).__name__}")
    for value in results.values():
        if value is not None and not isinstance(value, bool):
            if isinstance(value, (int, float)) and value < 0:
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
# <<< [雲端]
