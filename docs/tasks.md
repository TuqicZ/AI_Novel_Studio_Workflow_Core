# 持久任务与执行容量

[项目概览](../README.md) · [使用手册](../使用手册.md) · [测试指南](../tests/README.md)

Web 建档和视频生产使用持久任务服务。该服务为本机单进程部署设计，不需要 Redis 或 Celery，也不是分布式任务队列。

## 存储与生命周期

- `database/studio.db` 保存小说、章节等业务数据。
- `database/tasks.db` 保存任务类型、输入引用、状态、进度、结果、错误摘要和时间戳。
- `database/tasks.db.lock` 保护任务执行所有权；锁文件存在不代表锁仍被占用，不要在服务运行时手动删除它。

任务库独立于小说库，因为建档过程中可能持有小说库的写事务，同时还需要更新任务进度。共用一个 SQLite 写事务会使回调等待自身释放锁。

应用通过 `create_app()` 创建，数据库初始化与执行器启动发生在 FastAPI lifespan 中，而不是模块导入时。正常启动会创建缺少的任务表，不删除现有小说数据。应用工厂支持注入 `task_store`、`task_service` 与 `database_path` 便于测试；页面与脚本位于 `backend/web/static/`，接口按功能拆分在 `backend/web/routes/`，详见 [Web 结构说明](web.md)。

## 状态与接口兼容

任务记录使用 `state` 表达真实状态。旧页面依赖的 `status` 字段继续保留：

| `state` | `status` | 含义 |
| --- | --- | --- |
| `queued` | `queued` | 已持久化并等待执行 |
| `running` | `running` | 已由当前执行器接管 |
| `succeeded` | `done` | 完成并保存结果，进度为 100 |
| `failed` | `error` | 提交到执行器或执行过程失败 |
| `interrupted` | `error` | 服务停止、异常退出或启动对账发现任务未完成 |

合法执行路径为 `queued → running → succeeded/failed/interrupted`；排队任务也可因提交失败或停止服务进入 `failed/interrupted`。终态不可回到运行态。进度只接受运行中任务的更新，范围为 0–100，不允许倒退。

记录含 `created_at`、`updated_at`、`started_at`、`finished_at`，时间采用带时区的 UTC ISO 格式；尚未开始或结束的时间为 `null`。错误摘要最长保留 2000 个字符，公开诊断信息前仍需检查并脱敏。

## 查询和提交

| 方法 | 路径 | 结果 |
| --- | --- | --- |
| POST | `/api/import` | multipart 上传，成功返回 `task_id` |
| POST | `/api/video` | 指定分集，成功返回 `task_id` |
| GET | `/api/task/{task_id}` | 查询单个任务；不存在返回 404 |
| POST | `/api/task/{task_id}/cancel` | 取消仍处于排队状态的任务；已开始/已结束返回 409，不存在返回 404 |
| DELETE | `/api/task/{task_id}` | 删除已结束任务；排队/运行中返回 409，不存在返回 404 |
| GET | `/api/tasks?limit=20` | 按创建时间倒序返回历史，limit 为 1–100 |
| GET | `/api/tasks/summary` | 返回各状态任务计数与当前容量配置 |

`/api/tasks/summary` 返回 `states`（`queued`/`running`/`succeeded`/`failed`/`interrupted` 与 `total`）和 `capacity`（`max_workers`、`max_queued`、`history_limit`），用于本机运维检查，不包含任务输入或结果内容。

取消只针对仍处于 `queued` 的任务：记录会立即变为 `interrupted`（`error` 说明在启动前被取消），执行器跳过该任务并释放准入名额；已经开始运行的处理器不会被强行终止。

以下是本机 Bash 示例；先启动 Web 服务。Windows 可使用 `curl.exe` 并调整文件路径：

```bash
curl -F "file=@novels/input/demo_novel.txt" -F "episodes=2" http://127.0.0.1:8000/api/import
curl "http://127.0.0.1:8000/api/tasks?limit=20"
curl "http://127.0.0.1:8000/api/task/TASK_ID"
```

