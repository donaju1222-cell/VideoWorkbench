from pathlib import Path
from PySide6.QtCore import Qt,Signal
from PySide6.QtWidgets import *
from video_workbench.ui.dialogs import button
from copy import deepcopy
from video_workbench.application.auto_policy import DEFAULT
from video_workbench.domain.models import FolderBatch,MediaAsset,EditSession

class AutoWorkspace(QWidget):
    member_operation_finished=Signal(str,str)
    member_locate_requested=Signal(str)
    queue_changed=Signal()
    scope_changed=Signal(object)
    select_scope=Signal(object)
    def __init__(self,service,background):
        super().__init__();self.s=service;self.background=background;self.loading=False;self.current_asset=lambda:None
        outer=QVBoxLayout(self);outer.setContentsMargins(0,0,0,0);self.scroll=QScrollArea();self.scroll.setWidgetResizable(True);outer.addWidget(self.scroll);content=QWidget();self.scroll.setWidget(content);layout=QVBoxLayout(content);layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize);layout.addWidget(QLabel('自动压缩配置'))
        from video_workbench.ui.auto_profiles import AutoProfiles
        self.profiles=AutoProfiles(service);layout.addWidget(self.profiles);self.profiles.changed.connect(self.strategy_changed);self.profiles.setSizePolicy(QSizePolicy.Policy.Preferred,QSizePolicy.Policy.Minimum)
        title_row=QHBoxLayout();layout.addLayout(title_row);title_row.addWidget(QLabel('压缩队列'));title_row.addStretch(1)
        from video_workbench.ui.asset_navigation import MemberTree
        self.batches=MemberTree();self.batches.locate_requested.connect(self.member_locate_requested.emit);self.batches.setHeaderLabels(['队列 / 视频','进度与配置']);self.batches.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection);self.batches.setMinimumHeight(160);self.batches.setColumnWidth(0,180);self.batches.setToolTip('批次成员复选框用于设置参照；高亮选择用于移除成员。完整文件名可悬停查看。');layout.addWidget(self.batches,1)
        self.batches.itemDoubleClicked.connect(lambda item,column:self.member_details());self.batches.currentItemChanged.connect(self.load_batch)
        row=QGridLayout();row.setColumnStretch(0,1);row.setColumnStretch(1,1);layout.addLayout(row)
        self.add_button=QPushButton('加入队列');row.addWidget(self.add_button,0,0);self.add_button.clicked.connect(lambda:self.change_current_member());self.add_button.setProperty('visualRole','primary');self.add_button.setToolTip('将素材中心当前视频加入所选准备队列（=），不是批量勾选集合；不会立即编码。')
        self.remove_current_button=QPushButton('移出当前视频');row.addWidget(self.remove_current_button,0,1);self.remove_current_button.clicked.connect(lambda:self.change_current_member(remove=True));self.remove_current_button.setToolTip('从所选准备队列移出素材中心当前视频（-），不删除文件、队列或任务。')
        self.delete_button=QPushButton('删除待提交队列');row.addWidget(self.delete_button,1,0,1,2);self.delete_button.clicked.connect(self.delete_preparation);self.delete_button.setProperty('visualRole','danger')
        more=QToolButton();more.setText('新建压缩队列');more.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup);more.clicked.connect(self.create_selected);more.setToolTip('使用素材中心当前勾选的视频创建新的命名压缩队列，不会立即开始编码。右侧箭头打开组织和扫描操作。');title_row.addWidget(more);self.create_button=more;menu=QMenu(more);more.setMenu(menu);self.batch_actions={};menu.aboutToShow.connect(self.update_batch_actions)
        self.batches.itemSelectionChanged.connect(self.update_batch_actions)
        for title,fn in [('将勾选视频加入队列',self.add_selected),('共享素材选择',self.shared),('添加文件夹批次',self.add_folders),('重命名',self.rename_batch),('上移',lambda:self.move(-1)),('下移',lambda:self.move(1)),('归档',self.archive_batch),('取消当前批次文件夹扫描',lambda:background.cancel_scan(self.current().id) if self.current() else None),('恢复扫描',self.resume),('选择当前筛选视频',lambda:self.select_scope.emit(True)),('取消当前筛选选择',lambda:self.select_scope.emit(False))]:self.batch_actions[title]=menu.addAction(title,fn)
        for key,text,tip in [('共享素材选择','返回共享素材范围','取消当前队列查看范围，不清除压缩勾选'),('添加文件夹批次','从文件夹创建压缩队列…','创建文件夹来源队列并扫描，不是单纯导入素材库'),('上移','队列列表上移','只改变组织列表顺序，不调整已提交任务优先级'),('下移','队列列表下移','只改变组织列表顺序，不调整已提交任务优先级')]:
            self.batch_actions[key].setText(text);self.batch_actions[key].setToolTip(tip)
        self.references_group=QWidget();layout.addWidget(self.references_group);references_row=QGridLayout(self.references_group);references_row.setContentsMargins(0,4,0,4);references_row.setColumnStretch(0,1);self.references_label=QLabel('参照视频：未指定');references_row.addWidget(self.references_label,0,0,1,2);self.reference_button=QPushButton('设为参照视频');self.clear_references_button=QToolButton();self.clear_references_button.setText('清除参照');references_row.addWidget(self.reference_button,1,0);references_row.addWidget(self.clear_references_button,1,1);self.reference_button.clicked.connect(self.set_references);self.clear_references_button.clicked.connect(lambda:self.set_references(True));self.reference_button.setToolTip('将当前批次中勾选的视频设为寻优参照，替换原有参照集合。每个参照分别搜索 CRF，软件取平均值供整个批次使用。');self.clear_references_button.setToolTip('清除当前压缩队列的参照设置，不删除任何视频。');self.batches.itemChanged.connect(lambda *a:self.update_batch_actions())
        layout.addWidget(QLabel('输出设置'))
        from video_workbench.ui.output_location import OutputLocation
        self.output=OutputLocation();self.output.set_path(service.settings.output);self.output.changed.connect(self.output_changed);layout.addWidget(self.output)
        self.summary_label=QLabel();self.summary_label.setWordWrap(True);layout.addWidget(self.summary_label)
        self.repeat=QCheckBox('允许重复压缩');self.repeat.setToolTip('仅本次提交，保留旧历史；活动或未确认任务仍受保护');self.repeat.toggled.connect(self.update_summary);layout.addWidget(self.repeat)
        self.submit_button=QPushButton('提交压缩');self.submit_button.clicked.connect(self.enqueue);layout.addWidget(self.submit_button)
        background.batch_changed.connect(self.refresh);service.edits.changed.connect(self.refresh);self.refresh()
    def shared(self):
        self.batches.setCurrentItem(None);self.batches.clearSelection();self.output.set_path(self.s.settings.output);self.scope_changed.emit(None);self.update_summary()
    def output_changed(self,path):
        b=self.current()
        if b:self.s.workflow.set_output(b,path)
        else:
            self.s.settings.output=path;self.s.persist_settings()
            panel=getattr(self.window(),'panel',None)
            if panel:panel.output_control.set_path(path)
        self.update_summary()
    def strategy_changed(self,config):
        if self.loading:return
        b=self.current()
        if b:b.strategy=deepcopy(config);self.s.save('batch',b);self.refresh()
        self.update_summary()
    def config(self):return self.profiles.config()
    def load_config(self,config):self.profiles.load_config(config)
    def current(self):
        item=self.batches.currentItem()
        if item and item.parent():item=item.parent()
        return next((b for b in self.s.batches if item and b.id==item.data(0,Qt.ItemDataRole.UserRole)),None)
    def refresh(self):
        current=self.current();identity=current.id if current else None
        expanded={self.batches.topLevelItem(n).data(0,Qt.ItemDataRole.UserRole) for n in range(self.batches.topLevelItemCount()) if self.batches.topLevelItem(n).isExpanded()}
        checks={(self.batches.topLevelItem(i).data(0,Qt.ItemDataRole.UserRole),self.batches.topLevelItem(i).child(j).data(0,Qt.ItemDataRole.UserRole)) for i in range(self.batches.topLevelItemCount()) for j in range(self.batches.topLevelItem(i).childCount()) if self.batches.topLevelItem(i).child(j).checkState(0)==Qt.CheckState.Checked}
        self.batches.blockSignals(True);self.batches.clear()
        from video_workbench.application.auto_configs import describe
        for b in self.s.batches:
            if self.s.workflow.historical(b):continue
            item=QTreeWidgetItem([self.s.workflow.name(b),self.s.workflow.summary(b)+' · '+describe(b.strategy)]);item.setData(0,Qt.ItemDataRole.UserRole,b.id);item.setToolTip(0,b.root+'\n'+describe(b.strategy));self.batches.addTopLevelItem(item)
            for row in self.s.workflow.members(b):
                jobs=row['jobs'];status=' / '.join(j.status for j in jobs) or (row.get('submission') or {}).get('reason','未提交');m=row.get('metadata',{});detail=f"{row.get('size','未知')} 字节 · {m.get('width','?')}×{m.get('height','?')} · {m.get('fps','?')}fps · {m.get('duration','?')}秒 · {m.get('codec','?')} · {status}"
                if jobs and jobs[-1].config.get('_actual'):
                    a=jobs[-1].config['_actual'];detail+=f" · 输出 {a['output_bytes']} 字节 · 节省 {1-a['ratio']:.1%}"
                refs=self.s.workflow.data(b).get('references',[]);detail=('参照 · ' if row['id'] in refs else '')+detail
                child=QTreeWidgetItem([Path(row['path']).name,detail]);child.setData(0,Qt.ItemDataRole.UserRole,row['id']);child.setToolTip(0,row['path']);item.addChild(child)
                if b.strategy.get('_shared_crf_mode') and not self.s.workflow.jobs(b) and not self.s.workflow.data(b).get('shared_submissions'):child.setCheckState(0,Qt.CheckState.Checked if (b.id,row['id']) in checks else Qt.CheckState.Unchecked)
            item.setExpanded(b.id in expanded)
            if b.id==identity:self.batches.setCurrentItem(item)
        self.batches.blockSignals(False)
        if identity and self.current() is None:self.output.set_path(self.s.settings.output)
        self.update_summary()
    def refresh_index_counts(self):
        # Clear-index changes live membership/counts, not batch members or their snapshots.
        batches=[b for b in self.s.batches if not self.s.workflow.historical(b)]
        items={self.batches.topLevelItem(n).data(0,Qt.ItemDataRole.UserRole):self.batches.topLevelItem(n) for n in range(self.batches.topLevelItemCount())}
        if set(items)!={b.id for b in batches} or any(items[b.id].childCount()!=len(b.asset_ids) for b in batches):self.refresh();return
        from video_workbench.application.auto_configs import describe
        for b in batches:items[b.id].setText(1,self.s.workflow.summary(b)+' · '+describe(b.strategy))
        self.update_summary()
    def load_batch(self,item=None,previous=None):
        b=self.current()
        old=previous.parent() if previous is not None and previous.parent() is not None else previous
        if b and old is not None and old.data(0,Qt.ItemDataRole.UserRole)==b.id:
            # Moving within one queue changes highlight, not configuration/output or submit preview.
            if item is not None and item.parent() is None:item.setExpanded(True)
            return
        self.loading=True
        if b:
            self.load_config(b.strategy);self.output.set_path(self.s.workflow.output(b));item=self.batches.currentItem()
            if item and not item.parent():item.setExpanded(True)
        else:self.output.set_path(self.s.settings.output)
        self.loading=False;self.update_summary()
    def show_files(self,*args):
        b=self.current();self.scope_changed.emit(set(b.asset_ids) if b else None)
    def add_folders(self):
        dialog=QFileDialog(self,'选择多个文件夹');dialog.setOption(QFileDialog.Option.DontUseNativeDialog);dialog.setFileMode(QFileDialog.FileMode.Directory)
        for view in dialog.findChildren(QAbstractItemView):view.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        if dialog.exec():self.add_roots(dialog.selectedFiles())
    def add_roots(self,roots):
        for root in roots:
            b=self.s.workflow.create(Path(root).name,[],self.config(),root);self.background.scan([root],b.id)
        self.refresh()
    def resume(self):
        b=self.current()
        if b and b.status in ('已取消','已中断，可恢复','扫描失败'):b.status='扫描中';self.s.save('batch',b);self.background.scan([b.root],b.id);self.refresh()
    def move(self,delta):
        b=self.current()
        if not b:return
        r=self.s.batches.index(b);n=r+delta
        if 0<=n<len(self.s.batches):
            self.s.batches[r],self.s.batches[n]=self.s.batches[n],b
            for order,x in enumerate(self.s.batches):x.order=order;self.s.save('batch',x)
            self.refresh()
    def enqueue(self):
        from video_workbench.application.auto_configs import validate,describe
        b=self.current();ids=self.selected_videos() if not b else list(b.asset_ids);config=b.strategy if b else self.config();error=validate(config)
        if error:QMessageBox.warning(self,'配置不可用',error);return
        if config.get('_shared_crf_mode'):
            if not b:QMessageBox.warning(self,'请选择压缩队列','请先新建压缩队列，并从队列成员中勾选至少一个视频设为参照。');return
            from video_workbench.application.shared_crf import references
            try:references(self.s,b)
            except ValueError as exc:QMessageBox.warning(self,'尚未指定有效参照',str(exc));return
        if b and b.status=='扫描中':QMessageBox.warning(self,'请稍候','队列仍在扫描');return
        if not ids:QMessageBox.information(self,'没有待提交视频','请选择视频或打开批次');return
        name=self.s.workflow.name(b) if b else '选中视频队列'
        preview=self.s.workflow.preview(b,self.repeat.isChecked()) if b else self.s.queue_service.enqueue(ids,'预览',config,dry_run=True,allow_history_repeat=self.repeat.isChecked())
        output=self.s.workflow.output(b) if b else self.s.settings.output
        if output and not Path(output).is_dir():QMessageBox.warning(self,'目录不可用','请选择存在的输出目录');return
        d=QDialog(self);d.setWindowTitle('确认提交压缩任务');d.resize(850,550);l=QVBoxLayout(d);title=QLineEdit(name);title.setReadOnly(bool(b));l.addWidget(QLabel('队列名称'));l.addWidget(title);l.addWidget(QLabel(describe(config)));summary=QLabel(('本次允许安全历史重复；活动/未确认任务不可绕过。\n' if self.repeat.isChecked() else '')+f"成员 {preview['total']} · 可新增 {preview['added']}（重复历史 {preview.get('repeat_allowed',0)}） · 去重/已提交 {preview['skipped']} · 无效/拒绝 {preview['failed']}\n加入后按现有队列自动执行；队列未暂停时可立即开始。");summary.setWordWrap(True);l.addWidget(summary);items=QPlainTextEdit();items.setReadOnly(True);lines=[]
        for item in preview['items']:
            path=item['path'];target=output or str(Path(path).parent) if path else output or '未知'
            lines.append(f"{path or item['id']}\n  {item['reason']} · 输出目录：{target}")
        items.setPlainText('\n'.join(lines));l.addWidget(items);buttons=QDialogButtonBox();back=buttons.addButton('返回修改',QDialogButtonBox.ButtonRole.RejectRole);go=buttons.addButton('确认提交压缩任务',QDialogButtonBox.ButtonRole.AcceptRole);go.setEnabled(preview['added']>0);back.clicked.connect(d.reject);go.clicked.connect(d.accept);l.addWidget(buttons)
        if d.exec()!=QDialog.DialogCode.Accepted:self.repeat.setChecked(False);return
        if not b:b=self.s.workflow.create(title.text().strip() or name,ids,config);self.s.workflow.set_output(b,output)
        try:result=self.s.workflow.submit(b,self.repeat.isChecked());self.repeat.setChecked(False);self.report(result);self.refresh();self.queue_changed.emit()
        except ValueError as exc:QMessageBox.warning(self,'未提交',str(exc))
        finally:self.repeat.setChecked(False)
    def report(self,result):
        from video_workbench.ui.results import show_report
        show_report(self,result)
    def member_details(self):
        item=self.batches.currentItem();b=self.current()
        if not item or not item.parent() or not b:return
        row=next((r for r in self.s.workflow.members(b) if r['id']==item.data(0,Qt.ItemDataRole.UserRole)),None)
        if not row:return
        import json
        from dataclasses import asdict
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtCore import QUrl
        d=QDialog(self);d.setWindowTitle('成员详情（原片/结果仅打开，不删除）');d.resize(750,500);l=QVBoxLayout(d);text=QPlainTextEdit();text.setReadOnly(True);text.setPlainText(json.dumps(dict(row,jobs=[asdict(j) for j in row['jobs']]),ensure_ascii=False,indent=2));l.addWidget(text)
        buttons=QHBoxLayout();l.addLayout(buttons)
        if row['jobs']:
            j=row['jobs'][-1]
            for title,path in [('打开结果',j.config.get('_result_path')),('打开结果文件夹',j.config.get('_result_path')),('打开日志',j.config.get('_log_path') or str(self.s.repo.directory/'encoding-logs'/(j.id+'.log')))]:
                if path:
                    if title.startswith('打开结果'):
                        from video_workbench.ui.result_links import open_result
                        button(buttons,title,lambda checked=False,path=path,folder=title=='打开结果文件夹':open_result(self,path,folder))
                    else:button(buttons,title,lambda checked=False,path=path:QDesktopServices.openUrl(QUrl.fromLocalFile(path)))
        d.exec()
    def action(self,fn):
        b=self.current()
        if not b:return False
        try:fn(b);self.refresh();self.queue_changed.emit();return True
        except ValueError as exc:QMessageBox.warning(self,'未执行',str(exc));return False
    def confirm(self):self.action(lambda b:self.report(self.s.workflow.submit(b)))
    def selected_videos(self):return [k for k in self.s.selection.selected if k in self.s.assets and self.s.assets[k].kind=='video']
    def create_selected(self):
        ids=self.selected_videos()
        if not ids:QMessageBox.information(self,'新建压缩队列','请先在素材中心勾选视频');return
        name,ok=QInputDialog.getText(self,'新建压缩队列','队列名称')
        if ok and name.strip():self.s.workflow.create(name.strip(),ids,self.config());self.refresh()
    def current_member_reason(self,remove):
        b=self.current();a=self.current_asset()
        if not b:return '请先选择一个准备压缩队列。'
        if not a:return '请先在当前素材视图中选择一个有效视频；隐藏、失效或未加载的视频不可操作。'
        if self.s.edits.busy:return '记录正在更新，请稍后再试。'
        if self.s.workflow.data(b).get('shared_submissions'):return '共享批次已提交，成员已冻结；请创建新准备队列。'
        if b.status=='扫描中':return '请先结束当前队列的扫描。'
        if a.id in {j.asset_id for j in self.s.workflow.jobs(b)}:return '已提交成员不能修改；请在任务中心管理原任务。'
        if remove and self.s.workflow.busy(b):return '队列仍有活动或待处理任务，当前不能移出成员。'
        return ''
    def member_feedback(self,text):
        window=self.window()
        if hasattr(window,'statusBar'):window.statusBar().showMessage(text,6000)
    def change_current_member(self,remove=False):
        reason=self.current_member_reason(remove)
        if reason:self.member_feedback(reason);return False
        b=self.current();a=self.current_asset();asset_id=a.id;batch_id=b.id
        if (asset_id in b.asset_ids)==remove:
            if not self.action(lambda batch:self.s.workflow.change_members(batch,[asset_id],remove=remove)):return False
            self.member_feedback(('已移出：' if remove else '已加入：')+Path(a.path).name)
        else:self.member_feedback('当前视频不在此队列，无需移出。' if remove else '当前视频已在此队列，未重复加入。')
        self.member_operation_finished.emit(asset_id,batch_id);return True
    def add_selected(self):self.action(lambda b:self.s.workflow.change_members(b,self.selected_videos()))
    def checked_references(self):
        b=self.current();ids=[]
        for i in range(self.batches.topLevelItemCount()):
            parent=self.batches.topLevelItem(i)
            for j in range(parent.childCount()):
                child=parent.child(j)
                if child.checkState(0)==Qt.CheckState.Checked:
                    if not b or parent.data(0,Qt.ItemDataRole.UserRole)!=b.id:raise ValueError('当前勾选包含其他批次成员，请先取消其他批次勾选')
                    ids.append(child.data(0,Qt.ItemDataRole.UserRole))
        return ids
    def set_references(self,clear=False):
        b=self.current()
        if not b:return
        try:
            ids=[] if clear else self.checked_references()
            if not clear and not ids:raise ValueError('请在当前批次成员列表中勾选视频；高亮行不等于勾选集合')
            self.s.workflow.set_references(b,ids);self.refresh()
        except ValueError as exc:QMessageBox.warning(self,'参照设置未执行',str(exc))
    def preparation_selection(self):
        items=self.batches.selectedItems();b=self.current()
        if not b or not items:return None,[],False
        parents=[i for i in items if not i.parent()]
        if parents:return (b,[],True) if len(items)==1 else (None,[],False)
        if any(i.parent().data(0,Qt.ItemDataRole.UserRole)!=b.id for i in items):return None,[],False
        return b,[i.data(0,Qt.ItemDataRole.UserRole) for i in items],False
    def update_batch_actions(self):
        b,ids,parent=self.preparation_selection();busy=not b or self.s.workflow.busy(b) or self.s.edits.busy
        submitted={j.asset_id for j in self.s.workflow.jobs(b)} if b else set()
        frozen=bool(b and self.s.workflow.data(b).get('shared_submissions'))
        safe=not busy and not frozen and (not self.s.workflow.jobs(b) if parent else bool(ids) and not submitted.intersection(ids))
        self.delete_button.setText('删除待提交队列' if parent else '移出队列'+(f'（{len(ids)}）' if len(ids)>1 else ''));self.delete_button.setEnabled(safe)
        self.delete_button.setToolTip('删除未提交队列组织，不删除视频；已提交成员请在任务中心管理。' if parent else '将当前队列树中高亮选中的未提交成员移出队列。不会删除素材文件。复选框只用于参照选择。')
        self.add_button.setEnabled(not self.current_member_reason(False));self.remove_current_button.setEnabled(not self.current_member_reason(True) and bool(b and self.current_asset() and self.current_asset().id in b.asset_ids))
        jobs=self.s.workflow.jobs(b) if b else [];effective=jobs[0].config if jobs else b.strategy if b else {}
        shared=bool(effective.get('_shared_crf_mode'));refs=self.s.workflow.data(b).get('references',[]) if b else [];editable=bool(b) and not busy and not frozen and not self.s.workflow.jobs(b)
        try:checked=self.checked_references();valid=bool(checked);reference_reason='' if valid else '请在当前批次中勾选成员，高亮行不是勾选集合'
        except ValueError as exc:valid=False;reference_reason=str(exc)
        if not b:reference_reason='请先创建或选择压缩队列'
        elif not editable:reference_reason='当前批次已提交、正在扫描或记录操作中，参照不可修改'
        self.reference_button.setToolTip('将当前批次中勾选的视频设为寻优参照，替换原有参照集合。每个参照分别搜索 CRF，软件取平均值供整个批次使用。'+('\n'+reference_reason if reference_reason else ''))
        self.references_group.setVisible(shared)
        self.references_label.setText(f'参照视频：已指定 {len(refs)} 条' if refs else '参照视频：未指定');self.reference_button.setEnabled(shared and editable and valid);self.clear_references_button.setEnabled(shared and editable and bool(refs))
        for name,a in self.batch_actions.items():
            allowed=bool(b)
            if name=='将勾选视频加入队列':allowed=bool(b) and not frozen and b.status!='扫描中' and not self.s.edits.busy and bool(self.selected_videos())
            if name in ('归档',):allowed=not busy
            if name=='取消当前批次文件夹扫描':allowed=bool(b and b.status=='扫描中')
            if name=='上移':allowed=bool(b and self.s.batches.index(b)>0)
            if name=='下移':allowed=bool(b and self.s.batches.index(b)<len(self.s.batches)-1)
            if name=='恢复扫描':allowed=bool(b and b.root and b.status in ('已取消','已中断，可恢复','扫描失败'))
            if '筛选' in name or name in ('共享素材选择','添加文件夹批次'):allowed=True
            a.setEnabled(allowed)
    def remove_member(self):self.delete_preparation()
    def delete_preparation(self):
        self.update_batch_actions()
        if not self.delete_button.isEnabled():QMessageBox.information(self,'未执行','请选择未提交成员或无关联任务的准备批次；扫描或记录操作进行中时不可删除。');return
        b,ids,parent=self.preparation_selection()
        if parent:
            if QMessageBox.question(self,'删除待提交队列',f'{self.s.workflow.name(b)}：{len(b.asset_ids)} 个成员。仅删除组织，不删除视频。继续？')==QMessageBox.StandardButton.Yes:self.delete_organization()
        else:self.action(lambda batch:self.s.workflow.change_members(batch,ids,remove=True))

    def rename_batch(self):
        b=self.current()
        if not b:return
        name,ok=QInputDialog.getText(self,'重命名压缩队列','名称',text=self.s.workflow.name(b))
        if ok and name.strip():self.action(lambda b:self.s.workflow.rename(b,name.strip()))
    def archive_batch(self):self.action(self.s.workflow.archive)
    def delete_batch(self):
        if not self.current():QMessageBox.information(self,'请选择批次','请先选择仍存在的批次组织');return
        if QMessageBox.question(self,'删除批次组织记录','仅删除批次组织记录；保留正式任务、原片、结果和日志。继续？')==QMessageBox.StandardButton.Yes:self.delete_organization()

    def delete_organization(self):
        from video_workbench.ui.record_actions import run_edit
        b=self.current();run_edit(self,self.s.edits,lambda:self.s.workflow.delete(b))
    def update_summary(self):
        self.update_batch_actions()
        b=self.current();ids=list(b.asset_ids) if b else self.selected_videos();submitted={j.asset_id for j in self.s.workflow.jobs(b)} if b else set();count=sum(k not in submitted and k in self.s.assets for k in ids)
        try:
            plan=self.s.workflow.preview(b,self.repeat.isChecked()) if b else self.s.queue_service.enqueue(ids,'提交范围预览',self.config(),dry_run=True,allow_history_repeat=self.repeat.isChecked())
            count=plan['added'];counts=f"可新增 {count} · 已提交/去重 {plan['skipped']} · 无效/拒绝 {plan['failed']}"
        except ValueError:count=0;counts='配置或依赖暂不可用'
        self.submit_button.setText(f'提交压缩（{count} 个视频）');self.submit_button.setEnabled(bool(ids) and not (b and b.status=='扫描中'))
        output=self.s.workflow.output(b) if b else self.s.settings.output
        self.summary_label.setText(('队列：'+self.s.workflow.name(b) if b else '范围：共享素材选中视频（确认后新建队列）')+f'\n成员 {len(ids)} · 本队列已有任务成员 {len(submitted)} · {counts}\n输出：'+(output or '每个视频各自的原文件夹')+'\n已入队任务的参数和输出目录保持冻结。')
