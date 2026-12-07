# AI 短剧视频生产 Demo

对标当前业界主流 AI 视频生产流程（可灵 / 即梦 / 海螺 / Runway 等），本项目给出**全本地**实现。

## 一、业界最佳实践流程（对标）

```mermaid
flowchart LR
    A["剧本/小说"] --> B["① 分镜脚本<br/>LLM 拆镜头"]
    B --> C["② 逐镜头画面/视频生成<br/>文生图 / 图生视频"]
    B --> D["③ 角色配音<br/>多音色 + 语气"]
    C --> E["④ 合成剪辑<br/>画面+配音+字幕"]
    D --> E
    E --> F["成片 MP4"]
```

## 二、本项目实现对照

| 环节 | 业界做法 | 本项目本地实现 |
|---|---|---|
| ① 分镜脚本 | 商用大模型拆镜头 | Ollama `qwen2.5:14b` 导演 Agent，输出景别/运镜/英文画面 prompt/说话人/情绪/台词/时长 |
| ② 画面生成 | 云端视频模型 | ComfyUI + SDXL（AMD RX 7900 GRE 本地出图，可扩展图生视频 AnimateDiff/Wan） |
| ③ 配音 | 云端 TTS + 音色克隆 | MiniMax（云端，多音色）或 edge-tts（免费）；按**角色分配音色**、按**情绪调整语速** |
| ④ 合成 | 剪辑软件 | FFmpeg 自动拼接 + 字幕烧录 |

## 三、完整数据流

```
TXT 小说
  └─ 导入 → 章节库(SQLite) → 摘要 → 人物/事件/伏笔 → Story Bible
  └─ 分集剧本 episodes/book_X_EP001.json
        └─ 导演 Agent → 分镜脚本 script.json（含 speaker/emotion/prompt）
              ├─ ComfyUI 逐镜头出图 → frames/
              ├─ TTS 按角色音色+语气配音 → audio/
              └─ FFmpeg 合成 → EP001.mp4
```

## 四、使用步骤

### 1. 建档（网页）
打开 `http://127.0.0.1:8000`，上传 TXT，点击「开始建档」，带进度条。

### 2. 生产视频（网页，新）
在「② 视频生产」下拉框选择分集，点击「生产视频」，实时显示进度。

### 3. 命令行等价操作
```bash
# 建档
.venv\Scripts\python.exe run_workflow.py --input novels/input/xxx.txt --episodes 6

# 生产某一集视频
.venv\Scripts\python.exe run_video.py --episode episodes/book_5_EP001.json
```

## 五、产物位置

| 产物 | 路径 |
|---|---|
| 分镜脚本 | `output/book_<id>/EP<no>/script.json` |
| 画面 | `output/book_<id>/EP<no>/frames/` |
| 配音 | `output/book_<id>/EP<no>/audio/` |
| 成片 | `output/book_<id>/EP<no>/EP<no>.mp4` |

## 六、可配置项（config/settings.json）

- `tts.provider`：`minimax`（云端，音质好）或 `edge`（免费）
- `tts.voice_pool`：音色池，按说话人依次分配（可自定义音色）
- `tts.emotion_speed`：情绪 → 语速倍率（愤怒/紧张加快，悲伤放慢）
- `tts.minimax.api_key / group_id`：MiniMax 密钥（申请见官方平台）
- `comfyui.base_url`：ComfyUI 地址（默认 `http://127.0.0.1:8188`）
- `video.resolution / fps / shot_duration_seconds`：成片参数
