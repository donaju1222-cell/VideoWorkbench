from PySide6.QtCore import QObject, QUrl, Signal, QEvent
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
from PySide6.QtMultimediaWidgets import QVideoWidget

class QtPlayback(QObject):
    error = Signal(str)
    started = Signal()
    mute_changed = Signal(bool)
    volume_changed = Signal(int)
    def __init__(self, parent=None, muted=True):
        super().__init__(parent)
        self.widget = QVideoWidget()
        self.play_when_visible=False;self.widget.installEventFilter(self)
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.audio.setMuted(muted)
        self.audio.mutedChanged.connect(self.mute_changed.emit)
        self.audio.volumeChanged.connect(lambda v:self.volume_changed.emit(round(v*100)))
        self.player.playbackStateChanged.connect(lambda state:self.started.emit() if state==QMediaPlayer.PlaybackState.PlayingState else None)
        self.player.setAudioOutput(self.audio)
        self.player.setVideoOutput(self.widget)
        self.player.errorOccurred.connect(lambda *args: self.error.emit(self.player.errorString()))
        self.source_read = None
        self.pending_position = 0
        self.player.mediaStatusChanged.connect(self._loaded)
    def eventFilter(self,watched,event):
        if watched is self.widget:
            if event.type()==QEvent.Type.Hide:self.pause()
            elif event.type()==QEvent.Type.Show and self.play_when_visible:self.play()
        return super().eventFilter(watched,event)
    def _loaded(self, status):
        if status == QMediaPlayer.MediaStatus.LoadedMedia and self.pending_position:
            self.seek(self.pending_position)
            self.pending_position = 0
    def load(self, path: str, position: int = 0, source_read=None):
        # Optional caller-owned qualification covers the whole backend lifetime.
        # Ordinary playback has no additional filesystem work.
        if source_read is not None or self.source_read is not None:self.release()
        try:
            if source_read is not None:
                source_read.__enter__();self.source_read=source_read
            self.pending_position = position
            self.player.setSource(QUrl.fromLocalFile(path))
        except Exception as exc:
            self.release();self.error.emit('视频来源校验失败：'+str(exc))
    def set_muted(self,value):self.audio.setMuted(bool(value))
    def set_volume(self,value):self.audio.setVolume(max(0,min(100,value))/100)
    def play(self):
        if self.player.source().isEmpty():return
        if not self.widget.isVisible():self.play_when_visible=True;return
        self.play_when_visible=False;self.started.emit();self.player.play()
    def pause(self): self.play_when_visible=False;self.player.pause()
    def toggle(self):
        if self.player.source().isEmpty():return
        if self.player.playbackState()==QMediaPlayer.PlaybackState.PlayingState:self.pause()
        else:self.play()
    def stop(self): self.play_when_visible=False;self.player.stop()
    def release(self):
        self.play_when_visible=False
        self.pending_position=0;self.player.stop();self.player.setSource(QUrl())
        guard,self.source_read=self.source_read,None
        if guard is not None:
            try:guard.__exit__(None,None,None)
            except Exception as exc:self.error.emit('视频读取保护释放：'+str(exc))
    def seek_relative(self,seconds):
        if self.player.source().isEmpty() or self.player.duration()<=0:return
        self.player.setPosition(max(0,min(self.player.duration(),self.player.position()+round(seconds*1000))))
    def seek(self, milliseconds: int):
        ended=self.player.mediaStatus()==QMediaPlayer.MediaStatus.EndOfMedia
        if ended:self.player.play();self.player.pause()
        self.player.setPosition(milliseconds)
