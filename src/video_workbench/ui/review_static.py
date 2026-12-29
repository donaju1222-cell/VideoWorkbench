"""Thin review-to-static adapter. No review mutations, decoding or player reloading."""
from copy import deepcopy
from fractions import Fraction
import math,time
from PySide6.QtWidgets import QPushButton
from video_workbench.application.frame_match import CompareRequest,MediaFile
from video_workbench.infrastructure.media_reads import identity
from video_workbench.application.families import file_identity
from video_workbench.ui.static_compare import StaticCompareDialog


def labels_for(versions):
    left,right=versions
    if right.get('parent_version_id')==left['id']:return ('左侧父版本','右侧子版本'),'已登记直接父子关系，不代表严格帧映射。'
    if left.get('parent_version_id')==right['id']:return ('左侧子版本','右侧父版本'),'已登记直接父子关系，不代表严格帧映射。'
    if left.get('parent_version_id') and left.get('parent_version_id')==right.get('parent_version_id'):return ('左侧同父版本','右侧同父版本'),'已登记共同父版本，不代表相同剪辑或时间轴。'
    return ('左侧版本 A','右侧版本 B'),'来源/剪辑关系未确认；仅尝试局部内容近似匹配。'


def build_request(snap):
    media=[];durations=[]
    for v,info in zip(snap['versions'],snap['infos']):
        if v['path'].startswith('\\\\'):raise ValueError('当前静态比较仅支持本地媒体')
        if file_identity(v['path'])!=v['identity']:raise ValueError('审核文件与冻结版本身份不符')
        observed=identity(v['path'])
        if any(observed[k]!=v['identity'][k] for k in ('device','file_id','size','mtime_ns')):raise ValueError('冻结期间文件身份变化')
        videos=[s for s in info['streams'] if s.get('codec_type')=='video']
        if len(videos)!=1 or 'start_time' not in videos[0]:raise ValueError('缺少明确视频流或展示起点，未猜测时间轴')
        stream=videos[0];durations.append(Fraction(stream.get('duration',str(info['duration']))));Fraction(stream['start_time'])
        media.append(MediaFile(v['path'],v['id'],observed,stream['index'],full_identity=v['identity']))
    common=min(*durations,Fraction(str(snap['duration'])))
    if not math.isfinite(snap['position']) or not 0<=snap['position']<common:raise ValueError('播放位置不在双方合法共同区间，未显示错误配对')
    # Each decoder adds its own presentation origin. No ancestry-derived offset.
    return CompareRequest(*media,snap['position'],reference_end=float(common),target_end=float(common),same_view=False,selection='display',context_token=snap['context_token'])


