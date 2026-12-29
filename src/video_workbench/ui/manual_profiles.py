"""Manual controls over the existing CompressionProfile store, not a second preset database."""
from copy import deepcopy
from PySide6.QtCore import Qt
from video_workbench.ui.preset_support import assess
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QComboBox,QPushButton,QLabel,QInputDialog,QMessageBox,QToolButton,QMenu
from video_workbench.domain.models import CompressionProfile

class ManualProfiles(QWidget):
    def __init__(self,service,panel):
        super().__init__();self.s=service;self.panel=panel;self.refresh_callback=None;layout=QVBoxLayout(self);layout.setContentsMargins(0,0,0,0);layout.addWidget(QLabel('配置方案'))
        row=QHBoxLayout();layout.addLayout(row);self.choice=QComboBox();self.choice.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon);self.choice.setMinimumContentsLength(8);row.addWidget(self.choice,1)
        self.manage_button=QToolButton();self.manage_button.setText('管理');self.manage_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup);self.menu=QMenu(self.manage_button);self.manage_button.setMenu(self.menu);row.addWidget(self.manage_button)
        self.actions={}
        for title,fn in [('另存为新配置',self.save_new),('更新当前配置',self.update),('重命名',self.rename),('删除',self.delete),('设为默认',self.default)]:self.actions[title]=self.menu.addAction(title,fn)
        self.menu.addSeparator();self.reload_action=self.menu.addAction('刷新 VidCoder 预设与编码器列表',self.reload_catalog);self.menu.aboutToShow.connect(self.permissions)
        self.status=QLabel('选择方案后应用参数。');self.status.setWordWrap(True);layout.addWidget(self.status)
        self.panel.form.setRowVisible(self.panel.native_combo,False)
        self.choice.currentIndexChanged.connect(self.choose);panel.edited.connect(self.edited);panel.catalog_changed.connect(self.refresh);panel.display_loaded.connect(self.loaded);self.refresh()
    def find_key(self,key):return next((i for i in range(self.choice.count()) if self.choice.itemData(i)==key),-1)
    def current(self):
        key=self.choice.currentData()
        return next((p for p in self.s.profiles if key==('custom',p.id) and p.kind=='fixed'),None)
    def permissions(self):
        from video_workbench.ui.config_explanations import manual
        summary,details=manual(self.panel.config().get('native_profile',{}));self.status.setToolTip(summary+'\n'+details);self.choice.setToolTip(self.choice.currentText()+'\n'+details)
        for name in ('更新当前配置','重命名','删除','设为默认'):self.actions[name].setEnabled(self.current() is not None)
        self.reload_action.setEnabled(self.refresh_callback is not None)
    def reload_catalog(self):
        if self.refresh_callback:self.refresh_callback()
    def refresh(self,identity=None):
        preferred=('custom',identity) if identity else self.choice.currentData()
        if preferred is None:preferred=('custom',self.s.settings.ui_preferences.get('manual_profile'))
        self.choice.blockSignals(True);self.choice.clear()
        self.choice.addItem('我的配置');self.choice.model().item(0).setEnabled(False)
        for p in self.s.profiles:
            if p.kind=='fixed' and p.config.get('native_profile'):self.choice.addItem(p.name+(' · 默认' if p.default else ''),('custom',p.id))
        self.choice.addItem('VidCoder 预设');self.choice.model().item(self.choice.count()-1).setEnabled(False)
        self.native_support={name:assess(profile,self.panel.encoder_info) for name,profile in self.panel.native_presets.items()}
        for name,profile in self.panel.native_presets.items():
            if self.native_support[name][0]=='已支持':
                self.choice.addItem(name,('native',name))
                from video_workbench.ui.config_explanations import manual
                self.choice.setItemData(self.choice.count()-1,name+'\n'+manual(profile)[1],Qt.ItemDataRole.ToolTipRole)
        hidden=sum(state!='已支持' for state,reason in self.native_support.values())
        self.choice.setToolTip(f'原生预设仅显示已核实透传且宿主具备对应能力的项；本级额外排除 {hidden} 项，未开放的编码器已由原读取层过滤。我的配置不参与此筛选。')
        i=self.find_key(preferred)
        if i<0:i=self.find_key(('native',self.panel.native_name))
        self.choice.setCurrentIndex(i);self.choice.blockSignals(False);self.permissions()
    def loaded(self):
        # A saved profile match is only a label; never apply it during a page refresh.
        config=self.panel.config();selected=self.current()
        if selected:self.refresh(selected.id)
        else:
            self.choice.blockSignals(True);self.choice.setCurrentIndex(self.find_key(('native',self.panel.native_name)));self.choice.blockSignals(False)
            self.permissions()
        self.edited(config)
    def snapshot(self):
        config=self.panel.config()
        if not config.get('native_profile') or config.get('_native_unavailable'):
            QMessageBox.warning(self,'配置不可用','请等待原生能力读取，并选择可用编码器。');return None
        return deepcopy(config)
    def remember(self,p):self.s.settings.ui_preferences['manual_profile']=p.id;self.s.persist_settings()
    def choose(self):
        key=self.choice.currentData()
        if not key:return
        if key[0]=='native':
            old=self.panel.loading;self.panel.loading=True;self.panel.native_combo.setCurrentText(key[1]);self.panel.loading=old
            self.panel.select_native(key[1]);self.permissions();return
        p=self.current()
        if not p:return
        c=deepcopy(p.config);self.panel.native_name=c.get('native_preset',self.panel.native_name);self.panel.loading=True;self.panel.native_combo.setCurrentText(self.panel.native_name);self.panel.loading=False
        self.panel.display_profile(c['native_profile'],c.get('native_picker',{}));self.panel.edited.emit(self.panel.config());self.remember(p);self.status.setText('已加载 · 待应用');self.permissions()
    def edited(self,config):
        p=self.current()
        native=self.panel.native_presets.get(self.panel.native_name)
        modified=(config!=p.config) if p else bool(self.panel.dirty)
        self.status.setText('已修改 · 未保存' if modified else '已保存的配置' if p else '原生预设 · 调整后可另存')
        self.permissions()
    def save_new(self):
        c=self.snapshot()
        if c is None:return
        name,ok=QInputDialog.getText(self,'保存手动配置','名称')
        if ok and name.strip():
            p=CompressionProfile(name.strip(),c,'fixed');self.s.save_profile(p);self.remember(p);self.refresh(p.id);self.status.setText('配置已保存')
    def update(self):
        p=self.current();c=self.snapshot()
        if p and c is not None:p.config=c;self.s.save_profile(p);self.status.setText('配置已更新')
    def rename(self):
        p=self.current()
        if not p:return
        name,ok=QInputDialog.getText(self,'重命名','名称',text=p.name)
        if ok and name.strip():p.name=name.strip();self.s.save_profile(p);self.refresh(p.id)
    def delete(self):
        p=self.current()
        if p and QMessageBox.question(self,'删除自定义配置','删除 '+p.name+'？不会修改原生自带预设。')==QMessageBox.StandardButton.Yes:
            self.s.profiles.remove(p);self.s.repo.delete('profile',p.id);self.refresh()
    def default(self):
        p=self.current()
        if p:p.default=True;self.s.save_profile(p);self.remember(p);self.refresh(p.id);self.status.setText('默认用于尚无草稿的新素材；已有素材草稿保留。')
