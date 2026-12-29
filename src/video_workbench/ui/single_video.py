"""Original-file viewing only; never starts encoding or NativePreview."""
from video_workbench.ui.control_layout import ControlFlow
from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QLabel,QSlider,QPushButton
from video_workbench.adapters.playback import QtPlayback
from video_workbench.ui.assets import media_details

class SingleVideo(QWidget):
    def __init__(self,operations):
        super().__init__();self.operations=operations;self.key=None;self.positions={}
        layout=QVBoxLayout(self);self.title=QLabel('选择视频后切换到单视频；此处只播放原片');self.title.setWordWrap(True);layout.addWidget(self.title)
        self.player=QtPlayback(self);layout.addWidget(self.player.widget,1);self.placeholder=QLabel();self.placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter);self.placeholder.setProperty('themePlaceholder',True);layout.addWidget(self.placeholder,1);self.placeholder.hide();self.slider=QSlider(Qt.Orientation.Horizontal);layout.addWidget(self.slider)
        self.player.player.durationChanged.connect(lambda d:self.slider.setRange(0,d));self.player.player.positionChanged.connect(lambda p:self.slider.setValue(p) if not self.slider.isSliderDown() else None);self.slider.sliderMoved.connect(self.player.seek)
        row=ControlFlow();layout.addLayout(row)
        for text,fn in [('播放原片',self.player.play),('暂停',self.player.pause),('停止',self.player.release)]:
            b=QPushButton(text);b.clicked.connect(fn);row.addWidget(b)
        from video_workbench.ui.audio_controls import AudioControls
        self.audio_controls=AudioControls(operations.s,self.player,self);row.addWidget(self.audio_controls)
        self.player.error.connect(self.title.setText)
    def show_asset(self,a):
        key=(a.id,a.path,a.size,a.mtime) if a else None
        if not a or a.kind!='video' or a.status in ('源文件离线','已回收') or self.operations.busy_path(a.path):
            self.player.release();self.key=None;self.player.widget.hide();self.placeholder.show();self.placeholder.setText('已移入回收站' if a and a.status=='已回收' else '当前原片不可用');self.title.setText((Path(a.path).name+' · '+media_details(a)) if a else '请返回视频墙或列表选择');return
        self.placeholder.hide();self.player.widget.show()
        self.title.setText(Path(a.path).name+' · 原片浏览（不生成压缩预览） · '+media_details(a))
        if self.key!=key or self.player.player.source().isEmpty():
            self.release();self.key=key;self.player.load(a.path,self.positions.get(key,0),source_read=self.operations.s.playback_read(a.path));self.player.play()
    def release(self):
        if self.key and not self.player.player.source().isEmpty():self.positions[self.key]=self.player.player.position()
        self.player.release()
    def hideEvent(self,event):self.release();super().hideEvent(event)
