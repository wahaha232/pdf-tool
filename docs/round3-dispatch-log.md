# 第三輪：L1～L5 地端分派紀錄

- 實驗開始（本機時間）：2026-10-28 14:06:03
- 地端呼叫區間：2026-10-28 14:23:05 ～ 14:26:21
- 統計時間：2026-10-28 14:33:17
- 分類定義：「程式」＝地端產出與規格不符；「測試」＝測試碼本身有誤；「規格」＝規格矛盾或不可實作。

| 函式 | 呼叫次數 | 每次的結果（PASS／TEST_FAILED／其他） | 失敗原因分類 | 第一次就 PASS？ | 地端來源檔 | 備註 |
|---|---:|---|---|---|---|---|
| L1 `estimate_image_dpi` | 3 | TEST_FAILED、TEST_FAILED、TEST_FAILED | 程式 ×3（`isinstance(x, (int, float))` 未排除 `bool`，只檢查了 `width_px` 的型別） | 否 | `tmp/projects/PDF_TOOL_cloud-904ffc2e/20261028062305-estimate_image_dpi/dpi.py` | 3 次都失敗，改由雲端撰寫並標記 `[雲端]` |
| L2 `rank_levels_by_size` | 3 | TEST_FAILED、TEST_FAILED、TEST_FAILED | 程式 ×3（同大小／同為 `None` 時沒有套用 `screen`→`ebook`→`printer` 的固定順序，直接照字母排） | 否 | `tmp/projects/PDF_TOOL_cloud-904ffc2e/20261028062440-rank_levels_by_size/rank.py` | 3 次都失敗，改由雲端撰寫並標記 `[雲端]` |
| L3 `parse_gs_version` | 1 | PASS | — | 是 | `tmp/projects/PDF_TOOL_cloud-904ffc2e/20261028062521-parse_gs_version/gsver.py` | 地端程式碼原樣保留（13 行） |
| L4 `sanitize_output_name` | 1 | PASS | — | 是 | `tmp/projects/PDF_TOOL_cloud-904ffc2e/20261028062538-sanitize_output_name/fname.py` | 地端程式碼原樣保留（12 行） |
| L5 `format_duration` | 3 | TEST_FAILED、TEST_FAILED、TEST_FAILED | 程式 ×3（小於 60 秒的分支沒有去掉小數尾端的 0，`5.0` 輸出 `"5.0 s"`） | 否 | `tmp/projects/PDF_TOOL_cloud-904ffc2e/20261028062553-format_duration/duration.py` | 3 次都失敗，改由雲端撰寫並標記 `[雲端]` |

## 合計

| 指標 | 數值 |
|---|---:|
| 地端呼叫次數 | 11（L1 3、L2 3、L3 1、L4 1、L5 3） |
| 第一次就 PASS | 2／5（L3、L4） |
| 最後 PASS | 5／5（L1、L2、L5 由雲端接手） |
| 失敗呼叫次數 | 9（全部為程式錯誤，0 次測試錯誤、0 次規格問題） |
| 地端保留行數 | 25（L3 13＋L4 12，雲端修改 0 行） |
| 地端產生 token（區間內 11 次合計） | 6,647 |
| 地端累計耗時（區間內 11 次合計） | 116.8 秒 |
| entry.jsonl 區間紀錄數 | 11，與本表 11 次呼叫一致 |
