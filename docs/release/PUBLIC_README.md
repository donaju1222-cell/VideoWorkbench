# VideoWorkbench

Windows 视频素材管理、播放、比较与压缩工作台。

由 **JUN** 以个人身份维护，免费、非盈利开源发布。联系：[donaju1222@gmail.com](mailto:donaju1222@gmail.com)。

## 下载与运行

在 [GitHub Releases](https://github.com/donaju1222-cell/VideoWorkbench/releases) 下载 `VideoWorkbench-0.5.0-win-x64.zip`，完整解压后运行 `VideoWorkbench.exe`。

保留同目录的 `_internal` 和 `tools`。普通使用无需安装 Python、FFmpeg 或 .NET SDK，也无需手填 FFmpeg 路径。源码和第三方源码归档供开发者使用，普通用户只需运行包。

## 主要功能

- 视频/文件夹导入、分析、缩略图及持久资料库。
- 列表与视频墙浏览、播放和画质比较。
- 手动编码、自动省空间压缩、队列及任务历史。
- 工具路径迁移恢复，以及失败素材重新分析。

## 数据与问题反馈

默认资料库位于 `%LOCALAPPDATA%/VideoWorkbench/library-v1`。关闭软件后再备份资料库。旧实验库不自动迁移，首次使用需要重新导入媒体目录。

本版主要验证导入分析、播放、手动/自动编码、输出回读和重启恢复。其他功能通过社区反馈迭代；视频墙在部分窗口尺寸下可能有列数或留白偏差，可切换列表视图。

请在 [Issues](https://github.com/donaju1222-cell/VideoWorkbench/issues) 提供版本、操作步骤、预期/实际结果及错误文字，避免公开私人媒体和数据库。

## 从源码运行与构建

Windows x64、Python 3.11。创建虚拟环境后安装 `packaging/requirements-release-lock.txt`，再安装本项目：`pip install -e . --no-deps`。

下载同一版本的完整运行 ZIP，执行 `python scripts/restore_dependencies.py --bundle <运行包.zip>` 恢复原生工具。使用 `run-dev.cmd` 启动独立开发资料库；执行 `python scripts/prepare_release.py` 构建运行目录。修改原生 VidCoder 时使用其源码和 .NET 10 SDK，见 `vendor/VidCoder/WORKBENCH-MODIFICATIONS.md`。

## 许可证与致谢

项目自有源码采用 [MIT](LICENSE)。VidCoder、HandBrake、FFmpeg、mpv、Qt 等第三方组件保留各自许可与版权，见 [第三方声明](docs/release/THIRD_PARTY_NOTICES.md)；运行包中同名声明位于根目录，原始许可文件在 `tools/licenses`。发布页同时提供项目源码及已整理的第三方源码归档。
