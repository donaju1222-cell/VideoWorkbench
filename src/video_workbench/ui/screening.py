from video_workbench.ui.control_layout import ControlFlow
from pathlib import Path
from PySide6.QtCore import Qt,QTimer,QSize,Signal
from PySide6.QtGui import QPixmap,QKeySequence,QShortcut,QIcon
from PySide6.QtWidgets import *
from video_workbench.ui.sort_options import SORT_LABELS
from video_workbench.ui.assets import AssetFilter,Wall,media_details,asset_state
from video_workbench.ui.thumbnail_delegate import AssetThumbnailDelegate
from video_workbench.ui.dialogs import button
from video_workbench.adapters.playback import QtPlayback
class Screening(QWidget):
    hover_stopped=Signal()
    recycle_requested=Signal()
    focus_changed=Signal()
    preview_requested=Signal(object)
    def __init__(self,service,model,background,operations):
        super().__init__();self.s=service;self.background=background;self.operations=operations;self.current_key=None;self.zoom=1.;self.pixmap=QPixmap()
        layout=QVBoxLayout(self);bar=QHBoxLayout();self.search=QLineEdit();self.search.setPlaceholderText('媒体筛选：文件名');bar.addWidget(self.search)
        self.layout_choice=QComboBox();self.layout_choice.addItems(['列表 + 大画面','媒体墙','单视频']);self.layout_choice.hide();self._layout_index=0;bar.addWidget(self.layout_choice);layout.addLayout(bar)
        self.proxy=AssetFilter();self.proxy.allowed={'image','video'};self.proxy.independent=True;self.proxy.setSourceModel(model);self.search.textChanged.connect(self.proxy.setFilterFixedString)
        self.sort=QComboBox();self.sort.addItems(SORT_LABELS);self.sort.currentIndexChanged.connect(self.proxy.sort_by_option);bar.addWidget(self.sort)
        self.search.hide();self.sort.hide()
        self.split=QSplitter();self.list=QListView();self.list.setModel(self.proxy);self.list.setItemDelegate(AssetThumbnailDelegate(self.list));self.list.setUniformItemSizes(True);self.list.setIconSize(QSize(64,40));self.list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection);self.split.addWidget(self.list)
        preview=QWidget();box=QVBoxLayout(preview);self.label=QLabel('选择视频或图片');self.label.setAlignment(Qt.AlignmentFlag.AlignCenter);self.label.setMinimumSize(1,1);self.label.setScaledContents(False)
        self.player=QtPlayback(self);self.player.widget.setMinimumSize(1,1);self.stack=QStackedWidget();self.stack.addWidget(self.label);self.stack.addWidget(self.player.widget);box.addWidget(self.stack,1)
        self.message=QLabel();self.message.setWordWrap(True);self.message.setMaximumHeight(80);box.addWidget(self.message);self.slider=QSlider(Qt.Orientation.Horizontal);box.addWidget(self.slider);self.player.player.durationChanged.connect(lambda d:self.slider.setRange(0,d));self.player.player.positionChanged.connect(lambda p:self.slider.setValue(p) if not self.slider.isSliderDown() else None);self.slider.sliderMoved.connect(self.player.seek);self.player.error.connect(self.message.setText)
        row=ControlFlow()
        for text,fn in [('上一个',lambda:self.step(-1)),('下一个',lambda:self.step(1)),('播放',self.player.play),('暂停',self.player.pause),('缩小',lambda:self.scale(.8)),('放大',lambda:self.scale(1.25)),('移入回收站',self.recycle)]:button(row,text,fn).setToolTip('下一项：↓；←/→跳转5秒；仅导航，不写入保留或审核状态' if text=='下一个' else 'Space 播放/暂停' if text in ('播放','暂停') else text)
        from video_workbench.ui.audio_controls import AudioControls
        self.audio_controls=AudioControls(service,self.player,self);row.addWidget(self.audio_controls)
        box.addLayout(row);self.split.addWidget(preview);self.split.setSizes([300,700]);layout.addWidget(self.split,1)
        self.wall=Wall();self.wall.grid_count=9;self.wall.setModel(self.proxy);self.wall.setSelectionModel(self.list.selectionModel());layout.addWidget(self.wall,1);self.wall.hide();self.wall.doubleClicked.connect(self.preview_requested.emit);self.list.doubleClicked.connect(self.preview_requested.emit);self.wall.clicked.connect(self.focus_wall);self.list.clicked.connect(self.open)
        self.list.selectionModel().currentChanged.connect(self.current_changed)
        self.layout_choice.currentIndexChanged.connect(self.switch)
        self.history_toggle=QPushButton('回收站记录 ▾');self.history_toggle.setCheckable(True);self.history_toggle.setChecked(True);layout.addWidget(self.history_toggle)
        self.history=QListWidget();self.history.setMaximumHeight(140);layout.addWidget(self.history);self.history_toggle.toggled.connect(self.history.setVisible)
        self.restore_button=QPushButton('还原选中的记录');self.restore_button.setEnabled(False);layout.addWidget(self.restore_button);self.history.currentRowChanged.connect(self.restore_state);self.restore_button.clicked.connect(self.restore)
        self.refresh_history();operations.finished.connect(self.operation_done);background.rows_changed.connect(self.updated)
    def switch(self,n):
        self.hover_stopped.emit();self.player.release();self._layout_index=n
        self.split.setVisible(n!=1);self.list.setVisible(n==0);self.wall.setVisible(n==1)

    def current_changed(self,index,previous):
        if self.proxy.busy or not index.isValid():return
        mode=self.layout_choice.currentIndex()
        if mode==1 and self.wall.hasFocus():self.focus_wall(index)
        elif mode==0 and self.list.hasFocus():self.open(index)
    def focus_wall(self,index):
        self.current_key=index.data(Qt.ItemDataRole.UserRole);self.s.selection.current=self.current_key;self.s.persist_settings();self.focus_changed.emit()
    def open_wall(self,index):self.layout_choice.setCurrentIndex(0);self.open(index)
    def open(self,index):
        self.hover_stopped.emit()
        key=index.data(Qt.ItemDataRole.UserRole);a=self.s.assets.get(key)
        if not a or self.operations.busy_path(a.path):return
        if a.kind=='video' and self.current_key==key and Path(self.player.player.source().toLocalFile())==Path(a.path) and a.status not in ('已回收','源文件离线'):return
        self.player.release();self.current_key=key;self.s.selection.current=key;self.s.persist_settings();self.focus_changed.emit()
        self.message.setText(a.path+'\n'+media_details(a)+' · '+asset_state(a))
        if a.status in ('已回收','源文件离线'):self.stack.setCurrentIndex(0);self.label.clear();self.label.setProperty('themePlaceholder',True);self.label.setText('已移入回收站' if a.status=='已回收' else '源文件离线');return
        self.label.setStyleSheet('')
        if a.kind=='video':self.stack.setCurrentIndex(1);self.player.load(a.path,source_read=self.s.playback_read(a.path));self.player.play()
        else:
            self.stack.setCurrentIndex(0);self.zoom=1.;self.pixmap=QPixmap(a.thumbnail) if a.thumbnail else QPixmap();self.render()
            if self.pixmap.isNull():self.background.force_thumbnails.add(a.id)
            self.background.analyze([a.id])
    def updated(self,keys):
        if self.current_key in keys:
            a=self.s.assets.get(self.current_key)
            if a:
                if a.status in ('源文件离线','已回收') or self.operations.busy_path(a.path):
                    self.player.release();self.stack.setCurrentIndex(0);self.label.clear();self.label.setProperty('themePlaceholder',True);self.label.setText('已移入回收站' if a.status=='已回收' else '文件暂不可用')
                self.message.setText(a.path+'\n'+media_details(a)+' · '+asset_state(a)+' '+a.error)
                if a.kind=='image':self.pixmap=QPixmap(a.thumbnail);self.render()
    def render(self):
        if self.pixmap.isNull():self.label.setText('图片加载中 / 无可用预览');return
        size=self.label.size()*self.zoom;self.label.setPixmap(self.pixmap.scaled(size,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation))
    def scale(self,factor):self.zoom=max(.1,min(5,self.zoom*factor));self.render()
    def step(self,delta,video_only=False,include_unavailable=True):
        model=self.proxy.sourceModel();source_row=model.rows.get(self.current_key,-1);row=self.proxy.mapFromSource(model.index(source_row,0)).row()
        for n in range(row+delta,self.proxy.rowCount() if delta>0 else -1,delta):
            i=self.proxy.index(n,0);a=self.s.assets[i.data(Qt.ItemDataRole.UserRole)]
            if (include_unavailable or a.status not in ('已回收','源文件离线')) and (not video_only or a.kind=='video'):self.list.setCurrentIndex(i);self.open(i);break
    def recycle(self):
        self.recycle_requested.emit()
    def operation_done(self,result):
        if result['operation']=='recycle' and result['status']=='成功':
            asset=next((a for a in self.s.assets.values() if Path(a.path)==Path(result['path'])),None)
            if asset and asset.id==self.current_key and not self.operations.closed:
                self.player.release();self.stack.setCurrentIndex(0);self.label.setText('已移入回收站');self.step(1,include_unavailable=False)
        if result['operation']=='restore' and result['status']=='成功' and self.isVisible() and self.layout_choice.currentIndex()!=1:
            a=self.s.assets.get(self.current_key)
            if a and Path(a.path)==Path(result.get('target','')):
                model=self.proxy.sourceModel();self.open(self.proxy.mapFromSource(model.index(model.rows.get(a.id,-1),0)))
        self.refresh_history()
    def refresh_history(self):
        selected=self.history.currentItem();key=selected.data(Qt.ItemDataRole.UserRole)['id'] if selected else None
        self.history.clear()
        for record in self.operations.history:
            if record.get('operation')!='recycle':continue
            restored=any(r.get('restore_of')==record['id'] and r['status']=='成功' for r in self.operations.history)
            text=Path(record['path']).name+' · '+('已还原' if restored else '已移入回收站' if record['status']=='成功' else record['status'])+' '+record.get('error','')
            item=QListWidgetItem(text);item.setToolTip(record['path']);item.setData(Qt.ItemDataRole.UserRole,record);self.history.addItem(item)
            if record['id']==key:self.history.setCurrentItem(item)
        self.restore_state()
    def restore_state(self,*args):
        item=self.history.currentItem();record=item.data(Qt.ItemDataRole.UserRole) if item else {}
        restored=any(r.get('restore_of')==record.get('id') and r['status']=='成功' for r in self.operations.history)
        contexts=record.get('version_context') or []
        identity_ok=bool(contexts) and all(all(k in c.get('observed',c.get('identity',{})) for k in ('device','file_id','size','mtime_ns')) for c in contexts)
        self.restore_button.setEnabled(bool(record.get('status')=='成功' and identity_ok and record.get('recycle_path') and Path(record['recycle_path']).is_file()) and not restored and not Path(record.get('path','')).exists() and not self.operations.inflight)
        self.restore_button.setToolTip('需选择成功回收且身份信息完整的记录；旧记录可在系统回收站中还原')
    def restore(self):
        self.restore_state()
        if not self.restore_button.isEnabled():return
        try:self.operations.restore(self.history.currentItem().data(Qt.ItemDataRole.UserRole))
        except ValueError as exc:QMessageBox.warning(self,'恢复不可用',str(exc))
    def active_view(self):return self.wall if self.layout_choice.currentIndex()==1 else self.list
    def hideEvent(self,event):self.hover_stopped.emit();self.player.release();super().hideEvent(event)

