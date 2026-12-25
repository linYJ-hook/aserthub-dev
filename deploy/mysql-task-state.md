# 应用状态迁移到 MySQL

当前验收为 Windows 本机，数据库查询确认 MySQL Community Server 8.0.27，应用表使用 InnoDB。素材库 SQL 连接复用现有配置。迁移脚本使用现有授权完成表创建，并给应用账户授予新表的读写权限。应用启动时沿用普通账户。

| 旧 SQLite 文件 | MySQL 内容 | 已验证行数 |
| --- | --- | ---: |
| native-jobs.db | ah_task_*，任务、目录、断点和旧扫描记录 | 22,703 |
| usage.db | ah_billing_calls，费用和预算预留 | 148 |
| ingest-events.db | ah_ingest_events，入库事件 | 2,383 |
| model-rate.db | ah_rate_calls 和 ah_rate_cooldown，限流状态 | 9 |
| preview-fingerprints.db | ah_preview_canonical，预览指纹 | 65 |

迁移以服务停止时的 SQLite 快照为输入，保留标识、文本、状态和时间值，逐表比较完整行内容。新表使用独立名称，原有素材表未迁移。Celery Beat 的 beat.db 属于调度器内部状态，继续由 Celery 本机管理。旧 SQLite 文件留作快照来源，SQLite 连接仍用于隔离测试和未切换的部署。

## 安装和恢复

在准备迁移旧实例时先停止 AssetHub 进程，确认自动任务没有运行。暂停状态和待处理清单可随任务库一起复制。使用具有创建表和授权权限的连接执行 `.venv\Scripts\python.exe -X utf8 -m assethub_backend.maintenance.migrate_task_state --workers-stopped`。脚本在本机 AI 数据目录备份 SQLite，核对表内容后登记迁移版本。当前实例备份目录为 `sqlite-backup-20261225-101248-132445`。

在启用前，用应用普通账户核对任务列表、账本和入库日志。AI 数据目录的 `mysql-state-v1` 文件启用 MySQL，随后使用 `windows.ps1 start` 启动。当前实例已启用。旧快照已与启用前的数据做过二次比较。

切换后 MySQL 是当前应用状态的来源。SQLite 快照记录迁移时的状态。后续若已产生新任务、断点或计费记录，应先备份 MySQL 并合并切换后的数据，再考虑恢复旧程序和旧数据库。直接切回 SQLite 会回到旧进度。应用表与素材表应一起备份。

## 服务与目录

API 提供网页、检索和素材访问，直接调用 AI 业务。Celery worker 和 Beat 独立处理分析、索引及调度。各进程共用项目根目录的 Python 3.12 环境。业务代码按 Python 包分组，共用入库、媒体和数据库基础模块。

| 目录 | 内容 |
| --- | --- |
| tests/api | API 单元测试 |
| tests/ai | AI 和任务单元测试 |
| deploy/linux | 原有 Linux 服务模板，未在本轮运行 |
| reports/engineering | 工程审查与实验记录 |