将 `TASK_ID` 替换为提交响应中的真实 ID。当前页面仍按任务 ID 轮询，不会自动展示历史列表；重新打开页面后可通过历史 API 找回记录。

## 容量配置

将以下片段合入 `config/settings.json`，不要覆盖其余模型和工作流配置：

```json
{
  "tasks": {
    "max_workers": 1,
    "max_queued": 16,
    "history_limit": 500
  }
}
```

- `tasks.max_workers`：1–8 的整数，控制同一进程内的执行线程数，默认 1。
- `tasks.max_queued`：0–128 的整数，控制额外准入名额，默认 16。
- `tasks.history_limit`：0–100000 的整数，启动时保留最近多少条已结束任务记录，默认 500；设为 0 表示不自动清理，排队/运行中的任务不会被清理。
- 总准入上限为 `max_workers + max_queued`，包括正在运行及尚未被线程接管的任务。设置 `max_queued=0` 时没有额外等待名额。
- 非法数值、布尔值或未知任务配置键会使启动失败，避免拼写错误被静默忽略。
- 配置在应用启动时读取，修改后需要重启。GPU 推理通常应从单 worker 开始，根据实际显存再调整。

## 满载和重复提交

- 容量不足返回 **429**，JSON 保留 `error` 字段并提供 `Retry-After`。等待已有任务完成后重试，不应立即无限重试。
- 同一分集已有活动 Web 视频任务时返回 **409**。该保护按分集的规范化文件路径判断，不阻止其他分集进入队列。
- 执行器不接受新任务或拒绝调度时返回 **503**。
- 上传采用唯一文件名，原始名称保存在任务输入引用中，避免同名请求覆盖彼此。上传被队列拒绝时会清理刚写入的文件。

默认忽略新增的 `novels/input/` 内容，保留仓库演示小说；任务数据库和锁文件也不会进入版本控制。上传输入没有自动保留期限，使用者需要自行管理磁盘与私人数据。

## 重启、停止与部署

一个项目目录只运行一个 Web 执行进程。例如：

```bash
python -m uvicorn backend.web.app:app --host 127.0.0.1 --port 8000 --workers 1
```

不要使用多个 Uvicorn worker 共享同一任务库。第二个执行器会明确拒绝启动，不能把第一个执行器仍在运行的任务标记为中断。不同项目目录使用不同数据库，可以独立运行。

正常停止时，执行器停止准入、取消尚未开始的任务并标记 `interrupted`，等待已运行的任务结束后释放锁。等待时间取决于提供方调用；服务没有强行终止模型进程的通用机制。

进程异常退出后，下次启动只有在取得独占执行锁后才进行对账：所有残留的 `queued/running` 任务变为 `interrupted`，完成与失败历史仍可查询。不会把残留任务直接重放，也不会假装它们仍在运行。若曾强制终止服务，重跑前应确认遗留的推理子进程已经退出。对账完成后若 `tasks.history_limit` 大于 0，会保留最近的终态记录并删除更早的记录；排队/运行中的任务不受影响。

## 升级与限制

- 旧版本的内存任务没有可迁移历史；只有启用持久存储后提交的任务可在重启后查询。
- 任务记录恢复与视频产物续跑是两层机制：任务重启后不会自动重放旧任务，但再次提交同一分集时，`VideoPipeline` 会按 `manifest.json` 指纹复用已成功阶段；只有显式 `regenerate=True` 才会清空中间目录重新生成。详见 [视频阶段契约](video.md)。
- 同分集保护由 `EpisodeLock` 提供，Web 任务服务与直接运行视频 CLI 共用同一把锁；并发提交会抛出 `EpisodeBusy` / 返回 409。直接运行 CLI 不会进入任务队列，也不会消耗任务容量。
- 已结束任务可通过 `DELETE /api/task/{task_id}` 删除，服务启动时按 `tasks.history_limit` 清理更早的终态记录；排队/运行中的任务不会被删除或清理。暂无用户配额、分布式调度或多用户认证。
- 数据库和输入路径均在本机；Web 仍应只绑定可信本机地址。任务输入和错误可能包含私人信息。
- 备份或维护数据库前，应停止服务并确认任务结束；不要通过删除锁文件绕过执行所有权。