from PySide6.QtWidgets import QMessageBox
def run_edit(widget,service,operation):
 try:operation()
 except ValueError as exc:QMessageBox.warning(widget,'未执行',str(exc));return
 def complete(ok,text):
  service.finished.disconnect(complete)
  from shiboken6 import isValid
  if not isValid(widget):return
  (QMessageBox.information if ok else QMessageBox.warning)(widget,'记录管理',text)
 service.finished.connect(complete)
