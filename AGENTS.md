# AssetHub 工程规范

## 项目边界

本机素材库服务于运营找商品、找同款和连续换款。保持本机免登录管理及回环访问限制。不得把服务暴露到公网。共享盘离线时使用本地样本和模拟依赖。测试默认不上传素材、不调用付费模型、不写真实共享盘。

- 后端源码统一位于 src/assethub_backend，按功能分包，采用 Python Packaging 的 src 布局。网页资源位于 web，由 FastAPI 提供。主 API 入口为 assethub_backend.http.app，在进程内调用 AI 业务。Celery 独立运行，入口为 assethub_backend.queue.celery_tasks。共用根目录 Python 环境，使用完整包名导入。分层与前端约定见 docs/architecture.md。
- cli 提供运营命令行。skills 保存 Codex 使用指引。修改接口需检查网页、CLI 和技能说明兼容性。
- 当前 Windows 实例已核实为 MySQL Community Server 8.0.27，使用 InnoDB。素材、检索索引和应用任务状态均保存在 MySQL。Redis 和 Celery 负责调度，Qdrant 保存向量。SQLite 旧文件和 Celery Beat 调度文件保留。其他主机需以服务端 VERSION()、@@version_comment 及表引擎查询为准。跨存储操作明确提交顺序、幂等标识和恢复措施。

## 本机运行与验证

在 Windows PowerShell 项目根目录执行 `.\windows.ps1 start`，网页为 http://127.0.0.1:8282/library ，查询接口使用 8788。队列状态见 `/api/v1/health/workers`。停止用 `.\windows.ps1 stop`。重启前确认无正在处理的任务。依赖及安装参考 README.md 和 windows.ps1。

使用根目录 `.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s` 分别指定 tests/api、tests/ai 和 cli。确保 ImageMagick 和 ExifTool 已加入 PATH。改动跨服务时跑三套测试。发行打包和异机部署步骤待单独验证。

检索基准见 reports/retrieval/结果.md。固定样本适用时在根目录执行 `python -X utf8 reports/retrieval/evaluate.py new_run`，用 compare.py 对比同批样本。区分检索接口、CLI 完整流程和原件打开时间。检索试验可用 `.\reports\retrieval\switch.ps1 legacy` 回退，trial 恢复。此开关仅影响检索试验。

## 本地工程验证

- 在项目根目录运行 `.venv\Scripts\python.exe -X utf8 reports/engineering/probe.py` 验证连接池和向量翻页。运行 `.venv\Scripts\python.exe -X utf8 reports/engineering/check_scale.py` 检查临时目录增量和本机混合查询。后者需要本机服务和至少 10 张已建向量的素材。
- 手动入库默认快速增量。扫描按来源和所选子目录持久化目录待办和文件进度，新批次放到所选目录的直接下一层。旧批次发生变更时选中对应子目录逐文件核对。预检不推进正式入库断点。
- 入库发布中断后，启动时核对 .publishing 中的标记。未提交目录保留到媒体根目录的 .recovery 下，人工核实前不得清理。多机写入前需重做跨主机协调。
- 工程变更、验证边界和恢复方式见 reports/engineering/整改.md。

## Code Review Rules

- 常驻 API 和各 worker 分进程预算数据库连接。检查并发上限、等待超时、断线重连、事务回滚和关闭。数据库连接由 src/assethub_backend/storage/resources_local.py 统一管理，每进程最多 8 个。入库用同机跨进程文件锁按内容串行化。GET_LOCK 属于会话锁，禁止将仍持锁的连接放回池中。避免长事务包含模型请求和转码。
- 数据库优先过滤和分页。检查执行计划、每请求连接及查询次数、峰值内存。向量分页以原始页判断后续数据，验证过滤、同分、跨页、删除及版本过期。普通搜索保留精确总数约定。
- 保持单品准入和主商品判断，覆盖尺码表、多商品、穿搭及小面积陪衬。区别同款、同色、相似和同来源。无证据不强制合并。水印不降权，不针对固定素材编号写算法。
- 批任务验证并发配置、取消、重试、重复提交、断网和异常恢复。保护原件、已有标签和历史任务。迁移及回填先明确备份、验证和回退路径。
- 校验文件、来源根目录和本机访问边界。日志、测试样本和报告不保存令牌、凭据及敏感原始路径。
- 功能改动补回归测试。性能改动记录前后中位数、P95、样本规模、并发和正确性。报告未覆盖的共享盘、模型及规模边界。
