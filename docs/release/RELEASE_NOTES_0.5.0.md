# VideoWorkbench 0.5.0

JUN个人维护，免费、非盈利开源发布。Windows x64完整解压即可运行，无需另装Python、FFmpeg或.NET SDK。

## 本版功能

- 视频和文件夹导入、分析与缩略图，持久资料库及重开恢复。
- 列表、视频墙、播放、画质比较及成果回读。
- 手动编码、自动省空间压缩、任务队列、历史和去重。
- 随包工具相对路径定位，旧发行路径恢复，失败素材显式重新分析。
- 完整运行依赖和第三方许可随包，项目源码及第三方源码材料单独提供。

## 下载

- 普通用户：VideoWorkbench-0.5.0-win-x64.zip。
- 开发者：VideoWorkbench-0.5.0-source.zip。
- 第三方源码材料：VideoWorkbench-0.5.0-third-party-sources.zip。
- 校验：SHA256SUMS.txt。

## 验证范围与已知事项

主要验证导入分析、播放、手动/自动编码、输出回读和重开恢复；其余功能通过用户反馈迭代。视频墙在部分窗口宽度或缩放条件下可能有列数/留白偏差，可切换列表视图。

硬件编码能力取决于硬件与驱动。重复任务默认去重，需要重做历史任务时使用“允许重复压缩”。旧实验库不自动迁移；关闭软件后再备份当前资料库。Windows程序当前未做代码签名。

源代码中自有部分采用MIT，第三方组件保留原许可，详见THIRD_PARTY_NOTICES.md。反馈：https://github.com/donaju1222-cell/VideoWorkbench/issues 。
