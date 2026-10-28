# 測試結果

- 執行環境：Windows、Python 3.10.6、pikepdf 10.13.0.post1、ReportLab 5.1.0、tkinterdnd2 已安裝。
- Ghostscript：**10.08.0**（`GPL Ghostscript 10.08.0 (2026-09-08)`），路徑 `D:\Ghostscript\bin\gswin64c.exe`，已寫入 `config.json` 的 `ghostscript_path`。
- 測試資料由 `testdata\make_testdata.py` 產生，未使用任何真實文件。

## 單元測試

指令：`.\.venv\Scripts\python.exe -m unittest discover -s tests`

```
Ran 51 tests in 0.959s

OK
```

0 失敗、0 略過。原本 49 項全部通過，其中沒有任何測試是因為缺少 Ghostscript 而略過；另新增 2 項壓縮輸出檔路徑的迴歸測試（見「修正的 bug」）。

| 測試模組 | 測試數 | 結果 |
|---|---:|---|
| `test_config.py`（T2） | 10 | 通過 |
| `test_paths.py`（T3） | 5 | 通過 |
| `test_gs_args.py`（T4） | 4 | 通過 |
| `test_format.py`（T5） | 8 | 通過 |
| `test_signature.py`（T6） | 4 | 通過 |
| `test_compress_errors.py`（T8） | 5（含新增 2） | 通過 |
| `test_integration.py`（T7、T9、T11、T12） | 15 | 通過 |

## 測試資料

| 檔案 | 大小 | 頁數 | 說明 |
|---|---:|---:|---|
| `plain.pdf` | 2,946 B | 3 | 一般文字 PDF |
| `copy_locked_rc4.pdf` | 3,054 B | 3 | 空開啟密碼、擁有者密碼、RC4-128、禁止複製 |
| `copy_locked_aes256.pdf` | 3,796 B | 3 | 空開啟密碼、擁有者密碼、AES-256、禁止複製 |
| `user_pw.pdf` | 3,796 B | 3（需密碼開啟） | 開啟密碼 `open123` |
| `signed_like.pdf` | 2,977 B | 3 | 含 `/ByteRange` 字樣 |
| `image_heavy.pdf` | 4,052,973 B | 1 | 900×1200 噪聲圖片，用於觀察壓縮效果 |

## 解除複製限制實測

以 pikepdf 重新開啟輸出檔檢查：

| 來源 | 處理前 | 輸出大小 | 頁數 | 輸出是否加密 | 大小變化 |
|---|---:|---:|---:|---|---|
| `copy_locked_rc4.pdf` | 3,054 B | 2,564 B | 3 | 否（未加密） | 3 KB → 2.5 KB（-16%） |
| `copy_locked_aes256.pdf` | 3,796 B | 2,630 B | 3 | 否（未加密） | 3.7 KB → 2.6 KB（-31%） |
| `user_pw.pdf`（密碼 `open123`） | 3,796 B | 2,630 B | 3 | 否（未加密） | 3.7 KB → 2.6 KB（-31%） |

- 頁數全部不變（3 頁）。
- `user_pw.pdf` 以錯誤密碼處理時拋出「開啟密碼錯誤或未提供」，且**未產生輸出檔**。
- 原檔保持加密狀態，未被覆寫。

## 壓縮實測

對象為 `testdata` 內三份未加密 PDF，一律呼叫程式本身的 `pdftool.compress.compress_pdf`（Ghostscript 為 10.08.0），每次輸出到獨立目錄。百分比為 (壓縮後 − 壓縮前) ÷ 壓縮前；負值代表變小。「保留原檔」表示壓縮後沒有變小，程式刪除暫存輸出、不產生新檔。

