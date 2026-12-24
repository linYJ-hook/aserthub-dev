# AssetHub Windows x64

在 Windows PowerShell 中运行 .\build.ps1 -SkillFile "C:\path\to\assethub\SKILL.md"。使用系统 .NET Framework 4.x 编译器。CLI 安装器内嵌命令行程序和 Skill，单独的 Codex 安装器只含 Skill。Skill 更新后重新构建两个安装器。将 AssetHub-CLI-Setup.exe 和 AssetHub-Codex-Setup.exe 发布至 /srv/assethub/studioLab-cli/windows/，供登录后的开发者接入页下载。发布文件未签名。

CLI 默认访问 127.0.0.1:8788。安装器从文件名末尾读取返回数量和目录选项，如 -4-assets.exe。重命名后未能识别选项时会使用默认值，可在安装窗口中修改。当前版本没有注册自动更新或卸载程序。

CLI 安装至当前用户的 LocalAppData\Programs\AssetHub\bin 并在用户 PATH 开头添加此目录。Skill 使用 CODEX_HOME 或用户目录下的 .codex。卸载时从用户 PATH 移除此目录并删除对应安装文件。若曾安装 Python CLI，移除新版目录后原命令可能重新生效。保留自定义的 Skill 和需要的备份。

1.8 新增 collect ID... [--check] [--format json|markdown]，以及 search --exclude 186,209 --distinct file|product|style。需要配套本地 API。构建时传入 -SkillFile、-WorkBuddyFile 和 -CommonFile，确保 COMMON.md 同级的 references 目录包含七个模块。三个安装包支持 --check-package 隔离自检。
