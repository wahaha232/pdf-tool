"""執行外部程式（Ghostscript、Tesseract）：不開主控台視窗，逾時或取消時立即結束子程序。"""

import subprocess
import time

_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class ProcessCancelled(Exception):
    pass


class ProcessTimeout(Exception):
    pass


def run_process(args, timeout, cancel_event=None, poll=0.25):
    """回傳 (結束碼, stdout, stderr)。取消拋 ProcessCancelled、逾時拋 ProcessTimeout；無法啟動時拋 OSError。"""
    proc = subprocess.Popen(
        args,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=_CREATE_NO_WINDOW,
    )
    start = time.monotonic()
    try:
        while True:
            try:
                stdout, stderr = proc.communicate(timeout=poll)
                return proc.returncode, stdout or b"", stderr or b""
            except subprocess.TimeoutExpired:
                pass
            if cancel_event is not None and cancel_event.is_set():
                _kill(proc)
                raise ProcessCancelled()
            if time.monotonic() - start > timeout:
                _kill(proc)
                raise ProcessTimeout()
    finally:
        if proc.poll() is None:
            proc.kill()


def _kill(proc):
    proc.kill()
    try:
        proc.communicate(timeout=10)
    except subprocess.TimeoutExpired:
        pass
