"""把 PDF 工具打包成 Windows 程式：dist\\PDFTool\\PDFTool.exe。

用法（在專案根目錄）：
    .venv\\Scripts\\python.exe -m pip install pyinstaller
    .venv\\Scripts\\python.exe scripts\\build_exe.py
    .venv\\Scripts\\python.exe scripts\\build_exe.py --shortcut   # 另外在桌面建立捷徑

打包成資料夾（onedir）而不是單一 exe：啟動比較快，也不會每次解壓到暫存資料夾。
Ghostscript 不會被包進去（授權為 AGPL，而且體積大），由程式在執行時自動尋找。
打包完會用 --self-check 驗證 exe 能啟動、pikepdf 和拖放功能都有被包進去。
"""

import argparse
import json
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAME = "PDFTool"
DIST = os.path.join(ROOT, "dist", NAME)


def build():
    args = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean",
        "--onedir", "--windowed",
        "--name", NAME,
        "--distpath", os.path.join(ROOT, "dist"),
        "--workpath", os.path.join(ROOT, "build"),
        "--specpath", os.path.join(ROOT, "build"),
        "--paths", ROOT,
        # tkinterdnd2 的 tkdnd 函式庫是資料檔，PyInstaller 不會自動帶上。
        "--collect-all", "tkinterdnd2",
        os.path.join(ROOT, "scripts", "pdftool_entry.py"),
    ]
    subprocess.run(args, check=True, cwd=ROOT)
    for name in ("config.example.json", "README.md"):
        shutil.copy2(os.path.join(ROOT, name), os.path.join(DIST, name))


def self_check():
    exe = os.path.join(DIST, NAME + ".exe")
    report = os.path.join(ROOT, "build", "self_check.json")
    if os.path.exists(report):
        os.remove(report)
    completed = subprocess.run([exe, "--self-check", "--self-check-report", report], timeout=120)
    if completed.returncode != 0 or not os.path.isfile(report):
        raise SystemExit(f"自我檢查失敗：結束碼 {completed.returncode}")
    with open(report, encoding="utf-8") as fh:
        result = json.load(fh)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if not all(result.get(k) for k in ("ok", "frozen", "drag_and_drop", "encryption_roundtrip")):
        raise SystemExit("自我檢查結果不完整，請看上面的內容")
    return exe


def create_shortcut(exe):
    """在目前使用者的桌面建立捷徑（透過 PowerShell 的 WScript.Shell）。"""
    script = (
        "$s = New-Object -ComObject WScript.Shell; "
        "$d = [Environment]::GetFolderPath('Desktop'); "
        f"$l = $s.CreateShortcut((Join-Path $d '{NAME}.lnk')); "
        f"$l.TargetPath = '{exe}'; "
        f"$l.WorkingDirectory = '{os.path.dirname(exe)}'; "
        "$l.Save(); Join-Path $d 'PDFTool.lnk'"
    )
    out = subprocess.run(["powershell", "-NoProfile", "-Command", script],
                         check=True, capture_output=True, text=True)
    print("已建立捷徑：" + out.stdout.strip())


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--shortcut", action="store_true", help="在桌面建立捷徑")
    parser.add_argument("--skip-build", action="store_true", help="只做自我檢查（和建立捷徑）")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if not args.skip_build:
        build()
    exe = self_check()
    print(f"完成：{exe}")
    if args.shortcut:
        create_shortcut(exe)


if __name__ == "__main__":
    main()
