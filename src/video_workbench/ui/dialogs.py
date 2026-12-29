from copy import deepcopy
from pathlib import Path
import json
from PySide6.QtCore import Qt,Signal
from PySide6.QtWidgets import *
from video_workbench.domain.models import CompressionProfile, AppSettings, uid

def button(row, text, callback):
    b=QPushButton(text); b.clicked.connect(callback); row.addWidget(b); return b

class QueueDialog(QDialog):
    changed=Signal()
    def __init__(self,service,parent=None,history=False):
        super().__init__(parent)
        from video_workbench.ui.queue_panel import QueuePanel
        self.setWindowTitle('任务中心');self.resize(1080,700);self.setSizeGripEnabled(True)
        layout=QVBoxLayout(self);self.tabs=QTabWidget();layout.addWidget(self.tabs)
        self.panels=[QueuePanel(service,history=False),QueuePanel(service,history=True)]
        for panel,title in zip(self.panels,('进行中','历史记录')):
            self.tabs.addTab(panel,title);panel.changed.connect(lambda p=panel:self.panel_changed(p))
            panel.history_requested.connect(lambda:self.select_scope(True))
        self.tabs.currentChanged.connect(lambda index:self.panels[index].refresh())
        self.select_scope(history)
        from video_workbench.ui.visual import task_style
        task_style(self)
    def select_scope(self,history=False):
        self.tabs.setCurrentIndex(1 if history else 0);self.panels[self.tabs.currentIndex()].refresh()
    def panel_changed(self,origin):
        # Hidden pages only become dirty; rebuild on first display.
        for panel in self.panels:
            if panel is not origin:panel.refresh()
        self.changed.emit()

class ProfilesDialog(QDialog):
    def __init__(self,service,config,kind='fixed',parent=None):
        super().__init__(parent);self.s=service;self.config=config;self.kind=kind;self.chosen=None
        self.setWindowTitle('参数方案与智能策略');self.resize(700,500)
        layout=QVBoxLayout(self);self.list=QListWidget();layout.addWidget(self.list)
        self.editor=QPlainTextEdit();layout.addWidget(self.editor); self.list.currentRowChanged.connect(self.load)
        row=QHBoxLayout()
        for text,fn in [('新建',self.create),('保存修改',self.save),('重命名',self.rename),('复制',self.copy),('删除',self.delete),('设为默认',self.default),('使用',self.choose)]:button(row,text,fn)
        layout.addLayout(row);row=QHBoxLayout();button(row,'JSON 导入',self.import_);button(row,'JSON 导出',self.export);layout.addLayout(row);self.refresh()
    def refresh(self):
        self.list.clear()
        for p in self.s.profiles:self.list.addItem(f'{p.name} · {p.kind}'+(' · 默认' if p.default else ''))
    def current(self):
        r=self.list.currentRow();return self.s.profiles[r] if 0<=r<len(self.s.profiles) else None
    def load(self,*args):
        p=self.current();self.editor.setPlainText(json.dumps(p.config if p else {},ensure_ascii=False,indent=2))
    def create(self):
        name,ok=QInputDialog.getText(self,'新建预设','名称')
        if ok and name.strip():self.s.save_profile(CompressionProfile(name,deepcopy(self.config),self.kind));self.refresh()
    def save(self):
        p=self.current()
        if p:
            try:
                config=json.loads(self.editor.toPlainText())
                if not isinstance(config,dict):raise ValueError('配置必须是对象')
                p.config=config;self.s.save_profile(p);self.refresh()
            except (ValueError,TypeError) as exc:QMessageBox.warning(self,'格式错误',str(exc))
    def rename(self):
        p=self.current()
        if p:
            name,ok=QInputDialog.getText(self,'重命名','名称',text=p.name)
            if ok and name.strip():p.name=name;self.s.save_profile(p);self.refresh()
    def copy(self):
        p=self.current()
        if p:self.s.save_profile(CompressionProfile(p.name+' 副本',deepcopy(p.config),p.kind));self.refresh()
    def delete(self):
        p=self.current()
        if p:self.s.profiles.remove(p);self.s.repo.delete('profile',p.id);self.refresh()
    def default(self):
        p=self.current()
        if p:p.default=True;self.s.save_profile(p);self.refresh()
    def choose(self):
        p=self.current()
        if p:self.chosen=p;self.accept()
    def import_(self):
        path,_=QFileDialog.getOpenFileName(self,'导入预设','','JSON (*.json)')
        if path:
            try:self.s.import_profiles(path);self.refresh()
            except (ValueError,TypeError,OSError,KeyError) as exc:QMessageBox.warning(self,'导入失败',str(exc))
    def export(self):
        path,_=QFileDialog.getSaveFileName(self,'导出预设','profiles.json','JSON (*.json)')
        if path:
            try:self.s.export_profiles(path)
            except OSError as exc:QMessageBox.warning(self,'导出失败',str(exc))

