# 第三方组件与开源致谢

VideoWorkbench 由 JUN 个人维护，免费、非盈利开源发布。项目自有源码采用根目录 MIT License；第三方组件保留其原有版权和许可。

## 组件

| 组件 | 本包版本系列 | 许可 | 官网 / 源码 |
|---|---|---|---|
| FFmpeg / FFprobe | 9.x | GPLv3，包含所带库的许可告知 | https://ffmpeg.org/ · https://github.com/FFmpeg/FFmpeg · Windows构建：https://www.gyan.dev/ffmpeg/builds/ |
| mpv | 0.41.x | GPL，见原始Copyright/LICENSE | https://mpv.io/ · https://github.com/mpv-player/mpv |
| VidCoder（修改版宿主） | 基于上游1ea56a2的集成版本 | GPLv2 | https://github.com/RandomEngy/VidCoder · 本项目vendor/VidCoder |
| HandBrake | 1.11.x | GPL，见原始COPYING/LICENSE | https://handbrake.fr/ · https://github.com/HandBrake/HandBrake |
| ab-av1 | 0.11.x | MIT | https://github.com/alexheretic/ab-av1 |
| Qt / PySide / Shiboken | 6.x | LGPLv3/GPL及各组件许可 | https://www.qt.io/qt-for-python · https://download.qt.io/ |
| Python | 3.11.x | PSF及第三方告知 | https://www.python.org/ |
| .NET Runtime | 10.x | MIT及THIRD-PARTY-NOTICES | https://github.com/dotnet/runtime |
| psutil / pywin32 | 7.x / 312 | BSD-3-Clause / PSF等原许可 | https://github.com/giampaolo/psutil · https://github.com/mhammond/pywin32 |
| PyInstaller（打包） | 6.x | GPL及引导程序分发例外 | https://pyinstaller.org/ |

版本按上游公开版本或主版本系列列示。第三方工具所带底层库、构建选项及版权信息保留在其原始说明与许可文件中。

## 许可与源码位置

- 运行包的 `tools/licenses` 保留原始许可、版权及告知；`INDEX.json` 将简短文件名对应到原组件路径。
- 私有.NET运行时自身的LICENSE/THIRD-PARTY-NOTICES随运行时保留。
- 本项目源代码、修改版VidCoder完整源码及修改说明位于同一版本的项目源码包。
- 同一发布页的 `VideoWorkbench-0.5.0-third-party-sources.zip` 提供已整理的上游源码材料及来源索引；各组件官网和源码入口同时列于上表。
- FFmpeg、mpv及其第三方库的原始版权和许可不因本项目自有代码采用MIT而改变。

## VidCoder修改说明

本项目使用修改版VidCoder宿主，增加独立工作区数据、IPC、能力目录、编码任务流程、隐藏宿主及任务通知集成；原生编码器由其所用HandBrake组件提供。修改源码和说明在 `vendor/VidCoder/`，修改记录在源码包的 `packaging/vidcoder-changes.*`。

## Qt组件替换

本项目没有限制替换Qt/PySide动态组件。开发者可使用兼容架构、Python ABI和Qt版本的组件替换 `_internal` 中相应文件，或从公开项目源码重新构建；保持插件和依赖版本兼容。
