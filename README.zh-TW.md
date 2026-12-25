<h1 align="center"><img src="docs/assets/brand-lockup.svg" alt="AI Novel Studio Workflow Core" width="620"></h1>

<p align="center"><strong>將小說變成可檢視、可接續製作的影音故事。</strong><br>TXT → Story Bible → 分鏡 → 圖像 / 影片 → 配音 → 剪輯</p>

<p align="center"><a href="README.md">简体中文</a> · <a href="README.en.md">English</a> · <a href="README.ja.md">日本語</a> · <a href="README.zh-TW.md">繁體中文</a></p>

<p align="center"><a href="https://github.com/TuqicZ/AI_Novel_Studio_Workflow_Core/stargazers"><img src="https://img.shields.io/github/stars/TuqicZ/AI_Novel_Studio_Workflow_Core?style=social" alt="GitHub stars"></a> <a href="https://github.com/TuqicZ/AI_Novel_Studio_Workflow_Core/actions/workflows/offline-tests.yml"><img src="https://github.com/TuqicZ/AI_Novel_Studio_Workflow_Core/actions/workflows/offline-tests.yml/badge.svg?branch=main" alt="Offline regression tests"></a></p>

<p align="center"><a href="#快速開始">快速開始</a> · <a href="#演示素材">演示素材</a> · <a href="使用手册.md">安裝手冊</a> · <a href="tests/README.md">測試指南</a> · <a href="CONTRIBUTING.md">參與貢獻</a></p>

一套在本機協調執行的工作流程，將 TXT 小說整理為章節資料、Story Bible、分集劇本與分鏡，並在具備必要媒體工具時產生配音 MP4。文字建檔不需要 GPU；現有媒體設定主要面向 Windows 與 AMD/ROCm，實際相容性取決於顯示卡、驅動程式及推論環境。

![小說建檔、導演分鏡與媒體製作流程](docs/assets/workflow.svg)

## 演示素材

以下預留文生圖、圖生影片、配音/剪輯，以及端到端流程影片的位置。**目前沒有放入模擬成果**；等目標環境實際執行並錄製後，再替換這些空位。

![真實圖片、影片、配音及完整流程示範預留位置](docs/assets/demo-slots.svg)

發布示範時建議附上提示詞、模型/提供者、解析度、GPU 與耗時。若素材包含小說摘錄或線上 TTS，請先確認作品權利與服務資料傳輸範圍。

> **在本機協調執行不等於全流程離線。** MiniMax 與 edge-tts 都需要網路連線，模型首次下載也需要網路。離線文字建檔前，請在 `config/settings.json` 設定 `ollama.enabled=false`。離線迴歸測試使用模擬提供者，不執行真實模型推論。

完整安裝與測試步驟目前提供簡體中文版本，請參閱連結文件。

## 功能

- 讀取 UTF-8、GB18030、BIG5 文字，使用主要針對中文小說設計的規則辨識章節。
- 以本機規則擷取人物、事件與伏筆，也可透過 Ollama 加強摘要。
- 輸出 Story Bible 與分集 JSON，供人工檢查及重複利用；分集 JSON 帶 `schema_version`，舊檔讀取時會自動正規化，未知的更高版本會報錯；不保證生成內容自動維持一致。
- 由導演階段產生鏡頭、提示詞、說話者、情緒、台詞與時長。
- 透過另外設定的推論 Python 產生 SDXL 圖片及 SVD 影片片段。
- 使用 MiniMax 配音，失敗時嘗試線上 edge-tts 服務；依書籍持久化角色音色對應，並支援手動覆寫與 CLI `--voice-override SPEAKER=PROVIDER:VOICE`。
- 以 FFmpeg 合成影片與字幕，提供 CLI 與 FastAPI Web 介面。
- 生成前驗證鏡頭腳本，並以結構化欄位回報各階段狀態與降級原因；可切換允許降級或嚴格失敗策略。

