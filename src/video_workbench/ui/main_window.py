from pathlib import Path
import json,time,os
import shutil
from PySide6.QtCore import Qt,QTimer,QUrl,QEvent,QItemSelectionModel,QItemSelection,QPoint,QPersistentModelIndex
from PySide6.QtGui import QAction,QDesktopServices,QKeySequence,QPixmap,QCursor
from PySide6.QtWidgets import *
from PySide6.QtMultimedia import QMediaPlayer
from video_workbench.domain.models import MediaAsset,normalize
from video_workbench.application.background import Background
from video_workbench.ui.assets import AssetModel,AssetFilter,Wall
from video_workbench.ui.browser import Browser
from video_workbench.ui.parameters import ParameterPanel
from video_workbench.ui.automatic import AutoWorkspace
from video_workbench.ui.dialogs import QueueDialog,ProfilesDialog,SettingsDialog
from video_workbench.ui.comparison import Comparison
from video_workbench.adapters.playback import QtPlayback

from video_workbench import __version__
from video_workbench.ui.sort_options import SORT_LABELS,FOLDER_SORT,DEFAULT_SORT,sort_index,sort_spec

class MainWindow(QMainWindow):
    def __init__(self, service, channel='dev'):
        super().__init__();self.s=service;self.channel=channel;self.background=Background(service)
        self.setWindowTitle('VideoWorkbench · 视频工作台 · '+__version__+('.dev1 · 开发版' if channel=='dev' else ''));self.resize(1440,920);self.setAcceptDrops(True)
        self.search_timer=QTimer(self);self.search_timer.setSingleShot(True);self.search_timer.setInterval(200);self.search_timer.timeout.connect(self.flush_search)
        self.clearing=False;self.actions={};self.hover_key=None;self.view_index=min(service.settings.view,3);self.restoring=False
        self.model=AssetModel(service);self.background.cached_thumbnail=lambda a:bool(a.thumbnail and a.thumbnail in self.model.icons and not self.model.icons[a.thumbnail].isNull());self.background.broken_thumbnail=lambda a:bool(a.thumbnail and a.thumbnail in self.model.icons and self.model.icons[a.thumbnail].isNull());self.proxy=AssetFilter();self.proxy.setSourceModel(self.model);self.proxy.allowed={'video'};self.wall_proxy=self.proxy;self.list_proxy=AssetFilter();self.list_proxy.setSourceModel(self.model)
        root=QWidget();layout=QVBoxLayout(root);self.setCentralWidget(root)
        self.work_mode=QComboBox();self.work_mode.addItems(['视频压缩','文件管理']);self.display_choice=QComboBox();self.display_choice.addItems(['视频墙','列表','单视频']);self.source_choice=QComboBox();self.source_choice.addItems(['素材库','浏览文件夹'])
        self.browse_context={};self.workspace_ready=False;self.focus_seen=set();self.feature_group=1 if self.view_index==3 else 0;self.feature_display={0:1 if self.view_index==1 else 0,1:1}
        self.mode=QComboBox();self.mode.addItems(['手动压缩（VidCoder）','全自动压缩（ab-av1）']);self.search=QLineEdit();self.search.setPlaceholderText('搜索素材文件名');self.search.textChanged.connect(self.search_changed);self.search.returnPressed.connect(self.flush_search)
        self.condition=QComboBox();self.condition.addItems(['全部','未入队','已入队','处理中','已完成','失败','已取消','待分析','文件失效','离线/错误']);self.condition.currentTextChanged.connect(self.filter_changed)
        self.filetype=QComboBox();self.filetype.addItems(['全部类型','视频','图片','音频','字幕','其他']);self.filetype.currentIndexChanged.connect(self.type_filter)
        self.filter_button=QPushButton('组合条件…');self.filter_button.clicked.connect(self.advanced_filter)
        self.sort_box=QComboBox();self.sort_box.addItems(SORT_LABELS);self.sort_box.currentIndexChanged.connect(self.sort_changed)
        self.selection_label=QLabel();self.browse_summary=QLabel();self.statusBar().addPermanentWidget(self.browse_summary);self.statusBar().addPermanentWidget(self.selection_label)
        self.batch_clear_button=QPushButton('清空勾选');self.batch_clear_button.clicked.connect(self.clear_selection);self.statusBar().addPermanentWidget(self.batch_clear_button)
        self.unlock_button=QPushButton('解除锁定');self.unlock_button.clicked.connect(self.unlock_video);self.statusBar().addPermanentWidget(self.unlock_button)
        from video_workbench.ui.browse_toolbar import BrowseToolbar
        self.browse_toolbar=BrowseToolbar(self);layout.addWidget(self.browse_toolbar)
        self.result_notice=QWidget();notice_layout=QHBoxLayout(self.result_notice);notice_layout.setContentsMargins(0,0,0,0)
        self.result_label=QLabel();self.result_label.setWordWrap(True);notice_layout.addWidget(self.result_label,1)
        details=QPushButton('查看入队详情');details.clicked.connect(self.show_enqueue_details);notice_layout.addWidget(details)
        dismiss=QToolButton();dismiss.setText('×');dismiss.setToolTip('收起反馈，详情仍可从压缩菜单查看');dismiss.clicked.connect(self.result_notice.hide);notice_layout.addWidget(dismiss)
        layout.addWidget(self.result_notice);self.result_notice.hide()
        self.vertical=QSplitter(Qt.Orientation.Vertical);layout.addWidget(self.vertical,1)
        self.pages=QStackedWidget();self.pages.setMinimumHeight(160);self.pages.setSizePolicy(QSizePolicy.Policy.Preferred,QSizePolicy.Policy.Ignored);self.vertical.addWidget(self.pages)
        self.split=QSplitter();self.views=QStackedWidget();self.wall=Wall();self.wall.setModel(self.proxy);self.wall.grid_count=service.settings.grid;self.wall.card_width=service.settings.ui_preferences.get('card_width',0);self.wall.size_changed.connect(self.save_card_size)
        self.table=QTableView();self.table.setModel(self.list_proxy);self.table.horizontalHeader().setSortIndicator(0,Qt.SortOrder.AscendingOrder);self.table.setSortingEnabled(False);self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows);self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection);self.table.setColumnWidth(0,260);self.table.setColumnWidth(1,330)
        self.browser=Browser();self.views.addWidget(self.wall);self.views.addWidget(self.table);self.views.addWidget(self.browser);self.asset_surface=QWidget();self.asset_surface_layout=QGridLayout(self.asset_surface);self.asset_surface_layout.setContentsMargins(0,0,0,0);self.asset_surface_layout.addWidget(self.views,0,0);self.split.addWidget(self.asset_surface)
        self.panel=ParameterPanel();self.panel.setMinimumWidth(320);self.sidebars=QStackedWidget();self.sidebars.setMinimumWidth(360);self.sidebars.addWidget(self.panel);self.split.addWidget(self.sidebars);self.split.setCollapsible(1,False);self.pages.addWidget(self.split)
        self.auto=AutoWorkspace(service,self.background);self.sidebars.addWidget(self.auto);self.mode.currentIndexChanged.connect(self.change_mode)
        from video_workbench.application.file_operations import FileOperations
        from video_workbench.ui.screening import Screening
        from video_workbench.ui.queue_panel import QueueOverview
        service.families.warning.connect(lambda text:self.statusBar().showMessage(text,15000))
        self.file_operations=FileOperations(service);self.file_operations.changed.connect(self.files_changed);self.file_operations.finished.connect(lambda r:self.statusBar().showMessage(r['status']+' '+r.get('error','')))
        self.screening=Screening(service,self.model,self.background,self.file_operations);self.views.addWidget(self.screening)
        self.screening.list.selectionModel().selectionChanged.connect(lambda *args:self.update_selection_feedback() if self.view_index==3 else None)
        self.screening.layout_choice.currentIndexChanged.connect(lambda *args:self.sync_workspace() if self.view_index==3 else None)
        from video_workbench.ui.single_video import SingleVideo
        self.single=SingleVideo(self.file_operations);self.views.addWidget(self.single)
        self.bottom=QWidget();self.bottom.setMinimumHeight(36);bottom_layout=QVBoxLayout(self.bottom);bottom_layout.setContentsMargins(4,2,4,2)
        self.bottom_title=QToolButton();self.bottom_title.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon);self.bottom_title.clicked.connect(self.toggle_bottom);bottom_layout.addWidget(self.bottom_title)
        from video_workbench.application.encoding import Encoding
        self.s.encoding=Encoding(service,self);self.s.encoding.changed.connect(self.queue_updated)
        self.s.edits.changed.connect(self.queue_updated);self.s.edits.changed.connect(lambda:self.auto.setEnabled(not self.s.edits.busy))
        self.queue_panel=QueueOverview(service);self.queue_panel.open_requested.connect(self.queue);bottom_layout.addWidget(self.queue_panel);self.vertical.addWidget(self.bottom);self.vertical.setCollapsible(1,False)
        self.vertical.splitterMoved.connect(self.bottom_dragged);self.vertical.handle(1).installEventFilter(self);self.vertical.installEventFilter(self)
        self.auto.scope_changed.connect(self.set_scope);self.auto.select_scope.connect(self.select_filtered);self.auto.queue_changed.connect(self.queue_updated);self.queue_panel.changed.connect(self.queue_updated)
        self.model.checks_changed.connect(self.restore_selection)
        for view in [self.wall,self.table]:
            view.clicked.connect(self.click);view.doubleClicked.connect(self.double);view.selectionModel().selectionChanged.connect(lambda *args,v=view:self.selection_changed(v))
        self.table.selectionModel().currentChanged.connect(self.list_current_changed)
        self.wall.selectionModel().currentChanged.connect(self.wall_current_changed)
        self.browser.selected.connect(self.disk_select);self.browser.opened.connect(self.disk_open);self.browser.imported.connect(self.import_paths)
        self.panel.edited.connect(self.edit);self.panel.apply_requested.connect(self.apply);self.panel.queue_requested.connect(self.enqueue);self.panel.compare_requested.connect(self.compare)
        from video_workbench.ui.asset_publication import AssetPublication
        self.publication=AssetPublication(self,self.refresh_model,lambda:not any(p.busy for p in (self.wall_proxy,self.list_proxy,self.screening.proxy)),lambda:bool(self.model.ids))
        for p in (self.wall_proxy,self.list_proxy,self.screening.proxy):p.busy_changed.connect(self.publication.activity)
        self.background.cache_capacity=lambda session:self.publication.accepts_more(len(self.s.assets)-len(self.model.ids),known_rows=max(getattr(session,'cache_count',0),len(self.s.assets)))
        self.publication.failed.connect(lambda text:self.statusBar().showMessage(text))
        self.background.scan_finished.connect(self.publication.flush)
        self.background.changed.connect(self.publication.request);self.background.rows_changed.connect(self.media_rows_changed);self.background.progress.connect(self.statusBar().showMessage);self.background.progress.connect(self.browse_toolbar.scan_message)
        self.hover=QtPlayback(self);self.hover.widget.setParent(self.wall.viewport());self.hover.widget.hide();self.hover.widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents);self.hover.error.connect(self.statusBar().showMessage)
        self.hover_timer=QTimer(self);self.hover_timer.setSingleShot(True);self.hover_timer.timeout.connect(self.start_hover)
        self.hover_wall=None;self.hover_index=QPersistentModelIndex();self.hover_path=None;self.hover_stamp=None
        self.hover_players={self.wall:self.hover,self.screening.wall:QtPlayback(self)}
        for wall,player in self.hover_players.items():
            player.widget.setParent(wall.viewport());player.widget.hide();player.widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents);self.bind_hover(wall)
        self.hover_players[self.screening.wall].error.connect(self.statusBar().showMessage)
        self.installEventFilter(self)
        self.screening.hover_stopped.connect(self.stop_hover)
        self.scheduler=QTimer(self);self.scheduler.timeout.connect(self.analyze_visible);self.scheduler.start(500)
        self.file_operations.background=self.background;self.file_operations.players=[*self.hover_players.values(),self.screening.player,self.single.player]
        self.screening.recycle_requested.connect(lambda:self.file_action('recycle'));self.screening.focus_changed.connect(self.refresh_panel);self.screening.preview_requested.connect(self.double)
        from video_workbench.ui.refinement import Refinement
        self.refinement=Refinement(self)
        from video_workbench.ui.audio_controls import active_audio
        self.audio_state=active_audio(service);self.audio_state.claimed.connect(self.stop_hover)
        self.refinement.player.key_pressed.connect(lambda key,generation:self.keys.native(key) if generation==self.refinement.player.token else None)
        self.s.capabilities.changed.connect(lambda data:self.auto.profiles.show_info())
        self.setup_commands();self.setup_contexts()
        from video_workbench.ui.local_keys import LocalKeys
        self.keys=LocalKeys(self,self.claim_key,self.handle_key);self.keyboard_recycling=False
        self.actions['edit.delete'].setToolTip('文件墙 Delete 只回收鼠标所在视频；列表处理明确选择；压缩模式仍移除索引')
        self._projection_state={}
        self.browse_loading=QLabel();self.statusBar().addWidget(self.browse_loading)
        for projection in (self.wall_proxy,self.list_proxy,self.screening.proxy):
            projection.setParent(self)
            projection.busy_changed.connect(lambda busy,p=projection:self.projection_busy(p,busy))
            projection.failed.connect(lambda text:self.statusBar().showMessage(text,15000))
            if projection.busy:self.projection_busy(projection,True)
        # Restore the final query before any view requests a proxy sort.
        preferences=service.settings.ui_preferences;self.proxy.criteria=dict(service.settings.filters)
        for control,value in ((self.search,preferences.get('search','')),(self.condition,preferences.get('condition','全部')),(self.sort_box,sort_index(preferences.get('sort',DEFAULT_SORT))),(self.mode,preferences.get('mode',0))):
            control.blockSignals(True)
            if control is self.search:control.setText(value)
            elif control is self.condition:control.setCurrentText(value)
            else:control.setCurrentIndex(value)
            control.blockSignals(False)
        self.sidebars.setCurrentIndex(self.mode.currentIndex())
        for key in ('params.apply','profiles.manage'):
            self.actions[key].setVisible(self.mode.currentIndex()==0);self.actions[key].setEnabled(self.mode.currentIndex()==0)
        self.set_view(self.view_index);self.bottom_change(service.settings.bottom_mode);self.refresh_panel();self.statusBar().showMessage(f'{len(service.assets)} 个素材 · 模块就绪后自动执行队列')
        self.condition.currentIndexChanged.connect(self.browse_toolbar.refresh_state);self.filetype.currentIndexChanged.connect(self.browse_toolbar.refresh_state);self.sort_box.currentIndexChanged.connect(self.browse_toolbar.refresh_state)
        self.workspace_ready=True;self.work_mode.currentIndexChanged.connect(self.navigate_workspace);self.display_choice.currentIndexChanged.connect(self.navigate_workspace);self.source_choice.currentIndexChanged.connect(self.navigate_workspace);self.sync_workspace()
        from video_workbench.ui.visual import theme_for
        self.theme=theme_for(self,service)
        self.browse_metrics=None
        if os.environ.get('VWB_BROWSE_METRICS')=='1':
            from video_workbench.ui.browse_timing import BrowseTiming
            self.browse_metrics=BrowseTiming(self)
        from video_workbench.ui.asset_navigation import AssetNavigation
        self.asset_navigation=AssetNavigation(self)
        self.auto.member_locate_requested.connect(self.locate_preparation_member)
        self.auto.current_asset=self.compression_asset;self.auto.member_operation_finished.connect(self.queue_member_finished);self.auto.update_batch_actions()
        self.single.player.player.sourceChanged.connect(self.single_source_changed);self.single.player.player.mediaStatusChanged.connect(self.single_source_changed)
    def projection_busy(self,projection,busy):
        views=[v for v in (self.wall,self.table,self.screening.list,self.screening.wall) if v.model() is projection]
        if busy:
            saved=[]
            for view in views:
                saved.append((view,not view.testAttribute(Qt.WidgetAttribute.WA_ForceDisabled),self.view_selected_ids(view) if projection.independent else []))
                # Python-only display marker: no stylesheet repolish or input changes.
                view._projection_busy_thumbnails=view.isEnabled()
                view.selectionModel().blockSignals(True);view.setEnabled(False)
            self._projection_state[projection]=saved
            if projection is self.proxy:self.browse_loading.setText('正在筛选 / 排序…');self.panel.setEnabled(False)
            return
        saved=self._projection_state.pop(projection,[])
        was_restoring=self.restoring;self.restoring=True
        try:
            # Enabling a view may synchronously emit selection signals. Keep the
            # whole projection restoration inside one non-user transaction.
            for view,enabled,ids in saved:view.setEnabled(enabled)
            if getattr(self,"_closing_assets",False) or projection is not self.proxy:return
            key=self.s.selection.current;source_row=self.model.rows.get(key,-1)
            index=projection.mapFromSource(self.model.index(source_row,0))
            for view in views:view.selectionModel().setCurrentIndex(index,QItemSelectionModel.SelectionFlag.NoUpdate)
            if projection.independent:
                selection=self.screening.list.selectionModel();ranges=QItemSelection()
                for key in (saved[0][2] if saved else []):
                    idx=projection.mapFromSource(self.model.index(self.model.rows.get(key,-1),0))
                    if idx.isValid():ranges.select(idx,idx)
                selection.select(ranges,QItemSelectionModel.SelectionFlag.ClearAndSelect)
                if self.screening.current_key and not projection.mapFromSource(self.model.index(self.model.rows.get(self.screening.current_key,-1),0)).isValid():
                    self.screening.current_key=None;self.screening.player.release();self.s.selection.current=None;self.s.persist_settings()
            self.browse_loading.clear();self.restore_selection();self.refresh_panel()
            if self.view_index in (3,4):self.restore_browse_focus()
        finally:
            for view,_,_ in saved:
                view._projection_busy_thumbnails=False
                view.selectionModel().blockSignals(False)
            self.restoring=was_restoring
    def stop_browse_requests(self):
        if self.browse_metrics is not None:self.browse_metrics.close()
        for projection in (self.wall_proxy,self.list_proxy,self.screening.proxy):projection.stop_requests()
        for view in (self.wall,self.table,self.screening.list,self.screening.wall):view._projection_busy_thumbnails=False
    def single_source_changed(self,*args):
        if self.view_index==4:self.auto.update_batch_actions()
    def locate_preparation_member(self,key):self.asset_navigation.locate(key)
    def reset_asset_filters(self):self.asset_navigation.reset_filters()
    def choose_work(self,n):
        self.source_choice.blockSignals(True);self.source_choice.setCurrentIndex(0);self.source_choice.blockSignals(False)
        if self.work_mode.currentIndex()!=n:self.work_mode.setCurrentIndex(n)
        else:self.navigate_workspace()
    def choose_display(self,n):
        self.source_choice.blockSignals(True);self.source_choice.setCurrentIndex(0);self.source_choice.blockSignals(False)
        self.display_choice.blockSignals(True);self.display_choice.setCurrentIndex(n);self.display_choice.blockSignals(False);self.navigate_workspace()
    def open_assets(self):
        self.source_choice.blockSignals(True);self.source_choice.setCurrentIndex(0);self.source_choice.blockSignals(False);self.navigate_workspace()
    def navigate_workspace(self,*args):
        if not self.workspace_ready or getattr(self,'navigating',False):return
        group=self.work_mode.currentIndex()
        if self.sender() is self.work_mode:
            self.display_choice.blockSignals(True);self.display_choice.setCurrentIndex(self.feature_display.get(group,0));self.display_choice.blockSignals(False)
        display=self.display_choice.currentIndex();self.feature_display[group]=display;self.navigating=True
        try:
            index=2 if self.source_choice.currentIndex() else 3 if group else [0,1,4][display]
            self.set_view(index)
            if index==3:
                target=[1,0,2][display]
                if self.screening.layout_choice.currentIndex()!=target:self.screening.layout_choice.setCurrentIndex(target)
                else:self.screening.switch(target)
                self.restore_browse_focus()
        finally:self.navigating=False
        self.sync_workspace();self.restore_browse_focus();QTimer.singleShot(0,self.resume_hover);self.focus_interaction()
    def focus_interaction(self):
        if not hasattr(self,'keys'):return
        target=self.single if self.view_index==4 else self.screening.stack if self.view_index==3 and self.screening.layout_choice.currentIndex()==2 else self.active_view()
        self.keys.focus_view(target)
    def sync_workspace(self):
        if not self.workspace_ready or getattr(self,'navigating',False):return
        group=1 if self.view_index==3 else self.work_mode.currentIndex() if self.view_index==2 else 0
        display=[1,0,2][self.screening.layout_choice.currentIndex()] if self.view_index==3 else 2 if self.view_index==4 else 1 if self.view_index==1 else self.feature_display.get(group,0)
        for control,value in ((self.work_mode,group),(self.display_choice,display),(self.source_choice,int(self.view_index==2))):
            control.blockSignals(True);control.setCurrentIndex(value);control.blockSignals(False)
        self.feature_group=group;self.feature_display[group]=display;self.display_choice.setEnabled(self.view_index!=2)
        if hasattr(self,'asset_navigation'):self.asset_navigation.schedule()
        self.mode.setVisible(group==0);self.sidebars.setVisible(group==0);self.browse_toolbar.refresh_state();self.update_selection_feedback()
        for key in ('params.apply','profiles.manage','queue.add','queue.again'):
            self.actions[key].setEnabled(group==0 and (key in ('queue.add',) or self.mode.currentIndex()==0))
            self.actions[key].setVisible(group==0)
    def restore_browse_focus(self):
        if self.view_index==2:return
        key=self.s.selection.current;row=self.model.rows.get(key,-1);index=self.proxy.mapFromSource(self.model.index(row,0))
        if self.view_index==4:
            self.single.show_asset(self.current() if index.isValid() else None);return
        view=self.active_view()
        if index.isValid():
            view.selectionModel().setCurrentIndex(index,QItemSelectionModel.SelectionFlag.NoUpdate)
            if view not in self.focus_seen:view.scrollTo(index);self.focus_seen.add(view)
        if self.view_index==3:
            self.screening.current_key=key if index.isValid() else None
            if self.screening.layout_choice.currentIndex() in (0,2) and not getattr(self,'navigating',False):
                if index.isValid():self.screening.open(index)
                else:self.screening.player.release();self.screening.label.setText('当前筛选中没有选中的素材')
    def resume_hover(self):
        if not self.isVisible() or not self.isActiveWindow():return
        for wall in self.hover_players:
            if not wall.isVisible():continue
            point=wall.viewport().mapFromGlobal(QCursor.pos())
            if wall.viewport().rect().contains(point):
                index=wall.indexAt(point)
                if index.isValid():self.hover_enter(index,wall)
                return
    def hover_data_changed(self,wall,top,bottom,*args):
        if self.hover_wall is not wall:return
        index=self.hover_index
        if not index.isValid():self.stop_hover();return
        if not top.row()<=index.row()<=bottom.row():return
        a=self.s.assets.get(self.hover_key)
        if (not a or (a.path,a.size,a.mtime)!=self.hover_stamp or a.status in ('源文件离线','已回收')
            or index.data(Qt.ItemDataRole.UserRole)!=self.hover_key or self.file_operations.busy_path(a.path)):
            self.stop_hover()
    def command(self,id,label,fn,shortcut=None):
        action=QAction(label,self);action.setObjectName(id);action.triggered.connect(fn)
        if shortcut:action.setShortcut(QKeySequence(shortcut));action.setAutoRepeat(False)
        self.actions[id]=action;return action
    def setup_commands(self):
        definitions={
        '文件':[('file.add','添加文件…',lambda:self.add_files(False),'Ctrl+O'),('file.add_many','添加多个文件…',lambda:self.add_files(True),None),('file.folder','添加文件夹…',self.add_folder,None),('file.folders','添加多个文件夹…',self.add_folders,None),('app.quit','退出程序',self.close,'Ctrl+Q')],
        '编辑':[('edit.all','全选',self.select_all,'Ctrl+A'),('edit.none','取消选择',self.clear_selection,None),('edit.remove','从工作区移除（保留文件）',self.remove,None),('edit.clear_assets','清空全部素材（保留磁盘文件）…',self.clear_all_assets,None),('edit.copy','复制路径',self.copy_paths,'Ctrl+Shift+C'),('edit.reset','重置未应用参数',self.reset,None),('edit.undo','撤销移除',self.undo,None),('edit.relocate','重新定位源文件…',self.relocate,None)],
        '素材中心':[('view.search','搜索素材',self.focus_search,'Ctrl+F'),('view.assets','素材中心',self.open_assets,None),('view.screen','文件管理',lambda:self.choose_work(1),None),('view.wall','视频墙',lambda:self.choose_display(0),None),('view.list','列表',lambda:self.choose_display(1),None),('view.single','单视频（原片）',lambda:self.choose_display(2),None),('view.browser','浏览文件夹',lambda:self.source_choice.setCurrentIndex(1),None),('view.four','四宫格',lambda:self.set_grid(4),None),('view.six','六宫格',lambda:self.set_grid(6),None),('view.nine','九宫格',lambda:self.set_grid(9),None),('view.reset','恢复默认布局',self.reset_layout,None),('view.full','最大化比较 / 预览',self.preview_selected,'F11'),('view.refresh','刷新素材',self.refresh,'F5')],
        '压缩':[('review.open','成果审核…',self.open_review,None),('mode.auto','自动模式',lambda:self.mode.setCurrentIndex(1),None),('params.apply','应用参数',self.apply,'Ctrl+Enter'),('profiles.manage','保存 / 管理参数方案',self.profiles,None),('queue.add','加入压缩队列',self.enqueue,None),('queue.open','任务中心',self.queue,None),('queue.details','最近入队结果详情',self.show_enqueue_details,None)],
        '工具':[('media.info','媒体信息与伴随文件',self.info,None),('tools.check','外部依赖检测',self.dependencies,None),('cache.manage','缓存管理',self.cache,None),('logs.open','日志查看',self.logs,None),('scan.cancel','取消扫描',lambda:self.background.cancel_scan(),None)],
        '设置':[('settings.output','输出位置',self.settings,None),('settings.player','播放器配置',self.settings,None),('settings.hardware','硬件和性能配置',self.settings,None),('settings.appearance','外观',self.settings,None),('settings.shortcuts','快捷键入口',self.shortcuts,None)],
        '帮助':[('help.guide','使用说明',self.help,None),('help.version','版本信息',lambda:self.message('VideoWorkbench '+__version__+('.dev1' if self.channel=='dev' else '')+'\n当前通道：'+self.channel),None),('help.licenses','开源许可证与组件',self.licenses,None)]}
        for name,items in definitions.items():
            menu=self.menuBar().addMenu(name)
            for id,label,fn,shortcut in items:menu.addAction(self.command(id,label,fn,shortcut))
            if name=='文件':
                self.recent=menu.addMenu('最近打开');self.update_recent()
        self.browse_toolbar.set_actions(self.actions)
        files_menu=self.menuBar().addMenu('文件操作')
        for id,label,fn in [('file.open','系统默认程序打开',self.open_system),('file.reveal','资源管理器定位',self.reveal),('file.properties','文件属性',self.properties),('file.rename','重命名…',lambda:self.file_action('rename')),('file.copy','复制到…',lambda:self.file_action('copy')),('file.move','移动到…',lambda:self.file_action('move')),('file.recycle','移入回收站…',lambda:self.file_action('recycle'))]:files_menu.addAction(self.command(id,label,fn))
        files_menu.addAction(self.command('file.preview','打开 / 预览',self.preview_selected))
        self.addAction(self.command('edit.delete','删除当前视图选中项',self.delete_key,'Delete'))
        files_menu.addAction(self.command('queue.again','以当前已应用参数再次入队',lambda:self.enqueue(True)))
        if self.channel=='dev':
            menu=self.menuBar().addMenu('开发验证');menu.addAction(self.command('dev.reference','本地对照视频同步测试…',self.reference))
    def focus_search(self):self.search.setFocus();self.search.selectAll()
    def active_key_player(self):
        # Resolve the viewing scene before hover; never route a list to an unrelated preview.
        if self.view_index==4:
            return self.single.player if not self.single.player.player.source().isEmpty() else None
        if self.view_index==3 and self.screening.layout_choice.currentIndex()!=1:
            return self.screening.player if not self.screening.player.player.source().isEmpty() else None
        if self.view_index in (0,3):
            for player in self.hover_players.values():
                if player.widget.isVisible() and not player.player.source().isEmpty():return player
        if self.view_index==0:
            ref=getattr(self,'refinement',None)
            if ref and ref.player.widget.isVisible() and ref.player.proc:return ref.player
        return None
    def list_video(self):
        index=self.table.currentIndex();a=self.s.assets.get(index.data(Qt.ItemDataRole.UserRole)) if index.isValid() else None
        return a if a and a.kind=='video' and a.status not in ('已回收','源文件离线') and not self.file_operations.busy_path(a.path) else None
    def claim_key(self,key):
        if key in ('=','-'):return self.feature_group==0 and self.view_index in (0,1,4) and self.mode.currentIndex()==1
        if key=='Undo':return self.view_index in (0,1,3,4)
        if key=='Delete':return True
        if key=='Escape':return self.isFullScreen()
        focus=QApplication.focusWidget()
        in_history=bool(focus and (focus is self.screening.history or self.screening.history.isAncestorOf(focus)))
        if self.view_index==3 and in_history:return False
        if key in ('Left','Right','M'):return self.active_key_player() is not None
        if key in ('Up','Down'):return self.view_index==4 or (self.view_index==3 and self.screening.layout_choice.currentIndex()==2)
        if key=='Space':return bool(self.list_video()) if self.view_index==1 else self.active_key_player() is not None
        return False
    def step_single(self,delta):
        model=self.wall_proxy;row=self.model.rows.get(self.single.key[0] if self.single.key else self.s.selection.current,-1)
        current=model.mapFromSource(self.model.index(row,0))
        if not current.isValid():return
        for n in range(current.row()+delta,model.rowCount() if delta>0 else -1,delta):
            a=self.s.assets.get(model.index(n,0).data(Qt.ItemDataRole.UserRole))
            if a and a.kind=='video' and a.status not in ('已回收','源文件离线') and not self.file_operations.busy_path(a.path):
                self.s.selection.current=a.id;self.s.persist_settings();self.single.show_asset(a);self.refresh_panel();return
    def handle_key(self,key):
        focus=QApplication.focusWidget()
        if key=='Delete' and self.view_index==3 and focus and (focus is self.screening.history or self.screening.history.isAncestorOf(focus)):
            self.statusBar().showMessage('回收记录不支持 Delete；请选择记录后使用还原操作。',5000);return
        if key in ('=','-'):self.auto.change_current_member(remove=key=='-')
        elif key=='Delete':
            if self.view_index==3 and self.screening.layout_choice.currentIndex()==1:self.recycle_pointer()
            elif self.view_index==3 and self.file_operations.inflight:return
            else:self.delete_key()
        elif key=='Undo':self.undo()
        elif key=='Escape':self.showNormal()
        elif key=='Space':
            if self.view_index==1:
                a=self.list_video()
                if a:self.s.selection.current=a.id;self.choose_display(2);self.refresh_panel()
            else:
                player=self.active_key_player()
                if player:player.toggle()
        elif key=='M':
            player=self.active_key_player()
            if player:
                if player in self.hover_players.values():
                    self.s.settings.muted=not self.s.settings.muted;player.audio.setMuted(self.s.settings.muted);self.s.persist_settings()
                else:self.audio_state.toggle()
        elif key in ('Up','Down'):
            if self.view_index==4:self.step_single(-1 if key=='Up' else 1)
            else:self.screening.step(-1 if key=='Up' else 1,video_only=True)
        elif key in ('Left','Right'):
            player=self.active_key_player()
            if player:player.seek_relative(-5 if key=='Left' else 5)
    def pointer_video(self):
        wall=self.screening.wall
        if self.view_index!=3 or self.screening.layout_choice.currentIndex()!=1 or not wall.isVisible():return None
        point=wall.viewport().mapFromGlobal(QCursor.pos())
        if not wall.viewport().rect().contains(point):return None
        index=wall.indexAt(point);a=self.s.assets.get(index.data(Qt.ItemDataRole.UserRole)) if index.isValid() else None
        if not a or a.kind!='video' or a.status in ('已回收','源文件离线') or self.file_operations.busy_path(a.path):return None
        try:
            stat=Path(a.path).stat()
            if not Path(a.path).is_file() or (stat.st_size,stat.st_mtime_ns)!=(a.size,a.mtime):return None
        except OSError:return None
        return (a.id,a.path,a.size,a.mtime)
    def recycle_pointer(self):
        if self.keyboard_recycling or self.file_operations.inflight:return
        target=self.pointer_video()
        if not target:self.statusBar().showMessage('鼠标当前没有指向身份有效的视频卡片，未执行回收',4000);return
        def valid():
            a=self.s.assets.get(target[0])
            if not a or (a.id,a.path,a.size,a.mtime)!=target or self.file_operations.busy_path(a.path):return False
            try:
                st=Path(a.path).stat();return Path(a.path).is_file() and (st.st_size,st.st_mtime_ns)==target[2:]
            except OSError:return False
        self.keyboard_recycling=True
        try:self.file_action('recycle',paths_override=[target[1]],validate=valid)
        finally:self.keyboard_recycling=False
    def open_review(self):
        self.stop_hover();self.audio_state.suspend()
        window=getattr(self,'review_center',None)
        if window is None:
            from video_workbench.ui.review_center import ReviewCenter
            window=ReviewCenter(self.s,self);self.review_center=window
            window.destroyed.connect(lambda:setattr(self,'review_center',None))
        window.show();window.raise_();window.activateWindow();window.keys.focus_view(window.compare if window.compare.isVisible() else window)
    def update_recent(self):
        self.recent.clear()
        for path in self.s.settings.recent:
            a=self.recent.addAction(path);a.triggered.connect(lambda checked=False,p=path:self.import_paths([p]))
    def message(self,text):QMessageBox.information(self,'视频工作台',text)
    def change_mode(self,index):
        self.stop_hover();self.pages.setCurrentIndex(0);self.sidebars.setCurrentIndex(index);self.sidebars.setVisible(self.view_index!=3)
        for key in ('params.apply','profiles.manage'):
            self.actions[key].setVisible(index==0);self.actions[key].setEnabled(index==0)
        self.set_view(self.view_index)
        self.restore_selection();self.refresh_panel()
    def sort_changed(self,n,restore=True):
        n=sort_index(n)
        if self.sort_box.currentIndex()!=n:
            self.sort_box.blockSignals(True);self.sort_box.setCurrentIndex(n);self.sort_box.blockSignals(False)
        column,order=sort_spec(n)
        if self.view_index==2:
            if n>=6:return
            self.browser.list.sortByColumn([0,0,1,1,3,3][n],order)
        else:
            self.restoring=True
            if self.view_index==1:self.table_sort_mode(n)
            self.proxy.sort_by_option(n)
            if self.view_index==3:
                self.screening.sort.blockSignals(True);self.screening.sort.setCurrentIndex(n);self.screening.sort.blockSignals(False)
            self.restoring=False
            if restore:self.restore_selection()
    def table_sort_mode(self,n):
        # A folder mode is not a virtual column. Prevent QTableView from replacing it.
        enabled=n not in (FOLDER_SORT,DEFAULT_SORT)
        if self.table.isSortingEnabled()!=enabled:
            if enabled:
                column,order=sort_spec(n);self.table.horizontalHeader().setSortIndicator(column,order)
            self.table.setSortingEnabled(enabled)
        self.table.horizontalHeader().setSectionsClickable(enabled)
        self.table.horizontalHeader().setToolTip('特殊排序生效；可在排序菜单切回列排序' if not enabled else '')
    def filter_changed(self,value):
        if self.view_index==2:return
        
        if self.proxy.condition==value:return
        self.restoring=True;self.proxy.condition=value;self.proxy.invalidateFilter();self.restoring=False;self.restore_selection();self.stop_hover()
    def search_changed(self,text):self.search_timer.start()
    def flush_search(self):
        self.search_timer.stop();text=self.search.text();self.stop_hover()
        if self.view_index==2:
            if self.browser.filtered.query!=text:self.browser.set_file_filter(text,['','video','image','audio','subtitle','other'][self.filetype.currentIndex()])
            return
        if self.proxy.literal_query==text.casefold():return
        views=[self.screening.list,self.screening.wall] if self.view_index==3 else [self.active_view()]
        for view in views:view.selectionModel().blockSignals(True)
        self.restoring=True;self.proxy.setFilterFixedString(text);self.restoring=False
        for view in views:view.selectionModel().blockSignals(False);view.viewport().update()
        self.restore_selection()
    def type_filter(self,n):
        kind=['','video','image','audio','subtitle','other'][n]
        if self.view_index==2:self.browser.set_file_filter(self.search.text(),kind);return
        self.restoring=True
        if kind:self.proxy.criteria['kind']=kind
        else:self.proxy.criteria.pop('kind',None)
        self.proxy.invalidateFilter();self.restoring=False;self.restore_selection();self.s.settings.filters=dict(self.proxy.criteria);self.s.persist_settings()
    def advanced_filter(self):
        from video_workbench.ui.filters import FilterDialog
        dialog=FilterDialog(self.proxy.criteria,self)
        if dialog.exec() and dialog.criteria!=self.proxy.criteria:
            self.restoring=True;self.proxy.criteria=dialog.criteria;self.proxy.invalidateFilter();self.restoring=False
            self.s.settings.filters=dict(dialog.criteria);self.sync_type_control();self.s.persist_settings();self.restore_selection()
        self.browse_toolbar.refresh_state()
    def set_scope(self,scope):
        self.restoring=True
        for proxy in (self.wall_proxy,self.list_proxy):proxy.scope=scope;proxy.invalidateFilter()
        self.restoring=False;self.restore_selection()
    def select_filtered(self,checked):
        ids={self.proxy.index(n,0).data(Qt.ItemDataRole.UserRole) for n in range(self.proxy.rowCount())}
        ids={k for k in ids if self.s.assets[k].kind=='video'};selected=set(self.s.selection.selected)
        self.s.select(selected|ids if checked else selected-ids);self.restore_selection();self.active_view().viewport().update()
    def bottom_limits(self):
        title=max(36,self.bottom_title.sizeHint().height()+6)
        summary=self.queue_panel.summary.sizeHint().height()
        expanded=title+self.queue_panel.sizeHint().height()+12
        return title,max(100,title+summary+48),max(180,expanded)
    def bottom_change(self,n):
        if not n and self.s.settings.bottom_mode==2:
            prefs=self.s.settings.ui_preferences;prefs.setdefault('bottom_expanded_height',max(self.bottom_limits()[2],prefs.get('bottom_height',320)))
        self.s.settings.bottom_mode=n
        if n:self.s.settings.ui_preferences['bottom_open_mode']=n
        self.apply_bottom_layout();self.s.persist_settings()
    def apply_bottom_layout(self):
        self._bottom_changing=True
        title,compact_min,expanded_min=self.bottom_limits();prefs=self.s.settings.ui_preferences;n=self.s.settings.bottom_mode
        if n:
            key='bottom_expanded_height' if n==2 else 'bottom_compact_height'
            desired=max(expanded_min if n==2 else compact_min,int(prefs.get(key,prefs.get('bottom_height',220 if n==2 else 140))))
            desired=min(desired,expanded_min+60)
            if n==1:desired=min(desired,expanded_min-1)
            available=max(compact_min,self.vertical.height()-self.vertical.handleWidth()-160)
            actual=min(desired,available);display_mode=1 if actual<expanded_min else n
        else:actual=title;display_mode=0
        self.bottom.setMinimumHeight(title if not n else compact_min);self.bottom.setMaximumHeight(title if not n else 16777215)
        self.queue_panel.setVisible(n>0);self.queue_panel.set_compact(display_mode==1)
        self.bottom_title.setText('任务概览 · '+['收起','精简','展开'][display_mode]);self.bottom_title.setArrowType(Qt.ArrowType.RightArrow if not n else Qt.ArrowType.DownArrow)
        self.vertical.setSizes([max(160,self.vertical.height()-actual-self.vertical.handleWidth()),actual])
        self._bottom_changing=False
    def toggle_bottom(self):
        self.bottom_change(0 if self.s.settings.bottom_mode else self.s.settings.ui_preferences.get('bottom_open_mode',2))
    def bottom_dragged(self,*args):
        if getattr(self,'_bottom_changing',False) or not self.s.settings.bottom_mode:return
        title,compact_min,expanded_min=self.bottom_limits();height=max(compact_min,self.vertical.sizes()[1]);n=1 if height<expanded_min else 2
        prefs=self.s.settings.ui_preferences;prefs['bottom_compact_height' if n==1 else 'bottom_expanded_height']=height
        prefs['bottom_height']=height;prefs['bottom_open_mode']=n;self.s.settings.bottom_mode=n
        self.queue_panel.set_compact(n==1);self.bottom_title.setText('任务概览 · '+('精简' if n==1 else '展开'));self.s.persist_settings()
    def eventFilter(self,obj,event):
        if hasattr(self,'hover_players'):
            if obj is self:
                if event.type()==QEvent.Type.WindowDeactivate:self.stop_hover()
                elif event.type()==QEvent.Type.WindowActivate:QTimer.singleShot(0,self.resume_hover)
            for wall in self.hover_players:
                if obj is not wall.viewport():continue
                if event.type()==QEvent.Type.Show:QTimer.singleShot(0,self.resume_hover)
                elif event.type()==QEvent.Type.Hide and self.hover_wall is wall:self.stop_hover()
                elif event.type()==QEvent.Type.Leave and self.hover_wall is wall:
                    if not wall.viewport().rect().contains(wall.viewport().mapFromGlobal(QCursor.pos())):self.stop_hover()
                elif event.type()==QEvent.Type.MouseMove:
                    guard=getattr(self,'_navigation_hover_guard',None)
                    if guard is not None and event.globalPosition().toPoint()!=guard:self._navigation_hover_guard=None
                    index=wall.indexAt(event.position().toPoint())
                    if index.isValid():self.hover_enter(index,wall)
                    elif self.hover_wall is wall:self.stop_hover()
        if hasattr(self,'bottom_title') and obj is self.vertical and event.type()==QEvent.Type.Resize:QTimer.singleShot(0,self.apply_bottom_layout)
        if hasattr(self,'vertical') and obj is self.vertical.handle(1) and event.type()==QEvent.Type.MouseButtonRelease:
            if self.s.settings.bottom_mode:self.apply_bottom_layout()
        return super().eventFilter(obj,event)
    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,'bottom_title'):QTimer.singleShot(0,self.apply_bottom_layout)
    def save_card_size(self,width):self.s.settings.ui_preferences['card_width']=width;self.s.persist_settings()
    def queue_updated(self):
        self.s.queue_service.reindex();self.queue_panel.refresh();self.auto.refresh();self.model.refresh(list(self.s.job_states));self.statusBar().showMessage(f'{len(self.s.jobs)} 个任务 · 队列已连接')
        if hasattr(self,'task_center'):
            for panel in self.task_center.panels:panel.refresh()
    def set_view(self,index):
        began=time.perf_counter()
        previous_index=self.view_index;old_group=self.feature_group;new_group=self.work_mode.currentIndex() if index==2 else 1 if index==3 else 0
        previous=self.proxy
        if previous_index!=2:self.browse_context[old_group]={'criteria':dict(previous.criteria),'query':self.search.text(),'condition':self.condition.currentText(),'sort':self.sort_box.currentIndex(),'current':self.s.selection.current}
        context=self.browse_context.get(new_group) if old_group!=new_group else None
        if old_group!=new_group:
            context=context or {'criteria':{},'query':'','condition':'全部','sort':DEFAULT_SORT,'current':self.s.selection.current}
            for control,value in ((self.search,context['query']),(self.condition,context['condition']),(self.sort_box,sort_index(context['sort']))):
                control.blockSignals(True)
                if isinstance(value,str):control.setText(value) if control is self.search else control.setCurrentText(value)
                else:control.setCurrentIndex(value)
                control.blockSignals(False)
            self.s.selection.current=context['current'] if context['current'] in self.s.assets else None
        if previous_index==2 and old_group==new_group and index!=2:
            self.sort_box.blockSignals(True);self.sort_box.setCurrentIndex(sort_index(self.browse_context.get(new_group,{}).get('sort',DEFAULT_SORT)));self.sort_box.blockSignals(False)
        self.search_timer.stop();self.restoring=True;self.stop_hover();self.single.release()
        if self.isVisible() and self.view_index!=3 and all(self.split.sizes()):self.s.settings.ratios[str(self.view_index)]=self.split.sizes()
        self.view_index=index;self.feature_group=new_group;self.views.setCurrentIndex(index)
        self.proxy=self.wall_proxy if index in (0,4) else self.screening.proxy if index==3 else self.list_proxy
        allowed={'video'} if index in (0,4) else {'video','image'} if index==3 else None
        signature=(self.proxy.allowed,dict(self.proxy.criteria),self.proxy.condition,self.proxy.scope)
        self.proxy.allowed=allowed;self.proxy.criteria=dict(context['criteria'] if context else previous.criteria);self.proxy.condition=self.condition.currentText()
        if allowed and self.proxy.criteria.get('kind') not in allowed:self.proxy.criteria.pop('kind',None)
        if index==3:self.proxy.scope=None
        changed=signature!=(self.proxy.allowed,self.proxy.criteria,self.proxy.condition,self.proxy.scope)
        if self.proxy.literal_query!=self.search.text().casefold():self.proxy.setFilterFixedString(self.search.text())
        elif changed:self.proxy.invalidateFilter()
        self.condition.setEnabled(index!=2);self.filter_button.setEnabled(index!=2);self.filter_button.setToolTip('磁盘浏览支持名称、类型、大小及修改日期排序；媒体条件仅适用于已索引素材' if index==2 else '')
        for n,kind in enumerate(['','video','image','audio','subtitle','other']):self.filetype.model().item(n).setEnabled(not kind or allowed is None or kind in allowed)
        for n in (6,7,FOLDER_SORT,DEFAULT_SORT):
            self.sort_box.model().item(n).setEnabled(index!=2)
        self.sort_box.model().item(FOLDER_SORT).setToolTip('仅素材库：完整父路径分组，同目录自然文件名排序')
        self.sync_type_control()
        if index==2:
            self.browser.set_file_filter(self.search.text(),self.proxy.criteria.get('kind',''))
            if self.sort_box.currentIndex()>=6:self.sort_box.setCurrentIndex(0)
        if index==1:self.table_sort_mode(sort_index(self.sort_box.currentIndex()))
        self.sort_changed(self.sort_box.currentIndex(),restore=False)
        self.actions['edit.remove'].setEnabled(index!=2)
        self.actions['queue.again'].setEnabled(self.mode.currentIndex()==0)
        self.sidebars.setVisible(index!=3);self.bottom.setVisible(index in (0,1,4));self.s.settings.view=index if index<4 else 0
        sizes=self.s.settings.ratios.get(str(index),[980,420] if index==0 else [840,560])
        if not all(sizes):sizes=[980,420] if index==0 else [840,560]
        self.split.setSizes(sizes);self.s.persist_settings();self.restoring=False;self.restore_selection();self.restore_browse_focus();self.sync_workspace();QTimer.singleShot(0,self.resume_hover)
        if old_group!=new_group and hasattr(self,'refinement'):self.refresh_panel()
        from video_workbench.infrastructure.lifecycle import BoundedLog
        if (time.perf_counter()-began)*1000>=20:BoundedLog(self.s.repo.directory/'page-performance.log').write((json.dumps({'page':index,'assets':len(self.s.assets),'main_thread_ms':round((time.perf_counter()-began)*1000,2)})+'\n').encode())
    def set_grid(self,count):
        wall=self.screening.wall if self.feature_group==1 else self.wall;wall.card_width=0;wall.grid_count=count;wall.update_grid()
        if wall is self.wall:self.save_card_size(0);self.s.settings.grid=count;self.s.persist_settings()
        self.choose_display(0)
    def reset_layout(self):self.s.settings.ratios={};self.split.setSizes([980,420] if self.view_index==0 else [840,560])
    def compression_index(self):
        if self.feature_group!=0 or self.view_index not in (0,1,4) or self.proxy.busy:return None,None
        a=self.s.assets.get(self.s.selection.current);row=self.model.rows.get(a.id,-1) if a else -1
        index=self.proxy.mapFromSource(self.model.index(row,0))
        if not a or a.kind!='video' or a.status in ('已回收','源文件离线') or not index.isValid():return None,None
        return a,index
    def compression_asset(self):
        a,index=self.compression_index()
        if a is None or self.file_operations.busy_path(a.path):return None
        if self.view_index in (0,1) and self.active_view().currentIndex().data(Qt.ItemDataRole.UserRole)!=a.id:return None
        if self.view_index==4:
            if self.single.key!=(a.id,a.path,a.size,a.mtime) or self.single.player.player.source().isEmpty() or self.single.player.player.mediaStatus()==QMediaPlayer.MediaStatus.InvalidMedia:return None
            if Path(self.single.player.player.source().toLocalFile())!=Path(a.path):return None
        return a
    def wall_current_changed(self,index,previous):
        self.browse_current_changed(self.wall,index)
    def list_current_changed(self,index,previous):
        self.browse_current_changed(self.table,index)
    def browse_current_changed(self,view,index):
        if self.restoring or self.view_index not in (0,1) or view is not self.active_view() or self.proxy.busy:return
        key=index.data(Qt.ItemDataRole.UserRole) if index.isValid() else None
        if key not in self.s.assets:key=None
        if key==self.s.selection.current:return
        self.s.selection.current=key;self.s.persist_settings();self.refresh_panel()
        # Keyboard navigation updates current only. Click locking and hover remain independent.
        if view is self.wall:view.viewport().update()
    def reconcile_compression_current(self):
        if self.restoring or self.feature_group!=0 or self.view_index not in (0,1,4) or self.proxy.busy:return
        if self.s.selection.current is None:return
        a=self.s.assets.get(self.s.selection.current);row=self.model.rows.get(a.id,-1) if a else -1
        if a and a.status not in ('已回收','源文件离线') and self.proxy.mapFromSource(self.model.index(row,0)).isValid():return
        self.s.selection.current=None;self.s.persist_settings()
        view=self.table if self.view_index==1 else self.wall
        self.restoring=True
        try:view.selectionModel().setCurrentIndex(view.model().index(-1,0),QItemSelectionModel.SelectionFlag.NoUpdate)
        finally:self.restoring=False
        if self.view_index==4:self.single.show_asset(None)
        self.refresh_panel();self.statusBar().showMessage('原当前素材已失效或不在当前筛选范围，请重新选择视频。',5000)
    def queue_member_finished(self,asset_id,batch_id):
        # A local, one-event-loop focus return after a successful member operation.
        # Do not take focus from editors, another window or a changed context.
        if self.view_index!=1 or self.keys.editing():return
        origin=QApplication.focusWidget()
        def restore():
            from shiboken6 import isValid
            if not isValid(self) or self.view_index!=1 or not self.table.isVisible() or not self.keys.available() or self.keys.editing():return
            b=self.auto.current();a=self.compression_asset();focus=QApplication.focusWidget()
            if not b or b.id!=batch_id or not a or a.id!=asset_id:return
            if focus is not None and focus is not origin and focus is not self.table and not self.table.isAncestorOf(focus):return
            self.table.setFocus(Qt.FocusReason.OtherFocusReason)
        QTimer.singleShot(0,restore)
    def current(self):return self.s.assets.get(self.s.selection.current) or self.s.transient.get(self.s.selection.current)
    def sync_type_control(self):
        self.filetype.blockSignals(True);self.filetype.setCurrentIndex(['','video','image','audio','subtitle','other'].index(self.proxy.criteria.get('kind','')));self.filetype.blockSignals(False)
    def active_view(self):return self.browser.list if self.view_index==2 else self.screening.active_view() if self.view_index==3 else self.table if self.view_index==1 else self.wall
    def view_selected_ids(self,view):
        # Row selection ranges avoid materializing every table column.
        rows=set()
        for part in view.selectionModel().selection():
            if part.left()<=0<=part.right():rows.update(range(part.top(),part.bottom()+1))
        return [view.model().index(row,0).data(Qt.ItemDataRole.UserRole) for row in sorted(rows)]
    def selection_changed(self,view):
        if not self.restoring and not view.model().busy and view is self.active_view():
            ids=self.view_selected_ids(view)
            hidden=[k for k in self.s.selection.selected if k in self.model.rows and not self.proxy.mapFromSource(self.model.index(self.model.rows[k],0)).isValid()]
            self.s.select(hidden+[k for k in ids if self.s.assets[k].kind=='video']);self.update_selection_feedback()
    def restore_selection(self):
        self.reconcile_compression_current()
        if self.view_index>1:self.update_selection_feedback();return
        rows=[]
        for key in self.s.selection.selected:
            row=self.model.rows.get(key)
            if row is not None:
                idx=self.proxy.mapFromSource(self.model.index(row,0))
                if idx.isValid():rows.append(idx.row())
        rows=sorted(set(rows));ranges=QItemSelection();start=previous=None
        for row in rows+[None]:
            if start is not None and (row is None or row!=previous+1):
                ranges.select(self.proxy.index(start,0),self.proxy.index(previous,self.proxy.columnCount()-1));start=None
            if row is not None:
                if start is None:start=row
                previous=row
        selection=self.active_view().selectionModel();selection.blockSignals(True)
        selection.select(ranges,QItemSelectionModel.SelectionFlag.ClearAndSelect)
        selection.blockSignals(False);self.active_view().viewport().update();self.update_selection_feedback()
    def click(self,index):
        key=index.data(Qt.ItemDataRole.UserRole)
        if getattr(self,'_ignore_click',None)==key:return
        self.stop_hover();self.s.selection.click(key);self.s.persist_settings();self.refresh_panel();self.wall.viewport().update();self.background.analyze([key]);
        if self.s.selection.locked==key and self.view_index==0:self.hover_enter(index)
    def double(self,index):
        key=index.data(Qt.ItemDataRole.UserRole);self.s.selection.current=key;self._ignore_click=key
        if self.feature_group==0:self.s.selection.locked=key
        self.s.persist_settings();self.refresh_panel()
        if self.current() and self.current().kind=='video':self.compare()
        elif self.current() and self.current().kind=='image':self.set_view(3);self.screening.open_wall(self.screening.proxy.mapFromSource(self.model.index(self.model.rows[self.current().id],0)))
        else:self.open_system()
        QTimer.singleShot(0,lambda:setattr(self,'_ignore_click',None))
    def disk_select(self,path):
        # Disk click creates an editing reference without importing into the workspace.
        try:
            a=self.s.assets.get(self.s.paths.get(normalize(path)))
            if a is None:a=next((a for a in self.s.transient.values() if Path(a.path)==Path(path)),None)
            if a is None:
                import hashlib
                a=MediaAsset.from_path(path);a.id=hashlib.sha256(a.path.encode()).hexdigest();self.s.transient[a.id]=a
            self.s.selection.current=a.id;self.s.persist_settings();self.refresh_panel();self.background.analyze([a.id])
        except OSError as exc:self.message(str(exc))
    def disk_open(self,path):self.disk_select(path);self.compare()
    def refresh_panel(self):
        self.update_selection_feedback();a=self.current()
        if hasattr(self,'refinement'):self.refinement.focus(a)
        if a and a.kind=='video':self.panel.load(a,self.s.session(a.id))
        else:self.panel.setEnabled(False);self.panel.title.setText('选择一个视频');self.panel.preview.setText('压缩预览尚未生成')
    def edit(self,config):
        a=self.current()
        if a and hasattr(self,'refinement'):self.refinement.invalidate()
        if a:self.s.edit(a.id,config);self.panel.preview.setText('参数待应用');self.panel.state.setText('草稿已保存 · 参数待应用')
    def apply(self):
        if self.mode.currentIndex():return
        if self.view_index!=2 and self.proxy.busy:self.statusBar().showMessage('正在更新素材显示，请完成后应用参数。',5000);return
        a=self.current()
        if a:
            config=self.panel.config()
            reason=self.s.capabilities.reason(config)
            if reason:self.message(reason);return
            self.refinement.invalidate();self.s.edit(a.id,config);self.s.apply(a.id);self.refresh_panel();self.panel.state.setText('参数已应用；可直接入队，或自行生成画质预览。')
    def reset(self):
        a=self.current()
        if a:
            session=self.s.session(a.id)
            from video_workbench.domain.models import default_parameters
            self.s.edit(a.id,session.applied or default_parameters());self.refresh_panel()
    def enqueue(self,allow_duplicate=False):
        if self.mode.currentIndex()==1 and not allow_duplicate:self.auto.enqueue();return
        a=self.compression_asset() if self.view_index in (0,1,4) else self.current()
        if not a or a.kind!='video':self.message('请聚焦一个视频，再应用参数。');return
        if a.id in self.s.transient:a=self.s.add(a)
        result=self.s.enqueue([a.id],allow_duplicate=allow_duplicate);self.queue_updated()
        from video_workbench.ui.results import show_report,summary
        self.statusBar().showMessage(summary(result));show_report(self,result)
    def compare(self,reference=''):
        a=self.current()
        if not a or a.kind!='video' or a.status in ('已回收','源文件离线') or self.file_operations.busy_path(a.path):return
        self.stop_hover();self.screening.player.release();self.single.release();session=self.s.session(a.id)
        preview=self.refinement.preview if session.applied and not reference else None
        self.refinement.comparing=True;self.refinement.player.release()
        dialog=Comparison(a,session,self,reference,preview=preview);dialog.showMaximized();dialog.exec()
        self.refinement.comparing=False
        if preview and preview.complete:
            self.refinement.player.want_pause=not dialog.want_play
            self.refinement.ready(str(preview.output),preview.offset)
            local=max(0,session.position/1000-preview.data['start'])
            self.refinement.player.seek(local)
        self.s.save('session',session,a.id);dialog.deleteLater()
    def reference(self):
        path,_=QFileDialog.getOpenFileName(self,'选择本地测试对照视频')
        if path:self.compare(path)
    def add_files(self,multiple):
        result=QFileDialog.getOpenFileNames(self,'添加文件') if multiple else QFileDialog.getOpenFileName(self,'添加文件')
        paths=result[0] if multiple else [result[0]];self.import_paths([p for p in paths if p])
    def add_folder(self):
        path=QFileDialog.getExistingDirectory(self,'添加文件夹')
        if path:self.import_paths([path])
    def add_folders(self):
        dialog=QFileDialog(self,'添加多个文件夹');dialog.setOption(QFileDialog.Option.DontUseNativeDialog);dialog.setFileMode(QFileDialog.FileMode.Directory)
        for view in dialog.findChildren(QAbstractItemView):view.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        if dialog.exec():self.import_paths(dialog.selectedFiles())
    def import_paths(self,paths):
        if not paths:return
        if self.mode.currentIndex()==1:
            dirs=[p for p in paths if Path(p).is_dir()];self.auto.add_roots(dirs);paths=[p for p in paths if p not in dirs]
        if paths:self.background.scan(paths)
        self.s.settings.recent=list(dict.fromkeys(paths+self.s.settings.recent))[:12];self.s.persist_settings();self.update_recent()
    def dragEnterEvent(self,event):
        if event.mimeData().hasUrls():event.acceptProposedAction()
    def dropEvent(self,event):self.import_paths([u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]);event.acceptProposedAction()
    def select_all(self):
        if self.view_index==4:return
        self.flush_search()
        view=self.active_view()
        if self.view_index in (2,3):view.selectAll();return
        count=self.proxy.rowCount()
        if count:
            selection=QItemSelection(self.proxy.index(0,0),self.proxy.index(count-1,self.proxy.columnCount()-1))
            model=view.selectionModel();model.blockSignals(True);model.select(selection,QItemSelectionModel.SelectionFlag.ClearAndSelect);model.blockSignals(False)
            self.selection_changed(view);view.viewport().update()
    def clear_selection(self):
        model=self.active_view().selectionModel();model.blockSignals(True);model.clearSelection();model.blockSignals(False)
        if self.view_index!=3:self.s.select([])
        self.active_view().viewport().update();self.update_selection_feedback()
    def copy_paths(self):QApplication.clipboard().setText('\n'.join(self.selected_paths()))
    def remove(self):
        if self.clearing:return
        self.stop_hover()
        try:self.s.remove(self.selected_ids())
        except ValueError as exc:self.message(str(exc));return
        self.refresh_model();self.refresh_panel();self.auto.refresh()
    def unlock_video(self):
        self.stop_hover();self.s.unlock();self.update_selection_feedback();self.wall.viewport().update()

    def undo(self):
        if self.keys.editing():return
        if self.view_index==3:
            self.screening.restore_state()
            if self.screening.restore_button.isEnabled():self.screening.restore()
            else:self.statusBar().showMessage('请选择身份可核验的可恢复回收记录',4000)
        elif self.view_index in (0,1,4):
            if self.s.undo_stack:self.s.undo();self.refresh_model()
            else:self.statusBar().showMessage('当前没有可撤销的素材索引移除',4000)
    def relocate(self):
        a=self.current()
        if not a:return
        path,_=QFileDialog.getOpenFileName(self,'重新定位 '+Path(a.path).name)
        if path:
            try:self.s.relocate(a.id,path);self.model.refresh([a.id]);self.refresh_model();self.refresh_panel();self.background.analyze([a.id])
            except (OSError,ValueError) as exc:self.message(str(exc))
    def refresh(self):
        self.background.refresh_files();self.statusBar().showMessage('后台检查文件变化；界面可继续操作')
    def media_rows_changed(self,keys):
        if getattr(self,"_closing_assets",False):return
        # Unpublished assets already retain their result in Workbench; cache at publication.
        keys=[key for key in keys if key in self.model.rows]
        if not keys:return
        for key in keys:
            asset=self.s.assets.get(key)
            if not asset:continue
            self.model.icons.pop(asset.thumbnail,None)
            for wall in (self.wall,self.screening.wall):
                cache=getattr(wall.itemDelegate(),'pictures',{})
                for token in list(cache):
                    if token[0]==asset.thumbnail:cache.pop(token,None)
        self.model.refresh(keys)
        if self.view_index==4 and self.s.selection.current in keys:self.single.show_asset(self.current())
    def refresh_model(self):
        was_restoring=self.restoring;self.restoring=True
        try:structural=self.model.refresh()
        finally:self.restoring=was_restoring
        if structural and not getattr(self,"_closing_assets",False):self.restore_selection();self.restore_browse_focus()
        if hasattr(self,"publication"):self.publication.synced()
    def visible_ids(self,view,proxy):
        if not proxy.rowCount():return []
        top=view.indexAt(QPoint(10,10))
        if not top.isValid() and isinstance(view,Wall):
            size=view.gridSize()
            for y in range(5,min(view.viewport().height(),size.height()+20),20):
                top=view.indexAt(QPoint(min(view.viewport().width()-1,size.width()//2),y))
                if top.isValid():break
        start=max(0,top.row() if top.isValid() else 0)
        if isinstance(view,QTableView):start=max(0,view.rowAt(0))
        count=max(30,view.viewport().height()//20+12)
        return [proxy.index(n,0).data(Qt.ItemDataRole.UserRole) for n in range(max(0,start-6),min(proxy.rowCount(),start+count))]
    def analyze_visible(self):
        if self.s.repo.error:
            self.statusBar().showMessage('数据库写入失败，素材显示不代表已保存；请保留现场：'+self.s.repo.error)
            return
        if self.view_index==2:return
        if self.view_index==3:
            screen=self.screening;view=screen.active_view()
            ids=([screen.current_key] if screen.current_key else [])+self.visible_ids(view,screen.proxy)
        elif self.view_index==4:ids=[self.current().id] if self.current() else []
        else:ids=([self.current().id] if self.current() else [])+self.visible_ids(self.active_view(),self.proxy)
        self.background.analyze(ids)
    def bind_hover(self,wall):
        # Both walls share one player/timer; the originating view owns the index.
        wall.hover.connect(lambda index,w=wall:self.hover_enter(index,w))
        wall.exited.connect(self.stop_hover)
        wall.verticalScrollBar().valueChanged.connect(self.stop_hover)
        wall.horizontalScrollBar().valueChanged.connect(self.stop_hover)
        wall.layout_changing.connect(self.stop_hover)
        wall.viewport().installEventFilter(self)
        model=wall.model()
        for signal in (model.modelAboutToBeReset,model.layoutAboutToBeChanged,model.rowsAboutToBeRemoved):
            signal.connect(lambda *args,w=wall:self.stop_hover() if self.hover_wall is w else None)
        model.dataChanged.connect(lambda top,bottom,*args,w=wall:self.hover_data_changed(w,top,bottom,*args))
        model.layoutChanged.connect(lambda *args:QTimer.singleShot(0,self.resume_hover))
    def hover_enter(self,index,wall=None):
        if getattr(self,'_navigation_hover_guard',None) is not None:return
        wall=wall or self.wall
        if not wall.isVisible() or not index.isValid():self.stop_hover();return
        key=index.data(Qt.ItemDataRole.UserRole)
        lock=self.s.assets.get(self.s.selection.locked) or self.s.transient.get(self.s.selection.locked)
        if wall is self.wall and self.s.selection.locked and (not lock or lock.kind!='video' or lock.status in ('源文件离线','已回收')):self.unlock_video()
        if wall is self.wall and self.s.selection.locked and self.s.selection.locked!=key:
            # Preserve a locked main-wall preview; a screening pointer must never
            # leave a previous, different card playing underneath it.
            if wall is self.screening.wall:self.stop_hover()
            return
        a=self.s.assets.get(key)
        if (a and self.hover_wall is wall and self.hover_key==key and self.hover_stamp==(a.path,a.size,a.mtime)
            and not self.file_operations.busy_path(a.path) and a.status not in ('源文件离线','已回收')
            and (self.hover_timer.isActive() or not self.hover.player.source().isEmpty())):return
        self.stop_hover()
        if not a or a.kind!='video' or a.status in ('源文件离线','已回收') or self.file_operations.busy_path(a.path):return
        self.hover=self.hover_players[wall];self.hover_stamp=(a.path,a.size,a.mtime)
        self.hover_wall=wall;self.hover_index=QPersistentModelIndex(index);self.hover_key=key;self.hover_path=a.path
        self.hover_timer.start(self.s.settings.hover_delay)
    def start_hover(self):
        wall=self.hover_wall;index=self.hover_index
        if not wall or not wall.isVisible() or not index.isValid() or index.model() is not wall.model():self.stop_hover();return
        a=self.s.assets.get(self.hover_key)
        if (index.data(Qt.ItemDataRole.UserRole)!=self.hover_key or not a or (a.path,a.size,a.mtime)!=self.hover_stamp or a.kind!='video'
            or a.status in ('源文件离线','已回收') or self.file_operations.busy_path(a.path)
            or (wall is self.wall and self.s.selection.locked and self.s.selection.locked!=self.hover_key)):
            self.stop_hover();return
        rect=wall.visualRect(index)
        if not rect.intersects(wall.viewport().rect()):self.stop_hover();return
        self.hover.widget.setGeometry(rect.adjusted(13,13,-13,-65));self.hover.widget.show()
        self.audio_state.suspend()
        self.hover.audio.setMuted(self.s.settings.muted);self.hover.load(a.path,source_read=self.s.playback_read(a.path));self.hover.play()
    def stop_hover(self,*args):
        self.hover_timer.stop()
        for player in self.hover_players.values():player.release();player.widget.hide()
        self.hover_key=None;self.hover_wall=None;self.hover_index=QPersistentModelIndex();self.hover_path=None;self.hover_stamp=None
    def queue(self,history=False):
        if not hasattr(self,'task_center'):
            self.task_center=QueueDialog(self.s,self);self.task_center.changed.connect(self.queue_updated)
        self.task_center.select_scope(history);self.task_center.show();self.task_center.raise_();self.task_center.activateWindow()
    def profiles(self):
        if self.mode.currentIndex():return
        a=self.current();kind='smart' if self.mode.currentIndex()==1 else 'fixed';config=self.auto.config() if kind=='smart' else self.s.session(a.id).draft if a else {}
        dialog=ProfilesDialog(self.s,config,kind,self);dialog.exec()
        if dialog.chosen:
            if dialog.chosen.kind=='smart':self.mode.setCurrentIndex(1);self.auto.load_config(dialog.chosen.config);self.auto.config_changed()
            elif a:self.s.edit(a.id,dialog.chosen.config);self.refresh_panel()
    def settings(self):
        from dataclasses import asdict
        from copy import deepcopy
        before=deepcopy(asdict(self.s.settings))
        if SettingsDialog(self.s,self).exec():
            after=asdict(self.s.settings);changed={k for k in before if before[k]!=after[k]}
            old=before['ui_preferences'];new=after['ui_preferences']
            tools={k for k in ('vidcoder','mpv','ab_av1') if (old.get(k) or '')!=(new.get(k) or '')}
            if 'appearance' in changed:self.theme.apply(self.s.settings.appearance)
            if 'muted' in changed:
                for player in self.hover_players.values():player.audio.setMuted(self.s.settings.muted)
            if 'output' in changed:
                self.panel.output_path.setText(self.s.settings.output);self.panel.output_mode.setCurrentIndex(int(bool(self.s.settings.output)))
            if changed & {'cache','ffmpeg','ffprobe','everything','indexed_roots','scan_backend','workers','output'}:
                try:self.background.configure()
                except OSError as exc:self.message('设置已保存，但缓存目录不可用：'+str(exc))
            if changed & {'ffmpeg','ffprobe'}:
                self.background.analyze(self.background.priority)
            if changed & {'ffmpeg','ffprobe'} or tools & {'vidcoder','ab_av1'}:self.s.capabilities.refresh()
            if 'vidcoder' in tools:self.statusBar().showMessage('VidCoder宿主路径已保存，需要重新启动 VideoWorkbench 后生效。',12000)
    def info(self):
        a=self.current()
        if a:self.message(a.path+'\n'+json.dumps(a.metadata,ensure_ascii=False,indent=2)+'\n伴随候选（未经确认）：\n'+'\n'.join(s.path for s in self.s.sidecars if a.id in s.candidates))
    def dependencies(self):self.message('\n'.join(f'{name}: {shutil.which(getattr(self.s.settings,name)) or "不可用"}' for name in ['ffmpeg','ffprobe','everything'])+'\n播放器：Qt Multimedia / FFmpeg；编码支持以实际文件播放为准。')
    def cache(self):
        directory=self.background.tools.cache
        size=sum(p.stat().st_size for p in directory.glob('*') if p.is_file())
        if QMessageBox.question(self,'缓存管理',f'{directory}\n当前 {size/1048576:.1f} MB。清理本应用缓存？')==QMessageBox.StandardButton.Yes:
            if self.background.pending:self.message('媒体分析进行中，请稍后清理。');return
            # Restrict deletion to owned hash filenames, never recursively delete a configured directory.
            import re
            for p in directory.iterdir():
                if p.is_file() and re.fullmatch(r'[a-f0-9]{64}(?:\.json|\.jpg|\.thumb-v2\.jpg)',p.name):p.unlink()
            self.model.icons.clear()
            from video_workbench.domain.classifier import analysis_candidate
            changed=[]
            for a in self.s.assets.values():
                # Cache removal cannot change recycle/offline facts or infer a new
                # source identity. Re-read only requested media via normal scheduling.
                status=a.status if a.status in ('已回收','源文件离线') or not analysis_candidate(a) else '待分析'
                if a.thumbnail or a.status!=status:
                    a.thumbnail='';a.status=status;self.s.save('asset',a);changed.append(a.id)
            self.files_changed(changed)
    def logs(self):
        path=self.s.repo.directory/'workbench.log';path.touch(exist_ok=True);QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
    def shortcuts(self):self.message('应用窗口内快捷键（输入控件优先）：\n自动压缩素材墙/列表/单视频：= 将当前视频加入当前准备队列；- 移出当前视频（非勾选集合，不开始编码）。\nCtrl+F 搜索 · F5 刷新 · Ctrl+A 当前范围全选\n文件管理墙 Delete：仅鼠标当前视频；列表 Delete：明确选择\n文件管理单视频 ↑/↓ 上下项（含已回收记录），Delete 回收当前；←/→ 跳转5秒；普通回收无需额外确认\nSpace 播放/暂停；←/→已有播放器跳转5秒，不改变暂停状态\n素材墙/列表方向导航同步当前单项；Shift+↑↓及Ctrl+A沿用原生范围选择；导航需焦点位于素材视图\n成果审核 1/2选择左右（支持小键盘），←/→跳转5秒，↑/↓按家族列表导航\nF11 全屏切换；Esc 返回/关闭当前比较\n压缩列表 Space 打开高亮视频的单视频原片；压缩单视频 ↑/↓ 按当前筛选顺序切换，不改变勾选或锁定\nM 静音/取消静音；主动音量与悬停静音分别保存\n压缩模式 Delete 只移除索引，Ctrl+Z 撤销索引移除；文件管理 Ctrl+Z 还原所选身份可核验记录（不覆盖）；文本输入优先自身撤销')
    def help(self):self.message('添加文件或文件夹 → 选择素材 → 编辑草稿 → 应用参数 → 加入队列。\n单击视频锁定，再次单击解锁。双击打开最大化原片/预览比较窗口，保留系统关闭按钮；Esc 返回。\n全自动模式只提供视频、批次及任务操作；历史 A/C 配置不转换提交。\n右键提供系统文件操作；复制、移动、重命名和回收会操作真实文件。\n文件管理墙 Delete 仅回收鼠标当前视频；列表回收明确选择；普通回收无额外确认，大批量或目录仍需确认。压缩视图 Delete 只移除引用。\n搜索停顿 200ms 后过滤，Enter 立即执行。\nCtrl+滚轮调整卡片（缩放时暂停悬停播放）；点击任务标题折叠，拖动分界线改变高度。\n批量选择包含隐藏项，手动入队只处理当前焦点。')
    def licenses(self):self.message('本项目：MIT\nPySide6 / Qt：LGPLv3 / GPLv3 / 商业许可，分发需遵守所选许可。\nFFmpeg：正式包内含独立工具，具体许可见 tools/licenses 与 THIRD_PARTY_NOTICES.md。\nEverything / ES：免费专有软件，可选，不随包分发。\n详见 docs/dependencies.md。')
    def closeEvent(self,event):
        review=getattr(self,'review_center',None)
        if review is not None and review.isVisible():
            review.close_after(self.close);event.ignore();return
        if self.s.edits.busy or self.s.families.busy:self.message('记录正在写入，请稍候再退出');event.ignore();return
        if self.clearing:event.ignore();return
        from video_workbench.adapters.mpv_playback import reap_source_retirements
        reap_source_retirements(self.s)
        if getattr(self.s,'source_read_retirements',{}):
            self.message('比较播放器正在安全退出，请稍后再次退出');event.ignore();return
        if getattr(self.s.encoding,'source_reads',{}) and not self.s.encoding.active:
            self.message('宿主来源读取尚未确认结束；请保留当前实例并核查任务状态');event.ignore();return
        if getattr(self.refinement.preview,'source_reads',{}):
            self.refinement.preview.cancel();self.message('正在安全结束预览读取，请稍后再次退出');event.ignore();return
        if self.s.encoding.active:
            self.message('压缩正在进行，请取消当前任务或等待完成后退出。最小化可继续工作。');event.ignore();return
        if any(j.status=='状态待核查' for j in self.s.jobs):
            if QMessageBox.question(self,'原生状态待核查','存在状态未确认的任务。退出不会强制终止宿主或删除暂存，请保留日志核查。仍要退出？')!=QMessageBox.StandardButton.Yes:event.ignore();return
        if hasattr(self,'task_center'):self.task_center.close()
        self._closing_assets=True
        self.single.release();self.refinement.release()
        if getattr(self.s,'source_read_retirements',set()):
            self._closing_assets=False;self.message('比较播放器正在安全退出，请稍后再次退出');event.ignore();return
        self.refinement.close()
        self.s.encoding.timer.stop();self.s.host.close()
        self.search_timer.stop();self.scheduler.stop();self.stop_hover();self.s.settings.filters=dict(self.proxy.criteria);self.s.settings.ratios[str(self.view_index)]=self.split.sizes();self.s.settings.ui_preferences.update({'search':self.search.text(),'condition':self.condition.currentText(),'sort':self.sort_box.currentIndex(),'mode':self.mode.currentIndex()});self.s.persist_settings();self.screening.player.release();self.file_operations.shutdown();self.background.shutdown();self.publication.close();self.stop_browse_requests();event.accept()


    def selected_ids(self):
        if self.view_index!=2 and self.proxy.busy:return []
        if self.view_index==4 or self.view_index==3 and self.screening.layout_choice.currentIndex()==2:
            a=self.current();return [a.id] if a and a.id in self.s.assets else []
        if self.view_index==2:return [self.s.paths[p] for p in self.selected_paths() if p in self.s.paths]
        return self.view_selected_ids(self.active_view())
    def selected_paths(self):
        if self.view_index!=2 and self.proxy.busy:return []
        if self.view_index==2:return [self.browser.file_path(i) for i in self.browser.list.selectionModel().selectedRows(0)]
        return [self.s.assets[k].path for k in self.selected_ids() if k in self.s.assets]
    def open_system(self):
        for path in self.selected_paths():
            try:
                self.s.validate_path(path)
                QDesktopServices.openUrl(QUrl.fromLocalFile(path))
            except (OSError,ValueError) as exc:self.message(str(exc))
    def reveal(self):
        from win32com.shell import shell
        paths=self.selected_paths()
        if paths:
            item=shell.SHParseDisplayName(paths[0],0)[0];shell.SHOpenFolderAndSelectItems(item,[],0)
    def properties(self):
        from win32com.shell import shell,shellcon
        paths=self.selected_paths()
        if paths:
            try:
                self.s.validate_path(paths[0])
                shell.ShellExecuteEx(fMask=shellcon.SEE_MASK_INVOKEIDLIST,lpVerb='properties',lpFile=paths[0],nShow=1)
            except (OSError,ValueError) as exc:self.message(str(exc))
    def file_action(self,operation,paths_override=None,validate=None):
        self.refinement.invalidate();self.refinement.invalidate_batch()
        paths=self.selected_paths() if paths_override is None else list(paths_override)
        paths=[p for p in paths if self.s.assets.get(self.s.paths.get(normalize(p))) is None or self.s.assets[self.s.paths[normalize(p)]].status!='已回收']
        if not paths or validate and not validate():return
        target=''
        if operation=='rename':
            if len(paths)!=1:self.message('重命名一次选择一个文件；复制、移动和回收支持多选。');return
            name,ok=QInputDialog.getText(self,'重命名','新文件名',text=Path(paths[0]).name)
            if not ok or not name or Path(name).name!=name:return
            target=str(Path(paths[0]).parent/name)
        elif operation in ('copy','move'):
            target=QFileDialog.getExistingDirectory(self,'选择目标目录（冲突会拒绝覆盖）')
            if not target:return
        elif operation=='recycle' and (len(paths)>100 or any(Path(p).is_dir() for p in paths)):
            if QMessageBox.question(self,'确认扩大回收范围',f'本次包含目录或超过100个文件，共 {len(paths)} 项。仍按现有身份、占用及系统回收规则处理，继续？')!=QMessageBox.StandardButton.Yes:return
        if validate and not validate():self.statusBar().showMessage('确认期间文件身份或任务状态变化，未执行回收');return
        self.stop_hover();self.file_operations.run(operation,paths,target)
        self.statusBar().showMessage('等待媒体资源释放并执行文件操作；结果显示在状态栏和筛选中心回收记录。')

    def delete_key(self):
        if self.view_index==3:self.file_action('recycle')
        elif self.view_index!=2:self.remove()
    def update_selection_feedback(self):
        if not hasattr(self,'selection_label'):return
        a=self.current();name=Path(a.path).name if a else '无';self.browse_summary.setToolTip('当前素材：'+name)
        if self.feature_group==1:
            self.browse_summary.setText(f'素材 {len(self.s.assets)} · 文件选择 {len(self.selected_ids())} 项');self.selection_label.hide();self.batch_clear_button.hide();self.unlock_button.hide()
            self.browse_summary.setToolTip('当前素材：'+name+'；仅当前视图文件选择参与文件操作，压缩勾选和审核保留选择独立');return
        selected=[k for k in self.s.selection.selected if k in self.model.rows and self.s.assets[k].kind=='video']
        visible=sum(self.proxy.mapFromSource(self.model.index(self.model.rows[k],0)).isValid() for k in selected) if self.view_index!=2 else 0
        hidden=len(selected)-visible;lock=self.s.assets.get(self.s.selection.locked) or self.s.transient.get(self.s.selection.locked)
        self.browse_summary.setText(f'素材 {len(self.s.assets)}');parts=[]
        if lock:parts.append('已锁定')
        if selected:parts.append(f'勾选 {len(selected)}'+(f'（隐藏 {hidden}）' if hidden else ''))
        self.selection_label.setText(' · '.join(parts));self.selection_label.setVisible(bool(parts));self.selection_label.setToolTip('焦点：'+name+'\n锁定：'+(Path(lock.path).name if lock else '无')+'\n自动提交包含隐藏勾选，正式提交前原确认窗口列出完整成员；手动入队仍只处理焦点')
        self.unlock_button.setVisible(bool(lock));self.unlock_button.setEnabled(bool(lock));self.unlock_button.setToolTip('解除压缩视频锁：'+(Path(lock.path).name if lock else '无'))
        self.batch_clear_button.setVisible(bool(selected));self.batch_clear_button.setToolTip(f'取消全部 {len(selected)} 个压缩勾选（含隐藏 {hidden} 个），不移除素材')
        if hasattr(self,'auto'):self.auto.update_summary()
    def setup_contexts(self):
        for view in [self.wall,self.table,self.browser.list,self.screening.list,self.screening.wall]:
            view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            view.customContextMenuRequested.connect(lambda point,v=view:self.context_menu(v,point))
    def context_menu(self,view,point):
        index=view.indexAt(point)
        if not index.isValid():return
        if not view.selectionModel().isSelected(index):view.setCurrentIndex(index)
        if self.view_index!=2:
            self.s.selection.current=index.data(Qt.ItemDataRole.UserRole);self.s.persist_settings();self.refresh_panel()
        menu=QMenu(self)
        for key in ['file.preview','file.open','file.reveal','edit.copy','file.properties','file.rename','file.copy','file.move']:
            menu.addAction(self.actions[key])
        if self.view_index!=2:
            menu.addAction('重新分析失败项',lambda:self.background.retry_failed_analysis(self.selected_ids()))
            menu.addAction('重新生成缩略图',lambda:self.background.regenerate_thumbnails(self.selected_ids()))
        menu.addSeparator()
        if self.view_index!=2:menu.addAction(self.actions['edit.remove'])
        menu.addAction(self.actions['file.recycle']);menu.exec(view.viewport().mapToGlobal(point))
    def preview_selected(self):
        if self.view_index==2:
            paths=self.selected_paths()
            if paths:
                from video_workbench.domain.classifier import classify
                if classify(paths[0])=='video':self.disk_select(paths[0]);self.compare()
                else:self.open_system()
            return
        ids=self.selected_ids()
        if not ids:return
        key=ids[0];self.s.selection.current=key;self.refresh_panel();a=self.s.assets[key]
        if a.kind=='video':self.compare()
        elif a.kind=='image':self.set_view(3);self.screening.open_wall(self.screening.proxy.mapFromSource(self.model.index(self.model.rows[key],0)))
        else:self.open_system()

    def files_changed(self,ids):
        self.model.refresh(ids);self.screening.updated(ids);self.refresh_panel();self.background.queue_classification(ids)

    def show_enqueue_details(self):
        from video_workbench.ui.results import show_details
        return show_details(self)
    def notify_enqueue_result(self,result):
        from video_workbench.ui.results import summary
        prefix='入队失败，请查看原因 · ' if result['failed']==result['total'] and result['failed'] else '部分失败，请查看详情 · ' if result['failed'] else '入队结果 · '
        self.result_label.setText(prefix+summary(result));self.result_label.setStyleSheet('font-weight:bold;color:#e07737' if result['failed'] else '')
        self.result_notice.show();self.statusBar().showMessage(summary(result))

    def clear_all_assets(self):
        from video_workbench.application.jobs import RUNNING
        if self.clearing:return
        clear_requested=time.perf_counter()
        def busy():return self.background.active or self.file_operations.inflight or any(j.status in RUNNING for j in self.s.jobs)
        if self.background.active and not self.file_operations.inflight and not any(j.status in RUNNING for j in self.s.jobs):
            self.background.cancel_scan();self.statusBar().showMessage('正在取消导入；已接收批次保存完成后继续清空确认')
            if not getattr(self,'_clear_after_import',False):
                self._clear_after_import=True
                def after_import():
                    if self.background.closed:self._clear_after_import=False;return
                    if self.background.active:QTimer.singleShot(30,after_import);return
                    self._clear_after_import=False;self.clear_all_assets()
                QTimer.singleShot(30,after_import)
            return
        if busy():self.message('文件操作或任务正在执行，请完成后再清空。所有记录保持不变。');return
        ids=list(self.s.assets)
        if not ids:self.statusBar().showMessage('工作区没有素材，无需清空。');return
        try:fills=self.s.removal_plan(ids,all_assets=True)
        except ValueError as exc:self.message(str(exc));return
        text=(f'从工作区移除全部 {len(ids)} 项素材（包含筛选隐藏项）？\n'
              f'保留磁盘文件、{len(self.s.jobs)} 条任务、{len(self.s.batches)} 个批次、参数快照、偏好和回收记录。\n'
              f'将为 {len(fills)} 条能唯一对应素材的旧任务补齐源路径，配置和状态不变。\n'
              '批次保留历史发现记录，取消已移除素材的选择；重启不会自动重建已移除索引。')
        if QMessageBox.question(self,'清空全部素材（仅工作区索引）',text,QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
        if busy() or set(ids)!=set(self.s.assets):self.message('工作区状态已变化，请重新检查后再执行清空。');return
        self.clearing=True;self.stop_hover();self.single.release();self.screening.player.release();self.search_timer.stop();self.scheduler.stop();self.background.batch_timer.stop();self.background.priority=[]
        self._clear_started=time.perf_counter();self._clear_timing={'preflight_and_confirmation_s':self._clear_started-clear_requested,'remove_gui_s':0.0};self._clear_db_before=dict(self.s.repo.metrics);self._clear_captured=set();self._clear_receipts=[]
        self._clear_membership=[] if getattr(self.s.repo,'library',False) else None
        self._clear_ids=ids;self._clear_position=0;self._clear_undo=[];self._clear_error='';self._clear_finalized=False
        self.s.undo_stack.append(self._clear_undo)
        self._clear_actions={a:a.isEnabled() for a in self.actions.values()}
        for a in self._clear_actions:a.setEnabled(False)
        self.centralWidget().setEnabled(False);self.restoring=True
        # Detach during chunked removal so views cannot query already removed model rows.
        for proxy in (self.wall_proxy,self.list_proxy,self.screening.proxy):proxy.setSourceModel(None)
        self.clear_progress=QProgressDialog('正在清除素材索引；不操作磁盘文件','',0,len(ids),self)
        self.clear_progress.setCancelButton(None);self.clear_progress.setAutoClose(False);self.clear_progress.setAutoReset(False)
        self.clear_progress.setWindowFlags(Qt.WindowType.Dialog|Qt.WindowType.CustomizeWindowHint|Qt.WindowType.WindowTitleHint)
        self.clear_progress.setWindowModality(Qt.WindowModality.WindowModal);self.clear_progress.setMinimumDuration(0);self.clear_progress.show()
        self._clear_timing['coordination_s']=time.perf_counter()-self._clear_started
        QTimer.singleShot(0,self.clear_assets_chunk)
    def clear_assets_chunk(self):
        if self._clear_position<len(self._clear_ids) and not self._clear_error:
            ids=self._clear_ids[self._clear_position:self._clear_position+400];began=time.perf_counter()
            try:self.s.remove(ids,undo_group=self._clear_undo,finalize=False,captured_batches=self._clear_captured,write_receipts=self._clear_receipts,defer_membership=self._clear_membership);self._clear_position+=len(ids)
            except (ValueError,RuntimeError) as exc:
                self._clear_error=str(exc);self._clear_position=sum(key not in self.s.assets for key in self._clear_ids)
            self._clear_timing['remove_gui_s']+=time.perf_counter()-began
            if self._clear_position<len(self._clear_ids) and not self._clear_error:
                self.clear_progress.setLabelText(f'正在清除素材索引：{self._clear_position} / {len(self._clear_ids)}（不操作磁盘文件）');self.clear_progress.setValue(self._clear_position)
                QTimer.singleShot(0,self.clear_assets_chunk);return
        if not self._clear_finalized:
            # One ordered transaction after bounded in-memory removal, rather than
            # one durable commit per 400 rows. The acknowledgement is still awaited.
            if self._clear_membership:
                self._clear_receipts.append(self.s.repo.atomic([('library_deactivate_batch','clear',self._clear_membership)]))
            began=time.perf_counter()
            try:self.s.finish_removal()
            except (ValueError,RuntimeError) as exc:self._clear_error=str(exc)
            self._clear_finalized=True;self._clear_timing['finalize_selection_s']=time.perf_counter()-began
            self.clear_progress.setRange(0,0);self.clear_progress.setLabelText('正在保存索引变更…');self._clear_wait=time.perf_counter()
        if self.s.repo.operations.unfinished_tasks:
            QTimer.singleShot(20,self.clear_assets_chunk);return
        self._clear_timing['writer_wait_s']=time.perf_counter()-self._clear_wait
        for key in ('writes','write_seconds','sql_seconds','commit_seconds'):self._clear_timing['db_'+key]=self.s.repo.metrics.get(key,0)-self._clear_db_before.get(key,0)
        receipt_errors=[receipt.error for receipt in self._clear_receipts if receipt.error]
        if self.s.repo.error or receipt_errors:self._clear_error='索引保存失败：'+(self.s.repo.error or receipt_errors[0])
        self.clear_progress.setLabelText('正在更新素材列表…');QTimer.singleShot(0,self.clear_assets_model)
    def clear_assets_model(self):
        began=time.perf_counter();self.model.refresh();self._clear_timing['model_s']=time.perf_counter()-began
        began=time.perf_counter()
        for proxy in (self.wall_proxy,self.list_proxy,self.screening.proxy):proxy.setSourceModel(self.model)
        self.sort_changed(self.sort_box.currentIndex(),restore=False);self.restoring=True
        self._clear_timing['proxy_s']=time.perf_counter()-began
        self.clear_progress.setLabelText('正在完成清理…');QTimer.singleShot(0,self.clear_assets_ui)
    def clear_assets_ui(self):
        began=time.perf_counter();self.restore_selection();self.single.show_asset(None);self.refresh_panel();self.auto.refresh_index_counts();self.queue_panel.refresh()
        self.screening.current_key=None;self.screening.pixmap=QPixmap();self.screening.stack.setCurrentIndex(0);self.screening.label.setPixmap(self.screening.pixmap);self.screening.label.setText('工作区素材已移除');self.screening.message.clear()
        self._clear_timing['ui_s']=time.perf_counter()-began
        self.centralWidget().update();self._clear_ui_end=time.perf_counter();QTimer.singleShot(0,self.clear_assets_done)
    def clear_assets_done(self):
        self.restoring=False;self.clearing=False;self.centralWidget().setEnabled(True)
        for action,enabled in self._clear_actions.items():action.setEnabled(enabled)
        self.scheduler.start(500)
        self._clear_timing['ui_event_turn_s']=time.perf_counter()-self._clear_ui_end;self._clear_timing['total_s']=time.perf_counter()-self._clear_started
        self._clear_timing['status']='failed' if self._clear_error else 'complete';self._clear_timing['removed']=self._clear_position
        self.statusBar().showMessage((f'清除未全部完成：已移除 {self._clear_position} 项；' if self._clear_error else f'清除完成：已移除 {self._clear_position} 项；')+'磁盘文件、任务及历史保留。'+self._clear_error)
        from video_workbench.infrastructure.lifecycle import BoundedLog
        try:BoundedLog(self.s.repo.directory/'index-clear-performance.log').write((json.dumps(self._clear_timing)+'\n').encode())
        except OSError:pass
        self._clear_receipts=[]
        if not self._clear_error:
            self.clear_progress.setLabelText('清除完成');self.clear_progress.setRange(0,1);self.clear_progress.setValue(1)
        self.clear_progress.close();self.clear_progress.deleteLater()
        if self._clear_error:self.message(self._clear_error+'\n操作未全部完成，可能已有部分索引写入；请保留诊断记录。未删除任何磁盘文件。')
