"""Outcome review UI: existing complete files, immutable scopes, no file operations."""
from video_workbench.ui.control_layout import ControlFlow
from pathlib import Path
from fractions import Fraction
import json,subprocess,time
from PySide6.QtCore import Qt,QTimer,QThreadPool
from PySide6.QtGui import QKeySequence,QShortcut
from PySide6.QtWidgets import *
from video_workbench.application.review import ReviewWorkflow
from video_workbench.adapters.mpv_playback import MpvPlayback
from video_workbench.adapters.vidcoder import Call


def amount(v):return f"{v['identity']['size']/1048576:.2f} MiB"
def title(v):return Path(v['path']).name

def batch_name(s,key):
    if not key:return '独立压缩任务'
    return s.workflow.meta.get(key,{}).get('name') or next((s.workflow.name(b) for b in s.batches if b.id==key),key[:10])

class ReviewSources(QDialog):
    def __init__(self,s,parent):
        super().__init__(parent);self.s=s;self.scope=None;self.kwargs=None;self.setWindowTitle('创建审核批次 · 固定本次范围');self.resize(880,650)
        box=QVBoxLayout(self);self.name=QLineEdit('成果审核 '+time.strftime('%m-%d %H:%M'));box.addWidget(self.name)
        box.addWidget(QLabel('选择待审核来源（可多选）；预览后确认，后台新结果不会加入本次快照。'))
        self.sources=QTreeWidget();self.sources.setHeaderLabels(['压缩批次 / 来源','待审核结果']);self.sources.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection);box.addWidget(self.sources)
        groups={}
        for v in s.families.pending_review():
            for key in v.get('batch_ids') or ['']:
                groups.setdefault(key,[]).append(v['id'])
        for key,ids in groups.items():
            item=QTreeWidgetItem([batch_name(s,key),str(len(ids))]);item.setData(0,Qt.ItemDataRole.UserRole,(key,ids));self.sources.addTopLevelItem(item);item.setSelected(True)
        self.preview=QTreeWidget();self.preview.setHeaderLabels(['冻结候选家族 / 文件','大小']);self.preview.header().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch);self.preview.header().setSectionResizeMode(1,QHeaderView.ResizeMode.ResizeToContents);box.addWidget(self.preview,1)
        self.message=QLabel();self.message.setWordWrap(True);box.addWidget(self.message)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel);buttons.accepted.connect(self.accept);buttons.rejected.connect(self.reject);box.addWidget(buttons);self.ok=buttons.button(QDialogButtonBox.StandardButton.Ok);self.ok.setText('冻结并创建')
        self.sources.itemSelectionChanged.connect(self.update_scope);self.update_scope()
    def update_scope(self):
        self.preview.clear();self.scope=None;ids=set();batches=set()
        for item in self.sources.selectedItems():
            key,values=item.data(0,Qt.ItemDataRole.UserRole);ids.update(values)
            if key:batches.add(key)
        try:
            if not ids:raise ValueError('请选择待审核来源。若旧任务尚未关联版本，可先导入旧压缩历史。')
            self.kwargs={'source_batch_ids':sorted(batches),'version_ids':sorted(ids)}
            self.scope=self.s.families.preview_review(self.name.text(),**self.kwargs)
            for fid,f in self.scope['families'].items():
                parent=QTreeWidgetItem([f'家族 {fid[:10]} · {len(f["candidates"])} 个候选','']);self.preview.addTopLevelItem(parent)
                for key in f['candidates']:
                    v=self.s.families.versions[key];child=QTreeWidgetItem([title(v),amount(v)]);child.setToolTip(0,v['path']);parent.addChild(child)
                parent.setExpanded(True)
            self.message.setText('只冻结当前有效候选；已淘汰版本不会重新加入。同一家族的未结束审核需要先完成或放弃。')
        except (ValueError,KeyError,OSError) as exc:self.message.setText(str(exc));self.scope=None
        self.ok.setEnabled(self.scope is not None)

