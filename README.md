# VideoWorkbench — 视频素材管理与批量压缩 / Video Asset Manager & Batch Compressor

[中文](#中文) · [English](#english)

Windows 本地视频素材管理：递归浏览、游戏录像整理、批量视频压缩与多版本画质对比。

A local video organizer for Windows: browse your video library, manage gameplay recordings, batch compress videos, and compare versions.

[下载 Windows 版 / Download for Windows](https://github.com/donaju1222-cell/VideoWorkbench/releases/latest) · [反馈问题 / Report an issue](https://github.com/donaju1222-cell/VideoWorkbench/issues)

## 中文

**从扫描、观看、压缩、对比，到保留与删除，管理视频素材的完整生命周期。**

VideoWorkbench 是一款面向 Windows 的本地视频素材管理工具，把分散在不同文件夹中的视频集中到同一个工作台，连续完成浏览、筛选、批量压缩、效果检查和素材清理。

### 适合哪些素材？

适合整理游戏录像、屏幕录制、剪辑素材和个人视频存档：从多个文件夹集中找片，批量压缩节省存储空间，对比原片与压缩版本后再决定保留或删除。

### 不用跨文件夹翻找，集中浏览所有视频

添加素材目录后，递归扫描子文件夹，通过视频墙或列表集中浏览、筛选并播放视频。无论素材按日期、游戏名称还是录制批次存放，都可以放在统一视图中管理。

### 压缩前后直接对比，再决定如何保存

直接比较原视频与压缩结果：播放检查整体观感，暂停、放大或逐帧查看细节，再结合文件体积决定保留原片、保留压缩版本，或删除不再需要的素材。

### 同一个素材的多个版本，放在一起比较

同一段视频经过多次压缩、使用不同参数或留下多个输出版本时，围绕同一个素材查看与比较，选出需要保存的版本，清理重复和冗余文件。

### 批量压缩整批素材

将目录中的视频集中加入压缩队列，统一处理整批素材，查看处理进度和任务历史，减少逐个打开文件、设置参数和提交任务的重复操作。

### 同类视频，使用平均 CRF 自动批量压缩

例如一批同款游戏的录像：先选取参照素材评估压缩参数，再使用这些参照结果的平均 CRF／共享 CRF 批量处理整组视频，减少每段视频单独寻优的重复工作。当前共享方案使用软件 x265，适合内容特征接近、格式兼容的素材；平均参数不保证每段视频具有相同画质，最终效果仍可在工作台中比较取舍。

**递归扫描 → 集中观看 → 筛选素材 → 批量压缩 → 多版本对比 → 决定保留或删除**

资料库保存导入记录、任务历史与输出结果，关闭软件后仍可继续整理。

### 下载与使用

在 [Releases](https://github.com/donaju1222-cell/VideoWorkbench/releases) 下载 `VideoWorkbench-0.5.0-win-x64.zip`，完整解压并打开 `VideoWorkbench.exe`。保留 `_internal` 和 `tools` 文件夹，无需另装 Python、FFmpeg 或 .NET SDK。普通用户只需运行包。

默认资料库：`%LOCALAPPDATA%/VideoWorkbench/library-v1`。关闭软件后再备份资料库。旧实验库不自动迁移，首次使用需重新导入媒体目录。视频墙在部分窗口尺寸下可能有列数或留白偏差，可切换列表视图。

由 **JUN** 个人维护，免费、非盈利开源发布。素材在本地处理，无需上传私人视频。反馈请使用 [Issues](https://github.com/donaju1222-cell/VideoWorkbench/issues)。联系：donaju1222@gmail.com。

## English

**Manage the full lifecycle of your video footage—from discovery and playback to compression, comparison, and deciding what to keep or delete.**

VideoWorkbench is a local video asset manager for Windows. It brings videos scattered across folders into one workspace, connecting browsing, selection, batch compression, quality checks, and cleanup.

### Who is it for?

Organize gameplay recordings, screen recordings, editing footage, and personal video archives. Find clips across folders, reduce storage use with batch video compression, and compare original and compressed versions before choosing what to keep.

### Browse your videos without jumping between folders

Add your footage folders and scan their subfolders recursively. Browse, filter, and play videos in a unified video wall or list, whether your files are organized by date, game, or recording session.

### Compare before and after compression, then decide what to keep

Compare an original video with its compressed output. Play them to judge the overall result, or pause, zoom in, and inspect individual frames. Consider both visual quality and file size before keeping the original, retaining a compressed version, or deleting footage you no longer need.

### Compare multiple versions of the same video

Keep track of repeated encodes and alternative settings around the same source footage. Compare the resulting versions, choose the ones you want to retain, and clean up redundant copies.

### Compress an entire batch

Queue videos from your folders for batch processing, track progress, and review task history—without opening and configuring each file separately.

### Use an average CRF for similar footage

For a batch of recordings from the same game, select reference videos, evaluate their compression settings, and apply the average reference CRF as a shared setting across the batch. This reduces repeated per-video quality searches. The current shared-CRF workflow uses software x265 and is intended for similar footage with compatible formats. A shared CRF does not guarantee identical quality for every video; compare the results and decide which versions to retain.

**Scan recursively → Watch in one place → Select footage → Compress in batches → Compare versions → Keep or delete**

The library retains imported records, task history, and output records so you can resume organizing your footage after restarting the app.

### Download and run

Download `VideoWorkbench-0.5.0-win-x64.zip` from [Releases](https://github.com/donaju1222-cell/VideoWorkbench/releases), extract the complete archive, and run `VideoWorkbench.exe`. Keep the `_internal` and `tools` folders. No separate Python, FFmpeg, or .NET SDK installation is required. Regular users only need the Windows runtime archive.

Library location: `%LOCALAPPDATA%/VideoWorkbench/library-v1`. Close the app before backing up the library. Old experimental databases are not migrated automatically; reimport your media folders on first use. Some window sizes may produce imperfect video-wall column spacing; list view is available as an alternative.

Maintained independently by **JUN**, released free of charge as a non-profit open-source project. Your footage is processed locally and does not need to be uploaded. Report problems through [Issues](https://github.com/donaju1222-cell/VideoWorkbench/issues). Contact: donaju1222@gmail.com.

## Build / 构建

Windows x64, Python 3.11. Install `packaging/requirements-release-lock.txt` in a virtual environment, then `pip install -e . --no-deps`. Restore native tools from the matching runtime ZIP with `python scripts/restore_dependencies.py --bundle <runtime.zip>`. Run `run-dev.cmd` for an isolated development library; build with `python scripts/prepare_release.py`.

## License / 许可证

Self-authored project code is MIT. Third-party components retain their own licenses and copyrights. See `LICENSE`, `docs/release/THIRD_PARTY_NOTICES.md` in the source tree, and `THIRD_PARTY_NOTICES.md` / `tools/licenses` in the runtime bundle. Modified VidCoder source and modification notes are included under `vendor/VidCoder/`. Project source and collected third-party source materials accompany the release.

项目自有源码采用 MIT；第三方组件保留原有许可和版权。许可说明见上述文件，修改版 VidCoder 源码及修改说明位于 `vendor/VidCoder/`。发布页同时提供项目源码和已整理的第三方源码材料。