| 檔案 | 等級 | 壓縮前 | 壓縮後 | 變化 | 耗時 | 結果 |
|---|---|---:|---:|---:|---:|---|
| `plain.pdf` | 極限（`/screen`） | 2,946 B | 4,014 B | +36.3% | 0.31 s | 保留原檔（變大） |
| `plain.pdf` | 建議（`/ebook`） | 2,946 B | 3,992 B | +35.5% | 0.34 s | 保留原檔（變大） |
| `plain.pdf` | 低（`/printer`） | 2,946 B | 9,076 B | +208.1% | 0.32 s | 保留原檔（變大） |
| `image_heavy.pdf` | 極限（`/screen`） | 4,052,973 B | 929,227 B | **-77.1%** | 0.75 s | 壓縮完成 |
| `image_heavy.pdf` | 建議（`/ebook`） | 4,052,973 B | 532,912 B | -86.9% | 0.49 s | 壓縮完成 |
| `image_heavy.pdf` | 低（`/printer`） | 4,052,973 B | 3,252,170 B | -19.8% | 0.82 s | 壓縮完成 |
| `signed_like.pdf` | 極限（`/screen`） | 2,977 B | 4,014 B | +34.8% | 0.33 s | 保留原檔（變大） |
| `signed_like.pdf` | 建議（`/ebook`） | 2,977 B | 3,992 B | +34.1% | 0.33 s | 保留原檔（變大） |
| `signed_like.pdf` | 低（`/printer`） | 2,977 B | 9,074 B | +204.8% | 0.32 s | 保留原檔（變大） |

- 三個成功輸出（`image_heavy` × 3）都再用 pikepdf 開啟：可讀取、未加密、頁數與原檔相同（1 頁）。
- `image_heavy.pdf` 的「極限」等級明顯變小（4,052,973 B → 929,227 B，縮小 77.1%，只剩原來的 22.9%），符合預期。
- 純文字小檔（`plain.pdf`、`signed_like.pdf`）在三個等級都會變大，原因是 pdfwrite 重寫物件結構的固定開銷（字型、資源字典）遠大於原檔內容；程式以「不變大」為原則保留原檔，行為正確。

## 加密檔：先解除限制再壓縮

`copy_locked_rc4.pdf`（3,054 B、3 頁、RC4-128、禁止複製）：

1. `unlock_pdf` → 2,564 B、3 頁、未加密、0.01 s，原檔不變。
2. 對解除限制後的檔案執行「建議」等級壓縮 → Ghostscript 產出 3,990 B，比未加密原檔（2,564 B）大，因此判定「壓縮後沒有變小，已保留原檔」，不留下壓縮輸出。
3. 流程正常，兩步驟都以 pikepdf 驗證過頁數；此類小檔壓縮沒有收益，保留已解除限制的版本即可。

## 修正的 bug

1. **`pdftool/compress.py`：壓縮永遠回報「Ghostscript 未產生輸出檔」**
   - 原因：`compress_pdf` 先算出暫存路徑 `part = dst + ".part"`，但呼叫 `build_gs_args(...)` 時傳的是 `dst`，Ghostscript 因此直接寫入最終檔名；程式卻檢查並改名 `part`，所以 `os.path.isfile(part)` 永遠為 False，成功壓縮被誤判為失敗（`ok=False`），且「壓縮後變大」的情況也不會清掉已寫出的檔案。
   - 修正：先算 `part`，改傳 `part` 給 `build_gs_args`，讓 Ghostscript 寫暫存檔，再由程式檢查大小後 `os.replace` 成 `dst`。
   - 迴歸測試：`tests/test_compress_errors.py` 新增 2 項（以假的 Popen 驗證輸出寫入 `.part` 後改名、變大時保留原檔且不留檔案），測試總數 49 → 51。

## 其他驗收

| 項目 | 結果 |
|---|---|
| 數位簽章偵測 | `plain.pdf` 為 False、`signed_like.pdf` 為 True；處理前會跳出提醒 |
| `python -m pdftool --self-check` | 通過：視窗建立並銷毀，輸出「Ghostscript 可用：True」，結束碼 0 |
| `python -m pdftool` 啟動 | 通過：視窗存活 5 秒後正常關閉，stderr 無任何輸出，未出現「找不到 Ghostscript」提示 |
| 設定載入 | `load_config` 讀到 `D:\Ghostscript\bin\gswin64c.exe`，`ghostscript_available=True`，`warnings` 為空 |
| 拖放 | 使用 tkinterdnd2（已安裝）；未進行人工拖放操作驗證 |
| 輸出檔命名 | `_compressed`／`_unlocked`，同名時加 `(1)`、`(2)`（單元測試） |

## 第三輪：等級順序重測

