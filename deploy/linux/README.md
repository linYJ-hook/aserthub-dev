# Linux 服务模板

这里保存从 API 和 AI 源码目录移出的 systemd 文件。模板已切换到项目根目录的共享 .venv 和新的包入口。模板中的 mariadb.service 属于原 Linux 部署约定。本次运行验证针对 Windows 实例，其数据库已确认是 MySQL。部署到 Linux 前请按实际数据库服务单元、运行目录和虚拟环境修改模板。
