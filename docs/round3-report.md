# PDF 工具第三輪報告（獨立 repo、等級重測、地端負擔能力）

- 執行時間：2026-10-28 14:06:03 起（本機時間），地端呼叫 14:23:05～14:26:21
- 專案：`D:\VS CODE\PROJECT\PDF TOOL_cloud`

## 1. Repo 建立結果

| 項目 | 結果 |
|---|---|
| GitHub repo | `https://github.com/wahaha232/pdf-tool`（私有，使用者於網頁建立空的 repo） |
| 第一個 commit | `bb223df PDF 工具 READY 版（第二輪實機驗收）`，28 個檔案 |
| 推送 | `main` 已推上 `origin`，後續本輪修改以 `第三輪：地端 L1～L5、等級順序重測` 提交 |
| 上層 repo | `PDF TOOL_cloud/` 已加入 `D:\VS CODE\PROJECT\.git\info\exclude`；未修改上層 `.gitignore`，未在上層 commit |
| 版控範圍 | `.venv/`、`__pycache__/`、`*.pyc`、`*.part`、`realdata/`、`out/`、`*.log`、`testdata/*.pdf`、`testdata/*.png` 皆排除；`testdata/make_testdata.py`、`testdata/make_scan_like.py` 有納入。`scan_like.pdf`（2.9 MB）與 `image_heavy.pdf`（4.1 MB）超過 1 MB，未納入版控 |

## 2. 地端負擔能力

| 指標 | 數值 |
|---|---:|
| 呼叫次數 | 11（L1 3、L2 3、L3 1、L4 1、L5 3） |
| 第一次就 PASS | 2／5（L3、L4）＝40% |
| 最後 PASS | 5／5 |
| 失敗原因分類 | 程式 9、測試 0、規格 0（3 個函式各失敗 3 次） |
| 地端保留行數 | 25（L3 13 行、L4 12 行；雲端修改 0 行） |
| 地端產生 token | 6,647 |
| 地端累計耗時 | 116.8 秒 |
| entry.jsonl 紀錄 | 11 筆，與呼叫次數一致（其中 4 筆 JSON 因模型輸出含未轉義字元而無法用 `ConvertFrom-Json` 解析，改用時間戳與行數計數） |

與第一輪比較：

| 指標 | 第一輪 | 第三輪 |
|---|---|---|
| 第一次就 PASS | 2／5 | 2／5 |
| 失敗呼叫 | 5（程式 4、測試 1） | 9（程式 9、測試 0、規格 0） |
| 最後 PASS | 5／5 | 5／5 |

失敗的 3 個函式都是同一類型：規格的主要算式與範例都實作正確，但**參數驗證或排序／格式的細節**沒做完整：

- L1：`bool` 是 `int` 的子類，地端只對第一個參數做型別檢查，沒有排除 `bool`；規格給的 bool 範例只有 `(True, 10, 72, 72)`，地端就只守住那一格。
- L2：主排序正確，但同大小／同為 `None` 時的固定順序被忽略，直接用字母序。
- L5：數值換算正確，但「去掉多餘的 0」在小於 60 秒的分支沒有實作（`5.0` → `"5.0 s"`）。

地端 3 次都用相同的 prompt 重試，`completion_tokens` 完全相同（183／224／190），代表失敗是穩定且可重現的，不是隨機波動。

## 3. 雲端用量

| 項目 | 數值 |
|---|---|
| `dev_usage_stats.py --project $t` 追蹤到的工作階段 | 0 |
| 雲端 cost（Kilo 回報） | 無法取得（工具回報 0 個工作階段、0 費用，不能視為實際花費） |
| 雲端 token（input／cache_read／output） | 無法取得（同上） |
| 地端請求次數 | 11 |
| 地端 token | 6,647 |

`dev_usage_stats.py` 對本專案回報「工作階段數 0、`local_ai_task` 呼叫 0／0、費用 0」，與實際的 11 次呼叫不符，因此本輪的雲端 cost／token 沒有可信數字，不列估算值。地端側的 11 次請求與 token 數取自 `tmp\phase3h\logs\entry.jsonl` 與每次呼叫的回傳值。

