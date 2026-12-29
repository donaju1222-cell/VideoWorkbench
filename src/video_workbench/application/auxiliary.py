"""Private cancellable processes for preview/prediction, never queue jobs."""
import json
import os
import shutil
import tempfile
from pathlib import Path
from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, Signal
from video_workbench.adapters.compression import command


def stamp(path):
    p = Path(path).resolve(); s = p.stat()
    return str(p), s.st_size, s.st_mtime_ns


def video_filters(params):
    filters = []
    resolution = params.get('resolution', '原始')
    if resolution != '原始':
        if resolution not in ('3840x2160', '1920x1080', '1280x720'):
            raise ValueError('不支持的分辨率')
        w, h = resolution.split('x')
        if params.get('resolution_mode', '限制最大分辨率') == '限制最大分辨率':
            w, h = f"'min(iw,{w})'", f"'min(ih,{h})'"
        filters.append(f'scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2')
    fps = params.get('fps', '原始')
    if fps != '原始':
        if str(fps) not in ('24', '25', '30', '60'): raise ValueError('不支持的帧率')
        filters.append('fps=' + str(fps))
    return ','.join(filters)


def prediction_text(data):
    return (f"预计视频部分 {data['predicted_encode_size']/1048576:.2f} MiB · "
            f"预计编码 {data['predicted_encode_seconds']:.1f} 秒\n"
            '不含音轨、字幕和封装；不是最终文件大小。时间不含搜索、验证和保存。')


def json_events(text):
    for line in text.splitlines():
        try:
            value = json.loads(line)
            if isinstance(value, dict): yield value
        except ValueError: pass


class PrivateProcess(QObject):
    done = Signal(int, str)
    output = Signal(str)

    def __init__(self, root, ffmpeg, parent=None):
        super().__init__(parent)
        Path(root).mkdir(parents=True, exist_ok=True)
        self.directory = Path(tempfile.mkdtemp(prefix='session-', dir=root))
        self.ffmpeg = ffmpeg; self.proc = None; self.handle = None
        self.text = ''; self.cancelled = False

    def start(self, args):
        if self.proc:self.proc.deleteLater()
        self.text = ''; self.proc = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        ff = shutil.which(self.ffmpeg)
        if ff: env.insert('PATH', str(Path(ff).parent) + os.pathsep + env.value('PATH'))
        self.proc.setProcessEnvironment(env)
        self.proc.setWorkingDirectory(str(self.directory))
        self.proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.proc.readyReadStandardOutput.connect(self.read)
        self.proc.started.connect(self.contain)
        self.proc.finished.connect(self.finished)
        self.proc.errorOccurred.connect(self.error)
        self.proc.start(str(args[0]), [str(a) for a in args[1:]])

    def contain(self):
        if os.name != 'nt': return
        try:
            import win32job, win32api, win32con
            self.handle = win32job.CreateJobObject(None, '')
            info = win32job.QueryInformationJobObject(self.handle, win32job.JobObjectExtendedLimitInformation)
            info['BasicLimitInformation']['LimitFlags'] = win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            win32job.SetInformationJobObject(self.handle, win32job.JobObjectExtendedLimitInformation, info)
            h = win32api.OpenProcess(win32con.PROCESS_SET_QUOTA | win32con.PROCESS_TERMINATE, False, int(self.proc.processId()))
            try: win32job.AssignProcessToJobObject(self.handle, h)
            finally: h.Close()
        except Exception as exc:
            self.text += '\n子进程保护失败：' + str(exc); self.proc.kill()

    def read(self):
        text = bytes(self.proc.readAllStandardOutput()).decode('utf8', 'replace')
        self.text = (self.text + text)[-200000:]; self.output.emit(text)

    def finished(self, code, status):
        self.read()
        if self.handle: self.handle.Close(); self.handle = None
        if not self.cancelled: self.done.emit(code if status == QProcess.ExitStatus.NormalExit else -1, self.text)

    def error(self, error):
        if error == QProcess.ProcessError.FailedToStart and not self.cancelled:
            self.done.emit(-1, self.proc.errorString())

    def cancel(self):
        self.cancelled = True
        if self.handle:
            import win32job
            win32job.TerminateJobObject(self.handle, 1)
        if self.proc and self.proc.state() != QProcess.ProcessState.NotRunning:
            self.proc.kill(); self.proc.waitForFinished(3000)
        if self.handle: self.handle.Close(); self.handle = None

    def clean(self):
        self.cancel()
        try: shutil.rmtree(self.directory)
        except OSError: return False
        self.deleteLater()
        return True