生成器協定、驗證與降級細節請見[影片契約指南（簡體中文）](docs/video.md)；靜態資源與路由結構請見 [Web 結構指南（簡體中文）](docs/web.md)；設定載入與驗證請見[設定指南（簡體中文）](docs/settings.md)。

README 的翻譯不代表介面或章節解析器已支援多國語言。對非中文小說，請先驗證章節格式的辨識結果。

## 環境選擇

| 用途 | 必要條件 |
| --- | --- |
| 文字建檔 | Python 3.11 以上及應用程式相依套件；Ollama 為選用 |
| 離線迴歸測試 | 開發相依套件；不需 GPU、模型或 FFmpeg |
| 影片製作 | FFmpeg、模型與推論環境；可選用線上語音服務 |

現有 SDXL/SVD 整合使用 ComfyUI 可攜環境的 `python_embeded`。請確認 torch、ROCm/CUDA、diffusers 與驅動程式相容，不能只憑「可攜版」名稱判斷支援程度。範例中的 Windows 路徑必須依本機調整。

## 快速開始

從儲存庫根目錄執行。本輪重構位於開發分支：

```bash
git clone https://github.com/TuqicZ/AI_Novel_Studio_Workflow_Core.git
cd AI_Novel_Studio_Workflow_Core
git switch ft_20260221_devlop_branch
```

### Windows

```powershell
.\install\01_install_windows.bat
.\start_windows.bat
```

瀏覽器開啟 `http://127.0.0.1:8000`。安裝程式會建立 `.venv`、安裝應用程式相依套件並初始化 SQLite，不會自動安裝所有 GPU 模型與驅動程式。

也可以只使用 CLI：

```powershell
.\.venv\Scripts\python.exe run_workflow.py --input novels/input/demo_novel.txt --episodes 2
.\.venv\Scripts\python.exe run_video.py --episode episodes/book_1_EP001.json
# 忽略快取、全部重新生成時附加 --regenerate
```

請使用建檔實際回傳的分集路徑；`book_1_EP001.json` 只是範例。建檔 CLI 也支援 `--book-name` 和 `--author`。

