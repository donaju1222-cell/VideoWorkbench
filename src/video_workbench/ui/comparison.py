from video_workbench.ui.control_layout import ControlFlow
from PySide6.QtCore import Qt,QTimer
from PySide6.QtWidgets import QDialog,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QSlider,QSizePolicy
from video_workbench.adapters.mpv_playback import MpvPlayback
from video_workbench.adapters.playback import QtPlayback

def time_text(ms):
    s=max(0,int(ms)//1000);return f'{s//3600:02}:{s//60%60:02}:{s%60:02}'

class Comparison(QDialog):
    def __init__(self,asset,session,parent=None,reference='',preview=None):
        super().__init__(parent);self.setWindowFlags(Qt.WindowType.Window|Qt.WindowType.WindowCloseButtonHint|Qt.WindowType.WindowMinMaxButtonsHint)
        self.setWindowTitle('原片 / 真实压缩片段 · 单实例比较');self.resize(1200,780)
        self.asset=asset;self.session=session;self.preview=preview;self.closing=False;self.want_play=True;self.offset=0;self.normal_maximized=False;self.static_dialog=None;self.static_pending=None
        layout=QVBoxLayout(self);self.message=QLabel('尚未应用原生参数：仅播放原片');self.message.setWordWrap(True);layout.addWidget(self.message)
        self.player=MpvPlayback(parent.s,self) if preview else QtPlayback(self,False)
        layout.addWidget(self.player.widget,1);self.slider=QSlider(Qt.Orientation.Horizontal);self.slider.setRange(0,int(asset.metadata.get('duration',0)*1000));layout.addWidget(self.slider)
        self.label=QLabel();layout.addWidget(self.label);row=ControlFlow();layout.addLayout(row)
        for name,fn in [('播放',self.play),('暂停',self.pause),('逐帧',self.step),('关闭',self.close)]:
            b=QPushButton(name);b.clicked.connect(fn);row.addWidget(b)
        self.static_button=QPushButton('静态画质比较',self);self.static_button.setEnabled(False);self.static_button.setVisible(bool(preview));self.static_button.clicked.connect(self.open_static);row.addWidget(self.static_button)
        self.static_timer=QTimer(self);self.static_timer.setInterval(50);self.static_timer.timeout.connect(self.static_tick);self.static_timer.start()
        from video_workbench.ui.audio_controls import AudioControls
        self.audio_controls=AudioControls(parent.s,self.player,self);self.audio_controls.setSizePolicy(QSizePolicy.Policy.Maximum,QSizePolicy.Policy.Fixed);self.audio_controls.layout().setSpacing(4);row.addWidget(self.audio_controls)
        self.seek_timer=QTimer(self);self.seek_timer.setSingleShot(True);self.seek_timer.setInterval(250);self.seek_timer.timeout.connect(lambda:self.render_at(self.slider.value()))
        self.slider.sliderReleased.connect(self.seek_timer.start)
        if preview:
            preview.ready.connect(self.ready);preview.invalidated.connect(self.player.release);preview.invalidated.connect(self.invalidate_static);preview.message.connect(self.message.setText)
            self.player.position.connect(self.position);self.player.ended.connect(self.next_range);self.player.error.connect(self.message.setText)
            if preview.complete:self.ready(str(preview.output),preview.offset)
            else:self.message.setText('等待当前试编码；进入对比不会重新提交任务。' if preview.pending or preview.timer.isActive() else '尚无有效压缩片段；请在手动区应用支持预览的参数。')
        else:
            self.player.player.durationChanged.connect(lambda x:self.slider.setMaximum(x));self.player.player.positionChanged.connect(lambda x:self.position(x/1000));self.player.load(asset.path,session.position,source_read=parent.s.source_read(asset,'comparison'));self.player.play()
        from video_workbench.ui.local_keys import LocalKeys
        self.keys=LocalKeys(self,lambda key:key in ('Left','Right','Space','M','Escape','F11'),self.handle_key)
        if preview:self.player.key_pressed.connect(lambda key,generation:self.keys.native(key) if generation==self.player.token else None)
        self.keys.focus_view(self.player.widget)
    def handle_key(self,key):
        if key in ('Left','Right'):self.player.seek_relative(-5 if key=='Left' else 5)
        elif key=='M':self.audio_controls.state.toggle()
        elif key=='Space':self.pause() if self.want_play else self.play()
        elif key=='F11':
            if self.isFullScreen():self.showMaximized() if self.normal_maximized else self.showNormal()
            else:self.normal_maximized=self.isMaximized();self.showFullScreen()
            self.keys.focus_view(self.player.widget)
        elif key=='Escape':
            if self.isFullScreen():self.handle_key('F11')
            else:self.reject()
    def ready(self,path,offset):
        if self.closing:return
        self.invalidate_static()
        self.offset=offset;self.slider.setMaximum(round(self.preview.data['duration']*1000));self.player.load_pair(self.preview.data,path);self.player.seek(self.preview.data.get('play_from',0))
        if self.want_play:self.player.play()
        else:self.player.pause()
    def render_at(self,value):
        if self.preview:
            d=self.preview.data
            if self.preview.current_valid(self.asset,self.session.applied) and d['start']<=value/1000<d['end']:
                self.player.seek(value/1000-d['start'])
            else:self.player.release();self.preview.start(self.asset,self.session.applied,value)
        else:self.player.seek(value)
    def next_range(self):
        if self.static_pending or self.static_dialog:return
        d=self.preview.data
        if self.want_play and d['end']<d['duration']-.05:self.render_at(round(d['end']*1000))
    def position(self,seconds):
        if self.closing:return
        value=self.offset+round(seconds*1000);self.session.position=value
        if not self.slider.isSliderDown():self.slider.setValue(value)
        self.label.setText(time_text(value)+' / '+time_text(self.slider.maximum()))
    def play(self):self.want_play=True;self.player.play()
    def pause(self):self.want_play=False;self.player.pause()
    def step(self):
        if self.preview:self.player.step()
    def static_valid(self,snap):
        if self.closing or not self.preview or not self.preview.complete:return False
        p=self.preview
        if (self.player.token,p.generation,p.identity,str(p.output),p.cache_key)!=(snap['player_token'],snap['preview_generation'],snap['preview_id'],snap['path'],snap['cache_key']):return False
        if self.session.applied!=snap['params']:return False
        ops=getattr(self.parent(),'file_operations',None)
        return not ops or not any(ops.busy_path(path) for path in (snap['source'],snap['path']))
    def open_static(self):
        if self.static_dialog:
            self.static_dialog.raise_();self.static_dialog.activateWindow();return
        if self.static_pending or not self.preview or not self.preview.complete or self.player.actual_pause is None or self.player.last_position is None:return
        from copy import deepcopy
        import time
        p=self.preview;entry=p.segments.get(p.identity)
        if not entry:self.message.setText('当前片段缺少会话身份，请重新生成预览');return
        snap={'player_token':self.player.token,'preview_generation':p.generation,'preview_id':p.identity,'path':str(p.output),'cache_key':deepcopy(p.cache_key),'source':p.data['source'],'data':deepcopy(p.data),'params':deepcopy(self.session.applied),'stamp':tuple(entry['stamp']),'want_play':self.want_play,'resume':bool(self.want_play and not self.player.want_pause and self.player.actual_pause is False and not self.player.eof),'audio_owner':self.audio_controls.state.current,'deadline':time.monotonic()+3,'last':None,'stable':0}
        if not self.static_valid(snap):self.message.setText('预览对象已变化或文件操作进行中');return
        self.seek_timer.stop();self.static_pending=snap;self.player.pause();self.message.setText('正在确认暂停和比较时间…');self.static_button.setEnabled(False)
    def static_tick(self):
        import time
        if self.closing:return
        pending=self.static_pending
        if pending:
            if not self.static_valid(pending):self.invalidate_static();return
            if time.monotonic()>pending['deadline']:
                self.static_pending=None;self.message.setText('未能确认播放器暂停；未打开静态比较');self.restore_static_playback(pending);return
            if self.player.actual_pause is True and self.player.last_position is not None:
                position=self.player.last_position
                pending['stable']=pending['stable']+1 if position==pending['last'] else 0;pending['last']=position
                if pending['stable']>=2:
                    self.static_pending=None;pending['position']=position;self.show_static(pending)
        self.static_button.setEnabled(bool(self.preview and self.preview.complete and self.player.proc and self.player.actual_pause is not None and self.player.last_position is not None and not self.static_pending))
    def show_static(self,snap):
        from pathlib import Path
        from video_workbench.ui.static_compare import StaticCompareDialog
        from video_workbench.application.frame_match import CompareRequest,MediaFile
        from video_workbench.infrastructure.media_reads import identity
        asset_id=str(self.asset.id)
        def request_builder():
            if any(str(path).startswith('\\\\') for path in (snap['source'],snap['path'])):raise ValueError('首版静态比较仅支持本地媒体')
            source=identity(snap['source']);target=identity(snap['path'])
            if (source['size'],source['mtime_ns'])!=tuple(snap['cache_key'][1:3]) or (target['size'],target['mtime_ns'])!=snap['stamp']:raise ValueError('源文件或预览签名已变化')
            data=snap['data'];length=data['end']-data['start'];video=next(x for x in data['external_streams'] if x.get('codec_type')=='video');end=min(length,float(video.get('duration',length)))
            position=max(0,min(snap['position'],end-.000001))
            return CompareRequest(MediaFile(snap['source'],asset_id,source,full_identity=self.asset.identity or None),MediaFile(snap['path'],snap['preview_id'],target,full_identity=data.get('output_identity')),position,reference_start=data['start'],reference_end=data['end'],target_end=end,same_view=False,context_token=str((snap['player_token'],snap['preview_generation'],snap['preview_id'])),selection='display')
        dialog=StaticCompareDialog(self.parent().s.settings,request_builder,lambda:self.static_valid(snap),self);self.static_dialog=dialog
        dialog.finished.connect(lambda result:self.static_finished(dialog,snap));dialog.open()
    def restore_static_playback(self,snap):
        if self.static_valid(snap) and self.want_play==snap['want_play'] and self.audio_controls.state.current is snap['audio_owner'] and snap['audio_owner'] is self.player and self.player.want_pause:
            if snap['resume']:self.player.play()
    def static_finished(self,dialog,snap):
        if self.static_dialog is dialog:self.static_dialog=None
        if not dialog.invalidated and dialog.identities_valid():self.restore_static_playback(snap)
        if not self.closing:self.keys.focus_view(self.player.widget)
    def invalidate_static(self):
        self.static_pending=None
        if self.static_dialog:
            dialog=self.static_dialog;dialog.invalidate('原动态比较或预览已失效');dialog.close()
    def release_players(self):
        if self.closing:return
        self.closing=True;self.static_timer.stop();self.invalidate_static();self.seek_timer.stop();self.player.release()
        if self.preview:
            self.preview.ready.disconnect(self.ready);self.preview.invalidated.disconnect(self.player.release);self.preview.invalidated.disconnect(self.invalidate_static);self.preview.message.disconnect(self.message.setText)
    def done(self,result):self.release_players();super().done(result)
    def closeEvent(self,event):self.release_players();super().closeEvent(event)
