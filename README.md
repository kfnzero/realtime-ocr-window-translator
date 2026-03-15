# Realtime OCR Window Translator

Windows 桌面即時螢幕翻譯工具。選擇目標視窗，按下快捷鍵即可擷取畫面、辨識日文文字位置、翻譯為繁體中文，並以透明覆蓋層顯示在對應位置上。

## 功能

- **視窗擷取** — 自動追蹤前景視窗或手動指定目標視窗
- **智慧裁切** — Claude 自動分析截圖，排除瀏覽器書籤列、網址列等 UI
- **文字偵測** — CRAFT 模型精確偵測文字區域 bounding box
- **日文 OCR** — MangaOCR 專為日文漫畫/遊戲文字優化的辨識模型
- **AI 翻譯** — 透過 Claude Agent SDK 使用 Claude Max 訂閱進行翻譯
- **透明覆蓋層** — 翻譯結果直接顯示在原文位置，支援點擊穿透
- **垂直/水平文字** — 可切換文字排列方向
- **自訂快捷鍵** — UI 上錄製設定快捷鍵
- **翻譯中動畫** — 右下角旋轉動畫提示處理進度

## 技術棧

| 元件 | 技術 |
|------|------|
| UI / Overlay | PyQt6（透明點擊穿透覆蓋層） |
| 文字偵測 | [CRAFT Text Detector](https://github.com/fcakyon/craft-text-detector) |
| 日文 OCR | [MangaOCR](https://github.com/kha-white/manga-ocr) |
| 翻譯 | [Claude Agent SDK](https://pypi.org/project/claude-agent-sdk/)（Claude Max 訂閱認證） |
| 截圖 | mss + pywin32 |
| 快捷鍵 | keyboard |

## 參考專案

- [hgmzhn/manga-translator-ui](https://github.com/hgmzhn/manga-translator-ui) — 漫畫翻譯 UI，參考其 CRAFT + MangaOCR 的文字偵測與辨識架構
- [kfnzero/LMStudioByClaudeSdk](https://github.com/kfnzero/LMStudioByClaudeSdk) — Claude Agent SDK 使用範例，參考本地 Claude Code 認證方式

## 前置條件

- Windows 10/11
- Python 3.10+
- NVIDIA GPU（CUDA 支援，用於 CRAFT 和 MangaOCR 加速）
- [Claude Code](https://docs.anthropic.com/en/docs/claude-code) 已安裝並完成 Max 訂閱登入

## 安裝

```bash
# 1. Clone 專案
git clone https://github.com/kfnzero/realtime-ocr-window-translator.git
cd realtime-ocr-window-translator

# 2. 建立虛擬環境
python -m venv venv

# 3. 啟動虛擬環境
venv\Scripts\activate

# 4. 安裝依賴
pip install -r requirements.txt

# 5. 安裝 PyTorch CUDA 版本（依照你的 CUDA 版本調整）
# CUDA 12.8:
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128
# CUDA 12.4:
# pip install torch torchvision --index-url https://download.pytorch.org/whl/cu124
```

> 首次執行時會自動下載 CRAFT (~83MB) 和 MangaOCR (~444MB) 模型。

## 執行

雙擊 `run.bat` 或手動執行：

```bash
venv\Scripts\activate
python main.py
```

## 使用方式

1. 啟動程式
2. 選擇模式：
   - **自動追蹤前景視窗**（預設）— 按快捷鍵時自動擷取當前 focus 的視窗
   - **手動指定** — 取消勾選後從下拉選單選擇目標視窗
3. 選擇文字方向：垂直（日文漫畫預設）或水平
4. 切換到目標視窗，按下快捷鍵開始翻譯
5. 等待右下角動畫完成，翻譯結果會以覆蓋層顯示在原文位置

## 快捷鍵

| 功能 | 預設快捷鍵 | 說明 |
|------|-----------|------|
| 擷取翻譯 | `Ctrl+Alt+F8` | 截圖 → OCR → 翻譯 → 顯示覆蓋層 |
| 顯示/隱藏 | `Ctrl+Alt+F9` | Toggle 覆蓋層可見性 |

快捷鍵可在 UI 上點「設定」按鈕自訂。

## 檔案結構

```
├── main.py           # 入口點、主視窗 UI、工作流程
├── capture.py        # 視窗列舉、截圖、客戶區域擷取
├── ocr_engine.py     # CRAFT 文字偵測 + MangaOCR 日文辨識
├── translator.py     # Claude Agent SDK 翻譯 + 智慧裁切
├── overlay.py        # 透明點擊穿透覆蓋層
├── spinner.py        # 右下角翻譯中載入動畫
├── config.py         # 設定管理
├── run.bat           # 啟動腳本
├── requirements.txt  # 依賴清單
└── ocr_debug/        # Debug 輸出（截圖、OCR 結果、log）
```

## Debug

所有 debug 資料存放在 `ocr_debug/` 目錄：

- `YYYYMMDD_HHMMSS_capture.png` — 原始截圖
- `YYYYMMDD_HHMMSS_cropped.png` — 智慧裁切後的圖片
- `YYYYMMDD_HHMMSS_ocr.png` — OCR 偵測結果（紅框標示文字區域）
- `translator.log` — 執行日誌

## 處理流程

```
按下快捷鍵
  → 擷取目標視窗客戶區域截圖
  → [智慧裁切] Claude 分析截圖，裁切掉瀏覽器 UI
  → CRAFT 偵測文字區域 (bounding box)
  → MangaOCR 逐區辨識日文
  → Claude Agent SDK 批次翻譯為繁體中文
  → 透明覆蓋層顯示翻譯結果於原文位置
```
