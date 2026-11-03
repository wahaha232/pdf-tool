"""把 PDF 工具打包成 Windows 程式：dist\\PDFTool\\PDFTool.exe。

用法（在專案根目錄）：
    .venv\\Scripts\\python.exe -m pip install pyinstaller
    .venv\\Scripts\\python.exe scripts\\build_exe.py
    .venv\\Scripts\\python.exe scripts\\build_exe.py --shortcut   # 另外在桌面建立捷徑
    .venv\\Scripts\\python.exe scripts\\build_exe.py --bundle-gs  # 一起包進本機的 Ghostscript
    .venv\\Scripts\\python.exe scripts\\build_exe.py --bundle-gs --bundle-ocr  # 再包進 Tesseract OCR

打包成資料夾（onedir）而不是單一 exe：啟動比較快，也不會每次解壓到暫存資料夾。
--bundle-ocr 會把本機的 tesseract.exe 與它實際需要的 DLL（有安裝 pefile 時自動分析，
否則複製全部 DLL）、語言檔（chi_tra、chi_sim、eng 與中文直書模型）、pdf.ttf 複製到
dist\\PDFTool\\tesseract；語言檔優先取專案的 tessdata\\，沒有才用 Tesseract 安裝目錄的。
預設不包 Ghostscript，由程式在執行時自動尋找。加上 --bundle-gs 會把本機安裝的
gswin64c.exe 和 gsdll64.dll 複製到 dist\\PDFTool\\ghostscript\\bin，程式會優先使用它，
這樣複製到沒有安裝 Ghostscript 的電腦也能壓縮。Ghostscript 是 AGPL 授權，會一起附上
授權說明；把含 Ghostscript 的版本給別人時，必須遵守 AGPL。
打包完會用 --self-check 驗證 exe 能啟動、pikepdf 和拖放功能都有被包進去；
有包 Ghostscript 時，還會確認 exe 用的是內建的那一份，並實際壓縮一次。
打包後會刪掉用不到的資料（tkinterdnd2 附的其他平台版本、Tcl clock 指令的時區與語系資料），約省 5 MB。
加上 --zip 會在自我檢查通過後產生 dist\PDFTool-<版本>-win64.zip，方便傳到別台電腦。
"""

import argparse
import glob
import json
import os
import shutil
import subprocess
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAME = "PDFTool"
DIST = os.path.join(ROOT, "dist", NAME)
GS_FILES = ("gswin64c.exe", "gsdll64.dll")
GS_SOURCE_URL = "https://github.com/ArtifexSoftware/ghostpdl-downloads/releases"
VERSION_FILE = os.path.join(ROOT, "build", "version_info.txt")
# 程式沒有用到 Tcl 的 clock 指令，它的時區與語系資料可以刪；Tk 對話框的語系（_tk_data\msgs）要保留。
UNUSED_DIRS = (("_internal", "_tcl_data", "tzdata"), ("_internal", "_tcl_data", "msgs"))
TKDND_DIR = ("_internal", "tkinterdnd2", "tkdnd")
TKDND_KEEP = "win-x64"  # tkinterdnd2 在 64 位元 Windows、Tcl 8.6 上只載入這個資料夾
# 在 dist 裡執行過 exe 會產生個人設定，不放進 zip。
ZIP_SKIP = ("settings.json", "config.json")


def app_version():
    """pdftool.__version__（直接讀檔，不匯入套件，避免連帶載入 tkinter 等相依套件）。"""
    with open(os.path.join(ROOT, "pdftool", "__init__.py"), encoding="utf-8") as fh:
        for line in fh:
            if line.startswith("__version__"):
                return line.split("=", 1)[1].strip().strip("\"'")
    raise SystemExit("pdftool/__init__.py 裡找不到 __version__")


