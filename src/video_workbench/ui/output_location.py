from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget,QFormLayout,QComboBox,QLineEdit,QPushButton,QFileDialog
class OutputLocation(QWidget):
 changed=Signal(str)
 def __init__(self):
  super().__init__();f=QFormLayout(self);f.setContentsMargins(0,0,0,0);self.mode=QComboBox();self.mode.addItems(['原视频所在文件夹','指定目录']);self.path=QLineEdit();self.pick=QPushButton('选择导出目录…');f.addRow('导出位置',self.mode);f.addRow(self.path);f.addRow(self.pick);self.mode.currentIndexChanged.connect(self.emit_value);self.path.editingFinished.connect(self.emit_value);self.pick.clicked.connect(self.browse)
 def set_path(self,path):
  self.mode.blockSignals(True);self.path.setText(path);self.mode.setCurrentIndex(int(bool(path)));self.mode.blockSignals(False);self.path.setEnabled(bool(path))
 def emit_value(self):self.path.setEnabled(bool(self.mode.currentIndex()));self.changed.emit(self.path.text().strip() if self.mode.currentIndex() else '')
 def browse(self):
  path=QFileDialog.getExistingDirectory(self,'选择导出文件夹',self.path.text())
  if path:self.set_path(path);self.changed.emit(path)
