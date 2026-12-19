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
- 分集文件使用 `schema_version` 标识格式版本（当前为 1）。导入器写出 v1；读取不带版本号的旧文件时按 v0 在内存中补全默认 `book_id`/`episode`/`scenes`/`characters` 并升级为 v1，不改写原文件；高于当前支持的版本会在生成前抛出 `EpisodeSchemaError` 显式失败。
- 分镜必须为非空列表，每个镜头包含字符串 `prompt` 和 2–10 秒之间的数值 `duration`；缺失必填字段或非法时长在画面、视频、配音生成之前报错。

## 降级与严格策略

- `degrade`（默认）：提供方失败或未就绪时继续生成，使用占位画面、静态图或静音，并在结果中记录原因。
- `strict`：任何阶段降级（包括提供方未就绪）都会在合成成片前抛出 `StageFailed`，附带具体的阶段与镜头信息。
- 可在 `config/settings.json` 的 `video.policy` 设置默认策略，构造函数显式传入的 `policy` 优先；非法取值会在启动流水线时抛出 `ContractError`。
- `run_video.py` 支持 `--regenerate`，在命令行显式放弃缓存并全部重新生成。

无论采用哪种策略，合成阶段失败都会向上抛出原始异常，不会报告完成。

## 结构化结果

`run()` 在保留既有字段（`video`、`frames_generated`、`audio_generated`、`sdxl_used` 等）的同时新增：

- `policy`：本次使用的策略。
- `providers`：各阶段实际使用的实现名称。
- `stages`：按发生顺序记录每个阶段的 `stage`、`status`（`success`/`degraded`/`skipped`/`failed`）、`provider`、`shot`、`reason`、`artifact`。
- `degraded`：是否存在降级阶段。

这些字段是新增键，旧调用方可以继续忽略它们；分集 JSON 格式未改变，不需要迁移。

## 书籍级音色映射

角色音色按书籍持久化到 `config/voices_book_<book_id>.json`，由 `backend/video/voice_cast.py` 管理：

- 首次遇到角色时从 `tts.voice_pool` 分配并立即写入文件；已知角色按角色名排序后的位置分配，因此镜头或出场顺序变化不会改变既有映射，重启后继续复用。
- 角色数据中的别名（角色资产或分集 `characters` 的 `aliases`/`character_aliases`）会解析到同一正式角色名，共用同一音色。
- `overrides` 中的手动覆盖优先，并按提供方区分键（`edge`/`minimax`）；切换 `tts.provider` 时只使用当前提供方的音色 ID，不会把另一提供方的 ID 误传。
- 覆盖缺少当前提供方音色、覆盖为空或角色没有当前提供方可用音色时，流水线退回音色池分配并在结果 `voice_warnings` 中记录可见降级，而不是静默使用错误 ID。
- 不同书籍使用各自的文件，互不影响；损坏的映射文件会抛出 `VoiceCastError`，不会静默重置既有映射。
- 旧项目首次运行时会自动创建映射文件；删除该文件即重新分配。
- 命令行可用 `--voice-override SPEAKER=PROVIDER:VOICE`（可重复）临时覆盖音色，例如 `--voice-override Alice=minimax:male-qn-qingse`；`VideoPipeline.run(..., voice_overrides=...)` 接受同样的嵌套字典。覆盖会写入书籍映射并参与音频指纹，因此变更覆盖会正确使对应配音缓存失效。

## 语音提供方回退分派

`TTS` 根据 `tts.provider` 与 `tts.fallback` 解析尝试顺序：`fallback` 可为逗号分隔字符串或列表，省略时默认 `edge`，设为 `null` 时只使用主提供方。未知提供方或非法类型在构造 `TTS` 时抛出 `TTSError`；被禁用或缺少凭据的提供方会被跳过，某个提供方失败后按顺序继续尝试，全部失败时返回 `None` 并在 `speech` 阶段记为降级。成功时 `stages` 与 manifest 记录实际使用的提供方。

## 分集运行隔离、续跑与并发保护

`VideoPipeline.run()` 默认不再清空分集目录，而是为每次运行建立独立工作目录 `output/book_<id>/EP<no>/runs/<run_id>/`：

- **排他执行**：同一分集通过 `EpisodeLock`（进程内登记 + `filelock` 文件锁）串行化；并发提交会抛出 `EpisodeBusy`，不会删除或覆盖正在进行中的产物。Web 入口仍由任务服务返回 409。
- **阶段清单**：成功阶段写入 `output/book_<id>/EP<no>/manifest.json`，记录输入指纹、产物相对路径与提供方；同样输入再次运行会复用已有脚本、画面、动态片段与配音，结果中的 `reused_stages` 表示复用数量。
- **失效规则**：指纹覆盖提示词、分辨率、种子、模型/提供方配置、台词、音色、语速与情绪；任一关键参数变化只会重新生成受影响的阶段。产物缺失或为空时对应阶段也会重新生成。
- **原子发布**：成片先写入本次运行目录，校验存在且非空后才用 `os.replace` 替换最终 `EP<no>.mp4`；合成失败不会破坏上一次成功成片。
- **显式重新生成**：`run(..., regenerate=True)` 才会清空清单与 `frames`、`audio`、`clips` 并全部重算；默认只做增量续跑。