def write_version_file(path, version):
    """產生 PyInstaller --version-file 用的版本資訊（exe 內容 → 詳細資料會顯示）。"""
    numbers = [int(part) for part in version.split(".")[:4]]
    numbers += [0] * (4 - len(numbers))
    tup = tuple(numbers)
    text = f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={tup}, prodvers={tup}, mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([
      StringTable('040404B0', [
        StringStruct('FileDescription', 'PDF 工具'),
        StringStruct('FileVersion', '{version}'),
        StringStruct('InternalName', '{NAME}'),
        StringStruct('OriginalFilename', '{NAME}.exe'),
        StringStruct('ProductName', 'PDF 工具'),
        StringStruct('ProductVersion', '{version}')])
    ]),
    VarFileInfo([VarStruct('Translation', [0x0404, 1200])])
  ]
)
"""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return path


def build():
    write_version_file(VERSION_FILE, app_version())
    args = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean",
        "--onedir", "--windowed",
        "--name", NAME,
        "--distpath", os.path.join(ROOT, "dist"),
        "--workpath", os.path.join(ROOT, "build"),
        "--specpath", os.path.join(ROOT, "build"),
        "--paths", ROOT,
        # tkinterdnd2 的 tkdnd 函式庫、pypdfium2 的 pdfium.dll 都是資料檔，PyInstaller 不會自動帶上。
        "--collect-all", "tkinterdnd2",
        "--collect-all", "pypdfium2",
        "--collect-all", "pypdfium2_raw",
        # Sun Valley 主題的 tcl 與圖片；pystray／darkdetect 依作業系統動態載入後端，要明確列出。
        "--collect-all", "sv_ttk",
        "--hidden-import", "pystray._win32",
        "--hidden-import", "darkdetect._windows_detect",
        # 程式圖示（視窗、通知區域）與 exe 的圖示。
        "--add-data", os.path.join(ROOT, "pdftool", "assets") + os.pathsep + "pdftool/assets",
        "--icon", os.path.join(ROOT, "pdftool", "assets", "app.ico"),
        "--version-file", VERSION_FILE,
        # 用不到、但會被連帶打包的模組：AVIF 圖片支援（7.5 MB）、lxml（pikepdf 的 XMP 中繼資料才用）、SSL。
        "--exclude-module", "PIL._avif",
        "--exclude-module", "PIL.AvifImagePlugin",
        "--exclude-module", "lxml",
        "--exclude-module", "ssl",
        "--exclude-module", "_ssl",
        os.path.join(ROOT, "scripts", "pdftool_entry.py"),
    ]
    subprocess.run(args, check=True, cwd=ROOT)
    for name in ("config.example.json", "README.md"):
        shutil.copy2(os.path.join(ROOT, name), os.path.join(DIST, name))
    print(f"已刪除用不到的資料，省下 {trim_unused(DIST) / 1048576:.1f} MB")


def _tree_size(folder):
    return sum(os.path.getsize(os.path.join(base, name)) for base, _, files in os.walk(folder) for name in files)


def trim_unused(dist):
    """刪掉打包後用不到的資料夾，回傳省下的位元組數。

    找不到 win-x64 的 tkdnd 時不動 tkdnd，避免刪光後拖放功能失效（自我檢查會再確認拖放可用）。
    """
    targets = [os.path.join(dist, *parts) for parts in UNUSED_DIRS]
    tkdnd = os.path.join(dist, *TKDND_DIR)
    if os.path.isdir(os.path.join(tkdnd, TKDND_KEEP)):
        targets += [os.path.join(tkdnd, name) for name in os.listdir(tkdnd) if name != TKDND_KEEP]
    saved = 0
    for path in targets:
        if os.path.isdir(path):
            saved += _tree_size(path)
            shutil.rmtree(path)
    return saved


def make_zip(dist, version):
    """把整個資料夾壓成 dist 旁邊的 PDFTool-<版本>-win64.zip，解壓後是一個 PDFTool 資料夾。

    先寫成 .part 再改名，中途失敗不會留下不完整的 zip；根目錄的個人設定檔（ZIP_SKIP）不放進去。
    """
    path = os.path.join(os.path.dirname(dist), f"{NAME}-{version}-win64.zip")
    part = path + ".part"
    with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for base, dirs, files in os.walk(dist):
            dirs.sort()
            for name in sorted(files):
                full = os.path.join(base, name)
                rel = os.path.relpath(full, dist)
                if rel.lower() in ZIP_SKIP:
                    continue
                zf.write(full, os.path.join(NAME, rel))
    os.replace(part, path)
    return path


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
        f"本資料夾內含 Ghostscript（{version or '版本不明'}）。",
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


OCR_DATA = ("chi_tra", "chi_tra_vert", "chi_sim", "chi_sim_vert", "eng")


def tesseract_dlls(exe):
    """tesseract.exe 實際需要、而且放在同一個資料夾的 DLL。沒有 pefile 時回傳 None（改為全部複製）。"""
    try:
        import pefile
    except ImportError:
        return None
    folder = os.path.dirname(exe)
    local = {name.lower(): name for name in os.listdir(folder) if name.lower().endswith(".dll")}
    needed, todo = set(), [os.path.basename(exe)]
    while todo:
        name = todo.pop()
        pe = pefile.PE(os.path.join(folder, local.get(name.lower(), name)), fast_load=True)
        pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"]])
        for entry in getattr(pe, "DIRECTORY_ENTRY_IMPORT", []):
            dll = entry.dll.decode("ascii", "replace").lower()
            if dll in local and dll not in needed:
                needed.add(dll)
                todo.append(dll)
        pe.close()
    return sorted(local[name] for name in needed)


def find_strip():
    """GNU strip（MinGW binutils）：環境變數 STRIP、PATH，或 winget 安裝的 WinLibs。找不到回傳 None。"""
    candidates = [os.environ.get("STRIP"), shutil.which("strip")]
    winget = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet", "Packages")
    candidates += sorted(glob.glob(os.path.join(winget, "*WinLibs*", "mingw64", "bin", "strip.exe")), reverse=True)
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


def strip_debug(folder, strip=None):
    """去除 MinGW 編譯的 exe／DLL 裡的除錯資訊（Tesseract 的 libtesseract-5.dll 有 93 MB 是除錯資訊）。

    只動檔案裡的除錯區段，程式碼不變。回傳省下的位元組數；沒有 strip 時回傳 None。
    個別檔案處理失敗時只提示、保留原檔，不中斷打包。
    """
    strip = strip or find_strip()
    if not strip:
        return None
    files = [os.path.join(folder, n) for n in os.listdir(folder) if n.lower().endswith((".dll", ".exe"))]
    before = sum(os.path.getsize(p) for p in files)
    for path in files:
        try:
            subprocess.run([strip, "--strip-debug", path], check=True, capture_output=True, timeout=300)
        except (OSError, subprocess.SubprocessError) as exc:
            print(f"無法去除 {os.path.basename(path)} 的除錯資訊，保留原檔：{exc}")
    return before - sum(os.path.getsize(p) for p in files)


def bundle_tesseract(exe, tessdata_sources, dest_root):
    """把 Tesseract、需要的 DLL、語言檔與授權說明複製到 dest_root\\tesseract。回傳 (資料夾, 語言清單)。"""
    src_dir = os.path.dirname(exe)
    dest = os.path.join(dest_root, "tesseract")
    if os.path.isdir(dest):
        shutil.rmtree(dest)
    os.makedirs(os.path.join(dest, "tessdata"))
    dlls = tesseract_dlls(exe)
    if dlls is None:
        dlls = [name for name in os.listdir(src_dir) if name.lower().endswith(".dll")]
    for name in [os.path.basename(exe)] + dlls:
        shutil.copy2(os.path.join(src_dir, name), os.path.join(dest, name))
    saved = strip_debug(dest)
    if saved is None:
        print("找不到 strip（MinGW binutils），保留 Tesseract 的除錯資訊，資料夾會多約 90 MB")
    else:
        print(f"已去除 Tesseract 的除錯資訊，省下 {saved / 1048576:.1f} MB")
    copied = []
    for name in OCR_DATA + ("pdf",):
        filename = "pdf.ttf" if name == "pdf" else name + ".traineddata"
        for folder in tessdata_sources:
            path = os.path.join(folder, filename)
            if os.path.isfile(path):
                shutil.copy2(path, os.path.join(dest, "tessdata", filename))
                copied.append(name)
                break
    missing = [name for name in OCR_DATA + ("pdf",) if name not in copied]
    if missing:
        raise SystemExit("找不到 OCR 資料檔：" + ", ".join(missing) + "（請放在專案的 tessdata\\ 資料夾）")
    for name in ("LICENSE", "AUTHORS"):
        path = os.path.join(src_dir, "doc", name)
        if os.path.isfile(path):
            shutil.copy2(path, os.path.join(dest, name))
    with open(os.path.join(dest, "TESSERACT-NOTICE.txt"), "w", encoding="utf-8") as fh:
        fh.write(
            "本資料夾內含 Tesseract OCR 及其相依函式庫。\n"
            "Tesseract 採用 Apache License 2.0（見 LICENSE）；語言檔來自 github.com/tesseract-ocr/tessdata_best"
            " 與 tessdata_fast（直書模型），同為 Apache License 2.0。\n"
            "相依函式庫（Leptonica、libpng、libjpeg、libtiff、zlib 等）各有其開放原始碼授權，"
            "請見 https://github.com/UB-Mannheim/tesseract 的說明。\n"
        )
    return dest, [name for name in OCR_DATA if not name.endswith("_vert")]


def self_check(expect_bundled=False, expect_ocr=False):
    exe = os.path.join(DIST, NAME + ".exe")
    report = os.path.join(ROOT, "build", "self_check.json")
    if os.path.exists(report):
        os.remove(report)
    completed = subprocess.run([exe, "--self-check", "--self-check-report", report], timeout=180)
    if not os.path.isfile(report):
        raise SystemExit(f"自我檢查失敗：結束碼 {completed.returncode}")
    with open(report, encoding="utf-8") as fh:
        result = json.load(fh)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if completed.returncode != 0 or not all(result.get(k) for k in ("ok", "frozen", "drag_and_drop", "encryption_roundtrip", "render_ok",
                                       "thumbnail_ok", "theme_ok", "tray_ok", "image_ok",
                                       "settings_portable")):
        raise SystemExit("自我檢查結果不完整，請看上面的內容")
    if expect_bundled and not (result.get("ghostscript_source") == "bundled" and result.get("ghostscript_ran")):
        raise SystemExit("exe 沒有使用內建的 Ghostscript，或內建的 Ghostscript 無法壓縮")
    if expect_ocr and not (result.get("tesseract_bundled") and result.get("ocr_ran")):
        raise SystemExit("exe 沒有使用內建的 Tesseract，或內建的 OCR 無法辨識文字")
    return exe


def _ps_quote(text):
    """PowerShell 單引號字串：裡面的 ' 要寫成 ''。"""
    return "'" + str(text).replace("'", "''") + "'"


