import os
import subprocess
import sys

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT not in sys.path:
    sys.path.insert(0, PROJECT)

TESTDATA = os.path.join(PROJECT, "testdata")
REQUIRED = (
    "plain.pdf",
    "copy_locked_rc4.pdf",
    "copy_locked_aes256.pdf",
    "user_pw.pdf",
    "signed_like.pdf",
    "image_heavy.pdf",
)


def ensure_testdata():
    if all(os.path.isfile(os.path.join(TESTDATA, name)) for name in REQUIRED):
        return TESTDATA
    script = os.path.join(TESTDATA, "make_testdata.py")
    subprocess.run([sys.executable, script], check=True, cwd=PROJECT)
    missing = [name for name in REQUIRED if not os.path.isfile(os.path.join(TESTDATA, name))]
    if missing:
        raise RuntimeError(f"測試檔產生失敗：{missing}")
    return TESTDATA
