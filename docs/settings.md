# 配置加载与校验

[项目概览](../README.md) · [视频阶段契约](video.md) · [Web 说明](web.md)

`config/settings.json` 由 `backend/settings.py` 读取并在进入流水线前做结构校验，避免拼写错误被静默忽略。

## 加载规则

- `load_settings(root, path=None)` 读取 `config/settings.json`（或指定路径）；文件不存在时返回空对象，便于离线测试与最小配置。
- 文件存在但不是合法 JSON 或不是 JSON 对象时抛出 `SettingsError`，错误信息包含目标路径。
- `validate_settings(data)` 检查已知配置段（`tasks`、`ollama`、`workflow`、`director`、`video`、`comfyui`、`svd`、`sdxl`、`tts`、`ffmpeg`）必须为 JSON 对象，`encoding_candidates` 必须为字符串列表。
- 未知的额外顶层键会被保留，便于实验性配置；`VideoPipeline` 在构造时执行加载与校验，因此非法配置会在任何生成开始前失败。
- `tasks` 段的数值范围由 `task_options()` / `TaskService` 进一步校验（如 `max_workers`、`max_queued`、`history_limit`），详见[任务指南](tasks.md)。
