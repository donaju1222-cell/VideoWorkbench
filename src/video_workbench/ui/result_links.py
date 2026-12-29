from pathlib import Path
from PySide6.QtWidgets import QMessageBox
from PySide6.QtGui import QDesktopServices
from PySide6.QtCore import QUrl
def open_result(parent,path,folder=False):
 if not path or not Path(path).is_file():QMessageBox.warning(parent,'结果不可用','结果文件已不存在或未记录有效发布路径：'+str(path or '未知'));return
 try:
  if not folder and hasattr(parent,'s'):
   from video_workbench.domain.models import normalize
   expected=next((v['identity'] for v in parent.s.families.versions.values() if normalize(v['path'])==normalize(path)),None)
   parent.s.validate_path(path,expected)
  QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).parent if folder else Path(path))))
 except (OSError,ValueError) as exc:QMessageBox.warning(parent,'文件已变化',str(exc))
def media_summary(row):
 m=row.get('metadata',{});size=row.get('size');amount=f'{size/1048576:.2f} MiB' if isinstance(size,(int,float)) else '大小未知'
 status=('历史记录已移除' if row.get('history_removed') else '无可核实任务记录') if not row.get('jobs') else ' / '.join(j.status for j in row['jobs'])
 return f"{amount} · {m.get('duration','未知')}秒 · {m.get('width','?')}×{m.get('height','?')} · {m.get('fps','未知')}fps · {m.get('codec','编码未知')} · {status}"
