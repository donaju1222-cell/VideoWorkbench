"""Small UI preference binding for active viewing; hover retains settings.muted."""
from weakref import WeakSet
from PySide6.QtCore import QObject,Signal,QSignalBlocker,Qt
from PySide6.QtWidgets import QWidget,QHBoxLayout,QToolButton,QSlider,QStyle,QSizePolicy

class ActiveAudio(QObject):
    changed=Signal(bool,int)
    claimed=Signal()
    def __init__(self,service):
        super().__init__();self.s=service;self.players=WeakSet();self.current=None;self.applying=False
        state=service.settings.ui_preferences.get('active_audio',{})
        self.muted=bool(state.get('muted',False));self.volume=max(0,min(100,int(state.get('volume',70))))
    def attach(self,player):
        if player in self.players:return
        self.players.add(player);player.destroyed.connect(lambda:self.players.discard(player));player.set_muted(self.muted);player.set_volume(self.volume)
        player.started.connect(lambda:self.claim(player))
        player.mute_changed.connect(lambda value:self.backend(player,muted=value))
        player.volume_changed.connect(lambda value:self.backend(player,volume=value))
    def claim(self,player):
        if not player.widget.isVisible():player.pause();return
        self.current=player
        for other in list(self.players):
            if other is not player:other.pause()
        self.claimed.emit()
    def suspend(self):
        for player in list(self.players):player.pause()
        self.current=None
    def backend(self,player,**values):
        if not self.applying and player is self.current:self.update(**values)
    def update(self,muted=None,volume=None):
        mute=self.muted if muted is None else bool(muted)
        level=self.volume if volume is None else max(0,min(100,int(volume)))
        if (mute,level)==(self.muted,self.volume):return
        self.muted,self.volume=mute,level;self.applying=True
        try:
            for player in list(self.players):player.set_muted(mute);player.set_volume(level)
        finally:self.applying=False
        self.s.settings.ui_preferences['active_audio']={'muted':mute,'volume':level};self.s.persist_settings();self.changed.emit(mute,level)
    def toggle(self):self.update(muted=not self.muted)

def active_audio(service):
    if not hasattr(service,'_active_audio'):service._active_audio=ActiveAudio(service)
    return service._active_audio

class AudioControls(QWidget):
    def __init__(self,service,player,parent=None):
        super().__init__(parent);self.state=active_audio(service);self.state.attach(player)
        self.setSizePolicy(QSizePolicy.Policy.Maximum,QSizePolicy.Policy.Fixed)
        row=QHBoxLayout(self);row.setContentsMargins(0,0,0,0);row.setSpacing(4)
        self.mute=QToolButton();self.mute.setCheckable(True);self.mute.setToolTip('静音 / 取消静音（M）');row.addWidget(self.mute)
        self.volume=QSlider(Qt.Orientation.Horizontal);self.volume.setRange(0,100);self.volume.setFixedWidth(88);self.volume.setToolTip('主动播放音量；静音时保留此音量');row.addWidget(self.volume)
        self.mute.clicked.connect(lambda checked:self.state.update(muted=checked));self.volume.valueChanged.connect(lambda value:self.state.update(volume=value))
        self.state.changed.connect(self.refresh);self.refresh(self.state.muted,self.state.volume)
    def refresh(self,muted,volume):
        with QSignalBlocker(self.mute),QSignalBlocker(self.volume):
            self.mute.setChecked(muted);self.mute.setText('静音' if muted else '声音');self.volume.setValue(volume)
            self.mute.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_MediaVolumeMuted if muted else QStyle.StandardPixmap.SP_MediaVolume))
            self.mute.setAccessibleName('取消静音' if muted else '静音')
        self.volume.setAccessibleName('音量 '+str(volume))

def comparison_audio_side(left,right,versions):
    """A compared ancestor is the source; otherwise the explicit left baseline wins."""
    seen=set();parent=left.get('parent_version_id')
    while parent and parent not in seen:
        if parent==right['id']:return 1
        seen.add(parent);parent=versions.get(parent,{}).get('parent_version_id')
    return 0
