"""把 PDF 工具打包成 Windows 程式：dist\\PDFTool\\PDFTool.exe。

用法（在專案根目錄）：
    .venv\\Scripts\\python.exe -m pip install pyinstaller
    .venv\\Scripts\\python.exe scripts\\build_exe.py
    .venv\\Scripts\\python.exe scripts\\build_exe.py --shortcut   # 另外在桌面建立捷徑
    .venv\\Scripts\\python.exe scripts\\build_exe.py --bundle-gs  # 一起包進本機的 Ghostscript

打包成資料夾（onedir）而不是單一 exe：啟動比較快，也不會每次解壓到暫存資料夾。
預設不包 Ghostscript，由程式在執行時自動尋找。加上 --bundle-gs 會把本機安裝的
gswin64c.exe 和 gsdll64.dll 複製到 dist\\PDFTool\\ghostscript\\bin，程式會優先使用它，
這樣複製到沒有安裝 Ghostscript 的電腦也能壓縮。Ghostscript 是 AGPL 授權，會一起附上
授權說明；把含 Ghostscript 的版本給別人時，必須遵守 AGPL。
打包完會用 --self-check 驗證 exe 能啟動、pikepdf 和拖放功能都有被包進去；
有包 Ghostscript 時，還會確認 exe 用的是內建的那一份，並實際壓縮一次。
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
GS_FILES = ("gswin64c.exe", "gsdll64.dll")
GS_SOURCE_URL = "https://github.com/ArtifexSoftware/ghostpdl-downloads/releases"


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


def bundle_ghostscript(source, dest_root):
    """把 Ghostscript 的執行檔、DLL 與授權說明複製到 dest_root\\ghostscript。

    source 可以是 gswin64c.exe 的路徑或它所在的資料夾；回傳 (bin 資料夾, 版本文字)。
    Windows 版的字型與資源都編在 gsdll64.dll 裡，所以只需要這兩個檔案。
    """
    src_bin = source if os.path.isdir(source) else os.path.dirname(source)
    missing = [name for name in GS_FILES if not os.path.isfile(os.path.join(src_bin, name))]
    if missing:
        raise SystemExit(f"{src_bin} 裡缺少 {', '.join(missing)}，無法內建 Ghostscript")
    gs_root = os.path.join(dest_root, "ghostscript")
    dest_bin = os.path.join(gs_root, "bin")
    os.makedirs(dest_bin, exist_ok=True)
    for name in GS_FILES:
        shutil.copy2(os.path.join(src_bin, name), os.path.join(dest_bin, name))
    try:
        output = subprocess.run([os.path.join(dest_bin, GS_FILES[0]), "-version"],
                                capture_output=True, text=True, timeout=30).stdout.strip()
        version = output.splitlines()[0] if output else ""
    except (OSError, subprocess.SubprocessError):
        version = ""
    # 安裝版的授權全文在 doc\COPYING；也檢查安裝根目錄。
    install_root = os.path.dirname(src_bin)
    copied = []
    for folder in (install_root, os.path.join(install_root, "doc")):
        if not os.path.isdir(folder):
            continue
        for name in sorted(os.listdir(folder)):
            path = os.path.join(folder, name)
            if name.upper().startswith(("LICENSE", "COPYING")) and os.path.isfile(path) and name not in copied:
                shutil.copy2(path, os.path.join(gs_root, name))
                copied.append(name)
    lines = [
        f"本資料夾內含 Ghostscript（{version or '版本不明'}），取自 {src_bin}。",
        "Ghostscript 由 Artifex Software 以 GNU Affero General Public License（AGPL）v3 授權。",
        f"原始碼：{GS_SOURCE_URL}",
        "授權全文：https://www.gnu.org/licenses/agpl-3.0.html",
    ]
    if copied:
        lines.append(f"隨附的授權檔：{', '.join(copied)}")
    lines.append("PDF 工具以獨立程式的方式呼叫 Ghostscript。把含本資料夾的程式提供給他人時，須遵守 AGPL。")
    with open(os.path.join(gs_root, "GHOSTSCRIPT-NOTICE.txt"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    return dest_bin, version


def self_check(expect_bundled=False):
    exe = os.path.join(DIST, NAME + ".exe")
    report = os.path.join(ROOT, "build", "self_check.json")
    if os.path.exists(report):
        os.remove(report)
    completed = subprocess.run([exe, "--self-check", "--self-check-report", report], timeout=180)
    if completed.returncode != 0 or not os.path.isfile(report):
        raise SystemExit(f"自我檢查失敗：結束碼 {completed.returncode}")
    with open(report, encoding="utf-8") as fh:
        result = json.load(fh)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if not all(result.get(k) for k in ("ok", "frozen", "drag_and_drop", "encryption_roundtrip")):
        raise SystemExit("自我檢查結果不完整，請看上面的內容")
    if expect_bundled and not (result.get("ghostscript_source") == "bundled" and result.get("ghostscript_ran")):
        raise SystemExit("exe 沒有使用內建的 Ghostscript，或內建的 Ghostscript 無法壓縮")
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
    parser.add_argument(
        "--bundle-gs", nargs="?", const="auto", default=None, metavar="GS",
        help="一起包進 Ghostscript；可指定 gswin64c.exe 或它的資料夾，不指定就用本機自動找到的那一份",
    )
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if not args.skip_build:
        build()
    if args.bundle_gs:
        source = args.bundle_gs
        if source == "auto":
            sys.path.insert(0, ROOT)
            from pdftool.gsfind import find_ghostscript

            source = find_ghostscript(bundled=None)  # 不要拿 dist 裡舊的內建版當來源
            if not source:
                raise SystemExit("本機找不到 Ghostscript，請先安裝，或用 --bundle-gs <路徑> 指定")
        gs_bin, version = bundle_ghostscript(source, DIST)
        print(f"已內建 Ghostscript：{version}（{gs_bin}）")
    exe = self_check(expect_bundled=bool(args.bundle_gs))
    print(f"完成：{exe}")
    if args.shortcut:
        create_shortcut(exe)


if __name__ == "__main__":
    main()
