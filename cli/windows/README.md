# AssetHub Windows 安装器

在项目根目录执行 `pwsh -NoProfile -File cli/windows/build.ps1`。构建使用 Windows .NET Framework 4.x 编译器，默认从根目录的 skills 读取平台入口、共享规则和参考文件。可用 -SkillFile、-WorkBuddyFile 和 -CommonFile 指定自定义源。

构建会在 cli/windows 生成 CLI、Codex 和 WorkBuddy 的三个安装器。CLI 安装器包含命令行程序及可选的 Codex Skill。Codex 和 WorkBuddy 安装器分别安装对应技能。开发者接入页从该目录提供下载。技能改动后重新构建对应安装器。安装器未签名。


构建后，在运行中的 AssetHub 实例前执行 `.venv\Scripts\python.exe -X utf8 reports/engineering/check_delivery_windows.py`。脚本下载三个安装器并调用临时用户目录的安装检查模式，复测重装和 Codex 发现，并对本机样本走完两种 CLI 的检索、预览和原件校验。原件检查要求当前账号能读取共享来源。临时安装不修改实际用户 PATH。
