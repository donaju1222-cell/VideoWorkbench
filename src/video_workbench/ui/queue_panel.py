from PySide6.QtCore import Qt,Signal,QTimer
from PySide6.QtWidgets import *
from video_workbench.ui.dialogs import button
from video_workbench.application.jobs import WAITING, SUPPORTED_BACKENDS
from video_workbench.ui.result_links import media_summary,open_result as open_published
class JobList(QListWidget):
    reordered=Signal(list)
    def dropEvent(self,event):
        super().dropEvent(event);self.reordered.emit([self.item(n).data(Qt.ItemDataRole.UserRole) for n in range(self.count())])
class QueuePanel(QWidget):
    changed=Signal()
    history_requested=Signal()
    def __init__(self,service,history=False):
        super().__init__();self.s=service;self.history=history;self.dirty=True;self.refresh_pending=False
        layout=QVBoxLayout(self);self.summary=QLabel();self.summary.setWordWrap(True);layout.addWidget(self.summary)
        self.global_controls=QWidget();bar=QHBoxLayout(self.global_controls);bar.setContentsMargins(0,0,0,0)
        self.pause_button=button(bar,'暂停后续任务',self.pause)
        self.stop_button=button(bar,'取消正在执行的任务',self.stop)
        self.pause_button.setToolTip('仅控制后续任务调度，不暂停正在编码的任务；暂停状态不跨重启保存')
        self.stop_button.setToolTip('针对后台当前执行任务，与列表选择无关；保留原有取消和终态确认机制')
        layout.addWidget(self.global_controls);self.global_controls.setVisible(not history)
        self.progress=QLabel();self.progress.setWordWrap(True);layout.addWidget(self.progress);self.progress.setVisible(not history)
        filters=QGridLayout();self.search=QLineEdit();self.search.setPlaceholderText('搜索当前'+('历史记录' if history else '进行中任务')+'：名称、来源、状态');filters.addWidget(self.search,0,0,1,4)
        self.sort=QComboBox();self.sort.addItems(['队列顺序（显示）','文件名（仅显示排序）','大小（仅显示排序）','创建时间（仅显示排序）'])
        self.sort.setToolTip('这里只改变列表显示；编码优先级请用“调整顺序”，仅对等待任务生效')
        self.state_filter=QComboBox();self.state_filter.addItems(['全部状态','等待执行','等待压缩引擎','处理中','编码中','已完成','失败','已取消','无收益跳过','已中断','状态待核查'])
        self.mode_filter=QComboBox();self.mode_filter.addItems(['全部模式','自动','手动 / 旧任务'])
        for n,(label,control) in enumerate((('状态',self.state_filter),('处理模式',self.mode_filter),('显示排序',self.sort))):
            filters.addWidget(QLabel(label),1,n);filters.addWidget(control,2,n)
        self.clear_button=QPushButton('清除筛选');self.clear_button.clicked.connect(self.clear_filters);filters.addWidget(self.clear_button,2,3);layout.addLayout(filters)
        self.list=QTreeWidget();self.list.setHeaderLabels(['批次 / 视频','状态与结果']);self.list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection);self.list.setDragDropMode(QAbstractItemView.DragDropMode.NoDragDrop);self.list.setMinimumHeight(120);layout.addWidget(self.list,1)
        self.empty=QWidget();empty_layout=QHBoxLayout(self.empty);self.empty_text=QLabel();self.empty_text.setWordWrap(True);empty_layout.addWidget(self.empty_text,1)
        self.history_button=button(empty_layout,'查看历史记录',self.history_requested.emit);layout.addWidget(self.empty);self.empty.hide()
        self.controls=QWidget();row=QHBoxLayout(self.controls);row.setContentsMargins(0,0,0,0);layout.addWidget(self.controls)
        self.details_button=button(row,'任务详情',self.details);self.details_button.setToolTip('任务详情与参数快照；也可双击具体任务')
        self.result_button=button(row,'打开输出文件',self.open_result);self.retry_button=button(row,'重试任务',self.retry)
        self.cancel_button=button(row,'取消选中任务',self.cancel_selected);self.cancel_button.setVisible(not history);self.cancel_button.setProperty('visualRole','danger')
        self.order_button,self.order_menu=self.menu_button(row,'调整顺序');self.order_button.setVisible(not history);self.order_button.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup);self.order_button.clicked.connect(lambda:self.move('top'));self.order_button.setText('移至队首')
        self.order_actions=[self.order_menu.addAction(text,lambda checked=False,w=where:self.move(w)) for text,where in [('移至队列首位','top'),('上移',-1),('下移',1),('移至队列末尾','bottom')]]
        self.more_button,self.more_menu=self.menu_button(row,'更多操作')
        self.cancel_action=self.more_menu.addAction('取消选中等待任务',self.cancel);self.cancel_action.setVisible(False)
        self.dismiss_action=self.more_menu.addAction('收纳失败/中断任务至历史',self.dismiss);self.dismiss_action.setVisible(not history)
        self.dismiss_action.setToolTip('保留失败原因和状态；同批次还有活动任务时，该记录仍可能显示在进行中')
        results=self.more_menu.addMenu('结果与诊断');self.folder_action=results.addAction('打开输出文件夹',lambda:self.open_result(True));self.log_action=results.addAction('打开任务日志',self.open_log);self.details_action=results.addAction('任务详情与参数快照',self.details)
        records=self.more_menu.addMenu('记录管理');self.remove_action=records.addAction('删除任务记录',self.remove)
        self.batch_button,self.batch_menu=self.menu_button(row,'批次操作');self.batch_actions={op:self.batch_menu.addAction(title,lambda checked=False,o=op:self.batch_action(o)) for op,title in [('rename','重命名批次'),('archive','归档批次组织'),('delete','解散批次分组')]}
        self.batch_menu.setTitle("批次组织");self.more_menu.addMenu(self.batch_menu);self.batch_button.hide()
        self.batch_button.setToolTip('仅管理选中的批次父节点；归档不强制改变任务归属；解散保留任务与媒体文件')
        for control in (self.sort,self.state_filter,self.mode_filter):control.currentIndexChanged.connect(self.refresh)
        self.search.textChanged.connect(self.refresh);self.list.itemDoubleClicked.connect(lambda item,column:self.details());self.list.itemSelectionChanged.connect(self.update_actions)
        service.edits.changed.connect(self.refresh)
        if hasattr(service,'encoding'):service.encoding.changed.connect(self.refresh)
        self.update_actions()
    def menu_button(self,row,title):
        control=QToolButton();control.setText(title);control.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup);menu=QMenu(control);menu.setToolTipsVisible(True);control.setMenu(menu);row.addWidget(control);return control,menu
    def clear_filters(self):
        self.search.clear();self.state_filter.setCurrentIndex(0);self.mode_filter.setCurrentIndex(0)
    def showEvent(self,event):
        super().showEvent(event)
        if self.dirty:self.refresh()
    def refresh(self,*args):
        self.dirty=True
        if self.isVisible() and not self.refresh_pending:
            self.refresh_pending=True;QTimer.singleShot(0,self.refresh_visible)
    def update_actions(self):
        from pathlib import Path
        from video_workbench.application.batch_workflow import active
        engine=getattr(self.s,'encoding',None);busy=self.s.edits.busy;pending=self.s.edits.pending_ids
        targets=self.cancel_targets();parents=[i for i in self.list.selectedItems() if i.data(0,Qt.ItemDataRole.UserRole+1)]
        self.cancel_button.setText('取消选中批次' if len(parents)==1 and len(self.list.selectedItems())==1 else '取消选中任务'+(f'（{len(targets)}）' if len(targets)>1 else ''));self.cancel_button.setEnabled(bool(targets) and not busy)
        jobs=[j for j in self.s.jobs if j.id in self.selected()];eligible=[j for j in jobs if j.id not in pending]
        waiting=any(j.status in WAITING for j in eligible) and not busy
        self.pause_button.setEnabled(bool(engine));self.pause_button.setText('继续队列' if engine and engine.paused else '暂停后续任务');self.stop_button.setEnabled(bool(engine and engine.active))
        self.details_button.setEnabled(bool(jobs));self.details_action.setEnabled(bool(jobs));self.result_button.setEnabled(any(j.config.get('_result_path') and Path(j.config['_result_path']).is_file() for j in jobs))
        self.folder_action.setEnabled(self.result_button.isEnabled());self.result_button.setToolTip('打开选中任务现存的输出文件；无输出文件时不可用')
        self.log_action.setEnabled(any(Path(j.config.get('_log_path') or str(self.s.repo.directory/'encoding-logs'/(j.id+'.log'))).is_file() for j in jobs))
        self.retry_button.setEnabled(not busy and any(j.status in ('失败','已取消','已中断') and j.config.get('_backend') in SUPPORTED_BACKENDS for j in eligible))
        self.retry_button.setToolTip('仅支持可重试的失败、取消或中断任务；沿用原任务参数和后端')
        self.order_button.setEnabled(waiting);self.cancel_action.setEnabled(waiting)
        self.order_button.setToolTip('仅调整选中等待任务的编码顺序，不展开批次父节点')
        failed=not busy and any(j.status in ('失败','已中断') for j in eligible);self.dismiss_action.setEnabled(failed)
        self.dismiss_action.setToolTip('仅已终结的失败/中断任务可收纳，状态待核查不可；同批次仍有活动任务时不会立即离开进行中')
        items=self.list.selectedItems();key=items[0].data(0,Qt.ItemDataRole.UserRole+1) if len(items)==1 else None
        b=next((b for b in self.s.batches if b.id==key),None)
        self.batch_button.setEnabled(bool(b) and not busy)
        for op,action in self.batch_actions.items():action.setEnabled(bool(b) and not busy and (op=='rename' or not self.s.workflow.busy(b)))
        ids=set(self.selected());batch_ids={item.data(0,Qt.ItemDataRole.UserRole+1) for item in items} - {None}
        if self.history:ids.update(j.id for j in self.s.jobs if j.batch_id in batch_ids)
        deletion=[j for j in self.s.jobs if j.id in ids]
        safe=bool(deletion) and not busy and not self.s.families.busy and all(j.id not in pending and (not active(j) or not self.history and j.status in WAITING) and not (engine and engine.active is j) for j in deletion)
        if self.history and any(self.s.workflow.busy(b) for b in self.s.batches if b.id in batch_ids):safe=False
        self.more_button.setEnabled(bool(b) or bool(jobs) or bool(self.history and batch_ids and deletion))
        self.more_button.setToolTip('针对选中任务；历史批次的记录删除会包含整批任务' if self.more_button.isEnabled() else '请先选择具体任务，或含任务的历史批次')
        self.remove_action.setEnabled(safe);self.remove_action.setToolTip('删除任务记录及参数/历史关联，不删除源视频、输出或日志。历史父节点展开全部任务，含筛选隐藏项。活动或状态待核查任务不可删除。')
    def batch_action(self,op):
        chosen=self.list.selectedItems();item=chosen[0] if len(chosen)==1 else self.list.currentItem()
        if item and item.parent():item=item.parent()
        key=item.data(0,Qt.ItemDataRole.UserRole+1) if item else None;b=next((b for b in self.s.batches if b.id==key),None)
        if not b:QMessageBox.information(self,'请选择批次','此项没有可操作的批次组织');return
        if self.s.edits.busy:QMessageBox.information(self,'请稍候','记录正在写入');return
        try:
            if op=='rename':
                name,ok=QInputDialog.getText(self,'重命名批次','名称',text=self.s.workflow.name(b))
                if ok and name.strip():self.s.workflow.rename(b,name.strip())
            elif op=='archive':self.s.workflow.archive(b)
            elif QMessageBox.question(self,'解散批次分组','解散会删除批次组织及相关成员/提交快照，但不会删除视频文件、现有任务记录或日志。继续？')==QMessageBox.StandardButton.Yes:self.delete_organization(b)
            self.refresh();self.changed.emit()
        except ValueError as exc:QMessageBox.warning(self,'未执行',str(exc))
    def delete_organization(self,b):
        from video_workbench.ui.record_actions import run_edit
        run_edit(self,self.s.edits,lambda:self.s.workflow.delete(b))
    def set_compact(self,compact):
        # Detailed management now lives in the task center; retained caller API.
        pass
    def selected(self):return [i.data(0,Qt.ItemDataRole.UserRole) for i in self.list.selectedItems() if i.data(0,Qt.ItemDataRole.UserRole)]
    def refresh_visible(self):
        self.refresh_pending=False
        if not self.isVisible():return
        self.dirty=False
        engine=getattr(self.s,'encoding',None)
        if engine:self.progress.setText(('当前执行：'+engine.active.source_path+' · '+engine.message) if engine.active else '队列已暂停：当前编码继续，后续任务暂不启动' if engine.paused else '等待模块：在设置中配置 ab-av1' if not engine.executable() else '自动执行就绪')
        from collections import Counter
        self.list.blockSignals(True)
        from video_workbench.application.batch_workflow import active
        selected=set(self.selected());selected_batches={i.data(0,Qt.ItemDataRole.UserRole+1) for i in self.list.selectedItems()};expanded={self.list.topLevelItem(n).data(0,Qt.ItemDataRole.UserRole+1) for n in range(self.list.topLevelItemCount()) if self.list.topLevelItem(n).isExpanded()};self.list.clear();query=self.search.text().casefold();groups={};jobs=list(self.s.jobs);sort=self.sort.currentIndex()
        if sort:jobs.sort(key=lambda j:(j.source_path.casefold() if sort==1 else j.config.get('_actual',{}).get('source_bytes',0) if sort==2 else j.created))
        active_batches={j.batch_id for j in jobs if j.batch_id and active(j)}
        scope=[j for j in jobs if self.history!=(active(j) or bool(j.batch_id and j.batch_id in active_batches))];visible_jobs=[]
        for j in scope:
            if self.state_filter.currentIndex() and j.status!=self.state_filter.currentText():continue
            auto=j.config.get('_backend') in ('ab-auto-v1','ab-shared-v1') or j.config.get('type')=='gpu_fixed'
            if self.mode_filter.currentIndex() and auto!=(self.mode_filter.currentIndex()==1):continue
            batchname=self.s.workflow.job_batch_name(j) if j.batch_id else ''
            a=self.s.assets.get(j.asset_id);path=a.path if a else j.source_path;label=f'{j.priority+1} · {path} · {j.source}'
            if j.batch_id and self.s.workflow.meta.get(j.batch_id,{}).get('deleted'):label+=' · 原批次：'+batchname+'（组织已删除）'
            status=j.status;actual=j.config.get('_actual')
            if actual:status+=f" · {actual['source_bytes']/1048576:.2f} → {actual['output_bytes']/1048576:.2f} MiB · {actual['seconds']:.1f}秒 · 节省 {1-actual['ratio']:.1%}"
            if query and query not in (label+status+batchname).casefold():continue
            visible_jobs.append(j)
            parent=None
            if j.batch_id and not self.s.workflow.meta.get(j.batch_id,{}).get('deleted'):
                if j.batch_id not in groups:
                    related=[x for x in self.s.jobs if x.batch_id==j.batch_id];done=sum(x.status=='已完成' and x.output_verified for x in related)
                    group=QTreeWidgetItem([batchname,f'任务 {len(related)} · 已完成 {done} · '+('活动' if j.batch_id in active_batches else '历史')]);self.list.addTopLevelItem(group);group.setData(0,Qt.ItemDataRole.UserRole+1,j.batch_id);group.setExpanded(j.batch_id in expanded);group.setSelected(j.batch_id in selected_batches);groups[j.batch_id]=group
                parent=groups[j.batch_id]
            if '_shared_crf' in j.config:status+=f" · 参照寻优完成 · 共享 CRF {j.config['_shared_crf']:g}"
            elif j.config.get('_shared_crf_mode'):status+=(' · 参照寻优未完成，等待重试' if j.status in ('失败','已中断') else ' · 参照寻优阶段，平均 CRF 未就绪')
            item=QTreeWidgetItem([label,status]);item.setData(0,Qt.ItemDataRole.UserRole,j.id);item.setToolTip(0,str(j.config)+'\n输出：'+j.output+'\n'+j.error)
            if parent:parent.addChild(item)
            else:self.list.addTopLevelItem(item)
            item.setSelected(j.id in selected)
        if self.history:
            for b in self.s.batches:
                if b.id not in groups:continue
                shown={j.asset_id for j in self.s.workflow.jobs(b)}
                for row in self.s.workflow.members(b):
                    if row['id'] not in shown:groups[b.id].addChild(QTreeWidgetItem([row['path'],media_summary(row)]))
            for b in self.s.batches:
                if self.s.workflow.jobs(b) or not self.s.workflow.historical(b):continue
                name=self.s.workflow.name(b)
                if query and query not in name.casefold():continue
                if self.mode_filter.currentIndex()==2 or self.state_filter.currentIndex():continue
                group=QTreeWidgetItem([name,'历史批次 · 无关联任务']);group.setData(0,Qt.ItemDataRole.UserRole+1,b.id);self.list.addTopLevelItem(group);group.setSelected(b.id in selected_batches);group.setExpanded(b.id in expanded)
                for row in self.s.workflow.members(b):group.addChild(QTreeWidgetItem([row['path'],media_summary(row)]))
        batch_count=sum(bool(self.list.topLevelItem(n).data(0,Qt.ItemDataRole.UserRole+1)) for n in range(self.list.topLevelItemCount()))
        counts=Counter(j.status for j in scope)
        self.summary.setText(('历史记录' if self.history else '进行中')+f' · 本范围 {len(scope)} 条任务 · 当前匹配 {len(visible_jobs)} 条 · 显示批次 {batch_count} 个 · 独立任务 {self.list.topLevelItemCount()-batch_count} 条'+f" · 等待 {sum(counts[k] for k in WAITING)} / 编码 {counts['处理中']+counts['编码中']} / 失败或中断 {counts['失败']+counts['已中断']}（状态统计为本范围）")
        for key,group in groups.items():
            shown=sum(j.batch_id==key for j in visible_jobs);group.setText(1,group.text(1)+f' · 当前匹配 {shown} 条任务')
        empty=self.list.topLevelItemCount()==0;filtered=bool(query or self.state_filter.currentIndex() or self.mode_filter.currentIndex())
        self.empty.setVisible(empty);self.history_button.setVisible(empty and not filtered and not self.history)
        self.empty_text.setText('当前筛选条件下没有匹配任务' if filtered else '暂无历史任务记录' if self.history else '当前没有活动任务。已结束的任务可在历史记录中查看')
        self.list.blockSignals(False);self.update_actions()
    def details(self):
        import json
        jobs=[j for j in self.s.jobs if j.id in self.selected()]
        if not jobs:return
        j=jobs[0];d=QDialog(self);d.setWindowTitle('任务记录 · 编码完成不代表用户已审核');d.resize(800,550);l=QVBoxLayout(d);text=QPlainTextEdit();text.setReadOnly(True);text.setPlainText(json.dumps({'job_id':j.id,'batch_id':j.batch_id,'原批次':self.s.workflow.job_batch_name(j) if j.batch_id else '', '源路径':j.source_path,'指纹':j.fingerprint,'状态':j.status,'输出验证':j.output_verified,'输出':j.config.get('_result_path'),'创建时间':j.created,'完成时间':j.config.get('_finished_at','旧任务未知'),'配置与结果':j.config,'诊断':j.error},ensure_ascii=False,indent=2));l.addWidget(text);d.exec()
    def open_log(self):
        from pathlib import Path
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        for j in self.s.jobs:
            if j.id in self.selected():
                path=Path(j.config.get('_log_path') or str(self.s.repo.directory/'encoding-logs'/(j.id+'.log')))
                if path.exists():QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
    def dismiss(self):
        if QMessageBox.question(self,'收纳失败/中断任务至历史','保留原任务状态、失败原因和诊断；状态待核查不能收纳。同批次仍有活动任务时仍可能显示在进行中。继续？')!=QMessageBox.StandardButton.Yes:return
        for j in self.s.jobs:
            if j.id not in self.s.edits.pending_ids and j.id in self.selected() and j.status in ('失败','已中断'):j.config['_history_dismissed']=True;self.s.save('job',j)
        self.refresh();self.changed.emit()
    def move(self,where):
        ids=self.selected();waiting=[j for j in self.s.jobs if j.status in WAITING];positions=[n for n,j in enumerate(waiting) if j.id in ids]
        if not positions:return
        target=0 if where=='top' else len(waiting) if where=='bottom' else min(positions)+where
        self.s.queue_service.reorder(ids,target);self.refresh();self.changed.emit()
    def drop(self,ids):
        if self.search.text() or self.sort.currentIndex():self.refresh();return
        waiting={j.id for j in self.s.jobs if j.status in WAITING}
        for n,key in enumerate(k for k in ids if k in waiting):self.s.queue_service.reorder([key],n)
        self.refresh();self.changed.emit()
    def cancel_targets(self):
        ids=set(self.selected());bids={i.data(0,Qt.ItemDataRole.UserRole+1) for i in self.list.selectedItems()}-{None}
        ids.update(j.id for j in self.s.jobs if j.batch_id in bids)
        engine=getattr(self.s,'encoding',None)
        return [j.id for j in self.s.jobs if j.id in ids and j.id not in self.s.edits.pending_ids and (j.status in WAITING or engine and engine.active is j and not getattr(engine,"cancelled",False) and not (getattr(engine,"finalizing",False) and getattr(engine,"published_current",False)))]
    def cancel_selected(self):
        ids=self.cancel_targets()
        if not ids:return
        if QMessageBox.question(self,'取消选中任务',f'取消 {len(ids)} 条等待或正在执行任务；保留已完成任务、输出及历史。尚未完成的参照任务取消会中止该批次寻优，其他依赖成员需重试。继续？')!=QMessageBox.StandardButton.Yes:return
        self.s.queue_service.cancel_selected(ids);self.refresh();self.changed.emit()
    def cancel(self):self.s.queue_service.cancel(self.selected());self.refresh();self.changed.emit()
    def remove(self):
        from video_workbench.ui.record_actions import run_edit
        ids=set(self.selected());batches=set()
        if self.history:
            for item in self.list.selectedItems():
                key=item.data(0,Qt.ItemDataRole.UserRole+1)
                if key:batches.add(key)
            ids.update(j.id for j in self.s.jobs if j.batch_id in batches)
        if not ids:QMessageBox.information(self,'未选择任务','请选择任务；历史窗口也可选择整个批次');return
        text=f'永久删除 {len(ids)} 条任务记录及执行参数和历史关联，无法通过软件恢复。不会删除源视频、输出文件或日志。'+('选中的历史批次会展开全部任务，包含筛选隐藏项。' if self.history else '只删除选中任务，不展开批次。')
        if QMessageBox.question(self,'确认删除任务记录',text)!=QMessageBox.StandardButton.Yes:return
        run_edit(self,self.s.edits,lambda:self.s.edits.remove_jobs(ids,batches,history=self.history))
    def pause(self):
        if hasattr(self.s,'encoding'):self.s.encoding.paused=not self.s.encoding.paused;self.refresh();self.changed.emit()
    def stop(self):
        if hasattr(self.s,'encoding'):self.s.encoding.cancel()
    def retry(self):
        if hasattr(self.s,'encoding'):self.s.encoding.retry(self.selected())
    def replace(self):
        if self.s.edits.busy or self.s.families.busy:QMessageBox.information(self,'请稍候','记录正在写入，暂不替换原片');return
        from pathlib import Path
        from video_workbench.domain.models import normalize
        from video_workbench.adapters.export import replace_original
        engine=getattr(self.s,'encoding',None)
        if engine and engine.active:QMessageBox.warning(self,'暂不能替换','请等待当前编码结束');return
        jobs=[j for j in self.s.jobs if j.id in self.selected() and j.status=='已完成' and j.output_verified]
        if len(jobs)!=1:QMessageBox.information(self,'替换原片','请选择一个已验证完成的任务');return
        job=jobs[0]
        try:
            src=Path(job.source_path);expected_source=self.s.validate_path(str(src),job.config.get('_read_identity'));st=src.stat()
            if f'{normalize(str(src))}|{st.st_size}|{st.st_mtime_ns}'!=job.fingerprint:raise ValueError('源文件已变化，拒绝替换')
            result=job.config.get('_result_path','')
            if not result or not Path(result).is_file():raise ValueError('压缩结果不可用')
            version=self.s.families.versions.get(job.config.get('_family_result_version'),{})
            expected_result=self.s.validate_path(result,version.get('identity'));st_result=Path(result).stat()
            if job.config.get('_result_stamp')!=[st_result.st_size,st_result.st_mtime_ns]:raise ValueError('压缩结果已变化，拒绝替换')
            if QMessageBox.question(self,'确认替换原片',f'用已验证结果替换：\n{src}\n原片保留在同目录独立备份文件夹。继续？')!=QMessageBox.StandardButton.Yes:return
            context=self.s.families.capture_paths([str(src),result])
            # Release VW's own preview before a user-confirmed source replacement,
            # just as the existing file-operation controller does for move/recycle.
            owner=engine.parent() if engine else None
            operations=getattr(owner,'file_operations',None)
            if operations:
                targets={normalize(str(src)),normalize(result)}
                for player in operations.players:
                    if normalize(player.player.source().toLocalFile()) in targets:player.release()
            backup=replace_original(src,result,expected_source=expected_source,expected_result=expected_result)
            self.s.families.record_replacement(context,str(src),result,backup)
            job.config['_result_path']=str(src);job.config['_result_stamp']=[src.stat().st_size,src.stat().st_mtime_ns];job.config['_original_backup']=backup;job.error='原片已替换；备份：'+backup;self.s.save('job',job)
            a=self.s.assets.get(job.asset_id)
            if a:
                from video_workbench.domain.models import MediaAsset
                self.s.add(MediaAsset.from_path(str(src)))
                if owner is not None:owner.refresh_model()
            session=self.s.sessions.get(job.asset_id)
            if session:session.version+=1;session.preview_path='';session.preview_state='参数待应用';self.s.save('session',session,job.asset_id)
            self.refresh();self.changed.emit()
        except Exception as exc:QMessageBox.warning(self,'未完成替换',str(exc))

    def open_result(self,folder=False):
        for job in self.s.jobs:
            if job.id in self.selected():open_published(self,job.config.get('_result_path'),folder)


class QueueOverview(QWidget):
    """Bottom-bar projection only; detailed operations live in QueueDialog."""
    changed=Signal()
    open_requested=Signal()
    def __init__(self,service):
        super().__init__();self.s=service;layout=QVBoxLayout(self);self.summary=QLabel();self.progress=QLabel();self.progress.setWordWrap(True);layout.addWidget(self.summary);layout.addWidget(self.progress)
        row=QHBoxLayout();button(row,'打开任务中心',self.open_requested.emit);layout.addLayout(row)
        service.edits.changed.connect(self.refresh)
        if hasattr(service,'encoding'):service.encoding.changed.connect(self.refresh)
        self.refresh()
    def refresh(self,*args):
        engine=getattr(self.s,'encoding',None);waiting=sum(j.status in WAITING for j in self.s.jobs)
        self.summary.setText(f'当前任务概览 · 等待 {waiting} 条'+(' · 后续任务已暂停' if engine and engine.paused else ''))
        self.progress.setText(('当前执行：'+engine.active.source_path+' · '+engine.message) if engine and engine.active else '当前无执行任务；详细记录请打开任务中心')
    def set_compact(self,compact):self.progress.setVisible(not compact)
