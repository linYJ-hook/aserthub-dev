# studioLab-cli

Windows 运行 install.ps1，将两个命令文件安装到用户 Python 3.13 的 Scripts 目录。该目录应已包含在 PATH 中。也可直接用 Python 3.10+ 运行 assethub.py。仅使用标准库，访问本机 127.0.0.1:8788。首次连接被拒绝时尝试唤醒 AssetHub WSL，保持 180 秒并在启动期间重连。发行版内需已启用 studiolab-api 服务。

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
