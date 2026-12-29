# VideoWorkbench 0.5.0 使用说明

作者：JUN。个人维护，免费、非盈利开源发布。联系：donaju1222@gmail.com。

完整解压Windows x64运行包，双击VideoWorkbench.exe。保留_internal和tools；无需另装Python、FFmpeg或.NET SDK。

在素材中心导入视频或文件夹，等待分析与缩略图完成。随包FFmpeg/FFprobe自动定位；选中失败素材后右键“重新分析失败项”可以重试。

手动/自动压缩前核对输出目录及所选素材。历史完成任务默认去重；确需再次压缩时使用现有“允许重复压缩”选项。硬件编码能力取决于设备与驱动，可选择软件x264。

资料库位于%LOCALAPPDATA%/VideoWorkbench/library-v1。关闭程序后再备份，不复制正在写入的SQLite。旧实验库不自动迁移，首次使用重新导入媒体目录。

普通用户只需完整运行包。源码及第三方源码归档供查看、修改和重新构建。第三方许可、出处和源码入口见THIRD_PARTY_NOTICES.md。

问题反馈：https://github.com/donaju1222-cell/VideoWorkbench/issues 。提供版本、步骤及错误文字，避免上传私人媒体或数据库。
