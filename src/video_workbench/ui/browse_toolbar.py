"""Presentation-only toolbar: owns existing controls, never a query model."""
from PySide6.QtCore import Qt,QTimer,QSize,QPoint
from PySide6.QtGui import QActionGroup
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QGridLayout,QLabel,QDialog,QFormLayout,QToolButton,QMenu,QPushButton,QLayout,QSizePolicy,QApplication

class AnchoredMenu(QMenu):
    """Keep native QToolButton menu behavior and right-align on its monitor."""
    def __init__(self,anchor,parent):
        super().__init__(parent);self.anchor=anchor
    def showEvent(self,event):
        super().showEvent(event)
        edge=self.anchor.mapToGlobal(self.anchor.rect().bottomRight());screen=(QApplication.screenAt(edge) or self.anchor.screen()).availableGeometry()
        self.move(popup_position(self.anchor.mapToGlobal(self.anchor.rect().topLeft()),edge,self.size(),screen))


class BrowseToolbar(QWidget):
    def __init__(self,w):
        super().__init__();self.w=w;self.tier=None;layout=QVBoxLayout(self);layout.setContentsMargins(0,0,0,0);layout.setSpacing(4);layout.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint);self.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        self.global_row=QWidget();self.global_row.setObjectName('globalNavigation');self.global_layout=QHBoxLayout(self.global_row);self.global_layout.setContentsMargins(9,5,9,5);self.global_layout.setSpacing(6);layout.addWidget(self.global_row)
        self.query=QWidget();self.query.setObjectName('browseQueries');self.grid=QGridLayout(self.query);self.grid.setContentsMargins(9,7,9,7);self.grid.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint);self.query.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred);self.grid.setHorizontalSpacing(8);layout.addWidget(self.query)
        self.filter_popup=QDialog(w,Qt.WindowType.Popup|Qt.WindowType.FramelessWindowHint);self.filter_popup.setObjectName('browsePopup');self.filter_popup.setWindowTitle('素材筛选');form=QFormLayout(self.filter_popup)
        form.addRow('任务/素材状态',w.condition);form.addRow('媒体类型',w.filetype);w.filter_button.setText('组合条件…');form.addRow(w.filter_button)
        reset=QPushButton('重置全部筛选');reset.clicked.connect(self.reset_filters);form.addRow(reset)
        self.filter_toggle=QToolButton();self.filter_toggle.setText('筛选');self.filter_toggle.clicked.connect(lambda:self.show_popup(self.filter_popup,self.filter_toggle))
        self.sort_menu=QMenu(w);self.sort_group=QActionGroup(self.sort_menu);self.sort_actions=[]
        w.sort_box.hide() # compatibility/state owner, no intermediate popup
        for n in range(w.sort_box.count()):
            action=self.sort_menu.addAction(w.sort_box.itemText(n));action.setCheckable(True);self.sort_group.addAction(action);self.sort_actions.append(action)
            action.triggered.connect(lambda checked=False,index=n:w.sort_box.setCurrentIndex(index))
        self.sort_menu.aboutToShow.connect(self.sync_sort_menu)
        self.sort_toggle=QToolButton();self.sort_toggle.setText('排序');self.sort_toggle.setMenu(self.sort_menu);self.sort_toggle.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.more=QToolButton();self.more.setText('更多');self.more_menu=AnchoredMenu(self.more,w);self.more_popup=self.more_menu
        self.more.setMenu(self.more_menu);self.more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.source_box=self.labeled('来源',w.source_choice);self.mode_box=self.labeled('压缩',w.mode)
        self.search=w.search;self.search.setMinimumWidth(100);self.search.setClearButtonEnabled(True)
        for name,control in [('工作模式',w.work_mode),('显示方式',w.display_choice),('素材来源',w.source_choice),('压缩模式',w.mode)]:control.setAccessibleName(name);control.setToolTip(name)
        self.scan_timer=QTimer(self);self.scan_timer.setInterval(350);self.scan_timer.timeout.connect(self.scan_state)
        self.actions_ready=False
    def sync_sort_menu(self):
        for n,action in enumerate(self.sort_actions):
            action.setChecked(n==self.w.sort_box.currentIndex());action.setEnabled(self.w.sort_box.model().item(n).isEnabled());action.setToolTip(self.w.sort_box.itemData(n,Qt.ItemDataRole.ToolTipRole) or '')
    def labeled(self,text,control):
        widget=QWidget();row=QHBoxLayout(widget);row.setContentsMargins(0,0,0,0);row.setSpacing(3);row.addWidget(QLabel(text));row.addWidget(control);return widget
    def set_actions(self,actions):
        def action_button(action):
            b=QToolButton();b.setDefaultAction(action);return b
        from video_workbench.ui.brand import BrandMark
        self.wordmark=BrandMark();self.global_layout.addWidget(self.wordmark)
        for name in ('view.assets','queue.open','review.open'):
            b=action_button(actions[name]);b.setProperty('visualRole','navCurrent' if name=='view.assets' else 'nav');self.global_layout.addWidget(b)
            if name=='review.open':b.setText('成果审核')
        self.global_layout.addStretch(1)
        self.add=QToolButton();self.add.setText('添加素材');self.add.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup);menu=QMenu(self.add);menu.addAction(actions['file.add_many']);menu.addAction(actions['file.folders']);self.add.setMenu(menu);self.global_layout.addWidget(self.add)
        self.refresh_button=action_button(actions['view.refresh']);self.global_layout.addWidget(self.refresh_button)
        self.scan_label=QLabel();self.global_layout.addWidget(self.scan_label);self.scan_cancel=action_button(actions['scan.cancel']);self.global_layout.addWidget(self.scan_cancel)
        for name in ('edit.all','edit.none','media.info','view.reset','edit.copy'):
            self.more_menu.addAction(actions[name])
        self.overflow_separator=self.more_menu.addSeparator()
        self.source_menu=self.choice_menu('来源',self.w.source_choice)
        self.mode_menu=self.choice_menu('压缩模式',self.w.mode)
        self.actions_ready=True;self.scan_state();self.scan_timer.start();self.refresh_state();self.adapt()
    def choice_menu(self,title,control):
        # Same hidden combo remains the state owner and invokes its original slot.
        menu=self.more_menu.addMenu(title);group=QActionGroup(menu);entries=[]
        for n in range(control.count()):
            action=menu.addAction(control.itemText(n));action.setCheckable(True);group.addAction(action);entries.append(action)
            action.triggered.connect(lambda checked=False,index=n:control.setCurrentIndex(index))
        def sync():
            menu.menuAction().setEnabled(control.isEnabled())
            for n,action in enumerate(entries):
                action.setChecked(n==control.currentIndex());action.setEnabled(control.model().item(n).isEnabled())
        menu.aboutToShow.connect(sync);self.more_menu.aboutToShow.connect(sync)
        return menu
    def show_popup(self,popup,anchor):
        if popup.isVisible():popup.hide();return
        popup.adjustSize();edge=anchor.mapToGlobal(anchor.rect().bottomRight());screen=(QApplication.screenAt(edge) or anchor.screen()).availableGeometry()
        point=popup_position(anchor.mapToGlobal(anchor.rect().topLeft()),edge,popup.size(),screen)
        if isinstance(popup,QMenu):popup.popup(point)
        else:popup.move(point);popup.show()
    def reset_filters(self):
        w=self.w
        if w.view_index==2:
            w.filetype.blockSignals(True);w.filetype.setCurrentIndex(0);w.filetype.blockSignals(False)
            w.browser.set_file_filter(w.search.text(),'');self.refresh_state()
        else:w.reset_asset_filters()
    def refresh_state(self,*args):
        w=self.w;enabled=w.view_index!=2;active=bool(w.proxy.criteria or w.condition.currentIndex() or w.filetype.currentIndex())
        self.filter_toggle.setText('筛选 · 已启用' if active else '筛选');self.filter_toggle.setToolTip('当前筛选继续生效；状态/类型/组合条件' if active else '状态、类型和组合条件');self.sort_toggle.setToolTip(w.sort_box.currentText())
        self.mode_box.setVisible(self.tier==0 and w.feature_group==0)
        if self.actions_ready:
            self.source_menu.menuAction().setVisible(self.tier!=0)
            self.mode_menu.menuAction().setVisible(self.tier!=0 and w.feature_group==0)
            self.overflow_separator.setVisible(self.tier!=0)
        if not enabled:self.filter_toggle.setToolTip('浏览文件夹仍支持类型筛选；组合媒体条件仅适用于素材库')
    def scan_state(self):
        if not self.actions_ready:return
        b=self.w.background;active=b.active>0;cancellable=active and any(not token.is_set() for token in b.tokens.values())
        self.scan_label.setVisible(active);self.scan_cancel.setVisible(cancellable);self.w.actions['scan.cancel'].setEnabled(cancellable)
        self.scan_label.setText(f'扫描中 · {b.active}' if cancellable else '正在停止扫描' if active else '')
    def scan_message(self,text):
        if self.actions_ready and self.w.background.active:self.scan_label.setToolTip(text)
        self.scan_state()
    def minimumSizeHint(self):
        # Do not let the wide row prevent the resize that activates overflow.
        return QSize(380,super().minimumSizeHint().height())
    def resizeEvent(self,event):
        super().resizeEvent(event);self.adapt()
    def adapt(self):
        if hasattr(self,'wordmark'):self.wordmark.setVisible(self.width()>=980)
        tier=0 if self.width()>=1100 else 1 if self.width()>=620 else 2
        if self.tier==tier:return
        self.tier=tier
        for control in (self.w.work_mode,self.w.display_choice,self.source_box,self.mode_box,self.search,self.filter_toggle,self.sort_toggle,self.more):self.grid.removeWidget(control)
        for n in range(8):self.grid.setColumnStretch(n,0)
        controls=[self.w.work_mode,self.w.display_choice]
        if tier==0:controls.extend([self.source_box,self.mode_box])
        controls.append(self.search)
        if tier<2:controls.extend([self.filter_toggle,self.sort_toggle,self.more])
        for n,control in enumerate(controls):self.grid.addWidget(control,0,n);control.show()
        self.grid.setColumnStretch(controls.index(self.search),1)
        if tier==2:
            for n,control in enumerate((self.filter_toggle,self.sort_toggle,self.more)):self.grid.addWidget(control,1,n);control.show()
        self.source_box.setVisible(tier==0);self.refresh_state()


def popup_position(top,edge,size,screen):
    """Qt logical coordinates; right-align first, then clamp on this monitor."""
    x=edge.x()-size.width()+1;y=edge.y()+1
    if y+size.height()>screen.bottom()+1:y=top.y()-size.height()
    return QPoint(max(screen.left(),min(x,screen.right()-size.width()+1)),max(screen.top(),min(y,screen.bottom()-size.height()+1)))