class LegacyImport(QDialog):
    def __init__(self,s,parent):
        super().__init__(parent);self.s=s;self.rows=[];self.setWindowTitle('导入旧压缩历史 · 先预览证据');self.resize(900,560);box=QVBoxLayout(self)
        self.message=QLabel('正在检查现有历史记录，不扫描磁盘目录、不修改任何关系…');self.message.setWordWrap(True);box.addWidget(self.message)
        self.list=QTreeWidget();self.list.setHeaderLabels(['任务 / 输入','证据或拒绝原因','结果']);self.list.header().setSectionResizeMode(QHeaderView.ResizeMode.Stretch);box.addWidget(self.list,1)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel);box.addWidget(buttons);buttons.accepted.connect(self.accept);buttons.rejected.connect(self.reject);self.ok=buttons.button(QDialogButtonBox.StandardButton.Ok);self.ok.setText('确认导入勾选关系');self.ok.setEnabled(False)
        ids=[j.id for j in s.jobs if j.config.get('_family_result_version') not in s.families.versions]
        self.task=Call(lambda:s.families.legacy_preview(ids));self.task.signals.done.connect(self.loaded);QThreadPool.globalInstance().start(self.task)
    def loaded(self,rows):
        if isinstance(rows,dict):self.message.setText('预览失败：'+rows.get('error','未知错误'));return
        self.rows=rows
        for row in rows:
            item=QTreeWidgetItem([row.get('source_path',row['job_id']),row.get('reason',row['status']),row.get('result_path','')]);item.setData(0,Qt.ItemDataRole.UserRole,row['job_id']);self.list.addTopLevelItem(item)
            if row.get('token'):item.setCheckState(0,Qt.CheckState.Checked)
        self.message.setText('仅可勾选证据一致的关系；提交前会重新核对。已有身份冲突不强行合并，缺失文件不猜测。')
        self.ok.setEnabled(any(r.get('token') for r in rows))
    def selected_ids(self):return [self.list.topLevelItem(i).data(0,Qt.ItemDataRole.UserRole) for i in range(self.list.topLevelItemCount()) if self.list.topLevelItem(i).checkState(0)==Qt.CheckState.Checked]

