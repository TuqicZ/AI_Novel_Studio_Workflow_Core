# 测试指南

本目录区分自动化离线回归测试与显式执行的模型集成脚本。离线测试通过不代表 GPU、模型质量或真实视频生成已经验证。

## 安装测试依赖

从仓库根目录执行，要求 Python 3.11 或以上。依赖安装阶段需要软件源或预先准备的离线包；安装完成后的回归测试不需要网络、GPU、模型权重或 FFmpeg。

Linux：

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pip check
.venv/bin/python tests/run_offline.py
```

Windows PowerShell：

```powershell
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m pip check
.venv\Scripts\python.exe tests/run_offline.py
```

已有虚拟环境可以直接复用，无需重新创建。

## 离线回归入口

激活虚拟环境后统一执行：

```bash
python tests/run_offline.py
```

该命令只发现 `test_workflow.py` 和 `test_offline_*.py`。新增离线用例应采用 `test_offline_*.py` 命名并沿用标准库 unittest，不需要 GPU 测试框架。

入口拦截 Python socket 连接、DNS 查询和 `subprocess.Popen`。即使业务代码捕获了这些拦截异常，命令仍返回非零退出码。该防护用于发现意外外部调用，不是针对不可信代码的操作系统沙箱。

Windows 事件循环可能通过本机 TCP 创建 `socketpair` 作为线程唤醒通道。入口仅在线程内执行标准库 `socketpair` 创建期间允许其内部连接，退出或抛出异常后立即恢复限制；普通 `127.0.0.1` / localhost 服务连接仍被禁止。这不是对本机 Ollama、ComfyUI 或其他网络服务的放行。

当前覆盖范围：

| 测试文件 | 验证内容 |
| --- | --- |
| `test_workflow.py` | 中文章节解析、临时 SQLite 建档、Story Bible 与分集产物 |
| `test_offline_pipeline.py` | 假生成器编排、产物传递、图像/视频降级、无配音、语速及单次运行内音色一致性、合成错误 |
| `test_offline_contracts.py` | 注入假生成器、生成前校验、结构化阶段结果、降级与严格策略、阶段失败记录 |
| `test_offline_voice_cast.py` | 书籍级音色映射持久化、出场顺序变化、别名、手动覆盖、提供方切换与损坏文件 |
| `test_offline_resume.py` | 并发提交拒绝、中断续跑、缺失产物重生成、配置失效、原子发布与显式重新生成 |
| `test_offline_web_split.py` | 静态资源服务与目录穿越防护、路由注册、存储/服务注入、任务历史面板与前端错误处理 |
| `test_offline_settings_policy.py` | `video.policy` 默认值、设置读取、显式覆盖与非法取值 |
| `test_offline_settings_validation.py` | 配置加载、缺失文件默认值、非法 JSON/段类型拒绝与仓库配置校验 |
| `test_offline_cli.py` | `run_video.py`/`run_workflow.py` 参数解析默认值、`--regenerate` 透传与分集数下限 |
| `test_offline_tts_fallback.py` | `tts.provider`/`tts.fallback` 链解析、跳过禁用提供方、按序回退与全部失败降级 |
| `test_offline_task_retention.py` | 终态任务删除、活动任务拒绝删除、启动清理保留最近记录与 `tasks.history_limit` 校验 |
| `test_offline_task_delete_api.py` | `DELETE /api/task/{id}` 的 409/200/404 行为与启动清理后的历史查询 |
| `test_offline_task_summary.py` | 状态计数、容量汇总及 `/api/tasks/summary` 接口 |
| `test_offline_task_cancel.py` | 排队任务取消、容量释放、拒绝取消运行中/已结束任务与取消 API |
| `test_offline_episode_schema.py` | 分集 `schema_version` 规范化、旧文件兼容、未来版本拒绝与无版本分集渲染 |
| `test_offline_voice_override.py` | 音色覆盖参数解析、CLI 透传、覆盖生效与缓存失效 |
| `test_offline_ingest.py` | 章节编号去重、章节/人物持久化、合并计数、Bible 载荷与表名白名单 |
| `test_offline_web.py` | 应用工厂、持久历史、重启状态、429/409、上传隔离与真实建档事务兼容 |
| `test_offline_task_store.py` | SQLite 任务迁移、进度、终态保护、并发资源预留和历史重开 |
| `test_offline_task_service.py` | 有界准入、真实执行线程上限、并发提交、所有权锁和停止时排队/运行任务处理 |
| `test_offline_runner.py` | 测试失败退出码、网络/DNS/子进程拦截、被吞异常检测、socketpair 与直接本机连接的边界 |
| `test_offline_docs.py` | 四种语言 README 的导航和核心命令、本地链接、代码块及无脚本 SVG 流程图 |

数据、日志目录和生成产物只写入自动清理的临时目录。Web 测试使用 `task_helpers.py` 中的可控执行器，服务测试另外使用真实线程验证并发上限与停止行为；所有等待都有超时。两者都不调用实际模型或在线服务。

任务测试会重新打开 SQLite 记录并启动新的应用实例，验证历史保留与遗留任务中断标记；这不是 GPU 进程崩溃恢复测试。单项目只允许一个执行器，锁竞争通过独立执行器实例验证。音色映射测试覆盖跨集、重启和提供方切换；断点续跑测试通过指纹与缺失产物验证假生成器恢复路径，不代表真实模型崩溃恢复或多进程调度，具体边界见[任务指南](../docs/tasks.md)与[视频契约指南](../docs/video.md)。

Web 测试会规范化临时根目录，避免 Windows 短路径与应用解析后的长路径被误判为不同位置。文档测试只验证本地链接和固定技术信息，不会访问外部链接，也不能代替人工翻译审校。修改 README、流程图或贡献指南后同样需要运行离线入口。视频契约测试只覆盖校验与降级路径，不代表真实模型在 strict 策略下可用。

普通 unittest 发现也可执行：

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```

