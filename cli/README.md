# AssetHub CLI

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
