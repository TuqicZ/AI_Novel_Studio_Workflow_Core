<h1 align="center"><img src="docs/assets/brand-lockup.svg" alt="AI Novel Studio Workflow Core" width="620"></h1>

<p align="center"><strong>把小说变成可检查、可继续制作的视听故事。</strong><br>TXT → Story Bible → 分镜 → 图像 / 视频 → 配音 → 成片</p>

<p align="center"><a href="README.md">简体中文</a> · <a href="README.en.md">English</a> · <a href="README.ja.md">日本語</a> · <a href="README.zh-TW.md">繁體中文</a></p>

<p align="center"><a href="https://github.com/TuqicZ/AI_Novel_Studio_Workflow_Core/stargazers"><img src="https://img.shields.io/github/stars/TuqicZ/AI_Novel_Studio_Workflow_Core?style=social" alt="GitHub stars"></a> <a href="https://github.com/TuqicZ/AI_Novel_Studio_Workflow_Core/actions/workflows/offline-tests.yml"><img src="https://github.com/TuqicZ/AI_Novel_Studio_Workflow_Core/actions/workflows/offline-tests.yml/badge.svg?branch=main" alt="Offline regression tests"></a></p>

<p align="center"><a href="#快速开始">快速开始</a> · <a href="#演示素材">演示素材</a> · <a href="使用手册.md">安装手册</a> · <a href="tests/README.md">测试指南</a> · <a href="CONTRIBUTING.md">参与贡献</a></p>

一套在本机编排的「小说 → 分镜剧本 → 配音 → 视频」工作流。文本建档不要求 GPU；现有媒体生产配置主要面向 **Windows + Python + AMD GPU（ROCm）**，实际支持取决于驱动和模型环境。

输入一本 TXT 小说，自动完成章节切分、摘要、人物/事件/伏笔抽取、Story Bible、分集剧本，并进一步由导演 Agent 拆分镜、SDXL 出图、SVD 图生视频、TTS 配音、FFmpeg 合成带字幕的 MP4。

![文本建档、导演分镜与媒体生产流程](docs/assets/workflow.svg)

## 演示素材

下面预留了文生图、图生视频、配音/剪辑及端到端视频的位置。**目前没有放入模拟成果**；待项目在目标硬件上实际运行后，再替换为真实截图、短片与录制的视频。

![真实运行素材预留位：文生图、图生视频、配音剪辑和完整流程视频](docs/assets/demo-slots.svg)

建议录制时同时保留提示词、模型/提供者、分辨率、GPU 与耗时；发布含小说正文或在线 TTS 的素材前，确认文本授权及服务数据传输范围。

> **本地编排不等于全流程离线。** MiniMax 和 edge-tts 都需要联网；模型首次下载也需要网络。要离线建档，请先在 `config/settings.json` 中设置 `ollama.enabled=false`。离线回归测试使用假生成器，不会验证真实模型质量。

项目定位、环境边界和快速启动见下文；详细安装、配置、排错与贡献说明见对应指南。

## 功能特性

- **小说建档**：自动识别章节标题，多编码解码（UTF-8 / GB18030 / BIG5），生成章节库与摘要。
- **结构化抽取**：本地规则引擎抽取人物、事件、伏笔；安装 Ollama 后可用 `qwen2.5:14b` 增强章节摘要。
- **Story Bible**：输出角色、时间线、伏笔、章节摘要，作为人工校对和跨集复用的依据，不保证生成内容自动一致。
- **分集剧本**：按 `episode_chapters` 自动把章节编排为 `episodes/book_X_EPnnn.json`；文件带 `schema_version`，旧文件读取时自动规范化，未知高版本会报错。
- **导演 Agent**：把分集剧本拆成镜头（景别/运镜/英文提示词/说话人/情绪/台词/时长），提供角色提示信息；视觉一致性仍需要检查。
- **画面生成**：调用 ComfyUI 便携版内置的 `python_embeded`（含 torch ROCm）跑 SDXL 文生图。
- **图生视频**：SVD（Stable Video Diffusion）将定妆图动态化，再插帧到目标帧率。
- **多角色配音**：MiniMax（云端、多音色）失败时尝试 edge-tts（联网语音服务）；按书籍持久化角色音色映射，支持手动覆盖与 CLI `--voice-override SPEAKER=PROVIDER:VOICE`，按情绪调整语速。
- **自动合成**：FFmpeg 逐镜合成、拼接、烧录字幕，输出成片。
- **阶段契约**：分镜在生成前校验，各阶段输出结构化状态与降级原因；可切换允许降级或严格失败策略。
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
| 数据存储 | SQLite：小说库 `database/studio.db`，任务库 `database/tasks.db` |
| 大模型 | Ollama + `qwen2.5:14b`（可选，失败自动回退规则引擎） |
| 文生图 | SDXL（ComfyUI 便携版 `python_embeded` + torch ROCm） |
| 图生视频 | Stable Video Diffusion（SVD / SVD-XT） |
| 语音合成 | MiniMax T2A / edge-tts（均需联网） |
| 视频处理 | FFmpeg（支持 `imageio-ffmpeg` 自带二进制） |

