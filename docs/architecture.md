# AssetHub 后端与前端目录约定

## Python 后端的组织方式

Python Packaging User Guide 的 src 布局把可导入代码放在 src 下，使测试和命令通过安装后的包加载。Django 用一个项目管理多个业务应用，Flask 用 Blueprint 组织功能，FastAPI 用 APIRouter 组合路由。这些都是 Python 项目的常见做法。目录以内聚的功能和模块职责来划分。

| 后端目录 | 职责 |
| --- | --- |
| http | 路由、请求校验、访问边界及 HTTP 响应 |
| search、catalog | 检索排序、去重、素材查询和搜索索引 |
| ingest、media | 准入、共享盘来源、预览和媒体格式 |
| analysis、providers、index | 商品分析、模型客户端、向量和写回 |
| queue、operations | Celery 任务、扫描断点、配置、预算和观测 |
| storage、maintenance | 数据库连接、任务持久化、迁移和维护命令 |

所有模块位于 src/assethub_backend。模块较大时，在对应功能内进一步拆路由、业务函数和数据访问。路由调用业务函数，Celery 可直接复用业务函数。数据库连接和对外 SDK 放在负责该资源的模块。已有路由内的 SQL 随功能演进逐步迁出。

参考 [Python Packaging 的 src 布局](https://packaging.python.org/en/latest/discussions/src-layout-vs-flat-layout/)、[Django 的项目与应用](https://docs.djangoproject.com/en/5.2/intro/tutorial01/)、[Flask Blueprint](https://flask.palletsprojects.com/en/stable/blueprints/)、[FastAPI 多文件组织](https://fastapi.tiangolo.com/tutorial/bigger-applications/) 和 [FastAPI 社区的领域分包示例](https://github.com/zhanymkanov/fastapi-best-practices#project-structure)。

Windows 的网页和 CLI 入口监听 8282 和 8788，共用一个应用入口和一个 Python 环境。检索、图片准入和任务查询直接调用 Python 函数。批量入库、分析和索引继续由 Celery worker 异步执行，Beat 调度。运维状态从 GET /api/v1/health/workers 查看。Linux 部署升级时应停止并禁用之前安装的独立 studiolab-ai.service，再重启 API 和网页。Linux 模板未在当前主机运行验证。

## 前端独立后的目录约定

现有页面、CSS 和 JavaScript 在 web，由 FastAPI 返回。素材页还由后端注入标签字典。将来可以在同一仓库加 studioLab-web，作为独立构建的前端项目。

| 建议目录 | 内容 |
| --- | --- |
| src/app | 应用入口、路由和全局布局 |
| src/features/library | 素材列表、搜索、筛选和预览 |
| src/features/imports | 入库、目录和任务进度 |
| src/features/settings | 系统配置 |
| src/features/connect | CLI 和 Codex 接入 |
| src/shared | 公用组件、API 客户端和通用类型 |
| tests | 检索、预览、预检、失败反馈等页面流程 |

功能内部按实际需要放页面、组件、请求和类型。统一 API 客户端处理请求、错误和取消，业务状态留在对应功能。先把页面注入的标签数据改为从既有接口获取，再逐页迁移。开发可用 Vite 代理 API，生产可由同一域名反代两个服务。这样可以延用本机访问和同源校验。将来若开放跨域或非本机访问，需要一起调整认证与部署边界。

[Bulletproof React 的功能分包](https://github.com/alan2207/bulletproof-react/blob/master/docs/project-structure.md)、[Vite 的后端集成](https://vite.dev/guide/backend-integration.html) 和 [Vite 开发代理](https://vite.dev/config/server-options.html#server-proxy) 可作为参考。现阶段目录约定可用于现有 JavaScript，是否引入 React 和 TypeScript 由页面复杂度决定。
