# 视频阶段契约与降级策略

[项目概览](../README.md) · [测试指南](../tests/README.md) · [任务指南](tasks.md)

视频流水线通过小型协议依赖生成器，因此测试可以不加载模型权重、不启动推理进程，直接注入假实现。相关类型定义在 `backend/video/contracts.py`，生成前校验在 `backend/video/validation.py`。

## 生成器协议

| 协议 | 职责 | 当前实现 |
| --- | --- | --- |
| `Director` | `direct_episode(episode)` 生成分镜脚本 | `DirectorAgent`（Ollama 或规则回退） |
| `ImageGenerator` | `available()` 与 `generate(prompt, destination, ...)` 输出画面 | `SDXLGenerator` |
| `VideoGenerator` | `available()` 与 `generate(image_path, destination, ...)` 输出动态片段 | `SVDGenerator` |
| `SpeechSynthesizer` | `synthesize(text, destination, voice, speed)` 输出配音 | `TTS`（MiniMax / edge-tts） |
| `VideoComposer` | `compose(shots, frames, audio, workdir, destination, ...)` 合成成片 | `Composer` |

`VideoPipeline` 构造函数接受 `director`、`tts`、`sdxl`、`svd`、`composer` 关键字参数；省略时仍创建真实提供方，保持既有调用方式不变。

## 生成前校验

- 分辨率必须是 `宽x高` 形式的偶数整数，范围 64–8192；非法配置在调用导演 Agent 之前抛出 `ContractError`。
- 分集 JSON 的 `book_id`、`episode` 必须为整数，`scenes` 必须为列表；现有 `episodes/*.json` 无需迁移。
- 分镜必须为非空列表，每个镜头包含字符串 `prompt` 和 2–10 秒之间的数值 `duration`；缺失必填字段或非法时长在画面、视频、配音生成之前报错。

## 降级与严格策略

- `degrade`（默认）：提供方失败或未就绪时继续生成，使用占位画面、静态图或静音，并在结果中记录原因。
- `strict`：任何阶段降级（包括提供方未就绪）都会在合成成片前抛出 `StageFailed`，附带具体的阶段与镜头信息。

无论采用哪种策略，合成阶段失败都会向上抛出原始异常，不会报告完成。

## 结构化结果

`run()` 在保留既有字段（`video`、`frames_generated`、`audio_generated`、`sdxl_used` 等）的同时新增：

- `policy`：本次使用的策略。
- `providers`：各阶段实际使用的实现名称。
- `stages`：按发生顺序记录每个阶段的 `stage`、`status`（`success`/`degraded`/`skipped`/`failed`）、`provider`、`shot`、`reason`、`artifact`。
- `degraded`：是否存在降级阶段。

这些字段是新增键，旧调用方可以继续忽略它们；分集 JSON 格式未改变，不需要迁移。
