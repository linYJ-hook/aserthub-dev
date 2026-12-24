# AssetHub

企业内部素材库，支持共享盘增量入库、图片和视频打标、结构化筛选、以图搜图、视频关键帧检索和原件路径交付。

| 目录 | 功能 |
| --- | --- |
| [studioLab-api](studioLab-api) | FastAPI、网页、共享来源校验、MariaDB 表结构 |
| [studioLab-ai](studioLab-ai) | 北京百炼视觉分析、Qdrant 向量检索、Celery 后台任务 |
| [studioLab-cli](studioLab-cli) | Python CLI、Windows 客户端与安装器源码 |
| [studioLab-skill](studioLab-skill) | Codex 和 WorkBuddy 的 Skill、操作说明及安装脚本 |

## 开发与测试

使用 Python 3.12 和 uv。保留四个目录的名称和同级布局，批量任务和开发者接入页按相对位置加载相邻模块。

```bash
for project in studioLab-api studioLab-ai; do
  (cd "$project" && uv sync --frozen && uv run --frozen python -m unittest discover)
done
(cd studioLab-cli && python3 -m unittest discover)
```

## 部署约定

本仓库只包含源码和服务模板。运行数据、模型缓存、共享盘凭据、管理入口、Windows 二进制文件及主机私有配置均未纳入版本控制。服务单元采用现有主机的路径，部署到其他主机时需相应调整。

- Linux 根目录为 `/srv/assethub`，服务单元使用各自的 `.venv-python29`。需要 MariaDB、Redis、Qdrant、FFmpeg、ImageMagick 和 ExifTool。
- 使用 [schema.sql](studioLab-api/schema.sql) 初始化 MariaDB，数据库连接参数由服务账户从 `/etc/assethub-native.json` 读取。将 asset_storage 的 1 号来源配置为实际 UNC 根目录和 Linux 只读挂载点 `/mnt/assethub-materials`。Windows 客户端环境变量 `ASSETHUB_SHARE_ROOT` 应与 UNC 根目录一致。
- 百炼网关和 worker 从主机环境读取配置与凭据。Qdrant 使用名为 visual 的 1024 维向量。管理密钥及网关认证令牌须在主机上单独配置，禁止提交到仓库。
- 网页默认监听 127.0.0.1 的 8282 端口，API 使用 8788，内部模型网关使用 8787。入口路径为 `/library`、`/imports`、`/connect` 和 `/health`。网页管理需要本机授权。
- Windows 安装包需用 [构建脚本](studioLab-cli/windows/build.ps1) 在 Windows 上生成，再放到 CLI 的 windows 目录供接入页下载。

参阅 [批量入库说明](studioLab-api/BATCH-IMPORT.md)、[CLI 文档](studioLab-cli/README.md) 和 [Skill 文档](studioLab-skill/README.md)。