class ReviewStatic:
    def __init__(self,review):
        self.w=review;self.media=None;self.pending=None;self.dialog=None
        self.button=QPushButton('静态画质比较',review);self.button.setAutoDefault(False);self.button.setEnabled(False);self.button.clicked.connect(self.open)
    @property
    def active(self):return self.pending is not None or self.dialog is not None
    def set_media(self,data,duration):
        self.media=deepcopy({'versions':data['versions'],'infos':data['infos'],'duration':duration,'generation':self.w.render_generation,'pair_token':self.w.pair_token})
    def available(self):
        w=self.w
        return bool(self.media and w.ready and not w._closed and not w._close_requested and not w.pending and w.delayed_value is None and not w.cleanup_wait and not w.parent().file_operations.inflight and w.player.proc and w.player.actual_pause is not None and w.player.last_position is not None)
    def valid(self,snap):
        w=self.w
        if not self.available() or self.media['generation']!=snap['generation'] or w.player.token!=snap['player_token'] or w.pair_token!=snap['pair_token'] or (w.batch_id,w.family_id)!=(snap['batch_id'],snap['family_id']):return False
        batch=w.f.reviews.get(w.batch_id)
        if not batch or batch.get('phase','active')!=snap['phase']:return False
        try:
            state=w.flow.state(w.batch_id,w.family_id)
            if state['token']!=snap['pair_token'] or list(state['pair'])!=[v['id'] for v in snap['versions']]:return False
            if w.f.families[w.family_id]['review_revision']!=snap['family_revision']:return False
            for old in snap['versions']:
                v=w.f.versions.get(old['id'])
                if not v or v['path']!=old['path'] or v['identity']!=old['identity'] or v.get('file_state','online')!='online' or w.parent().file_operations.busy_path(v['path']):return False
        except (KeyError,ValueError):return False
        return True
    def open(self):
        if self.dialog:self.dialog.raise_();self.dialog.activateWindow();return
        if self.pending:return
        if not self.available():self.w.message.setText('当前没有已就绪的双视频比较，不能打开静态检查。');return
        w=self.w;snap=deepcopy(self.media);snap.update(player_token=w.player.token,batch_id=w.batch_id,family_id=w.family_id,phase=w.f.reviews[w.batch_id].get('phase','active'),family_revision=w.f.families[w.family_id]['review_revision'])
        snap.update(message=w.message.text(),resume=not w.player.want_pause and w.player.actual_pause is False and not w.player.eof,audio_owner=w.audio_controls.state.current,deadline=time.monotonic()+3,last=None,stable=0)
        snap['context_token']=str((snap['batch_id'],snap['family_id'],snap['pair_token'],snap['generation'],snap['player_token']))
        if not self.valid(snap):self.w.message.setText('审核版本或文件操作状态已变化，未打开静态检查。');return
        self.pending=snap;w.player.pause();w.message.setText('正在确认暂停和审核比较位置…');self.button.setEnabled(False)
    def tick(self):
        w=self.w
        if self.pending:
            snap=self.pending
            if not self.valid(snap):self.invalidate();return
            if time.monotonic()>snap['deadline']:
                self.pending=None;w.message.setText('未能确认暂停，未打开静态比较。');self.restore(snap);return
            if w.player.actual_pause is True and w.player.last_position is not None:
                at=w.player.last_position;snap['stable']=snap['stable']+1 if snap['last']==at else 0;snap['last']=at
                if snap['stable']>=2:
                    self.pending=None;snap['position']=at;self.show(snap)
        if self.dialog and not self.valid(self.snapshot):self.invalidate()
        self.button.setEnabled(self.available() and self.pending is None)
        self.button.setToolTip('查看当前审核双方的完整帧；右侧为逐帧目标，不证明实际编码来源。' if self.available() else '需要有效且已就绪的双视频版本对和播放定位；文件操作或审核保存期间不可用。')
    def show(self,snap):
        labels,relation=labels_for(snap['versions']);self.snapshot=snap
        note=relation+' 按各自展示起点的相同相对时间搜索；未知剪辑、变速或偏移不保证对应。'
        dialog=StaticCompareDialog(self.w.s.settings,lambda:build_request(snap),lambda:self.valid(snap),self.w,role_labels=labels,context_note=note)
        dialog.previous.setToolTip('上一张右侧版本真实显示帧，并重新匹配左侧。');dialog.next.setToolTip('下一张右侧版本真实显示帧，并重新匹配左侧。')
        self.w.message.setText('静态画质检查中，动态播放已暂停；关闭后返回当前审核。')
        self.dialog=dialog;dialog.finished.connect(lambda result:self.finished(dialog,snap));dialog.open()
    def restore(self,snap):
        try:
            if any(file_identity(v['path'])!=v['identity'] for v in snap['versions']):return
        except (OSError,ValueError):return
        if self.valid(snap) and snap['resume'] and self.w.audio_controls.state.current is snap['audio_owner'] and snap['audio_owner'] is self.w.player and self.w.player.want_pause:self.w.player.play()
    def finished(self,dialog,snap):
        if self.dialog is dialog:self.dialog=None
        if not dialog.invalidated and dialog.identities_valid() and self.valid(snap):
            self.restore(snap);self.w.message.setText(snap['message'])
        if not self.w._closed and not self.w._close_requested:
            if dialog.invalidated or not self.valid(snap):self.w.message.setText('静态检查上下文已失效，未恢复旧播放；请核对当前审核对象。')
            self.w.keys.focus_view(self.w.compare)
    def invalidate(self,clear_media=False):
        self.pending=None
        if clear_media:self.media=None
        if self.dialog:
            dialog=self.dialog;dialog.invalidate('审核版本、文件或播放上下文已变化');dialog.close()
        self.button.setEnabled(False)
