# Web 页面、API 路由与应用生命周期

[项目概览](../README.md) · [任务指南](tasks.md) · [测试指南](../tests/README.md)

Web 层按静态资源、路由模块和应用工厂拆分，保留原有单页功能与接口路径。

## 目录职责

| 路径 | 职责 |
| --- | --- |
| `backend/web/static/index.html` | 页面结构，通过 `/static/styles.css` 与 `/static/app.js` 引用资源 |
| `backend/web/static/styles.css` | 页面样式 |
| `backend/web/static/app.js` | 上传建档、分集加载、进度轮询与错误展示 |
| `backend/web/routes/pages.py` | `/` 与 `/static/{filename}`，拒绝目录穿越 |
| `backend/web/routes/imports.py` | `POST /api/import` 小说上传 |
| `backend/web/routes/video.py` | `POST /api/video` 视频任务提交 |
| `backend/web/routes/tasks.py` | `GET/DELETE /api/task/{task_id}`、`POST /api/task/{task_id}/cancel`、`GET /api/tasks` 与 `GET /api/tasks/summary` |
| `backend/web/routes/catalog.py` | 健康检查、分集列表与书籍查询 |
| `backend/web/dependencies.py` | `public_task` 兼容映射与 `submit_task` 错误转换 |
| `backend/web/app.py` | `create_app()` 应用工厂、后台 worker 与 `app` 实例 |

## 生命周期与依赖注入

`create_app()` 在构造阶段不创建数据库、目录或执行器。数据库初始化、任务服务启动与关闭都发生在 FastAPI lifespan 中：

- `create_app(root, settings, *, executor_factory=..., task_store=..., task_service=..., database_path=...)`。
- 注入 `task_store` 或 `database_path` 可在测试中使用临时任务库与小说库。
- 注入 `task_service` 时应用只使用传入的服务，不调用其 `start()` 或 `shutdown()`，生命周期由调用方负责。
- 模块导入时的 `app = create_app()` 同样不会触发任何文件系统副作用。

## 前端错误处理

`app.js` 不再使用空 `catch` 静默吞掉异常：上传、任务轮询和分集加载失败都会显示明确错误信息，停止对应定时器并恢复按钮可用状态，用户可以在排除问题后重试。

原有流程保持一致：上传小说建档并轮询进度、加载分集列表、提交视频任务、展示进度或错误结果。

页面还提供“任务历史”面板：通过 `/api/tasks?limit=20` 与 `/api/tasks/summary` 展示最近任务和状态计数；排队中的任务显示“取消”按钮（调用 `POST /api/task/{id}/cancel`），已结束任务显示“删除”按钮（调用 `DELETE /api/task/{id}`）。加载或操作失败会在历史输出区显示明确错误，不会静默吞掉。