def shortcut_script(exe):
    return (
        "$s = New-Object -ComObject WScript.Shell; "
        "$d = [Environment]::GetFolderPath('Desktop'); "
        f"$l = $s.CreateShortcut((Join-Path $d {_ps_quote(NAME + '.lnk')})); "
        f"$l.TargetPath = {_ps_quote(exe)}; "
        f"$l.WorkingDirectory = {_ps_quote(os.path.dirname(exe))}; "
        f"$l.Save(); Join-Path $d {_ps_quote(NAME + '.lnk')}"
    )


def create_shortcut(exe):
    """在目前使用者的桌面建立捷徑（透過 PowerShell 的 WScript.Shell）。"""
    script = shortcut_script(exe)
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
    parser.add_argument(
        "--bundle-ocr", nargs="?", const="auto", default=None, metavar="TESSERACT",
        help="一起包進 Tesseract OCR；可指定 tesseract.exe，不指定就用本機自動找到的那一份",
    )
    parser.add_argument("--zip", action="store_true", help="自我檢查通過後另外產生 zip 壓縮檔")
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
    if args.bundle_ocr:
        source = args.bundle_ocr
        if source == "auto":
            sys.path.insert(0, ROOT)
            from pdftool.ocr import find_tesseract

            source = find_tesseract(bundled=None)
            if not source:
                raise SystemExit("本機找不到 Tesseract，請先安裝，或用 --bundle-ocr <tesseract.exe> 指定")
        folder, langs = bundle_tesseract(
            source, [os.path.join(ROOT, "tessdata"), os.path.join(os.path.dirname(source), "tessdata")], DIST)
        print(f"已內建 Tesseract：{folder}，語言：{', '.join(langs)}")
    exe = self_check(expect_bundled=bool(args.bundle_gs), expect_ocr=bool(args.bundle_ocr))
    print(f"完成：{exe}")
    if args.zip:
        path = make_zip(DIST, app_version())
        print(f"已產生壓縮檔：{path}（{os.path.getsize(path) / 1048576:.1f} MB）")
    if args.shortcut:
        create_shortcut(exe)


if __name__ == "__main__":
    main()