## 环境要求

- **Python 3.11+**（加入 PATH）。
- **媒体推理环境**：现有脚本使用 ComfyUI 便携环境的 `python_embeded`。请自行确认其中的 torch、ROCm/CUDA、diffusers 与显卡兼容，不能仅凭“便携版”名称判断支持。
- **SDXL checkpoint**：如 `sd_xl_base_1.0.safetensors`，放入 ComfyUI 的 `models/checkpoints/`。
- **SVD 模型**：放到本仓库 `models/svd/`（默认读取该目录）。
- **FFmpeg**：可安装系统版并加入 PATH，或依赖 `imageio-ffmpeg` 自动下载。
- **Ollama**（可选）：`ollama pull qwen2.5:14b`，用于增强摘要与导演分镜。

## 快速开始

先选择使用范围：只做文本建档时无需准备 SDXL、SVD 或 FFmpeg；生产视频时才需要相应推理环境和 FFmpeg。请先克隆仓库并进入根目录：

```bash
git clone https://github.com/TuqicZ/AI_Novel_Studio_Workflow_Core.git
cd AI_Novel_Studio_Workflow_Core
git switch ft_20260221_devlop_branch
```

本轮重构在开发分支进行，默认分支不会自动同步。以下为 Windows 现有脚本入口：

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
# 忽略 manifest 缓存、全部重新生成时追加 --regenerate
```

> Ollama 不可用时可回退规则引擎；SDXL/SVD 不可用时可能使用占位画面或静态图。配音失败时可能没有音频。视频合成仍需要可用的 FFmpeg；这些降级结果不等于完整动画制作成功。

### Linux 文本建档与开发

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python run_workflow.py --input novels/input/demo_novel.txt --episodes 2
.venv/bin/python -m uvicorn backend.web.app:app --host 127.0.0.1 --port 8000
```

不使用 Ollama 时，请在执行建档前关闭 `ollama.enabled`。浏览器打开 `http://127.0.0.1:8000`；只需要 CLI 时无需启动 Web。CLI 也支持 `--book-name`、`--author`。Linux 文本入口不代表现有 Windows 模型路径可以直接复用，GPU 视频生产需要单独适配和验证。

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
│  ├─ web/app.py               # FastAPI 应用工厂与生命周期
│  ├─ web/routes/              # 按功能拆分的 API 路由
│  └─ web/static/              # 独立维护的页面、样式与脚本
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
| `tasks.max_workers` | Web 执行线程数，1–8，默认 1；不是 Uvicorn 进程数 |
| `tasks.max_queued` | 额外准入名额，0–128，默认 16；总容量为 workers + queued |
| `tasks.history_limit` | 启动时保留的已结束任务数量，0–100000，默认 500；0 表示不自动清理 |
| `video.resolution / fps / shot_duration_seconds` | 成片分辨率、帧率、默认镜头时长 |
| `video.policy` | `degrade`（允许降级）或 `strict`（任一阶段降级即失败） |
| `video.subtitle` | 是否烧录字幕 |
| `svd.python_path` | ComfyUI 便携版 `python_embeded\python.exe`（torch ROCm） |
| `svd.model_path` | SVD 模型目录，默认 `models/svd` |
| `sdxl.checkpoint` | SDXL 单文件权重；留空则用 ComfyUI 默认路径 |
| `tts.provider` | 首选语音提供方：`minimax` 或 `edge` |
| `tts.fallback` | 回退顺序，逗号分隔字符串或列表；默认 `edge`，设为 `null` 时只使用主提供方 |
| `tts.voice_pool` | 音色池；书籍级映射优先，未映射角色按角色名排序分配 |
| `tts.emotion_speed` | 情绪 → 语速倍率 |
| `tts.minimax.api_key / group_id` | MiniMax 密钥（云端） |
| `ffmpeg.binary` | ffmpeg 可执行文件名或绝对路径 |

