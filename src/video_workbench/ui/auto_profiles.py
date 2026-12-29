"""Automatic names use CompressionProfile smart records; never native VC profiles."""
from copy import deepcopy
from PySide6.QtCore import Signal
from PySide6.QtWidgets import *
from video_workbench.application.auto_configs import BUILTINS,PRESETS,effective,describe
from video_workbench.domain.models import CompressionProfile
class AutoProfiles(QWidget):
 changed=Signal(dict)
 def __init__(self,s):
  super().__init__();self.s=s;self.loaded=deepcopy(BUILTINS['daily']);l=QVBoxLayout(self);self.choice=QComboBox();l.addWidget(self.choice);self.info=QLabel();self.info.setWordWrap(True);l.addWidget(self.info);self.manage=QPushButton('配置管理');l.addWidget(self.manage);menu=QMenu(self.manage)
  for title,fn in [('新建/另存',self.create),('编辑/更新',self.update),('重命名',self.rename),('删除',self.delete),('设为默认',self.default)]:menu.addAction(title,fn)
  self.manage.setMenu(menu);self.manage.setToolTip('新建/另存、编辑/更新、重命名、删除自定义配置及设置默认；不改变已提交任务。')
  self.choice.currentIndexChanged.connect(self.choose);self.refresh(self.s.settings.ui_preferences.get('auto_default','daily'));self.choose()
 def profiles(self):return [p for p in self.s.profiles if p.kind=='smart' and p.config.get('_auto_config_v')]
 def refresh(self,identity='daily'):
  self.choice.blockSignals(True);self.choice.clear()
  for key,c in BUILTINS.items():self.choice.addItem(c['_profile_name'],key)
  for p in self.profiles():self.choice.addItem(p.name,p.id)
  self.choice.setCurrentIndex(max(0,self.choice.findData(identity)));self.choice.blockSignals(False)
 def current(self):return next((p for p in self.profiles() if p.id==self.choice.currentData()),None)
 def choose(self,*args):
  c=BUILTINS.get(self.choice.currentData());p=self.current()
  if c or p:self.loaded=deepcopy(c if c else p.config)
  self.show_info();self.changed.emit(self.config())
 def show_info(self):
  capability=getattr(self.s,'capabilities',None);error=capability.reason(self.loaded) if capability else '等待依赖检测'
  from video_workbench.ui.config_explanations import automatic
  summary,details=automatic(self.loaded);self.info.setText(summary+(' 当前不可提交：'+error if error else ''));self.info.setToolTip(details);self.choice.setToolTip(self.choice.currentText()+'\n'+details)
 def load_config(self,c):
  for key,v in BUILTINS.items():
   if c==v:self.refresh(key);self.choose();return
  p=next((p for p in self.profiles() if p.config==c),None)
  if p:self.refresh(p.id);self.choose();return
  self.refresh();self.choice.blockSignals(True);self.choice.addItem(c.get('_profile_name','批次历史配置（保留原值）'),'legacy');self.choice.setCurrentIndex(self.choice.count()-1);self.choice.blockSignals(False);self.loaded=deepcopy(c);self.show_info()
 def config(self):return deepcopy(self.loaded)
 def editor(self,original):
  if original.get('type')=='gpu_fixed':
   name,ok=QInputDialog.getText(self,'保存GPU固定方案','名称',text=original.get('_profile_name','GPU'))
   if ok and name.strip():return dict(deepcopy(original),_profile_name=name.strip())
   return
  d=QDialog(self);d.setWindowTitle('自动配置（不修改内置项）');form=QFormLayout(d);e=effective(original);name=QLineEdit(original.get('_profile_name','自定义自动配置'));form.addRow('名称',name);enc=QComboBox();enc.addItems(PRESETS);enc.setCurrentText(e['encoder']);form.addRow('编码器',enc);preset=QComboBox();form.addRow('速度预设',preset)
  def presets():
   old=preset.currentText();preset.clear();preset.addItems(PRESETS[enc.currentText()]);preset.setCurrentText(old if old in PRESETS[enc.currentText()] else '8' if enc.currentText()=='libsvtav1' else 'medium')
  enc.currentTextChanged.connect(presets);presets();preset.setCurrentText(str(e['preset']));v=QDoubleSpinBox();v.setRange(1,100);v.setValue(e['min_vmaf']);form.addRow('最低VMAF',v);size=QDoubleSpinBox();size.setRange(1,1000);size.setValue(e['max_encoded_percent']);size.setSuffix('%');form.addRow('预计体积上限',size);scale=QComboBox();scale.addItems(['跟随原视频','最高 1080p','最高 720p']);fps=QComboBox();fps.addItems(['跟随原视频','最高 60 FPS','最高 30 FPS'])
  from video_workbench.application.auto_policy import specifications
  resolution,rate=specifications(original.get('_auto_policy'));scale.setCurrentIndex(['source','1080p','720p'].index(resolution));fps.setCurrentIndex(['source','60','30'].index(rate));form.addRow('输出分辨率',scale);form.addRow('输出帧率',fps)
  if original.get('_shared_crf_mode'):enc.setEnabled(False)
  note=QLabel('AV1仅在FFmpeg实际支持时可提交。不同编码器预设不等效；预测比例不保证最终大小。');note.setWordWrap(True);form.addRow(note);buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel);buttons.accepted.connect(d.accept);buttons.rejected.connect(d.reject);form.addRow(buttons)
  if d.exec()!=QDialog.DialogCode.Accepted or not name.text().strip():return
  return {'type':'quality','_auto_config_v':1,'_shared_crf_mode':bool(original.get('_shared_crf_mode')),'_profile_name':name.text().strip(),'encoder':enc.currentText(),'preset':preset.currentText(),'min_vmaf':v.value(),'max_encoded_percent':size.value(),'_auto_policy':{'require_smaller':True,'version':2,'resolution':['source','1080p','720p'][scale.currentIndex()],'frame_rate':['source','60','30'][fps.currentIndex()],'scale':scale.currentIndex()!=0,'fps':fps.currentIndex()!=0}}
 def create(self):
  c=self.editor(self.config())
  if c:
   p=CompressionProfile(c['_profile_name'],c,'smart');self.s.save_profile(p);self.refresh(p.id);self.choose()
 def update(self):
  p=self.current()
  if not p:QMessageBox.information(self,'内置配置','内置配置不可覆盖，请使用新建/另存。');return
  c=self.editor(p.config)
  if c:p.name=c['_profile_name'];p.config=c;self.s.save_profile(p);self.refresh(p.id);self.choose()
 def rename(self):
  p=self.current()
  if not p:return
  name,ok=QInputDialog.getText(self,'改名','配置名称',text=p.name)
  if ok and name.strip():p.name=name.strip();p.config['_profile_name']=p.name;self.s.save_profile(p);self.refresh(p.id);self.choose()
 def delete(self):
  p=self.current()
  if p and QMessageBox.question(self,'删除配置','仅删除自定义配置；批次及任务冻结快照保留。')==QMessageBox.StandardButton.Yes:
   self.s.profiles.remove(p);self.s.repo.delete('profile',p.id)
   if self.s.settings.ui_preferences.get('auto_default')==p.id:self.s.settings.ui_preferences['auto_default']='daily';self.s.persist_settings()
   self.refresh();self.choose()
 def default(self):
  if self.choice.currentData()=='legacy':return
  self.s.settings.ui_preferences['auto_default']=self.choice.currentData();self.s.persist_settings();self.info.setText('默认配置已保存；现有批次与任务不变。')
