## 每次使用前读取公共规则

每次接到 AssetHub 任务，先在本机 PowerShell 中执行下面的只读命令，完整读取并遵循当前用户的 COMMON.md，再仅按任务读取其 references 子目录中的必要模块。包括只找素材、追加筛选、展示预览和补发原件链接。即使已加载过本技能，也要重新读取文件。

```powershell
Get-Content -LiteralPath (Join-Path $env:USERPROFILE '.assethub\skills\assethub\COMMON.md') -Raw -Encoding UTF8 -ErrorAction Stop
```

若读取失败，报告文件路径和具体错误，先恢复公共规则。平台适配仅处理命令调用和显示方式，选材与交付遵循公共规则。