目的：確認「極限（`/screen`）壓縮後反而比建議（`/ebook`）大」是否只發生在雜訊圖，還是接近真實的掃描文件也會。

方法：以程式本身的 `pdftool.compress.compress_pdf` 對每個檔案跑三個等級，輸出到 `out\round3\`；有效 DPI 用 `_local/dpi.py` 的 `estimate_image_dpi`（第一頁最大圖片的像素尺寸 ÷ 繪製尺寸），排序用 `_local/rank.py`，耗時用 `_local/duration.py`。腳本為 `scripts\round3_measure.py`，原始數據在 `docs\round3-measure.json`。

測試對象：

| 代號 | 檔案 | 大小 | 頁數 | 第一頁主要圖片 | 有效 DPI |
|---|---|---:|---:|---|---:|
| image | `testdata\image_heavy.pdf` | 4,052,973 B | 1 | 900×1200 RGB、均勻隨機雜訊 | 134.6 |
| scan | `testdata\scan_like.pdf` | 2,907,463 B | 3 | 2480×3508 灰階、A4 300 DPI 掃描風格（黑字＋輕微雜點） | 300.0 |

`realdata\` 不存在（或為空），依指示跳過，未使用任何真實文件。`scan_like.pdf` 由 `testdata\make_scan_like.py` 產生。

| 檔案 | 等級 | 壓縮前 | 壓縮後 | 變化 | 耗時 | 結果 |
|---|---|---:|---:|---:|---:|---|
| image | 極限（`/screen`） | 4,052,973 B | 929,227 B | -77.1% | 0.72 s | 壓縮完成 |
| image | 建議（`/ebook`） | 4,052,973 B | 532,912 B | -86.9% | 0.52 s | 壓縮完成 |
| image | 低（`/printer`） | 4,052,973 B | 3,252,171 B | -19.8% | 0.70 s | 壓縮完成 |
| scan | 極限（`/screen`） | 2,907,463 B | 64,415 B | -97.8% | 0.79 s | 壓縮完成 |
| scan | 建議（`/ebook`） | 2,907,463 B | 179,716 B | -93.8% | 0.83 s | 壓縮完成 |
| scan | 低（`/printer`） | 2,907,463 B | 2,330,149 B | -19.9% | 0.56 s | 壓縮完成 |

等級大小順序（`rank_levels_by_size`，由小到大）：

| 檔案 | 順序 | 極限是否最小 |
|---|---|---|
| image | 建議 → 極限 → 低 | 否 |
| scan | 極限 → 建議 → 低 | 是 |

判斷與原因（僅 image 出現「極限比建議大」）：

- 兩個檔案的所有輸出都能用 pikepdf 開啟，頁數與原檔相同（image 1 頁、scan 3 頁），且都未加密。
- `scan_like.pdf`（300 DPI 掃描風格）三個等級的順序正確，極限 64,415 B 只有原檔的 2.2%，遠小於建議的 179,716 B。這才是真實掃描文件的情況：300 DPI 高於 `/screen` 的降解析度門檻（72 DPI × 1.5 = 108 DPI），也高於 `/ebook` 的門檻（150 × 1.5 = 225 DPI），所以三個等級的解析度階梯正常發揮。
- `image_heavy.pdf` 的有效 DPI 只有 134.6，剛好超過 `/screen` 門檻（108 DPI），因此極限把圖片降到 481×641（約 72 DPI），但**輸出影像被存成 FlateDecode（無損）**，929,227 B 幾乎等於原始像素量（481×641×3 ≈ 924,663 B）；建議等級沒有降到解析度（134.6 < 225），但**輸出影像存成 DCTDecode（JPEG）**，只有 532,912 B。均勻隨機雜訊在無損壓縮下幾乎無法壓縮，才會出現「解析度降低、檔案卻更大」的結果。
- 這是雜訊圖的 JPEG／無損編碼特性造成，不是參數門檻沒觸發；依規則**不修改程式**。若日後要讓極限在雜訊圖也一定最小，可考慮在 `build_gs_args` 明確指定 `-dColorImageFilter=/DCTEncode` 與 JPEG 品質，但這會改變影像編碼行為，本輪未做。

## 最後判定

`READY`
