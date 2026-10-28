"""自動尋找 Ghostscript 執行檔。

依序檢查：PATH、Windows 登錄檔、Program Files\\gs\\gs*\\bin、常用的自訂安裝位置。
每一類都優先使用 64 位元版（gswin64c.exe），同一類有多個版本時取最新版。
"""

import glob
import os
import re
import shutil

EXE_NAMES = ("gswin64c.exe", "gswin32c.exe")
REGISTRY_KEYS = ("SOFTWARE\\GPL Ghostscript", "SOFTWARE\\Artifex Ghostscript")
FIXED_DIRS = ("D:\\Ghostscript\\bin", "C:\\Ghostscript\\bin")


def _version_key(text):
    numbers = re.findall(r"\d+", text)
    return tuple(int(n) for n in numbers) if numbers else (0,)


def _exe_in(directory):
    for name in EXE_NAMES:
        path = os.path.join(directory, name)
        if os.path.isfile(path):
            return path
    return None


def registry_dirs():
    """登錄檔裡每個 Ghostscript 版本的 bin 資料夾，新版在前。"""
    try:
        import winreg
    except ImportError:
        return []
    found = []
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for key_name in REGISTRY_KEYS:
            try:
                key = winreg.OpenKey(hive, key_name)
            except OSError:
                continue
            with key:
                index = 0
                while True:
                    try:
                        version = winreg.EnumKey(key, index)
                    except OSError:
                        break
                    index += 1
                    try:
                        with winreg.OpenKey(key, version) as sub:
                            dll, _ = winreg.QueryValueEx(sub, "GS_DLL")
                    except OSError:
                        continue
                    found.append((_version_key(version), os.path.dirname(str(dll))))
    found.sort(reverse=True)
    return [directory for _, directory in found]


def program_files_dirs(env=None):
    """Program Files\\gs\\gs<版本>\\bin，新版在前。"""
    env = os.environ if env is None else env
    found = []
    for var in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)"):
        base = env.get(var)
        if not base:
            continue
        for directory in glob.glob(os.path.join(base, "gs", "gs*", "bin")):
            found.append((_version_key(os.path.basename(os.path.dirname(directory))), directory))
    found.sort(reverse=True)
    return [directory for _, directory in found]


def find_ghostscript(which=shutil.which, registry=registry_dirs, program_files=program_files_dirs,
                     fixed_dirs=FIXED_DIRS):
    """回傳找到的 Ghostscript 執行檔完整路徑；找不到就回傳 None。"""
    for name in EXE_NAMES:
        path = which(name)
        if path and os.path.isfile(path):
            return os.path.abspath(path)
    for directories in (registry(), program_files(), list(fixed_dirs)):
        for directory in directories:
            path = _exe_in(directory)
            if path:
                return path
    return None