class ReviewCenter(QDialog):
    def __init__(self,s,parent=None):
        super().__init__(parent);self.s=s;self.f=s.families;self.flow=ReviewWorkflow(self.f);self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.WindowMinMaxButtonsHint | Qt.WindowType.WindowCloseButtonHint);self.normal_maximized=False
        self.setWindowTitle('成果审核 · 两两淘汰（不删除文件）');self.resize(1280,850)
        self.batch_id=None;self.family_id=None;self.pending=None;self.pending_callback=None;self.render_generation=0;self.loaded_key=None;self.pair_token='';self.ready=False;self.last_choice=-10;self.click_quiet=max(.45,QApplication.doubleClickInterval()/1000+.05);self._refreshing=False;self._closed=False;self._close_requested=False;self._close_allowed=False;self.close_callback=None;self.cleanup_wait=False;self.metadata={};self.tasks=[];self.feedback_until=0;self.optimistic=None;self.delayed_value=None
        layout=QHBoxLayout(self);self.left=QWidget();left=QVBoxLayout(self.left);layout.addWidget(self.left);self.left.setMaximumWidth(330)
        self.pending_label=QLabel();self.pending_label.setWordWrap(True);left.addWidget(self.pending_label)
        self.new_button=QPushButton('新建审核批次…');left.addWidget(self.new_button);self.new_button.clicked.connect(self.create_batch)
        self.discard_button=QPushButton('放弃当前家族的未完成修改');left.addWidget(self.discard_button);self.discard_button.clicked.connect(self.discard)
        summary_button=QPushButton('查看批次结果摘要');left.addWidget(summary_button);summary_button.clicked.connect(self.result_summary)
        legacy=QPushButton('导入旧压缩历史…');left.addWidget(legacy);legacy.clicked.connect(self.import_legacy)
        self.batches=QComboBox();left.addWidget(self.batches);self.batches.currentIndexChanged.connect(self.batch_selected)
        row=QHBoxLayout();left.addLayout(row);self.resume_button=QPushButton('继续');self.pause_button=QPushButton('暂停');self.abandon_button=QPushButton('放弃批次')
        for button in (self.resume_button,self.pause_button,self.abandon_button):row.addWidget(button)
        self.resume_button.clicked.connect(lambda:self.phase('active'));self.pause_button.clicked.connect(lambda:self.phase('paused'));self.abandon_button.clicked.connect(self.abandon)
        self.families=QListWidget();left.addWidget(self.families,1);self.families.itemSelectionChanged.connect(self.family_selected)
        self.summary=QLabel();self.summary.setWordWrap(True);left.addWidget(self.summary)
        center=QVBoxLayout();layout.addLayout(center,1);self.message=QLabel('请选择待审核成果或继续已有审核。');self.message.setWordWrap(True);center.addWidget(self.message)
        self.stack=QStackedWidget();center.addWidget(self.stack,1);self.compare=QWidget();compare=QVBoxLayout(self.compare);compare.setContentsMargins(0,0,0,0)
        self.player=MpvPlayback(s,self);compare.addWidget(self.player.widget,1);self.placeholder=QLabel();self.placeholder.setWordWrap(True);self.placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter);self.placeholder.setProperty('themePlaceholder',True);compare.addWidget(self.placeholder,1);self.placeholder.hide()
        info=QHBoxLayout();compare.addLayout(info);self.cards=[]
        for side in ('left','right'):
            card=QPushButton('');card.setAutoDefault(False);card.setDefault(False);card.setMinimumHeight(112);card.setStyleSheet('text-align:left;padding:8px;');card.clicked.connect(lambda checked=False,side=side:self.choose(side));info.addWidget(card,1);self.cards.append(card)
        self.stack.addWidget(self.compare);self.results=QPlainTextEdit();self.results.setReadOnly(True);self.stack.addWidget(self.results)
        self.slider=QSlider(Qt.Orientation.Horizontal);center.addWidget(self.slider);self.clock=QLabel('00:00 / 00:00');center.addWidget(self.clock)
        controls=ControlFlow();center.addLayout(controls);self.play_button=QPushButton('播放');self.stop_button=QPushButton('暂停播放');self.full_button=QPushButton('全屏 / 返回');self.undo_button=QPushButton('撤销最近选择');self.skip_button=QPushButton('跳过家族');self.single_button=QPushButton('确认唯一候选');exit_button=QPushButton('暂停并退出')
        for button in (self.play_button,self.stop_button,self.full_button,self.undo_button,self.skip_button,self.single_button,exit_button):controls.addWidget(button)
        from video_workbench.ui.audio_controls import AudioControls
        self.audio_controls=AudioControls(s,self.player,self);controls.addWidget(self.audio_controls)
        from video_workbench.ui.review_static import ReviewStatic
        self.static_compare=ReviewStatic(self);controls.addWidget(self.static_compare.button)
        self.play_button.clicked.connect(self.player.play);self.stop_button.clicked.connect(self.player.pause);self.full_button.clicked.connect(self.fullscreen);self.undo_button.clicked.connect(self.undo);self.skip_button.clicked.connect(self.skip);self.single_button.clicked.connect(self.single);exit_button.clicked.connect(self.close)
        self.slider.sliderReleased.connect(lambda:self.player.seek(self.slider.value()/1000));self.player.position.connect(self.position);self.player.selection_ready.connect(self.presented);self.player.error.connect(self.player_error);self.player.choice.connect(self.native_choice)
        from video_workbench.ui.local_keys import LocalKeys
        self.keys=LocalKeys(self,lambda key:key in ('1','2','Delete','Left','Right','Up','Down','Space','M','Escape','F11'),self.handle_key);self.player.key_pressed.connect(lambda key,generation:self.keys.native(key) if generation==self.player.token else None)
        self.cards[0].setToolTip('1 选择左侧版本；与鼠标点击相同');self.cards[1].setToolTip('2 选择右侧版本；与鼠标点击相同');self.play_button.setToolTip('Space 播放/暂停');self.skip_button.setToolTip('跳过家族；↑/↓ 按左侧列表顺序浏览，不等同跳过')
        from video_workbench.ui.review_cleanup import ReviewCleanup
        self.cleanup=ReviewCleanup(self,parent.file_operations);center.addWidget(self.cleanup)
        self.timer=QTimer(self);self.timer.setInterval(30);self.timer.timeout.connect(self.poll);self.timer.start();self.f.changed.connect(self.refresh);self.refresh()
        from video_workbench.ui.visual import review_style
        review_style(self)
    def refresh(self):
        if self._closed or self.pending or self.delayed_value is not None:return
        self._refreshing=True;self.pending_label.setText(f'后续待审核成果：{len(self.f.pending_review())} 个版本\n逻辑淘汰不会删除、回收或覆盖文件。')
        self.batches.clear()
        for b in sorted(self.f.reviews.values(),key=lambda b:b['created'],reverse=True):self.batches.addItem(b['name']+' · '+self.flow.status(b),b['id'])
        index=self.batches.findData(self.batch_id)
        if index<0:index=0
        self.batches.setCurrentIndex(index);self.batch_id=self.batches.currentData();self.families.clear()
        b=self.f.reviews.get(self.batch_id)
        if b:
            target=self.family_id if self.family_id in b['families'] else b.get('current_family_id')
            if target is None and all(not self.flow.unfinished(f) for f in b['families'].values()):target=next(iter(b['families']))
            for fid,f in b['families'].items():
                alive=self.flow.alive(f);status='重新审核中（旧结论保留）' if f.get('redo') else '已完成' if f.get('conclusion') else '已跳过' if fid in b.get('skipped',[]) else f'剩余{len(alive)}/{len(f["candidates"])}'
                v=self.f.versions[f['candidates'][0]];item=QListWidgetItem(title(v)+' · '+status);item.setData(Qt.ItemDataRole.UserRole,fid);item.setToolTip(fid);self.families.addItem(item)
                if fid==target:self.families.setCurrentItem(item)
            self.family_id=target;done=sum(not self.flow.unfinished(f) for f in b['families'].values());self.summary.setText(f'家族完成 {done}/{len(b["families"])}\n{self.flow.status(b)}')
        else:self.family_id=None;self.summary.setText('尚未创建审核批次')
        self._refreshing=False;self.render();self.cleanup.refresh()
    def batch_selected(self,*args):
        if self._refreshing or self.pending or self.delayed_value is not None:return
        self.batch_id=self.batches.currentData();self.family_id=None;self.loaded_key=None;self.refresh()
    def family_selected(self):
        if self._refreshing or self.pending or self.delayed_value is not None:return
        item=self.families.currentItem()
        if not item:return
        fid=item.data(Qt.ItemDataRole.UserRole)
        if fid==self.family_id:return
        b=self.f.reviews[self.batch_id];self.family_id=fid;self.cleanup.refresh()
        if b.get('phase')=='abandoned' or b['families'][fid].get('conclusion'):self.render()
        else:self.do(self.flow.navigate(self.batch_id,fid))
    def do(self,receipt,callback=None):
        if self.pending:return
        self.ready_before_write=self.ready;self.pending=receipt;self.pending_callback=callback;self.message.setText('正在保存审核事实…');self.ready=False;self.set_controls()
    def poll(self):
        self.static_compare.tick()
        if self.pending and self.pending.done.is_set():
            r=self.pending;callback=self.pending_callback;self.pending=None;self.pending_callback=None
            self.ready=getattr(self,'ready_before_write',False) and bool(self.player.proc)
            if r.error:
                self.optimistic=None;self.feedback_until=0;self.loaded_key=None;self.refresh();self.message.setText('操作未提交，选择保留：'+r.error);self._close_requested=False
            else:
                if callback:callback(r.value)
                if self.delayed_value is None:self.refresh()
            if self._close_requested and not self._close_allowed:self.close()
    def create_batch(self):
        if self.pending:return
        d=ReviewSources(self.s,self)
        if d.exec()!=QDialog.DialogCode.Accepted or not d.scope:return
        self.do(self.f.freeze_review(d.name.text().strip() or '成果审核',expected_scope=d.scope['scope_token'],**d.kwargs),self.created)
    def created(self,key):self.batch_id=key;self.family_id=None;self.loaded_key=None
    def discard(self):
        if not self.family_id or self.pending or self.delayed_value is not None:return
        self.optimistic=None;self.do(self.flow.discard_redo(self.batch_id,self.family_id))
    def result_summary(self):
        b=self.f.reviews.get(self.batch_id)
        if not b:return
        self.show_results(b);d=QDialog(self);d.setWindowTitle('批次结果摘要 · 文件未删除');d.resize(800,600)
        box=QVBoxLayout(d);text=QPlainTextEdit(self.results.toPlainText());text.setReadOnly(True);box.addWidget(text);d.exec()
    def import_legacy(self):
        if self.pending:return
        d=LegacyImport(self.s,self)
        if d.exec()==QDialog.DialogCode.Accepted:
            ids=d.selected_ids()
            if ids:self.do(self.f.confirm_legacy(d.rows,ids))
    def phase(self,phase):
        if not self.batch_id or self.pending:return
        self.player.pause();self.do(self.flow.set_phase(self.batch_id,phase))
    def abandon(self):
        if not self.batch_id or self.pending:return
        if QMessageBox.question(self,'放弃审核批次','保留已经完成的家族结论；未完成的选择保留为只读记录并释放占用，之后可重新创建审核。不会删除任何文件。继续？')!=QMessageBox.StandardButton.Yes:return
        self.phase('abandoned')
    def choose(self,side):
        if self.static_compare.active or self._close_requested or self._closed or not self.ready or self.pending or self.delayed_value is not None or time.monotonic()-self.last_choice<self.click_quiet:return
        b=self.f.reviews[self.batch_id];state=self.flow.state(self.batch_id,self.family_id)
        if b.get('phase')=='abandoned' or (b.get('phase','active')!='active' and not state['completed']):return
        if state['token']!=self.pair_token or not state['pair']:return
        winner=state['pair'][0 if side=='left' else 1]
        self.last_choice=time.monotonic();self.player.pause()
        self.optimistic=None if state['selected']==winner else winner
        self.paint_selection(self.optimistic)
        QTimer.singleShot(round(self.click_quiet*1000)+30,self.enable_after_quiet)
        if state['selected']==winner:
            self.do(self.flow.clear_selection(self.batch_id,self.family_id,state['token']),self.cleared)
        else:
            self.feedback_until=time.monotonic()+.32
            self.do(self.flow.choose(self.batch_id,self.family_id,winner,state['token']),self.chosen)
    def cleared(self,_):self.optimistic=None;self.loaded_key=None
    def chosen(self,value):
        self.delayed_value=value;self.set_controls()
        QTimer.singleShot(max(1,round(max(0,self.feedback_until-time.monotonic())*1000)),self.finish_feedback)
    def finish_feedback(self):
        if self._closed:return
        value=self.delayed_value;self.delayed_value=None;self.optimistic=None
        if not value:return
        b=self.f.reviews[self.batch_id];self.family_id=b.get('current_family_id') or value['family_id'];self.loaded_key=None;self.refresh()
    def enable_after_quiet(self):
        if not self._closed:self.set_controls()
    def native_choice(self,side,token):
        if not self.static_compare.active and token==self.pair_token:self.choose(side)
    def undo(self):
        if self.batch_id and not self.pending and self.delayed_value is None:self.do(self.flow.undo(self.batch_id),self.undo_done)
    def undo_done(self,fid):self.family_id=fid;self.loaded_key=None
    def skip(self):
        if self.batch_id and self.family_id and not self.pending:self.do(self.flow.skip(self.batch_id,self.family_id),self.skipped)
    def skipped(self,fid):self.family_id=fid;self.loaded_key=None
    def single(self):
        if not self.batch_id or not self.family_id or self.pending:return
        state=self.flow.state(self.batch_id,self.family_id)
        self.do(self.flow.complete_single(self.batch_id,self.family_id,state['revision']),lambda _:self.chosen({'family_id':self.family_id}))
    def set_controls(self):
        file_busy=self.cleanup_wait or bool(self.parent().file_operations.inflight)
        b=self.f.reviews.get(self.batch_id);f=b['families'].get(self.family_id) if b else None;active=bool(b and b.get('phase')!='abandoned' and f and (b.get('phase','active')=='active' or not self.flow.unfinished(f)) and not self.pending and self.delayed_value is None and not file_busy)
        for card in self.cards:card.setEnabled(active and self.ready and time.monotonic()-self.last_choice>=self.click_quiet)
        for widget in (self.new_button,self.batches,self.families,self.resume_button,self.pause_button,self.abandon_button):widget.setEnabled(not bool(self.pending) and self.delayed_value is None)
        self.undo_button.setEnabled(bool(self.delayed_value is None and b and b.get('phase')!='abandoned' and any(f.get('choices') for f in b['families'].values()) and not self.pending))
        self.discard_button.setVisible(bool(f and f.get('redo')));self.discard_button.setEnabled(not self.pending and self.delayed_value is None)
        self.skip_button.setEnabled(active and bool(f and self.flow.unfinished(f))); self.single_button.setVisible(bool(f and len(f['candidates'])==1 and not f.get('conclusion')));self.single_button.setEnabled(active and bool(f and len(f['candidates'])==1 and all(v['valid'] for v in self.f.candidates(self.batch_id,self.family_id))))
        self.paint_selection(self.optimistic if self.pending or self.delayed_value is not None else self.flow.state(self.batch_id,self.family_id)['selected'] if f else None)
        self.play_button.setEnabled(bool(self.player.proc) and not file_busy);self.stop_button.setEnabled(bool(self.player.proc));self.slider.setEnabled(bool(self.player.proc))
    def render(self):
        b=self.f.reviews.get(self.batch_id)
        if self.cleanup_wait or self.parent().file_operations.inflight:
            self.retire();self.message.setText('正在整理文件，暂停比较播放');return
        if not b or not self.family_id:
            self.retire();self.stack.setCurrentWidget(self.results);self.results.setPlainText('请选择待审核来源或一个已有审核批次。')
            if b:
                self.show_results(b);self.message.setText('剩余未完成家族已跳过；可从左侧选择家族继续，或暂停审核。')
            self.set_controls();return
        f=b['families'][self.family_id];state=self.flow.state(self.batch_id,self.family_id);pair=state['pair']
        self.set_controls()
        if not pair:
            self.retire();self.stack.setCurrentWidget(self.results);self.show_results(b)
            if not f.get('conclusion') and len(state['alive'])==1 and b.get('phase')!='abandoned':
                if all(v['valid'] for v in self.f.candidates(self.batch_id,self.family_id)):self.message.setText('唯一有效候选，无需双视频比较；点击“确认唯一候选”保存结论。')
                else:self.message.setText('唯一候选文件缺失或身份变化，不能确认完成；可暂停、跳过或放弃。')
            else:self.message.setText(self.flow.status(b)+'；所有淘汰均为逻辑记录，文件保持原样。')
            self.set_controls();return
        self.stack.setCurrentWidget(self.compare)
        try:self.flow.valid(self.f.data,f)
        except (ValueError,OSError) as exc:
            self.retire();self.stack.setCurrentWidget(self.compare);self.fill_cards(pair);self.paint_selection(state['selected']);self.player.widget.hide();self.placeholder.show();self.placeholder.setText('原文件已回收或身份不可用；保留版本记录，不播放失效路径');self.message.setText(str(exc)+'；可暂停、恢复文件或查看历史，不会自动淘汰。');self.set_controls();return
        self.placeholder.hide();self.player.widget.show()
        key=(self.batch_id,self.family_id,state['token'])
        if self.loaded_key==key:
            self.paint_selection(state['selected'])
            if self.ready and hasattr(self,'playback_notice'):self.message.setText(('审核已暂停；点击左侧继续后方可选择。\n' if b.get('phase')=='paused' else '')+self.playback_notice)
            self.set_controls();return
        self.retire();self.loaded_key=key;self.pair_token=state['token'];self.stack.setCurrentWidget(self.compare);self.message.setText('正在读取完整视频；不重新编码，不生成中间视频。');self.fill_cards(pair);self.paint_selection(state['selected'])
        generation=self.render_generation;versions=[dict(self.f.versions[k]) for k in pair];ffprobe=self.s.settings.ffprobe
        def probe():
            infos=[]
            for v in versions:
                p=subprocess.run([ffprobe,'-v','error','-show_format','-show_streams','-of','json',v['path']],capture_output=True,timeout=15,creationflags=subprocess.CREATE_NO_WINDOW)
                if p.returncode:raise ValueError(p.stderr.decode('utf8','replace')[-600:])
                info=json.loads(p.stdout);videos=[x for x in info.get('streams',[]) if x.get('codec_type')=='video']
                if len(videos)!=1:raise ValueError('当前审核只支持可明确选择的单视频轨道文件')
                info['duration']=float(info.get('format',{}).get('duration',0))
                if info['duration']<=0:raise ValueError('无法确认有效视频时长')
                infos.append(info)
            return {'generation':generation,'versions':versions,'infos':infos}
        def safe_probe():
            try:
                if getattr(self.s.repo,'library',False):
                    from contextlib import ExitStack
                    from video_workbench.infrastructure.source_read import SourceRead
                    with ExitStack() as stack:
                        for v in versions:stack.enter_context(SourceRead(v['path'],v['identity']))
                        return probe()
                return probe()
            except Exception as exc:return {'generation':generation,'error':str(exc)}
        task=Call(safe_probe);task.review_generation=generation;self.tasks.append(task);task.signals.done.connect(self.probed);QThreadPool.globalInstance().start(task)
    def probed(self,data):
        if self._closed or self._close_requested:return
        self.tasks[:]=[t for t in self.tasks if getattr(t,'review_generation',None)!=data.get('generation')]
        if data.get('generation')!=self.render_generation:return
        if data.get('error'):
            self.message.setText('无法比较：'+data['error']);self.ready=False;self.set_controls();return
        if data['generation']!=self.render_generation:return
        state=self.flow.state(self.batch_id,self.family_id)
        if state['token']!=self.pair_token:return
        try:self.flow.valid(self.f.data,self.f.reviews[self.batch_id]['families'][self.family_id])
        except ValueError as exc:self.player_error(str(exc));return
        a,b=data['infos'];duration=min(a['duration'],b['duration']);self.slider.setRange(0,int(duration*1000));self.slider.setValue(0)
        for v,info in zip(data['versions'],data['infos']):
            video=next(x for x in info['streams'] if x['codec_type']=='video')
            try:fps=float(Fraction(video.get('avg_frame_rate','0')))
            except (ValueError,ZeroDivisionError):fps=0
            self.metadata[v['id']]={'width':video.get('width'),'height':video.get('height'),'codec':video.get('codec_name'),'fps':round(fps,3)}
        self.fill_cards(state['pair']);self.paint_selection(state['selected']);self.playback_notice=f'共同可比区间 {duration:.2f} 秒（各全长 {a["duration"]:.2f} / {b["duration"]:.2f} 秒）；尾段差异不代表已比较。仅播放基准侧音轨，按各自起点计时；不同帧率/时间偏移不保证逐帧对齐。点击画面或卡片勾选保留；再次点击勾选侧取消。已完成家族的修改从首组重新审核。'
        self.message.setText(('审核已暂停；点击左侧继续后方可选择。\n' if self.f.reviews[self.batch_id].get('phase')=='paused' else '')+self.playback_notice)
        payload={'source':data['versions'][0]['path'],'start':0,'end':duration,'duration':duration,'streams':a['streams']}
        left,right=data['versions']
        # Prefer the compared parent even when it is on the right; otherwise left is the explicit comparison baseline.
        from video_workbench.ui.audio_controls import comparison_audio_side
        payload['audio_side']=comparison_audio_side(left,right,self.f.versions)
        payload['external_streams']=b['streams']
        payload['source_identity']=left['identity'];payload['output_identity']=right['identity']
        self.static_compare.set_media(data,duration)
        self.player.load_pair(payload,data['versions'][1]['path'],selection=self.pair_token);self.player.play();self.set_controls()
    def version_status(self,key):
        v=self.f.versions[key];state=v.get('file_state','online')
        if state=='recycled':return '已移入回收站'
        if state!='online':return '文件状态待核查'
        family=self.f.families.get(v['family_id'],{})
        return '已淘汰 · 待回收' if key in family.get('eliminated',[]) else '正常'
    def fill_cards(self,pair):
        self.display_pair=list(pair)
        for n,key in enumerate(pair):
            v=self.f.versions[key];m=self.metadata.get(key,v.get('metadata',{}));summary=json.dumps(v.get('encoding_summary',{}),ensure_ascii=False)
            self.cards[n].setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
            self.cards[n].base_text=f'{"左侧" if n==0 else "右侧"}：{title(v)[:55]}\n{amount(v)} · {m.get("width","?")}×{m.get("height","?")} · {m.get("fps","?")}fps · {m.get("codec","读取中")}\n{self.version_status(key)} · {"还原文件后才能比较" if v.get("file_state")=="recycled" else "单击勾选保留 / 再次单击取消"}'
            self.cards[n].setToolTip(v['path']+'\n'+summary)
    def paint_selection(self,selected):
        pair=getattr(self,'display_pair',[])
        for n,card in enumerate(self.cards):
            checked=bool(n<len(pair) and pair[n]==selected)
            card.setText(('✓ 已选择保留  ' if checked else '□  ')+getattr(card,'base_text',''))
            card.setStyleSheet('text-align:left;padding:8px;'+('border:3px solid #278856;background:#d5f2df;color:#11251a;' if checked else ''))
    def presented(self,token):
        if self._closed or token!=self.pair_token or not self.pair_token or self.pending:return
        self.ready=True;self.set_controls()
    def player_error(self,text):self.ready=False;self.message.setText('播放器不可用：'+text+'；可暂停或跳过，不影响编码队列。');self.set_controls()
    def position(self,seconds):
        if not self.slider.isSliderDown():self.slider.setValue(round(seconds*1000))
        self.clock.setText(f'{seconds:.2f} / {self.slider.maximum()/1000:.2f} 秒')
    def show_results(self,b):
        lines=[b['name'],self.flow.status(b),'审核选择只改变结论；实际回收通过待回收文件区域单独执行。','']
        for fid,f in b['families'].items():
            lines.append('家族 '+fid[:10]);conclusion=f.get('conclusion')
            if conclusion and self.f.families[fid]['review_revision']!=f['family_revision']+1:lines.append('已有后续审核修订；以下是本批次的历史结论。')
            for key in f['candidates']:
                v=self.f.versions[key];state='已移入回收站' if v.get('file_state')=='recycled' else '保留' if conclusion and key==conclusion['kept'] else '已淘汰 · 待回收' if conclusion else '未最终确认'
                lines.append(f'{state} · {amount(v)} · {"存在且身份匹配" if self.f.live(v) else "缺失或身份变化"}\n{v["path"]}')
            lines.append('')
        self.results.setPlainText('\n'.join(lines))
    def retire(self):
        self.static_compare.invalidate(clear_media=True)
        self.render_generation+=1;self.loaded_key=None;self.ready=False;self.pair_token='';self.player.release()
    def handle_key(self,key):
        if self.static_compare.active:return
        if key in ('1','2'):
            side=0 if key=='1' else 1
            if self.cards[side].isEnabled():self.choose('left' if side==0 else 'right')
        elif key in ('Left','Right'):self.player.seek_relative(-5 if key=='Left' else 5)
        elif key=='Delete':self.cleanup.recycle_retired()
        elif key in ('Up','Down'):
            if self.pending or self.delayed_value is not None or not self.families.isEnabled() or self.cleanup_wait or self.parent().file_operations.inflight:return
            row=self.families.currentRow()+(-1 if key=='Up' else 1)
            if 0<=row<self.families.count():self.families.setCurrentRow(row)
        elif key=='M':self.audio_controls.state.toggle()
        elif key=='Space':
            if self.play_button.isEnabled():self.player.toggle()
        elif key=='F11':self.fullscreen()
        elif key=='Escape':
            if self.isFullScreen():self.fullscreen()
            else:self.reject()
    def fullscreen(self):
        if self.isFullScreen():
            self.showMaximized() if self.normal_maximized else self.showNormal()
        else:
            self.normal_maximized=self.isMaximized();self.showFullScreen()
        self.keys.focus_view(self.compare if self.compare.isVisible() else self)
    def reject(self):
        if not self._closed:self.close()
    def close_after(self,callback):self.close_callback=callback;self.close()
    def closeEvent(self,event):
        if self._close_allowed:
            self._closed=True;self.timer.stop();self.retire();self.f.changed.disconnect(self.refresh);event.accept()
            if self.close_callback:QTimer.singleShot(0,self.close_callback)
            return
        if self.cleanup_wait or self.parent().file_operations.inflight:
            event.ignore();self.message.setText('文件操作进行中，请等待回执后关闭审核窗口');return
        event.ignore();self._close_requested=True;self.static_compare.invalidate(clear_media=True);self.player.pause()
        if self.pending:return
        b=self.f.reviews.get(self.batch_id)
        if b and b.get('phase')!='abandoned' and any(self.flow.unfinished(f) for f in b['families'].values()):
            self.do(self.flow.set_phase(self.batch_id,'paused'),lambda _:self.allow_close())
        else:self.allow_close()
    def allow_close(self):self._close_allowed=True;QTimer.singleShot(0,self.close)