## 4. 等級順序重測

| 檔案 | 有效 DPI | 極限 | 建議 | 低 | 大小順序 | 極限是否最小 |
|---|---:|---:|---:|---:|---|---|
| `image_heavy.pdf`（雜訊圖） | 134.6 | 929,227 B | 532,912 B | 3,252,171 B | 建議 → 極限 → 低 | 否 |
| `scan_like.pdf`（3 頁 A4、300 DPI 掃描風格） | 300.0 | 64,415 B | 179,716 B | 2,330,149 B | 極限 → 建議 → 低 | 是 |
| `realdata\` | — | — | — | — | — | 資料夾不存在，跳過 |

結論：

- 只有 `image_heavy.pdf` 出現「極限比建議大」。原因是編碼而不是門檻：極限把圖片降到 481×641（約 72 DPI，門檻確實觸發），但輸出影像用 **FlateDecode（無損）**，929,227 B 幾乎等於原始像素量；建議等級不降解析度（134.6 < 225）卻用 **DCTDecode（JPEG）**，只有 532,912 B。均勻隨機雜訊在無損壓縮下無法縮小，才會出現降了 DPI 反而更大。
- `scan_like.pdf`（接近真實的掃描文件）三個等級排序完全正確，極限只剩原檔的 2.2%，代表實際文件上「極限一定最小」成立。
- 依規則**本輪沒有修改 `build_gs_args` 或任何程式碼**；只在 `docs/test-results.md` 新增「第三輪：等級順序重測」章節與量測腳本 `scripts/round3_measure.py`。

## 5. 依證據判斷：把邊界值寫成範例有幫助嗎？

有幫助，但不夠：

- L3、L4 這類「輸入→輸出」明確、範例涵蓋所有分支的函式，地端第一次就 PASS（2/5），與第一輪相同，沒有退步。
- L1、L2、L5 的失敗都落在**範例沒有直接列出的組合**：L1 的 bool 範例只寫了 `width_px`，地端就只檢查 `width_px`；L2 的「同為 None」只出現在混合範例中，地端只顧到「有值」的排序；L5 的 `5.0 → "5 s"` 有列在範例裡，地端仍輸出 `"5.0 s"`。
- 因此「每個參數都要驗證」與「格式細節」這兩類，靠範例仍會漏；需要把規則寫成可逐項檢查的清單（例如「對 width_px、height_px、width_pt、height_pt 四個參數都要做 bool 檢查」）。第一輪失敗以程式錯誤為主（4/5），本輪 9 次失敗全部是程式錯誤，與第一輪一致：地端能掌握主邏輯，但邊界條件與格式細節仍不穩定。

## 6. 整合內容（雲端）

- L3：`pdftool/ui.py` 啟動時執行 `gs -version`，以 L3 解析後在狀態列顯示 `Ghostscript 10.08.0（路徑）`。
- L4：`pdftool/paths.py` 產生輸出檔名時套用 `sanitize_output_name`。
- L5：`pdftool/batch.py` 量測每筆處理時間，`pdftool/ui.py` 結果表新增「耗時」欄。
- L1／L2：用於 `scripts/round3_measure.py` 的 DPI 分析與等級排序。
- L1～L5 單元測試：`tests/test_local_dpi.py`、`test_local_rank.py`、`test_local_gsver.py`、`test_local_fname.py`、`test_local_duration.py`（全部標記 `[雲端]`）。
- 整合後測試：`python -m unittest discover -s tests` → `Ran 71 tests … OK`（原 51 項＋新增 20 項）。

## 7. 程式碼來源統計

見 `round3-attribution.md`：地端保留 25 行（L3 13、L4 12）、雲端修改 0 行、地端未驗證 0 行；L1／L2／L5 為 0 行（雲端接手）。既有未標註的程式碼（1,393 行）是本輪之前就存在的部分。