该命令不启用整个套件的外部 I/O 防护，CI 和日常完整回归应优先使用 `tests/run_offline.py`。模型脚本可能被导入，但不会执行其 `main()`；因此它们不计入已通过的模型测试。

## 显式模型集成检查

以下脚本不进入离线 CI。只能在准备好对应硬件、模型、服务及输入图后手动运行；它们可能调用服务、下载权重或写入视频产物。

| 脚本 | 前置条件 |
| --- | --- |
| `test_svd.py` | 安装匹配硬件的 torch、diffusers 与视频导出依赖；准备 SVD 权重和输入图；按本机环境修改脚本中的 Windows 模型、输入及输出路径 |
| `test_i2v.py` | ComfyUI 服务默认位于 `127.0.0.1:8188`；安装工作流需要的节点、LTX 或 Wan 模型；在 ComfyUI 输入目录准备 `test_i2v_input.png` |
| `test_animatediff.py` | ComfyUI 服务、AnimateDiff 节点、SDXL checkpoint 以及对应 motion model |

在包含上述依赖的 Python 环境中，从仓库根目录执行：

```bash
python tests/test_svd.py
python tests/test_i2v.py ltx
python tests/test_i2v.py wan
python tests/test_animatediff.py
```

仅运行自己已准备好环境的脚本。未运行的集成检查应记录为“未验证”，不能报告为“通过”。脚本退出码为零也不保证生成成功，例如 SVD 脚本找不到输入图时会直接返回；还需要检查生成日志及实际产物。

## 持续集成

工作流位于 `.github/workflows/offline-tests.yml`，覆盖 Ubuntu/Windows 与 Python 3.11/3.12 的四个组合。推送到 `main`、`ft_20260221_devlop_branch` 或向这些分支提出 PR 会触发检查，也可手动触发。

CI 先创建隔离虚拟环境，再安装开发依赖、检查依赖兼容性、运行离线入口并检查已跟踪文件未被修改，避免镜像预装工具影响项目的依赖解析。CI 未配置真实 GPU 集成测试。只有远端对应作业成功后，才能确认相应平台组合通过；本地 Linux 测试不能替代 Windows 验证。