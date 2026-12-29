# VideoWorkbench 0.5.0

## 中文

本地视频素材的全周期管理：递归扫描文件夹并集中观看、批量压缩、压缩前后及同一素材多版本对比，再决定保留或删除。针对同款游戏等相似素材，可选择参照视频，使用平均 CRF／共享 CRF（软件 x265）批量自动压缩。

个人维护，免费、非盈利开源发布。Windows x64 完整解压即可运行，无需另装 Python、FFmpeg 或 .NET SDK。功能介绍与使用方式见仓库中英双语 README。

## English

Manage the full lifecycle of local video footage: scan folders recursively, browse and watch in one workspace, compress in batches, compare originals with compressed outputs and alternative versions, then decide what to keep or delete. For similar footage such as recordings from the same game, select reference videos and use their average CRF as a shared setting for batch compression (software x265).

An independently maintained, free, non-profit open-source release for Windows x64. Extract the complete runtime archive and run the app; no separate Python, FFmpeg, or .NET SDK installation is required. See the bilingual repository README for features and usage.

## Downloads / 下载

- `VideoWorkbench-0.5.0-win-x64.zip` — Windows app / 完整运行包
- `VideoWorkbench-0.5.0-source.zip` — Project source / 项目源码
- `VideoWorkbench-0.5.0-third-party-sources.zip` — Collected upstream sources / 上游源码材料
- `SHA256SUMS.txt` — Checksums / 校验文件

## Notes / 已知事项

Core validation covers import/analysis, playback, manual/automatic encoding, output playback and restart persistence. Other features improve through community feedback. Some video-wall sizes may have imperfect column spacing; use list view if needed. Hardware encoding depends on hardware/drivers. A shared CRF does not guarantee identical quality across videos. The Windows executable is currently unsigned.

主要验证导入分析、播放、手动/自动编码、输出回读和重启恢复；其他功能通过社区反馈迭代。部分窗口尺寸下视频墙可能有列数/留白偏差，可切换列表。硬件编码依赖设备与驱动；平均 CRF 不保证每段素材画质相同。Windows 程序当前未做代码签名。

Author / 作者：JUN · donaju1222@gmail.com。Self-authored code: MIT; third-party licenses are preserved. 自有代码 MIT，第三方组件保留原许可。