class SettingsDialog(QDialog):
    def __init__(self,service,parent=None):
        super().__init__(parent); self.s=service;self.setWindowTitle('设置中心');self.resize(650,620)
        layout=QVBoxLayout(self);form=QFormLayout();self.fields={}
        labels={'output':'输出目录（扫描排除）','cache':'缓存目录（空值使用隔离目录）','ffmpeg':'FFmpeg 程序','ffprobe':'FFprobe 程序','everything':'Everything ES 程序','indexed_roots':'已确认索引目录（每行一个）','scan_backend':'扫描后端','hover_delay':'悬停延迟（毫秒）','muted':'悬停预览静音（独立于主动音量）','workers':'后台分析并发数','appearance':'外观','unattended':'无人值守（未来执行引擎使用）'}
        for key,label in labels.items():
            value=getattr(service.settings,key)
            if isinstance(value,bool):w=QCheckBox();w.setChecked(value)
            elif isinstance(value,int):w=QSpinBox();w.setRange(1,8) if key=='workers' else w.setRange(100,3000);w.setValue(value)
            elif key in ('appearance','scan_backend'):
                w=QComboBox()
                if key=='appearance':
                    for text,data in [('浅色','light'),('深色','dark'),('跟随系统','system')]:w.addItem(text,data)
                    w.setCurrentIndex(max(0,w.findData(value if value in ('light','dark','system') else 'system')))
                else:w.addItems(['native','everything']);w.setCurrentText(value)
            elif isinstance(value,list):w=QPlainTextEdit('\n'.join(value));w.setMaximumHeight(70)
            else:w=QLineEdit(value)
            self.fields[key]=w;form.addRow(label,w)
        self.ab_path=QLineEdit(service.settings.ui_preferences.get('ab_av1',''));form.addRow('ab-av1 路径（空值使用随包工具或 PATH）',self.ab_path)
        self.host_path=QLineEdit(service.settings.ui_preferences.get('vidcoder',''));form.addRow('VidCoder.exe（空值使用随包宿主；修改后重启）',self.host_path)
        self.mpv_path=QLineEdit(service.settings.ui_preferences.get('mpv',''));form.addRow('mpv.exe（空值使用随包播放器）',self.mpv_path)
        layout.addLayout(form);layout.addWidget(QLabel('自定义快捷键：后续阶段接入。当前快捷键通过稳定命令 ID 绑定。\n外观保存后立即生效；跟随系统自动响应系统应用外观。\n悬停静音保存后生效；延迟在下次悬停生效；主动音量在播放器中独立保存。\n分析并发/缓存与扫描配置用于后续调度，已在运行的操作继续使用原配置。\n工具路径用于后续工具调用，不重启当前编码或播放；VidCoder宿主路径需重启。'))
        row=QHBoxLayout();button(row,'保存',self.save);button(row,'取消',self.reject);layout.addLayout(row)
    def save(self):
        self.s.settings.ui_preferences['ab_av1']=self.ab_path.text().strip()
        self.s.settings.ui_preferences['vidcoder']=self.host_path.text().strip()
        self.s.settings.ui_preferences['mpv']=self.mpv_path.text().strip()
        for k,w in self.fields.items():
            value=w.currentData() if k=='appearance' else w.isChecked() if isinstance(w,QCheckBox) else w.value() if isinstance(w,QSpinBox) else w.currentText() if isinstance(w,QComboBox) else w.toPlainText().splitlines() if isinstance(w,QPlainTextEdit) else w.text()
            setattr(self.s.settings,k,value)
        self.s.persist_settings();self.accept()
