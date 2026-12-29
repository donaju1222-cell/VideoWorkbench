"""Shared Shell operations, explicit selection, and persistent recycle receipts."""
from pathlib import Path
from datetime import datetime
from PySide6.QtCore import Qt,QThreadPool
from PySide6.QtWidgets import *
from video_workbench.adapters.vidcoder import Call
from video_workbench.application.review_cleanup import eligible,risk

class ReviewCleanup(QGroupBox):
    def __init__(self,center,operations):
        super().__init__('文件整理（回收不等于立即释放空间）');self.center=center;self.s=center.s;self.ops=operations;self.task=None;self.selection_scope=None
        box=QVBoxLayout(self)
        self.retired_button=QPushButton('将已淘汰版本移入回收站');box.addWidget(self.retired_button);self.retired_button.clicked.connect(self.recycle_retired);self.retired_button.setProperty('visualRole','danger')
        self.pending_toggle=QToolButton();self.pending_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon);self.pending_toggle.setCheckable(True);self.pending_toggle.setChecked(False);self.pending_toggle.setArrowType(Qt.ArrowType.RightArrow);box.addWidget(self.pending_toggle)
        self.pending_body=QWidget();pending=QVBoxLayout(self.pending_body);pending.setContentsMargins(0,0,0,0);box.addWidget(self.pending_body)
        note=QLabel('列表复选框仅确定本次回收范围；上方视频勾号表示保留。');note.setWordWrap(True);pending.addWidget(note)
        self.rows=QTreeWidget();self.rows.setHeaderLabels(['待回收文件 / 原路径','大小','说明']);self.rows.setMaximumHeight(125);pending.addWidget(self.rows)
        bar=QHBoxLayout();pending.addLayout(bar)
        for name,fn in [('刷新待回收清单',self.refresh),('移入回收站',self.recycle)]:
            button=QPushButton(name);button.clicked.connect(fn);bar.addWidget(button)
        self.pending_body.hide();self.pending_toggle.toggled.connect(self.toggle_pending)
        heading=QHBoxLayout();box.addLayout(heading);heading.addWidget(QLabel('回收站记录'));self.record_scope=QComboBox();self.record_scope.addItems(['当前家族','整个批次']);heading.addWidget(self.record_scope);heading.addStretch()
        self.records=QTreeWidget();self.records.setHeaderLabels(['文件 / 原路径','大小 / 回收时间','当前状态']);self.records.setMaximumHeight(110);box.addWidget(self.records)
        self.empty=QLabel('当前范围暂无回收记录');box.addWidget(self.empty)
        self.restore_button=QPushButton('还原选中文件');box.addWidget(self.restore_button);self.restore_button.clicked.connect(self.restore);self.records.currentItemChanged.connect(self.restore_state)
        self.record_scope.currentIndexChanged.connect(self.refresh_records)
        self.ops.finished.connect(self.finished);self.refresh()
    def toggle_pending(self,expanded):
        self.pending_body.setVisible(expanded);self.pending_toggle.setArrowType(Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow)
    def origin(self,record):
        # Stable recorded batch/version IDs only; never infer from a file path.
        source=record.get('review')
        if not isinstance(source,(list,tuple)) or len(source)!=2:return None
        bid,vid=source
        if not isinstance(bid,str) or not isinstance(vid,str):return None
        batch=self.s.families.reviews.get(bid);v=self.s.families.versions.get(vid)
        if not batch or not v:return None
        fid=v['family_id'];f=batch['families'].get(fid)
        if not f or vid not in f['candidates']:return None
        return bid,fid,vid
    def restored(self,record):
        return any(x.get('restore_of')==record['id'] and x['status']=='成功' and not x.get('persistence_error') for x in self.ops.history)
    def refresh(self):
        scope=(self.center.batch_id,self.center.family_id)
        checks={self.rows.topLevelItem(i).data(0,Qt.ItemDataRole.UserRole):self.rows.topLevelItem(i).checkState(0) for i in range(self.rows.topLevelItemCount())} if scope==self.selection_scope else {}
        self.selection_scope=scope;self.rows.clear();bid,fid=scope;b=self.s.families.reviews.get(bid)
        if b:
            seen=set()
            families=[b['families'][fid]] if fid in b['families'] else list(b['families'].values())
            for f in families:
                for vid in f['candidates']:
                    v=self.s.families.versions[vid];identity=(v['identity']['device'],v['identity']['file_id'])
                    if identity in seen:continue
                    seen.add(identity)
                    try:eligible(self.s,self.ops,bid,vid)
                    except (ValueError,OSError,KeyError,IndexError,TypeError):continue
                    item=QTreeWidgetItem([Path(v['path']).name,f'{v["identity"]["size"]/1048576:.2f} MiB','外部项目路径依赖风险；默认不选' if risk(v['path']) else '列表选择仅表示本次回收范围'])
                    item.setToolTip(0,v['path']);item.setData(0,Qt.ItemDataRole.UserRole,vid)
                    item.setCheckState(0,checks.get(vid,Qt.CheckState.Unchecked if risk(v['path']) else Qt.CheckState.Checked));self.rows.addTopLevelItem(item)
        self.pending_toggle.setText(f'待回收文件（{self.rows.topLevelItemCount()} 项可整理）')
        self.pending_toggle.setToolTip('当前家族的有效候选；未选择家族时显示当前批次。收起不会执行文件操作。')
        self.retired_button.setEnabled(bool(fid) and self.rows.topLevelItemCount()>0 and not self.ops.inflight and not self.task and not self.s.families.busy)
        self.refresh_records()
    def recycle_retired(self):
        self.refresh()
        if not self.retired_button.isEnabled():return
        for i in range(self.rows.topLevelItemCount()):self.rows.topLevelItem(i).setCheckState(0,Qt.CheckState.Checked)
        self.recycle()
    def refresh_records(self,*args):
        old=self.records.currentItem();selected=old.data(0,Qt.ItemDataRole.UserRole)['id'] if old else None
        self.records.clear();bid=self.center.batch_id;fid=self.center.family_id
        for record in self.ops.history:
            if record.get('operation')!='recycle':continue
            origin=self.origin(record)
            if not origin or origin[0]!=bid or (self.record_scope.currentIndex()==0 and origin[1]!=fid):continue
            size=record.get('size');size=f'{size/1048576:.2f} MiB' if isinstance(size,(int,float)) else '大小未知'
            try:when=datetime.fromtimestamp(float(record['at'])).strftime('%Y-%m-%d %H:%M:%S')
            except (ValueError,KeyError,TypeError,OSError,OverflowError):when='时间未知'
            status='待核查' if record.get('persistence_error') else '已还原' if self.restored(record) else '已回收' if record['status']=='成功' else record['status']
            item=QTreeWidgetItem([Path(record['path']).name,size+' / '+when,status+' '+record.get('error','')]);item.setToolTip(0,record['path']);item.setData(0,Qt.ItemDataRole.UserRole,record);self.records.addTopLevelItem(item)
            if record['id']==selected:self.records.setCurrentItem(item)
        self.empty.setVisible(self.records.topLevelItemCount()==0);self.records.setVisible(self.records.topLevelItemCount()>0);self.restore_state()
    def restore_state(self,*args):
        item=self.records.currentItem();record=item.data(0,Qt.ItemDataRole.UserRole) if item else None
        self.restore_button.setEnabled(bool(record and record['status']=='成功' and not record.get('persistence_error') and record.get('recycle_path') and not self.restored(record) and not self.ops.inflight))
    def finished(self,_):self.refresh();self.center.set_controls()
    def recycle(self):
        if self.task or self.ops.inflight:return
        ids=[self.rows.topLevelItem(i).data(0,Qt.ItemDataRole.UserRole) for i in range(self.rows.topLevelItemCount()) if self.rows.topLevelItem(i).checkState(0)==Qt.CheckState.Checked]
        try:
            if not ids:raise ValueError('请勾选待整理文件')
            if self.s.families.busy:raise ValueError('审核事实正在保存，请稍后重试')
            parent=self.center.parent();ref=getattr(parent,'refinement',None)
            if ref and (getattr(ref.player,'proc',None) or getattr(getattr(ref,'preview',None),'identity',None) or getattr(getattr(ref,'preview',None),'pending',False) or getattr(getattr(ref,'preview',None),'preparing',None)):raise ValueError('请先停止手动编码预览')
            versions=[eligible(self.s,self.ops,self.center.batch_id,vid) for vid in ids]
        except (ValueError,OSError,KeyError) as exc:QMessageBox.warning(self,'暂不能整理',str(exc));return
        text='仅移入Windows回收站，不永久删除，不覆盖保留版本。\n'+'\n'.join(v['path'] for v in versions)+f'\n合计 {sum(v["identity"]["size"] for v in versions)/1048576:.2f} MiB。外部应用引用无法全部判断。继续？'
        if QMessageBox.question(self,'确认具体回收范围',text)!=QMessageBox.StandardButton.Yes:return
        proc=self.center.player.proc;self.center.retire();self.center.cleanup_wait=True;self.center.set_controls();bid=self.center.batch_id
        def wait_release():
            try:
                if proc:proc.wait(timeout=5)
                return {'ok':True}
            except Exception as exc:return {'error':'播放器尚未退出，未执行回收：'+str(exc)}
        def ready(result):
            self.task=None;self.center.cleanup_wait=False
            if result.get('error'):QMessageBox.warning(self,'未执行',result['error'])
            else:
                for vid,v in zip(ids,versions):self.ops.run('recycle',[v['path']],review=(bid,vid))
            self.center.set_controls();self.refresh()
        self.task=Call(wait_release);self.task.signals.done.connect(ready);QThreadPool.globalInstance().start(self.task)
    def restore(self):
        item=self.records.currentItem()
        if not item:return
        try:self.ops.restore(item.data(0,Qt.ItemDataRole.UserRole))
        except (ValueError,OSError) as exc:QMessageBox.warning(self,'还原不可用',str(exc))

