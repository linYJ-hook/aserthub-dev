# AssetHub CLI

新版 search 默认使用 auto。输入 `assethub tags summary --json` 查看字段，按需用 `categories --q 衬衫`、`attributes --category-gid GID` 或 `observed --label 风格` 分页查询。分类可加 --descendants，属性用 --attributes 属性GID=值GID，偏好用 --prefer color=蓝色。用 --cursor 延续相同查询，游标在当前服务进程保留最多五分钟。--strict 隐藏疑似与参考项。--mode exact 仅查结构化条件，--mode registered 仅查已登记同款。旧版入口用 --mode legacy。

默认不外发。冷查询需明确授权后加 --allow-external 才能发送检索短语或去除元数据的参考图，可能计费。检查 degraded、items、suspected、references 和 missing。仅语义或参考图查询请看 references。保持旧版安装的自定义规则时，先核对版本；明确升级共享规则可用 Skill 包内 install-skill.ps1 -Upgrade -UpgradeRules，会逐文件备份差异。

Windows 首选从 [本机开发者接入页](http://127.0.0.1:8282/connect) 下载 AssetHub CLI 安装器。它把独立的 assethub.exe 安装到当前用户的 `%LOCALAPPDATA%\Programs\AssetHub\bin` 并更新用户 PATH，可同时安装 Codex Skill。它依赖 Windows 的 .NET Framework 环境，无需安装 Python。首次安装后打开新终端验证。

Python ZIP 版可直接用 Python 3.10 或以上版本运行 assethub.py。ZIP 中的 install.ps1 为用户目录的 Python 3.13 提供命令安装，要求该 Python 的 Scripts 目录在 PATH 中。两种 CLI 都访问本机 127.0.0.1:8788。先启动 AssetHub，再调用 CLI。

查看原件时，CLI 使用本机 API 返回的已登记共享盘根目录。设置 ASSETHUB_SHARE_ROOT 后可额外限定本机允许读取的共享来源。`assethub open 100108 --dry-run --json` 检查原件可读性，无需打开窗口。

```powershell
assethub health --json
assethub tags list --json
assethub search --type image --item 牛仔裤 --color 蓝色 --fit 阔腿 --json
assethub search --type video --wear "item=衬衫,color=白色" --wear "item=牛仔裤,color=蓝色" --json
assethub get 17 --json
assethub preview 17 --output ./preview --json
assethub download 17 --output ./assets --json
```

--output 为目录。若路径已存在且内容相同，返回 unchanged。不同内容报错，不覆盖。查询为空时 total 为 0，调用失败时退出码非零。管道读取中文 JSON 时将 PowerShell 的 [Console]::OutputEncoding 设为 [Text.Encoding]::UTF8。

## 商品型号和视频服饰

`assethub search --query "白底平铺的黑色格纹衬衫" --json` 可组合受控中文词。超出字典的部分保留本地关键词匹配。明确筛选单品品牌和可见型号时用 `assethub search --type video --scope outfit --label-brand NIKE --model-number AJ1 --json`。只有型号、没有安全向量短语时使用结构化检索并报告降级。局部证据与穿戴对象分别返回 matched_observations 和 matched_wearables。
