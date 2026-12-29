"""Manual UI wiring: complete native range jobs and a single mpv comparison."""
from video_workbench.ui.control_layout import ControlFlow
from PySide6.QtWidgets import QPushButton,QHBoxLayout
from PySide6.QtCore import QTimer
from video_workbench.application.native_preview import Preview
from video_workbench.adapters.mpv_playback import MpvPlayback
from video_workbench.application.capabilities import Capabilities

class Refinement:
    def __init__(self,window):
        self.w=window;self.s=window.s;self.panel=window.panel;self.key=None;self.comparing=False;self.closed=False;self.catalog_retries=0
        self.catalog_retry=QTimer(window);self.catalog_retry.setSingleShot(True);self.catalog_retry.setInterval(1000);self.catalog_retry.timeout.connect(self.request_catalog)
        from video_workbench.ui.manual_profiles import ManualProfiles
        self.profiles=ManualProfiles(self.s,self.panel);self.panel.profile_layout.addWidget(self.profiles)
        self.preview=Preview(self.s,window);self.player=MpvPlayback(self.s,window)
        self.panel.preview_layout.insertWidget(1,self.player.widget);self.player.widget.hide()
        self.panel.preview.setMinimumHeight(24);self.panel.preview.setWordWrap(True)
        row=ControlFlow()
        self.play_buttons=[]
        for label,fn in [('播放对比',self.player.play),('暂停',self.player.pause),('停止预览',self.preview.cancel)]:
            b=QPushButton(label);b.clicked.connect(lambda checked=False,action=fn:action());row.addWidget(b);b.setEnabled(False);self.play_buttons.append(b)
        from video_workbench.ui.audio_controls import AudioControls
        self.audio_controls=AudioControls(self.s,self.player,self.panel);row.addWidget(self.audio_controls)
        self.panel.preview_layout.addLayout(row)
        self.preview.invalidated.connect(self.release);self.preview.ready.connect(self.ready);self.preview.message.connect(self.panel.preview.setText)
        self.player.error.connect(self.panel.preview.setText);self.player.ended.connect(self.next_range)
        self.panel.preview_requested.connect(self.generate)
        self.panel.output_path.setText(self.s.settings.output);self.panel.output_mode.setCurrentIndex(int(bool(self.s.settings.output)));self.panel.output_changed.connect(self.output)
        self.s.capabilities=Capabilities(self.s,window);self.s.capabilities.refresh()
        self.profiles.refresh_callback=self.refresh_catalog
        self.profiles.permissions()
        self.refresh_catalog()
    def refresh_catalog(self):
        if self.closed:return
        self.catalog_retry.stop();self.catalog_retries=1;self.request_catalog()
    def request_catalog(self):
        if not self.closed:self.s.host.async_call({'Op':'catalog'},self.catalog)
    def catalog(self,data):
        if self.closed:return
        self.s.native_catalog=data
        self.panel.set_catalog(data)
        if data.get('error') and self.catalog_retries:
            self.catalog_retries-=1;self.catalog_retry.start()
    def output(self,path):
        self.s.settings.output=path.strip();self.s.persist_settings()
        if self.w.auto.current() is None:self.w.auto.output.set_path(path.strip());self.w.auto.update_summary()
    def release(self):
        self.player.release();self.player.widget.hide()
        for b in self.play_buttons:b.setEnabled(False)
    def ready(self,path,offset):
        for b in self.play_buttons:b.setEnabled(True)
        if not self.comparing:self.player.widget.show();self.player.load_pair(self.preview.data,path);self.player.seek(self.preview.data.get('play_from',0))
    def next_range(self):
        data=self.preview.data
        if not self.comparing and data.get('end',0)<data.get('duration',0)-.05:self.preview.start(self.preview.asset,self.preview.params,round(data['end']*1000))
    def focus(self,asset):
        key=(asset.id,asset.path,asset.size,asset.mtime,self.s.session(asset.id).version) if asset else None
        if key!=self.key:self.key=key;self.invalidate()
    def invalidate(self):self.preview.cancel()
    def invalidate_batch(self):pass
    def generate(self):
        asset=self.w.current()
        if not asset:return
        if self.s.session(asset.id).applied is None:self.panel.preview.setText('请先应用参数；生成预览不会自动应用草稿。');return
        self.apply(asset)
    def apply(self,asset):
        params=self.s.session(asset.id).applied
        if params.get('native_profile',{}).get('VideoEncodeRateType')==0:
            self.invalidate();self.panel.preview.setText('参数已应用；目标大小不支持当前短片预算预览，仍可正式入队。');return
        self.play_buttons[-1].setEnabled(True)
        self.preview.start(asset,params)
    def close(self):
        self.closed=True;self.catalog_retry.stop();self.preview.cancel(keep_cache=False);self.s.capabilities.pool.waitForDone(25000)

