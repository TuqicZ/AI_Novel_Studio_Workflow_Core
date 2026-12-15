# AI Novel Studio · Workflow Core

一套**全本地**的「小说 → 分镜剧本 → 配音 → 动画成片」流水线，面向 **Windows + Python + AMD GPU（ROCm）** 环境。

输入一本 TXT 小说，自动完成章节切分、摘要、人物/事件/伏笔抽取、Story Bible、分集剧本，并进一步由导演 Agent 拆分镜、SDXL 出图、SVD 图生视频、TTS 配音、FFmpeg 合成带字幕的 MP4。

> 详细安装、配置、排错请阅读 [使用手册.md](./使用手册.md)。

## 功能特性

- **小说建档**：自动识别章节标题，多编码解码（UTF-8 / GB18030 / BIG5），生成章节库与摘要。
- **结构化抽取**：本地规则引擎抽取人物、事件、伏笔；安装 Ollama 后可用 `qwen2.5:14b` 增强章节摘要。
- **Story Bible**：输出角色、时间线、伏笔、章节摘要，保证跨集设定一致。
- **分集剧本**：按 `episode_chapters` 自动把章节编排为 `episodes/book_X_EPnnn.json`。
- **导演 Agent**：把分集剧本拆成镜头（景别/运镜/英文提示词/说话人/情绪/台词/时长），并生成角色定妆设定保持人物一致。
- **画面生成**：调用 ComfyUI 便携版内置的 `python_embeded`（含 torch ROCm）跑 SDXL 文生图。
- **图生视频**：SVD（Stable Video Diffusion）将定妆图动态化，再插帧到目标帧率。
- **多角色配音**：MiniMax（云端、多音色）或 edge-tts（本地免费）自动回退；按角色分配音色，按情绪调整语速。
- **自动合成**：FFmpeg 逐镜合成、拼接、烧录字幕，输出成片。
- **两种入口**：Web 界面（FastAPI）与命令行脚本。

## 处理流程

```mermaid
flowchart LR
    A["TXT 小说"] --> B["章节切分 / 摘要"]
    B --> C["人物·事件·伏笔"]
    C --> D["Story Bible"]
    D --> E["分集剧本 episodes/*.json"]
    E --> F["导演 Agent 分镜"]
    F --> G["SDXL 文生图"]
    G --> H["SVD 图生视频"]
    F --> I["TTS 配音"]
    H --> J["FFmpeg 合成 + 字幕"]
    I --> J
    J --> K["成片 MP4"]
```

## 技术栈

| 层 | 组件 |
|---|---|
| 运行环境 | Windows 10/11、Python 3.11+ |
| Web 服务 | FastAPI + Uvicorn |
| 数据存储 | SQLite（`database/studio.db`） |
| 大模型 | Ollama + `qwen2.5:14b`（可选，失败自动回退规则引擎） |
| 文生图 | SDXL（ComfyUI 便携版 `python_embeded` + torch ROCm） |
| 图生视频 | Stable Video Diffusion（SVD / SVD-XT） |
| 语音合成 | MiniMax T2A（云端）/ edge-tts（本地） |
| 视频处理 | FFmpeg（支持 `imageio-ffmpeg` 自带二进制） |

## 环境要求

- **Python 3.11+**（加入 PATH）。
- **AMD GPU + ROCm** 版 PyTorch：建议直接使用 **ComfyUI Windows 便携版（AMD 版）** 自带的 `python_embeded`，其中已装好 torch ROCm 与 diffusers，避免自己折腾驱动。
- **SDXL checkpoint**：如 `sd_xl_base_1.0.safetensors`，放入 ComfyUI 的 `models/checkpoints/`。
- **SVD 模型**：放到本仓库 `models/svd/`（默认读取该目录）。
- **FFmpeg**：可安装系统版并加入 PATH，或依赖 `imageio-ffmpeg` 自动下载。
- **Ollama**（可选）：`ollama pull qwen2.5:14b`，用于增强摘要与导演分镜。

## 快速开始

```powershell
# 1. 安装依赖并初始化数据库（会自动创建 .venv）
install\01_install_windows.bat

# 2. 把小说 TXT 放到 novels\input\（仓库已带 demo_novel.txt）

# 3. 启动 Web 界面
start_windows.bat
# 浏览器打开 http://127.0.0.1:8000
```

或使用命令行：

```powershell
# 建档：解析小说并生成 Story Bible + 分集剧本
.venv\Scripts\python.exe run_workflow.py --input novels/input/demo_novel.txt --episodes 2

# 生产某一集视频
.venv\Scripts\python.exe run_video.py --episode episodes/book_1_EP001.json
```

