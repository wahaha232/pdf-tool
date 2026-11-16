# PDF 工具

Windows 桌面小工具，使用 Python 3.10 以上與 tkinter 開發，介面套用 [Sun Valley](https://github.com/rdbende/Sun-Valley-ttk-theme) 主題（Windows 11 風格，有淺色和深色）。輸出一律另存新檔，不覆寫原檔。

**所有輸出都不加密**：壓縮、解除限制、修復、OCR、合併、拆分、移除／提取頁面、頁面整理產生的檔案都是未加密的 PDF，原檔的開啟密碼與權限限制（禁止複製、列印等）都會一併移除。需要保護的檔案，請在處理後自行重新加密。

## 功能

視窗分成五個分頁：批次處理、圖片、頁面工具、頁面整理、設定。

### 批次處理（可一次處理多個檔案）

- **壓縮**：呼叫 Ghostscript，提供三種等級：極限（`/screen`，最小）、建議（`/ebook`，預設）、低（`/printer`，畫質最好）。壓縮後沒有變小就保留原檔（結果列為「未變小」，不算失敗）。設有開啟密碼的檔案會先詢問密碼；壓縮後會比對頁數，頁數不符就判定失敗、不留下輸出檔。
- **解除複製限制**：用 pikepdf 移除權限密碼（owner password）的限制。設有開啟密碼的檔案會要求輸入密碼，不做任何破解。
- **修復 PDF**：先用 qpdf 重建損壞的交叉參照表；qpdf 也打不開時，改用 Ghostscript 把讀得到的內容重新輸出。
- **OCR（加上文字層）**：用 Tesseract 辨識掃描檔，把看不見的文字層疊回原頁面，外觀不變，之後就能搜尋、選取和複製文字。可選繁體中文、簡體中文、英文；預設會略過已有文字的頁面；每一頁都已有文字時不產生輸出檔。需要 tessdata 裡有 `pdf.ttf` 和至少一種上述語言，OCR 才會啟用。
- **合併**：依清單順序把多個 PDF 合併成一份，可用「▲ 上移」「▼ 下移」調整順序。有選取 2 個以上檔案時只合併選取的檔案。
- 共同功能：
  - **加入檔案**：可拖放 PDF 或資料夾；資料夾會連同子資料夾一起搜尋，並略過本程式產生的輸出檔。
  - **輸出位置**：可選「原檔旁邊」或「指定資料夾」。
  - **覆蓋原始檔案**：勾選「壓縮／解除限制後覆蓋原始檔案」，成功處理的檔案會直接取代原檔（執行前會確認，無法復原）。先寫到暫存檔、成功才取代；壓縮後沒有變小或失敗時原檔不變。
  - **處理過程**：在背景執行，有進度顯示，可以取消（包括 OCR 與修復時正在執行的 Tesseract／Ghostscript）。單一檔案出錯只會讓那個檔案失敗，其他檔案照常處理。
  - **數位簽章提醒**：壓縮、解除限制、修復、OCR、合併前，偵測到簽章（檔案含 `/ByteRange`）時會先提醒，處理後數位簽章會失效。本程式只偵測是否有簽章，不驗證簽章是否有效。
  - **密碼詢問**：視窗縮在通知區域時需要輸入開啟密碼，會先把視窗叫回來。

輸出檔名：`原檔名_compressed.pdf`、`_unlocked`、`_repaired`、`_ocr`，合併預設為 `_合併`。同名檔已存在時，會依序加上 `(1)`、`(2)`。輸出檔不能和來源檔是同一個檔案。

加入資料夾時略過的輸出檔：`_compressed`、`_unlocked`、`_repaired`、`_ocr`、`_removed`、`_extracted`、拆分的 `_p1-3`（`_p數字-數字`）、`_合併`、`_整理`，以及加上 `(1)` 的同名檔。

### 圖片（壓縮與格式轉換）

可讀取 JPG、PNG、WebP、BMP、TIFF，一次處理多張；可拖放圖片或資料夾，▲▼ 調整順序。只用 Pillow，不需要外部程式。

- **壓縮圖片**：
  - 等級：極限、建議、低。JPG 的品質分別約 60、78、90，WebP 約 55、75、88。PNG 在極限和建議等級會減成 128、256 色的調色盤（保留透明度），在低等級只做無損最佳化。
  - 輸出格式：維持原格式，或轉成 JPG、PNG、WebP。BMP、TIFF 維持原格式沒有壓縮效果，會自動改存成 JPG；有透明部分時則改存成 PNG。
  - 維持原格式而壓縮後沒有變小時，保留原檔（結果列為「未變小」）。原本就是低品質的 JPG（估計品質不高於所選等級）也直接保留，避免重複壓縮讓畫質越來越差。
  - 輸出檔名：`原檔名_compressed.jpg`（副檔名依輸出格式）。
- **轉換格式（高品質）**：
  - 可轉成 JPG（品質 92）、PNG、WebP（品質 90）、BMP、TIFF（LZW 壓縮）或 PDF。
  - 輸出檔名沿用原檔名、只換副檔名（`photo.png` → `photo.jpg`）；和原檔同名時加上 `_converted`。
  - 轉 PDF 時可勾選「全部合併成一個 PDF」，依清單順序每張圖一頁，例如把掃描的圖片做成一份文件。
- **共同規則**：
  - 盡量保留 EXIF（拍攝時間、方向等）與色彩描述檔。
  - JPG、BMP、PDF 不支援透明，透明部分會填成白色。
  - 動畫圖片（多格的 WebP 等）不支援。
  - 結果表格和批次處理一樣，可以按兩下開啟、按右鍵開啟所在資料夾。

### 頁面工具（單一檔案，依頁碼操作）

頁碼的寫法：`1-3, 5, 8-`，其中 `8-` 表示第 8 頁到最後一頁。

- **拆分 PDF**：每 N 頁存成一個檔案，或依頁碼範圍，每一段存成一個檔案（例如 `原檔名_p1-3.pdf`）。
- **移除頁面**：刪掉指定的頁面，其餘頁面另存（`_removed`）。
- **提取頁面**：只保留指定的頁面，並依輸入順序另存成一個檔案（`_extracted`）。

### 頁面整理（以縮圖編輯頁面）

- **縮圖與拖曳**：以縮圖顯示每一頁，拖曳縮圖就能調整順序。
- **選取**：Ctrl 或 Shift 可以多選，Ctrl+A 全選。
- **編輯**：向左轉、向右轉，或刪除頁面（Delete 鍵）。
- **插入其他 PDF**：會插在選取的頁面後面，也可以直接把 PDF 拖進縮圖區。
- **復原**：Ctrl+Z。
- **另存新檔**：整理完按「另存新檔」，才會產生新的 PDF（預設檔名 `_整理`）。存檔在背景進行，期間暫停編輯。
- **尚未儲存的判斷**：和開啟或最後一次存檔時的頁面相比；復原回原狀就不算尚未儲存。
- 縮圖畫完就會關閉檔案，不會鎖住 PDF；畫不出來的縮圖會顯示「無法顯示」，不會一直重試。

### 設定

- **外觀**：跟隨 Windows、淺色、深色，切換後立即生效，標題列也會跟著變色。
- **縮到通知區域（右下角圖示區）**：
  - 「按最小化時縮到通知區域」：預設開啟。
  - 「按 ✕ 時縮到通知區域，不結束程式」：預設關閉。開啟後，要結束程式請在圖示上按右鍵 →「結束」。
  - 按一下通知區域的圖示就會重新開啟視窗。
  - 第一次縮到通知區域時會跳出提示；視窗藏著時處理完成也會跳出通知，這項可以關閉。
- **外部程式**：顯示 Ghostscript 和 Tesseract 的版本、位置，以及可用的 OCR 語言。

偏好設定的存放位置：

- **exe 版**：存在 `PDFTool.exe` 旁邊的 `settings.json`，整個資料夾複製到別台電腦或 USB 時偏好會一起帶走。資料夾不能寫入（例如放在 `Program Files`）時，改存 `%APPDATA%\PDFTool\settings.json`。
- **原始碼版**：存在 `%APPDATA%\PDFTool\settings.json`。
- 從 1.2.0 以前的版本更新時，exe 旁邊還沒有 `settings.json` 會先沿用 `%APPDATA%` 的舊設定，下次修改設定就會存到 exe 旁邊。
- 重新打包會清空 `dist\PDFTool`，偏好設定會回到預設值（或沿用 `%APPDATA%` 的舊設定）。

結束程式時，如果還有檔案在處理，或「頁面整理」的結果還沒儲存，會先詢問。

高解析度螢幕（125%、150% 縮放）下文字清楚不模糊，視窗大小會自動配合螢幕。

## 外部程式：Ghostscript 與 Tesseract

壓縮與「修復時的進階重建」需要 Ghostscript；OCR 需要 Tesseract 和語言檔。程式啟動時會自動尋找這些程式，找不到時只會停用對應的功能，其他功能照常使用。

**Ghostscript** 依序檢查下列位置：

1. 程式內建的 `ghostscript\bin`。
2. PATH 環境變數。
3. Windows 登錄檔，有多個版本時用最新版。
4. `C:\Program Files\gs\gs<版本>\bin`。
5. `D:\Ghostscript\bin`、`C:\Ghostscript\bin`。

**Tesseract** 依序檢查下列位置：

1. 程式內建的 `tesseract\`。
2. PATH 環境變數。
3. Windows 登錄檔。
4. `C:\Program Files\Tesseract-OCR`。

**語言檔**依序檢查下列位置：

1. 程式內建的 `tesseract\tessdata`。
2. 專案的 `tessdata\`（開發用，不納入版控）。
3. Tesseract 安裝目錄的 `tessdata`。

需要的語言檔：

| 檔案 | 來源 | 說明 |
|---|---|---|
| `chi_tra.traineddata`、`chi_sim.traineddata`、`eng.traineddata` | [tessdata_best](https://github.com/tesseract-ocr/tessdata_best) | 繁中、簡中、英文 |
| `chi_tra_vert.traineddata`、`chi_sim_vert.traineddata` | [tessdata_fast](https://github.com/tesseract-ocr/tessdata_fast) | 中文直書模型，中文語言檔會自動載入，缺少就不能用 |
| `pdf.ttf` | Tesseract 安裝目錄的 `tessdata` | 產生文字層時需要 |

## 設定檔（選用）

一般不需要設定檔。要自訂時，把 `config.example.json` 複製成 `config.json`，放在程式旁邊：原始碼版放在專案根目錄，exe 版放在 `PDFTool.exe` 旁邊。

```json
{
  "ghostscript_path": "",
  "tesseract_path": "",
  "default_level": "recommended",
  "timeout_seconds": 300
}
```

- `ghostscript_path`、`tesseract_path`：留空就自動尋找。
- `default_level`：預設壓縮等級，可以填 `extreme`、`recommended`、`low`。
- `timeout_seconds`：單一檔案的壓縮或修復逾時秒數。

`config.json` 不納入版控，每台電腦可以各自設定。

## 使用

### 方式一：exe 版（不需要 Python）

雙擊 `dist\PDFTool\PDFTool.exe`。整個 `PDFTool` 資料夾要一起保留或複製，`_internal` 子資料夾不能刪。

exe 版是免安裝的攜帶版：用 `--bundle-gs --bundle-ocr` 打包時，Ghostscript、Tesseract、語言檔和 VC 執行階段都在資料夾裡，`config.json` 和偏好設定也存在資料夾內，整個資料夾複製到 USB 或別台電腦就能直接執行，不寫登錄檔。

### 方式二：從原始碼執行

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pdftool
```

## 測試

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt   # 含產生測試資料用的 ReportLab
.\.venv\Scripts\python.exe testdata\make_testdata.py
.\.venv\Scripts\python.exe -m unittest discover -s tests
```

`requirements.txt` 只有執行程式需要的套件；`requirements-dev.txt` 會先載入它，再加上打包（PyInstaller、pefile）、檢查（pyflakes）與產生測試資料（ReportLab）用的套件。介面相關的測試不會顯示視窗。

測試資料都是程式產生的，不含任何真實文件。OCR 的實測需要 Tesseract、語言檔，以及 Windows 內建的微軟正黑體；缺少時會自動略過。

## 打包成 exe

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe scripts\build_exe.py                            # 不含外部程式，約 55 MB
.\.venv\Scripts\python.exe scripts\build_exe.py --bundle-gs --bundle-ocr   # 含 Ghostscript 與 OCR，約 141 MB
.\.venv\Scripts\python.exe scripts\build_exe.py --bundle-gs --bundle-ocr --zip   # 另外產生 zip，約 83 MB
```

- **輸出位置**：`dist\PDFTool\`。
- **自動驗證**：打包完會用 `--self-check` 檢查以下項目，任一項失敗就會報錯：
  - exe 能不能啟動
  - pikepdf 與加密支援、pdfium 縮圖、縮圖顯示（PIL.ImageTk）、拖放功能是否都有包進去
  - 有內建 Ghostscript 或 OCR 時，exe 是否使用內建的那一份，並實際壓縮一次、辨識一次
  - 報告裡的 `ok` 反映上述所有項目的實際結果，任一項失敗 exe 會回傳結束碼 1
- **版本資訊**：exe 的「內容 → 詳細資料」會顯示版本，取自 `pdftool/__init__.py` 的 `__version__`。
- **排除用不到的模組**：PIL 的 AVIF 圖片支援、lxml、SSL 都不會打包進去，約省 15 MB。（因為沒有 lxml，程式存檔時都要帶 `fix_metadata_version=False`，否則含 XMP 的 PDF 會存檔失敗。）
- **`--bundle-gs`**：複製本機的 `gswin64c.exe`、`gsdll64.dll` 與授權說明，約 25 MB。
- **`--bundle-ocr`**：複製本機的 `tesseract.exe`，以及它實際需要的 DLL（用 pefile 分析），再加上語言檔與授權說明，約 65 MB，其中語言檔佔 44 MB。
  - **去除除錯資訊**：複製完會用 GNU `strip --strip-debug` 去除除錯資訊。`libtesseract-5.dll` 會從 97 MB 變成 4 MB，程式碼不變，辨識結果也相同。
  - **`strip` 的來源**：會從環境變數 `STRIP`、PATH，或 winget 安裝的 WinLibs 尋找。找不到時會略過這一步並提示，資料夾會多約 90 MB；個別檔案處理失敗時也只提示並保留原檔，不會中斷打包。
  - 授權說明檔（`GHOSTSCRIPT-NOTICE.txt`、`TESSERACT-NOTICE.txt`）不會寫入建置電腦的本機路徑。
- **刪除用不到的資料**：打包後會刪掉 tkinterdnd2 附的其他平台版本（只留 `win-x64`），以及 Tcl `clock` 指令的時區與語系資料，約省 3.4 MB。
- **`--zip`**：自我檢查通過後，另外產生 `dist\PDFTool-<版本>-win64.zip`，解壓後是一個 `PDFTool` 資料夾，方便傳到別台電腦。資料夾根目錄的 `settings.json`、`config.json`（在 dist 裡執行過 exe 產生的個人設定）不會放進去。
- **`--shortcut`**：在桌面建立捷徑。
- **`--skip-build`**：只做驗證，不重新打包。

## 更新紀錄

### 1.3.0

- 新增「壓縮／解除限制後覆蓋原始檔案」選項：成功處理的檔案直接取代原檔（先寫暫存檔、成功才取代；原檔被開啟中等取代失敗時原檔不變、不留暫存檔）。執行前會確認。
- 清除實驗用的對照報告（docs）與量測腳本。

### 1.2.2

- 修正 exe 版「解除複製限制」遇到含 XMP 中繼資料的 PDF 時失敗（`PdfError: While trying to update XMP metadata`）。原因是打包時排除了 lxml，而 pikepdf 存檔時預設會用 lxml 更新 XMP 裡的 PDF 版本；現在所有存檔都不再更新 XMP（XMP 原樣保留），合併、拆分、移除／提取頁面、頁面整理、修復、OCR 也一併修正。

### 1.2.1

- 攜帶版：exe 版的偏好設定改存在 `PDFTool.exe` 旁邊，整個資料夾帶著走；資料夾不能寫入時才存 `%APPDATA%`，並會沿用舊版存在 `%APPDATA%` 的設定。
- 打包後的自我檢查新增偏好設定位置檢查（settings_portable）。

### 1.2.0

- 新增「圖片」分頁：圖片壓縮（三個等級，可同時轉成 JPG／PNG／WebP）與格式轉換（JPG、PNG、WebP、BMP、TIFF、PDF，可把多張圖片合併成一個 PDF）。
- 處理結果表格改為共用元件，批次處理與圖片分頁都可以按兩下開啟、按右鍵開啟所在資料夾。
- 打包後的自我檢查新增圖片編碼器檢查（image_ok）。

### 1.1.2

- 空檔案或不是 PDF 的檔案，壓縮和修復都會直接顯示「不是有效的 PDF」；Ghostscript 只輸出空白頁時判定為失敗，不再回報修復成功。
- 處理結果表格：按兩下開啟輸出檔；按右鍵可以開啟檔案、開啟所在資料夾或複製路徑（沒有輸出檔的列改為開啟來源檔）。
- 頁面整理：狀態列顯示縮圖進度；開新檔時釋放舊檔的縮圖、略過舊檔還沒畫完的縮圖。
- 等待輸入開啟密碼時不再 300 秒後自動放棄；按「取消」或結束程式時立刻停止等待。

### 1.1.1

- 有開啟密碼的 PDF 壓縮前會先詢問密碼，壓縮後比對頁數；不再輸出空白頁卻回報完成。
- 輸出路徑含 `%` 時也能正確輸出；所有功能都拒絕把結果存回來源檔，失敗時不會刪掉來源檔。
- 批次處理中單一檔案出錯不會中斷其他檔案；合併、頁面工具、頁面整理存檔改在背景執行，視窗不再卡住。
- OCR 與修復可以立即取消；頁面整理的縮圖不再鎖住 PDF。
- 「未變小」「每一頁都已有文字」另外計數，不算失敗。

## 授權說明

以下說明不構成法律建議，對外散布前請自行確認。

- **Ghostscript**：AGPL 授權。本程式以獨立程式的方式呼叫它。自己使用沒有問題；把內建 Ghostscript 的版本提供給他人時，須遵守 AGPL，例如提供原始碼的取得方式。
- **Tesseract** 與語言檔：Apache License 2.0。它的相依函式庫（Leptonica、libpng、libjpeg、libtiff 等）各有其開放原始碼授權。
- **pikepdf**：MPL-2.0。
- **pypdfium2**：Apache-2.0／BSD-3-Clause（內含 PDFium）。
- **tkinterdnd2**：MIT。
- **sv-ttk**（Sun Valley 主題）：MIT。
- **pystray**（通知區域圖示）：LGPL-3.0。本程式以一般 Python 套件的方式匯入使用，沒有修改它的原始碼。
- **darkdetect**（偵測 Windows 淺色／深色模式）：BSD-3-Clause。
- **ReportLab**：BSD，只有產生測試資料時使用。
- 程式圖示由 `scripts/make_icon.py` 產生。
