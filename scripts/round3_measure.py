"""[雲端] 第三輪重測：對每個檔案跑三個壓縮等級，並用 L1／L2／L5 分析。

用法：python scripts\\round3_measure.py
輸出：docs\\round3-measure.json 與螢幕上的 markdown 表格。
"""

# >>> [雲端] 第三輪量測腳本（使用 L1／L2／L5）
import json
import os
import re
import sys
import time

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT)

import pikepdf

from pdftool._local.dpi import estimate_image_dpi
from pdftool._local.duration import format_duration
from pdftool._local.rank import rank_levels_by_size
from pdftool.compress import compress_pdf
from pdftool.pdfops import inspect_pdf

GS = os.environ.get("PDFTOOL_GS", r"D:\Ghostscript\bin\gswin64c.exe")
TESTDATA = os.path.join(PROJECT, "testdata")
REALDATA = os.path.join(PROJECT, "realdata")
OUTDIR = os.path.join(PROJECT, "out", "round3")
LEVELS = ("screen", "ebook", "printer")
LEVEL_TW = {"screen": "極限", "ebook": "建議", "printer": "低"}


IDENTITY = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def _mult(first, second):
    a1, b1, c1, d1, e1, f1 = first
    a2, b2, c2, d2, e2, f2 = second
    return (
        a1 * a2 + b1 * c2,
        a1 * b2 + b1 * d2,
        c1 * a2 + d1 * c2,
        c1 * b2 + d1 * d2,
        e1 * a2 + f1 * c2 + e2,
        e1 * b2 + f1 * d2 + f2,
    )


def _xobjects(resources):
    result = {}
    if resources is None:
        return result
    try:
        xobjects = resources.get("/XObject")
    except Exception:
        return result
    if xobjects is None:
        return result
    for name, value in xobjects.items():
        result[name.lstrip("/")] = value
    return result


def _walk(data, resources, ctm, found, depth=0):
    if depth > 8:
        return
    mapping = _xobjects(resources)
    stack = [ctm]
    tokens = data.split()
    for index, token in enumerate(tokens):
        if token == b"q":
            stack.append(stack[-1])
        elif token == b"Q":
            if len(stack) > 1:
                stack.pop()
        elif token == b"cm" and index >= 6:
            try:
                values = tuple(float(value) for value in tokens[index - 6:index])
            except ValueError:
                continue
            stack[-1] = _mult(stack[-1], values)
        elif token == b"Do" and index >= 1 and tokens[index - 1].startswith(b"/"):
            name = tokens[index - 1][1:].decode("latin-1")
            obj = mapping.get(name)
            if obj is None:
                continue
            try:
                subtype = obj.get("/Subtype")
            except Exception:
                continue
            if subtype == "/Image":
                width = int(obj.get("/Width", 0))
                height = int(obj.get("/Height", 0))
                if width <= 0 or height <= 0:
                    continue
                a, b, c, d = stack[-1][:4]
                found.append(
                    {
                        "width_px": width,
                        "height_px": height,
                        "width_pt": (a * a + b * b) ** 0.5,
                        "height_pt": (c * c + d * d) ** 0.5,
                    }
                )
            elif subtype == "/Form":
                try:
                    inner = obj.read_bytes()
                    inner_resources = obj.get("/Resources") or resources
                except Exception:
                    continue
                _walk(inner, inner_resources, stack[-1], found, depth + 1)


def main_image_dpi(path):
    with pikepdf.open(path) as pdf:
        page = pdf.pages[0]
        media = page.MediaBox
        page_size = (
            float(media[2]) - float(media[0]),
            float(media[3]) - float(media[1]),
        )
        found = []
        try:
            _walk(page.Contents.read_bytes(), page.Resources, IDENTITY, found)
        except Exception as exc:
            return {"error": str(exc)}
        if not found:
            return {"dpi": None, "assumed": True, "width_pt": page_size[0],
                    "height_pt": page_size[1]}
        main = max(found, key=lambda item: item["width_px"] * item["height_px"])
        return {
            "dpi": estimate_image_dpi(
                main["width_px"],
                main["height_px"],
                main["width_pt"],
                main["height_pt"],
            ),
            "width_px": main["width_px"],
            "height_px": main["height_px"],
            "width_pt": round(main["width_pt"], 2),
            "height_pt": round(main["height_pt"], 2),
            "images_on_first_page": len(found),
            "assumed": False,
        }


def measure(path, label):
    os.makedirs(OUTDIR, exist_ok=True)
    before = os.path.getsize(path)
    entry = {"label": label, "file": os.path.basename(path), "before": before}
    try:
        entry["dpi"] = main_image_dpi(path)
    except Exception as exc:
        entry["dpi"] = {"error": str(exc)}
    entry["levels"] = {}
    for level in LEVELS:
        dst = os.path.join(OUTDIR, f"{label}_{level}.pdf")
        if os.path.exists(dst):
            os.remove(dst)
        started = time.perf_counter()
        result = compress_pdf(path, dst, level, GS, timeout=600)
        elapsed = time.perf_counter() - started
        row = {
            "ok": result["ok"],
            "bigger": result["bigger"],
            "after": result["after"],
            "seconds": round(elapsed, 2),
            "duration_text": format_duration(elapsed),
            "message": result["message"],
        }
        if result["ok"]:
            with pikepdf.open(dst) as out, pikepdf.open(path) as src:
                row["pages"] = len(out.pages)
                row["pages_ok"] = row["pages"] == len(src.pages)
                row["encrypted"] = bool(out.is_encrypted)
        entry["levels"][level] = row
    entry["rank"] = rank_levels_by_size(
        {level: entry["levels"][level]["after"] for level in LEVELS}
    )
    entry["rank_by_ok"] = [
        level for level in entry["rank"] if entry["levels"][level]["ok"]
    ]
    return entry


def main():
    targets = []
    for name in ("image_heavy.pdf", "scan_like.pdf"):
        path = os.path.join(TESTDATA, name)
        if os.path.isfile(path):
            targets.append((name.split("_")[0], path))
    if os.path.isdir(REALDATA):
        real = sorted(
            os.path.join(REALDATA, name)
            for name in os.listdir(REALDATA)
            if name.lower().endswith(".pdf")
        )
        for index, path in enumerate(real, start=1):
            label = f"real{index}"
            try:
                info = inspect_pdf(path)
            except Exception as exc:
                print(f"{label}: 無法讀取（{exc}）")
                continue
            if info["needs_password"]:
                print(f"{label}: 需要開啟密碼，跳過")
                continue
            targets.append((label, path))

    results = []
    for label, path in targets:
        entry = measure(path, label)
        results.append(entry)
        cells = " | ".join(
            f"{LEVEL_TW[level]} {entry['levels'][level]['after']}" for level in LEVELS
        )
        print(f"{label}: {entry['before']} B | {cells} | rank={entry['rank']}")

    out = os.path.join(PROJECT, "docs", "round3-measure.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(results, fh, ensure_ascii=False, indent=1)
    print(f"\n已寫入 {out}")


if __name__ == "__main__":
    main()
# <<< [雲端]
