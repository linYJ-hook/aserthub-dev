# AssetHub 公共技能

同一 Windows 用户下，所有入口每次选材前都读取 `%USERPROFILE%\.assethub\skills\assethub\COMMON.md`。通用规则维护在这一份 UTF-8 文件，专项细节维护在同目录 references 下的七个模块中。无需常驻服务。已缓存旧技能的客户端，首次切换后可重开会话。

各平台的 SKILL.md 保留自己的元数据、启动和显示方式。改平台行为时只改对应入口，不要把通用规则复制进去。目标智能体必须能运行本地 PowerShell 或直接读取这个共享文件。没有本机读取能力的客户端需单独适配。

## 新增智能体

在本目录打开 PowerShell，将示例中的目录换成智能体实际的 skills 根目录。

```powershell
.\Add-Agent.ps1 -SkillsRoot "$env:USERPROFILE\.example\skills"
```

这会生成 skills\assethub\SKILL.md。自定义适配时先复制 adapter.example.md，保留 name 和 description，再通过 -Adapter 指定自己的文件。脚本自动附加公共规则读取说明。有不同的入口时默认停止，确认需要替换后加 -Upgrade，会备份旧入口。

## 安装和测试

源码仓库中的 COMMON.md 是新用户首次安装的默认规则快照。安装时仅自动迁移已识别的未定制 1.7 版，保留其他自定义内容。打包时如需发布更新的默认规则，请检查内容后通过 build.ps1 的 -CommonFile 指定要随包发布的版本。本地修改不会自动分发给其他电脑。
在源码目录中执行 pwsh -NoProfile -File ./test-sync.ps1，使用独立模拟用户验证多入口读取和重装。


## 1.8 选材与评测

- 批量获取图片、视频预览和原件链接用 `assethub collect 316 329 --json`。加 `--format markdown` 直接生成草稿。加 `--check` 读取原件首字节并核对大小，不打开窗口。原件不下载。遇到不可用编号检查每项状态。
- 连续选材用 `assethub search --scope product --composition 单品 --item T恤 --exclude 186,209 --distinct product --json`。file 按库编号，product 按款色，style 跨色。来源线索与结构不足时会保留，需核对预览。会话历史由智能体显式传入，CLI 不保存用户历史。
- 执行 `pwsh -NoProfile -File ./evaluate.ps1 -CheckShare -Report ./results.json` 测试当前 CLI。用 -Cli 指向另一客户端，比较每项耗时、调用次数和结果。评测依赖本机样本编号，图库变化后先核对样本。脚本不会自动登录或启动聊天客户端。
- 人工复查任一平台的实际回答时，将原始 Markdown 文本作为 -Markdown 参数，将该批次 collect --json 经 ConvertFrom-Json 解析的对象作为 -Manifest 参数传给 check-delivery.ps1。检查器核对编号、每张图与每份视频拼图的 URL、原件目标地址，报告缺失项。样式与视觉内容仍需目视确认。


## 分发方式

本机用户可从 [开发者接入](http://127.0.0.1:8282/connect) 下载 Codex 或 WorkBuddy 安装器。ZIP 备用包解压后运行 install-skill.ps1，WorkBuddy 加 `-WorkBuddy`。当前 ZIP 还包含共享规则安装流程，向其他客户端分发原生技能包时需要把平台入口和相关规则一起打包。

Codex 支持从指定 GitHub 仓库安装技能。WorkBuddy 支持在技能页上传本地技能包。若将来发布在线版本，使用固定版本地址，检查技能包包含所需的引用文件。未验证接收特定技能 URL 的官方 App 唤起协议，继续使用下载和手动导入入口。

- [Codex 技能文档](https://developers.openai.com/codex/skills/)
- [GitHub CLI 技能安装](https://cli.github.com/manual/gh_skill_install)
- [WorkBuddy 技能导入](https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Skills-Market)