> 没有 Ollama / SDXL / SVD 也能跑通：系统会回退到本地规则引擎、占位画面与纯色背景，仅配音+字幕合成。要得到完整动画成片，需按手册配置模型。

## 目录结构

```
.
├─ backend/
│  ├─ agents/qwen.py           # Ollama 客户端
│  ├─ rag/retriever.py         # 关键词检索
│  ├─ story/                   # 预留：故事模块
│  ├─ video/                   # 视频流水线
│  │  ├─ director.py           # 导演 Agent（分镜）
│  │  ├─ pipeline.py           # 总流水线
│  │  ├─ sdxl.py / sd_worker.py    # SDXL 文生图
│  │  ├─ svd.py / svd_worker.py    # SVD 图生视频
│  │  ├─ tts.py                # MiniMax / edge-tts 配音
│  │  ├─ composer.py           # FFmpeg 合成 + 字幕
│  │  └─ comfyui.py            # ComfyUI REST 客户端（可选）
│  ├─ web/app.py               # FastAPI + 单页 Web UI
│  └─ workflow/                # 章节解析 / 规则抽取 / 导入编排
├─ config/
│  ├─ settings.json            # 全局配置
│  ├─ characters_book_5.json   # 角色定妆示例（可编辑复用）
│  ├─ comfyui_t2i.json         # ComfyUI 文生图模板
│  ├─ ltx_i2v_workflow.json    # LTX 图生视频模板（扩展）
│  └─ wan22_ti2v_workflow.json # Wan2.2 图生视频模板（扩展）
├─ database/                   # schema.sql + db.py（studio.db 运行时生成）
├─ episodes/                   # 分集剧本示例
├─ install/                    # Windows 安装脚本
├─ novels/input/               # 小说 TXT（demo_novel.txt）
├─ story_bible/                # Story Bible 示例
├─ tests/                      # 模型/流水线测试脚本
├─ run_workflow.py             # CLI：建档
├─ run_video.py                # CLI：视频生产
├─ start_windows.bat           # 启动 Web
├─ VIDEO_DEMO.md               # 与业界流程对标说明
└─ 使用手册.md                  # 详细手册
```

## 配置要点（config/settings.json）

| 键 | 说明 |
|---|---|
| `ollama.enabled / model` | 是否启用 Ollama 及模型名，关闭则用规则引擎 |
| `workflow.episode_chapters` | 每集包含多少章 |
| `video.resolution / fps / shot_duration_seconds` | 成片分辨率、帧率、默认镜头时长 |
| `video.subtitle` | 是否烧录字幕 |
| `svd.python_path` | ComfyUI 便携版 `python_embeded\python.exe`（torch ROCm） |
| `svd.model_path` | SVD 模型目录，默认 `models/svd` |
| `sdxl.checkpoint` | SDXL 单文件权重；留空则用 ComfyUI 默认路径 |
| `tts.provider / fallback` | `minimax` 或 `edge`，失败自动回退 |
| `tts.voice_pool` | 音色池，按说话人顺序分配 |
| `tts.emotion_speed` | 情绪 → 语速倍率 |
| `tts.minimax.api_key / group_id` | MiniMax 密钥（云端） |
| `ffmpeg.binary` | ffmpeg 可执行文件名或绝对路径 |

## 产物位置

| 产物 | 路径 |
|---|---|
| Story Bible | `story_bible/book_<id>.json` |
| 分集剧本 | `episodes/book_<id>_EP<no>.json` |
| 分镜脚本 | `output/book_<id>/EP<no>/script.json` |
| 画面 | `output/book_<id>/EP<no>/frames/` |
| 动态片段 | `output/book_<id>/EP<no>/clips/` |
| 配音 | `output/book_<id>/EP<no>/audio/` |
| 成片 | `output/book_<id>/EP<no>/EP<no>.mp4` |

## 文档

- [使用手册.md](./使用手册.md)：安装、AMD/ROCm 配置、模型准备、参数详解、排错。
- [VIDEO_DEMO.md](./VIDEO_DEMO.md)：与业界 AI 短剧流程的对照说明。

## 说明

- `models/`（权重）、`output/`（成片）、`.venv/`、`database/studio.db`、`logs/` 均已在 `.gitignore` 中排除，请按手册自行准备。
- 本项目仅用于本地学习与创作辅助。导入的小说文本版权归原作者所有，请勿用于侵权用途。
