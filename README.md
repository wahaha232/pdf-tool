# PDF 工具：壓縮與解除複製限制

Windows 桌面小工具，使用 Python 3.10 與 tkinter 開發。

## 功能

- **PDF 壓縮**：呼叫 Ghostscript（`gswin64c.exe`），提供三種等級：
  - 極限（`/screen`）：檔案最小、畫質最低
  - 建議（`/ebook`，預設）
  - 低（`/printer`）：畫質較好、檔案較大
- **解除禁止複製**：使用 pikepdf 移除擁有者密碼（owner password）的權限限制，另存為未加密檔案。若檔案設有開啟密碼（user password），程式會要求輸入，不進行任何破解。
- 支援多檔批次、拖放（`tkinterdnd2`）、背景執行、進度顯示與取消。
- 顯示每個檔案處理前後的大小與百分比；壓縮後若未變小，保留原檔。
- 含 `/ByteRange` 的檔案會先提醒：處理後數位簽章將失效。
- 輸出檔一律另存，不覆寫原檔：
  - `原檔名_compressed.pdf`
  - `原檔名_unlocked.pdf`
  - 同名檔存在時依序加上 `(1)`、`(2)`。

## 安裝

1. 安裝 Python 3.10（或更新版本）與 Ghostscript。
   - Ghostscript 需自行安裝，本程式不會自動下載或安裝。
   - 官方網站：https://ghostscript.com/releases/gsdnld.html
2. 建立虛擬環境並安裝套件：

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

3. 編輯 `config.json`，把 `ghostscript_path` 指向實際的 `gswin64c.exe`：

   ```json
   {
     "ghostscript_path": "C:\\Program Files\\gs\\gs10.04.0\\bin\\gswin64c.exe",
     "default_level": "ebook",
     "timeout_seconds": 300
   }
   ```

   找不到 Ghostscript 時，程式仍可啟動，但壓縮功能會停用並顯示提示；解除限制功能不受影響。

## 使用

```powershell
.\.venv\Scripts\python.exe -m pdftool
```

- 以「選擇檔案」加入 PDF，或直接將檔案拖放到清單。
- 選擇壓縮等級後按「壓縮所選檔案」；或按「解除複製限制」。
- 未選取任何項目時，會處理清單中的全部檔案。
- 處理中可按「取消」，已完成的檔案會保留結果。

## 測試

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
```

測試資料由 `testdata\make_testdata.py` 產生，不含任何真實文件：

```powershell
.\.venv\Scripts\python.exe testdata\make_testdata.py
```

## 授權說明

- **Ghostscript** 採用 AGPL 授權。本程式僅以外部執行檔方式呼叫，不隨程式散布；若自行散布 Ghostscript，須遵守其 AGPL 條款。
- **pikepdf** 採用 MPL-2.0 授權。
- **tkinterdnd2** 採用 MIT 授權；**ReportLab**（僅測試資料產生使用）採用 BSD 授權。