class Preview(QObject):
    failed = Signal()
    ready = Signal(str, int)
    message = Signal(str)
    invalidated = Signal()
    finished = Signal()

    def __init__(self, workspace, parent=None):
        super().__init__(parent); self.s = workspace; self.task = None; self.generation = 0
        self.path = ''; self.offset = 0; self.source = ''; self.complete = False
        self.timer = QTimer(self); self.timer.setInterval(100); self.timer.timeout.connect(self.poll)
        self.retired = []

    def cancel(self):
        self.generation += 1; self.timer.stop(); self.path = ''; self.invalidated.emit()
        if self.task:
            self.task.cancel(); self.retired.append(self.task); self.task = None
        self.cleanup()

    def cleanup(self):
        self.retired = [task for task in self.retired if not task.clean()]
        if self.retired: QTimer.singleShot(500, self.cleanup)

    def start(self, asset, params, offset=0):
        self.cancel(); self.complete = False; self.offset = max(0, int(offset)); self.source = asset.path
        token = self.generation
        try:
            if params.get('encoder', 'libx264') != 'libx264': raise ValueError('真实预览暂仅支持 H.264 SDR；正式编码仍可使用其他已支持配置')
            self.source_stamp = stamp(asset.path)
            self.params = dict(params)
            self.task = PrivateProcess(self.s.repo.directory/'preview-sessions', self.s.settings.ffmpeg, self)
            # Validate the same supported parameters as formal encoding before rendering.
            command('ab-av1', asset.path, self.task.directory/('check.'+params.get('container','mp4')), params)
            self.task.done.connect(lambda code, text: self.probed(token, code, text))
            self.message.emit('检查媒体；准备真实预览…')
            self.task.start([self.s.settings.ffprobe, '-v', 'error', '-show_streams', '-show_format', '-of', 'json', asset.path])
        except Exception as exc: self.cancel(); self.message.emit(str(exc)); self.failed.emit()

    def probed(self, token, code, text):
        if token != self.generation: return
        try:
            if code: raise ValueError('预览媒体检查失败：'+text[-300:])
            data = json.loads(text); video = next(s for s in data['streams'] if s.get('codec_type') == 'video')
            if video.get('color_transfer') in ('smpte2084', 'arib-std-b67') or 'bt2020' in str(video.get('color_primaries','')) or '10' in video.get('pix_fmt','') or '12' in video.get('pix_fmt',''):
                raise ValueError('HDR / 高位深预览尚未验收；不替换色彩或编码器')
            if stamp(self.source) != self.source_stamp: raise ValueError('源文件变化，预览已失效')
            self.task.done.disconnect()
            self.task.done.connect(lambda c,t: self.encoded(token,c,t))
            p = self.params; folder = self.task.directory
            args = [self.s.settings.ffmpeg, '-hide_banner', '-nostdin', '-n', '-ss', str(self.offset/1000), '-i', self.source, '-t', '120',
                    '-map', '0:v:0', '-c:v', 'libx264', '-crf', str(p.get('quality',23)), '-preset', p.get('preset','medium')]
            filters = video_filters(p)
            if filters: args += ['-vf', filters]
            if p.get('audio','保留') == '保留': args += ['-map','0:a:0?', '-c:a','aac']
            else: args += ['-an']
            args += ['-sn','-f','hls','-hls_time','1','-hls_list_size','0','-hls_flags','temp_file',
                     '-hls_segment_filename',str(folder/'seg%05d.ts'),str(folder/'live.m3u8')]
            # Keep encoder GOP defaults: segments wait for actual keyframes.
            self.task.start(args); self.timer.start()
            self.message.emit('生成最多 120 秒真实预览；等待关键帧片段（保留 GOP，可能较慢）。音频仅首轨 AAC，字幕不显示；局部编码不等同全片逐帧结果。')
        except Exception as exc: self.cancel(); self.message.emit(str(exc)); self.failed.emit()

    def poll(self):
        if not self.task: return
        try:
            if stamp(self.source) != self.source_stamp: self.cancel(); self.message.emit('源文件变化，预览已失效'); return
            path = self.task.directory/'live.m3u8'
            if not self.path and path.exists() and '#EXTINF:' in path.read_text():
                self.path = str(path); self.ready.emit(self.path, self.offset)
        except OSError: pass

    def encoded(self, token, code, text):
        if token != self.generation: return
        if code: self.cancel(); self.message.emit('预览失败：'+text[-400:]); self.failed.emit(); return
        self.poll(); self.complete = True; self.finished.emit()
        self.message.emit('预览片段生成结束；播放结束由播放器确认。音频首轨 AAC / 不显示字幕；时间戳同步非逐帧保证。')


class Prediction(QObject):
    message = Signal(str)
    result = Signal(dict)

    def __init__(self, workspace, parent=None):
        super().__init__(parent); self.s = workspace; self.task = None; self.generation = 0

    def cancel(self):
        self.generation += 1
        if self.task: self.task.clean(); self.task = None

    def start(self, asset, params):
        self.cancel(); token = self.generation
        try:
            fingerprint = stamp(asset.path)
            tool = self.s.encoding.executable()
            if not tool: raise ValueError('请配置 ab-av1 0.11.7')
            self.task = PrivateProcess(self.s.repo.directory/'prediction-sessions', self.s.settings.ffmpeg, self)
            args = command(tool, asset.path, self.task.directory/('unused.'+params.get('container','mp4')), params)
            args[1] = 'sample-encode'; at = args.index('-o'); del args[at:at+2]
            args.remove('--verify'); args.remove('--fail-fast')
            args += ['--stdout-format','json','--cache','false','--temp-dir',str(self.task.directory)]
            def done(code, text):
                if token != self.generation: return
                try:
                    if stamp(asset.path) != fingerprint: raise ValueError('源文件变化，预测已失效')
                    values = [d for d in json_events(text) if d.get('type') == 'sample-encode-done']
                    if code or not values: raise ValueError('预测失败：'+text[-350:])
                    self.result.emit(values[-1]); self.message.emit(prediction_text(values[-1]))
                except Exception as exc: self.message.emit(str(exc))
                finally:
                    if self.task: self.task.clean(); self.task = None
            self.task.done.connect(done); self.message.emit('正在采样预测，可取消；正式队列不等待此结果。'); self.task.start(args)
        except Exception as exc: self.cancel(); self.message.emit(str(exc))
