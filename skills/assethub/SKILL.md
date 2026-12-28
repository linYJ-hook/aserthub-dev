---
name: assethub
description: 从本机 AssetHub 商品和穿搭素材库检索、预览和获取共享原件路径已有图片或视频。当用户要求调用 AssetHub、从素材库选片、寻找可复用的服饰图片或拍摄镜头时使用。仅讨论穿搭或编写文案时无需调用。
---

# AssetHub 选材

在 Windows 项目工作目录执行 assethub。找不到命令时先试用 `& "$env:LOCALAPPDATA\Programs\AssetHub\bin\assethub.exe"`。使用 Python ZIP 版时，可试用 `& "$env:LOCALAPPDATA\Programs\Python\Python313\Scripts\assethub.cmd"`。API 仅在本机运行。连接失败时检查 `assethub health --json` 和 Windows 本机 API 和配置指向的数据库服务状态，报告阻塞原因。

使用 2.2 公共规则与对应 CLI。按服务端分组交付，不运行旧 quick.ps1 或自动看图核验。

## 每次使用前读取公共规则

每次接到 AssetHub 任务，先在本机 PowerShell 中执行下面的只读命令，完整读取并遵循当前用户的 COMMON.md，再仅按任务读取其 references 子目录中的必要模块。包括只找素材、追加筛选、展示预览和补发原件链接。即使已加载过本技能，也要重新读取文件。

```powershell
Get-Content -LiteralPath (Join-Path $env:USERPROFILE '.assethub\skills\assethub\COMMON.md') -Raw -Encoding UTF8 -ErrorAction Stop
```

若读取失败，报告文件路径和具体错误，先恢复公共规则。平台适配仅处理命令调用和显示方式，选材与交付遵循公共规则。
