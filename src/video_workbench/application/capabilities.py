"""Short asynchronous runtime probes, not encoder-name assumptions."""
import subprocess
import shutil
from PySide6.QtCore import QObject, Signal, Slot, QRunnable, QThreadPool


class ProbeSignals(QObject):
    done = Signal(dict)


class Probe(QRunnable):
    def __init__(self, ffmpeg, token, ab='', ffprobe='ffprobe'):
        super().__init__(); self.ffmpeg = ffmpeg; self.signals = ProbeSignals()
        self.token=token;self.ab=ab;self.ffprobe=ffprobe

    def run(self):
        result = {'_token':self.token}
        def run(args):
            return subprocess.run(args, capture_output=True, timeout=20,
                                  creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        try:
            version = run([self.ffmpeg,'-version'])
            result['version'] = version.stdout.decode('utf8','replace').splitlines()[0]
            for encoder in ('libx264','libx265','libsvtav1'):
                test=run([self.ffmpeg,'-v','error','-f','lavfi','-i','color=size=64x64:rate=1','-frames:v','1','-c:v',encoder,'-preset','8' if encoder=='libsvtav1' else 'ultrafast','-f','null','-'])
                result[encoder]='' if test.returncode==0 else test.stderr.decode('utf8','replace')[-400:]
            probe=run([self.ffprobe,'-version'])
            result['version'] += ' / '+probe.stdout.decode('utf8','replace').splitlines()[0]
            if self.ab:
                ab=run([self.ab,'--version']);result['version'] += ' / '+ab.stdout.decode('utf8','replace').strip()
            else:result['version'] += ' / ab-av1 未配置，正式编码与预测不可用'
        except Exception as exc:
            for encoder in ('libx264','libx265','libsvtav1'): result[encoder] = str(exc)
        self.signals.done.emit(result)


class Capabilities(QObject):
    changed = Signal(dict)
    def __init__(self, workspace, parent=None):
        super().__init__(parent); self.s = workspace; self.results = {}; self.generation = 0
        self.pool = QThreadPool(self); self.pool.setMaxThreadCount(1);self.workers=[]

    def refresh(self):
        self.generation += 1; token = self.generation; self.results = {}
        self.changed.emit({})
        worker = Probe(self.s.settings.ffmpeg,token,self.s.encoding.executable(),self.s.settings.ffprobe)
        self.workers.append(worker)
        worker.signals.done.connect(self.accept)
        self.pool.start(worker)

    @Slot(dict)
    def accept(self, data):
        if data.pop('_token') == self.generation: self.results = data; self.changed.emit(data)

    def reason(self, config):
        if config.get('type')=='gpu_fixed':
            from video_workbench.application.gpu_auto import freeze
            try:freeze(self.s,config);return ''
            except ValueError as exc:return str(exc)
        if config.get('type') == 'target_size': return '模式 A 尚未实现，不能提交'
        if config.get('type')!='quality':
            if config.get('parameters',config).get('_native_unavailable'):return '此配置的原生编码器不可用，请检查硬件/宿主；不会自动切换编码器'
            from video_workbench.adapters.vidcoder import tool
            return '' if tool('vidcoder',self.s) and config.get('parameters',config).get('native_profile') else '请选择可用的 VidCoder 原生预设并应用'
        params = config.get('parameters',config)
        from video_workbench.application.auto_configs import validate,effective
        if params.get('_auto_config_v'):
            error=validate(params)
            if error:return error
        encoder = effective(params)['encoder']
        return self.results.get(encoder,'编码器运行能力尚未确认，请等待检测或检查设置')
