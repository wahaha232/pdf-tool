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

## Ghostscript

壓縮功能需要 Ghostscript，請自行安裝，本程式不會自動下載或安裝。官方網站：https://ghostscript.com/releases/gsdnld.html

程式啟動時會**自動尋找** Ghostscript，依序檢查以下位置，找到就停：

1. 程式內建：程式資料夾底下的 `ghostscript\bin`（打包時加上 `--bundle-gs` 才會有）。
2. PATH 環境變數裡的 `gswin64c.exe` 或 `gswin32c.exe`。
3. Windows 登錄檔中的 Ghostscript 安裝紀錄（`GPL Ghostscript`），有多個版本時用最新版。
4. `C:\Program Files\gs\gs<版本>\bin`，有多個版本時用最新版。
5. `D:\Ghostscript\bin`、`C:\Ghostscript\bin`。

找不到時，程式仍可啟動，但壓縮功能會停用並顯示提示；解除限制功能不受影響。

## 設定檔（選用）

一般不需要設定檔。要自訂時，把 `config.example.json` 複製成 `config.json`，放在程式旁邊：原始碼版放在專案根目錄，exe 版放在 `PDFTool.exe` 旁邊。

```json
{
  "ghostscript_path": "",
  "default_level": "recommended",
  "timeout_seconds": 300
}
```

- `ghostscript_path`：留空就自動尋找。填了但路徑不存在時，會改用自動尋找的結果，並在狀態列提示。
- `default_level`：預設壓縮等級，可以填 `extreme`、`recommended`、`low`，也接受 `screen`、`ebook`、`printer`。
- `timeout_seconds`：單一檔案的壓縮逾時秒數。

`config.json` 不納入版控，每台電腦可以各自設定。

## 使用

### 方式一：exe 版（不需要 Python）

雙擊 `dist\PDFTool\PDFTool.exe`。整個 `PDFTool` 資料夾要一起保留或複製，`_internal` 子資料夾不能刪。

### 方式二：從原始碼執行

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pdftool
```

### 操作

- 加入檔案：按「選擇檔案」或「加入資料夾」，也可以把 PDF 或資料夾直接拖放到清單。資料夾會連同子資料夾一起搜尋，並略過本程式產生的 `_compressed`、`_unlocked` 檔。
- 輸出位置：預設放在原檔旁邊；選「指定資料夾」後，所有輸出檔都放到同一個資料夾，同名檔會自動加上 `(1)`、`(2)`。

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

## 打包成 exe

```powershell
.\.venv\Scripts\python.exe -m pip install pyinstaller
.\.venv\Scripts\python.exe scripts\build_exe.py
```

- **輸出位置**：`dist\PDFTool\`，資料夾約 60 MB。
- **自動驗證**：打包完會用 `--self-check` 檢查 exe 能不能啟動，以及 pikepdf、加密支援、拖放功能是否都有包進去，任一項失敗就會報錯。
- **桌面捷徑**：加上 `--shortcut` 會在桌面建立捷徑；加上 `--skip-build` 則只做驗證、不重新打包。
- **預設不包含 Ghostscript**：程式會在執行時自動尋找本機安裝的 Ghostscript。
- **內建 Ghostscript**：加上 `--bundle-gs`，會把本機安裝的 `gswin64c.exe` 和 `gsdll64.dll` 複製到 `dist\PDFTool\ghostscript\bin`，並附上授權說明，資料夾大約增加 40～60 MB。複製到沒有安裝 Ghostscript 的電腦也能壓縮。也可以用 `--bundle-gs <gswin64c.exe 或其資料夾>` 指定來源。
  - Ghostscript 採用 AGPL 授權。自己使用沒有問題；把含 Ghostscript 的版本提供給他人時，須遵守 AGPL，例如提供原始碼的取得方式。

## 授權說明

- **Ghostscript** 採用 AGPL 授權。本程式僅以外部執行檔方式呼叫，不隨程式散布；若自行散布 Ghostscript，須遵守其 AGPL 條款。
- **pikepdf** 採用 MPL-2.0 授權。
- **tkinterdnd2** 採用 MIT 授權；**ReportLab**（僅測試資料產生使用）採用 BSD 授權。