## 产物位置

| 产物 | 路径 |
|---|---|
| 持久任务记录 | `database/tasks.db` |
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
- [tests/README.md](tests/README.md)：离线回归、硬件集成脚本及 CI 的验证边界。
- [CONTRIBUTING.md](CONTRIBUTING.md)：议题认领、测试要求和多语言文档维护。
- [docs/tasks.md](docs/tasks.md)：任务状态、队列容量、重启对账及单进程部署。
- [docs/video.md](docs/video.md)：生成器协议、生成前校验与降级/严格策略。
- [docs/web.md](docs/web.md)：Web 静态资源、API 路由、生命周期注入与前端错误处理。
- [docs/settings.md](docs/settings.md)：配置文件加载、结构校验与错误边界。

## 测试与支持范围

在已激活的 Python 虚拟环境中执行：

```bash
python -m pip install -r requirements-dev.txt
python tests/run_offline.py
```

CI 配置覆盖 Ubuntu/Windows 与 Python 3.11/3.12；以最新 Actions 结果为准。离线测试拦截网络和外部进程调用，不需要 GPU 或模型权重。真实 SDXL/SVD/ComfyUI 测试必须按测试指南显式运行。

## 当前限制与安全边界

- Web 任务已持久化，页面“任务历史”面板可查看最近记录并取消排队任务或删除已结束任务；也可通过 `/api/tasks?limit=20`、`/api/tasks/summary`、`POST /api/task/{id}/cancel` 与 `DELETE /api/task/{id}` 操作，服务启动时按 `tasks.history_limit` 清理更早的终态记录。重启时遗留的排队/运行任务会标记为 `interrupted`，不会自动重放；旧版内存任务无法追溯迁移。
- 每个项目只启动一个 Web 执行进程；执行线程与队列有上限，满载返回 429，同分集活动任务重复提交返回 409。多 Uvicorn worker 共享任务库会被拒绝。
- 分集运行默认不清空中间目录：成功阶段按 `manifest.json` 指纹复用，成片合成后原子替换；同分集并发提交会被 `EpisodeBusy` 拒绝，只有 `regenerate=True` 才显式重新生成。
- 角色音色按书籍持久化到 `config/voices_book_<id>.json`；覆盖无效或缺少当前提供方音色时会在结果 `voice_warnings` 中记录可见降级。
- Web 界面没有用户认证，请只绑定可信本机地址，不要直接暴露到公网。
- 不要提交真实 API 密钥、私人小说、模型权重或生成媒体；调用在线提供方前确认数据传输范围。
- 多语言 README 是使用说明，界面和章节识别并未因此获得多语言能力。章节规则主要针对中文小说，其他语言输入需要验证。
- 模型、硬件及驱动的兼容性需要按本机验证。当前测试通过不代表真实成片效果已验证。

这些限制的改进计划见 [重构路线图](https://github.com/TuqicZ/AI_Novel_Studio_Workflow_Core/discussions/8)。贡献者可先在对应 Issue 中讨论范围；不以增加提交数量替代可验证的改进。

## 说明

- 模型、成片、虚拟环境、小说/任务数据库及锁文件均已忽略；新增小说输入也默认忽略，保留仓库自带演示文本。请按手册准备资源，不要提交私人数据。
- 本项目仅用于本地学习与创作辅助。导入的小说文本版权归原作者所有，请勿用于侵权用途。