### Linux：文字建檔與開發

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python run_workflow.py --input novels/input/demo_novel.txt --episodes 2
.venv/bin/python -m uvicorn backend.web.app:app --host 127.0.0.1 --port 8000
```

不使用 Ollama 時，請在建檔前關閉 `ollama.enabled`。只使用 CLI 不需要啟動 Web。此文字流程不代表 Linux GPU 影片製作已驗證，原有 Windows 模型路徑也不會自動轉換。

## 設定

執行前編輯 `config/settings.json`，不要將真實憑證加入版本控制。

| 鍵 | 用途 |
| --- | --- |
| `ollama.enabled / model` | 啟用 Ollama 摘要與選擇模型 |
| `workflow.episode_chapters` | 每集章節數 |
| `tasks.max_workers` | 專案內執行緒數，1–8，預設 1；不是 Web 程序數 |
| `tasks.max_queued` | 額外准入名額，0–128，預設 16 |
| `tasks.history_limit` | 啟動時保留的已結束任務數量，0–100000，預設 500；0 表示不自動清理 |
| `video.resolution / fps` | 影片解析度與影格率 |
| `video.policy` | `degrade`（允許降級）或 `strict`（任一階段降級即失敗） |
| `video.subtitle` | 是否繪製字幕 |
| `svd.python_path` | 包含 GPU 推論相依套件的 Python |
| `svd.model_path` | SVD 模型目錄，通常為 `models/svd` |
| `sdxl.checkpoint` | SDXL 權重位置 |
| `tts.provider` | 主要語音提供者：`minimax` 或 `edge` |
| `tts.fallback` | 回退順序（逗號分隔字串或陣列）；預設 `edge`，設為 `null` 時停用 |
| `tts.voice_pool / emotion_speed` | 音色候選（書籍層級對應優先）與情緒語速 |
| `tts.minimax.api_key / group_id` | MiniMax 線上服務憑證 |
| `ffmpeg.binary` | FFmpeg 執行檔名稱或路徑 |

`tts.fallback` 會控制提供者的回退順序，依設定順序嘗試語音合成。模型無法使用時可能輸出佔位圖片或靜態畫面；語音失敗可能導致沒有音訊。影片合成仍需要 FFmpeg，降級輸出不代表完整動畫製作成功。

## 產物與程式碼結構

| 位置 | 內容 |
| --- | --- |
| `database/studio.db` | 執行時 SQLite 資料 |
| `database/tasks.db` | 持久任務輸入參照、狀態、時間與結果 |
| `story_bible/book_<id>.json` | Story Bible |
| `episodes/book_<id>_EP<no>.json` | 分集劇本 |
| `output/book_<id>/EP<no>/script.json` | 分鏡清單 |
| `output/book_<id>/EP<no>/frames/` | 圖片 |
| `output/book_<id>/EP<no>/clips/` | 影片片段 |
| `output/book_<id>/EP<no>/audio/` | 配音檔案 |
| `output/book_<id>/EP<no>/EP<no>.mp4` | 合成影片 |

`backend/workflow/` 負責建檔，`backend/video/` 負責媒體工作流程，`backend/web/app.py` 提供 Web 介面，`database/` 包含 SQLite 工具與資料表結構。儲存庫不附模型權重或生成媒體。

## 測試與疑難排解

在已啟用的虛擬環境中執行：

```bash
python -m pip install -r requirements-dev.txt
python tests/run_offline.py
```

安裝相依套件需要套件來源或預先準備的離線快取；測試執行階段會限制網路連線與外部程序。CI 涵蓋 Ubuntu/Windows 與 Python 3.11/3.12，各組合是否通過請以最新 Actions 結果為準。真實模型測試必須在滿足前置條件後明確執行。

- 找不到 Ollama：關閉它以使用規則建檔，或準備設定中的模型與服務。
- 缺少圖片或片段：先檢查推論 Python、模型路徑與 GPU 可用性。
- 缺少音訊：檢查網路、MiniMax 憑證及 edge-tts 服務。
- 合成失敗：確認應用程式環境能執行 FFmpeg。

## 目前限制與貢獻

Web 任務歷史已持久化至 `database/tasks.db`，可透過 `/api/tasks?limit=20` 或任務 ID 查詢，`/api/tasks/summary` 會回傳各狀態數量與容量。頁面「任務歷史」面板可查看最近記錄，並取消排隊任務或刪除已結束任務（API：`POST /api/task/{id}/cancel`、`DELETE /api/task/{id}`）；重新啟動時會依 `tasks.history_limit` 保留最新的終態記錄。重新啟動時，遺留的排隊與執行中任務會標記為 `interrupted`，不會自動重放；舊版記憶體任務無法追溯遷移。API 保留原有的 `status=done/error`，另以 `state` 表示完整生命週期。

每個專案只執行一個 Web 程序，透過有限的執行緒與准入名額控制負載。佇列滿時回傳 429，同分集已有活動任務時回傳 409；第二個程序不能接管相同任務資料庫。設定與恢復細節請見[任務操作指南（簡體中文）](docs/tasks.md)。

同分集保護以分集排他鎖同時涵蓋 Web 執行器與直接使用 CLI。重跑預設保留中間目錄，透過 `manifest.json` 依輸入指紋重用已成功階段，並在合成成功後原子替換最終影片；只有 `regenerate=True` 才會明確重新生成。音色對應依書籍持久化於 `config/voices_book_<id>.json`，無效覆寫或提供方缺少音色會透過 `voice_warnings` 顯示降級。上傳輸入沒有自動保留期限，需自行管理。Web 介面沒有使用者認證，請只綁定可信的本機位址，不要直接暴露至網際網路。

請先閱讀[貢獻指南](CONTRIBUTING.md)，在現有 Issue 討論範圍，並提供可重現的驗證結果。不要上傳私人小說、憑證、模型權重或生成媒體。請尊重原作與模型的權利及授權；公開儲存庫本身不等於已提供明確的專案授權條款。