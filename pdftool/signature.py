"""數位簽章偵測。"""

import os

_MARKER = b"/ByteRange"
_CHUNK = 1024 * 1024


def has_digital_signature(path):
    path = os.fspath(path)
    if not os.path.isfile(path):
        raise FileNotFoundError(f"找不到檔案：{path}")
    tail = b""
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(_CHUNK)
            if not chunk:
                return False
            if _MARKER in tail + chunk:
                return True
            tail = chunk[-len(_MARKER):]
