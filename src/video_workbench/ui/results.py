from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog,QVBoxLayout,QLabel,QPlainTextEdit,QPushButton,QComboBox

def summary(result):
    return f"参与 {result['total']} · 成功 {result['added']} · 跳过 {result['skipped']} · 失败 {result['failed']} · 源文件变化 {result['changed']}"

def show_details(parent):
    reports=getattr(parent,'enqueue_reports',[])
    if not reports:return
    dialog=QDialog(parent);dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose);dialog.setWindowModality(Qt.WindowModality.NonModal)
    dialog.setObjectName('enqueueDetails');dialog.setWindowTitle('入队逐项结果');dialog.resize(760,430)
    layout=QVBoxLayout(dialog);choice=QComboBox();layout.addWidget(choice)
    text=QPlainTextEdit();text.setReadOnly(True);layout.addWidget(text)
    labels={'added':'成功','skipped':'跳过','failed':'失败'}
    def display(n):
        result=reports[n]
        text.setPlainText('\n\n'.join(f"{labels[i['result']]} · {i['path'] or '(素材不存在)'}\n素材 ID: {i['id']}"+(f"\n任务 ID: {i['job_id']}" if i.get('job_id') else '')+f"\n{i['reason']}" for i in result['items']) or '没有参与本次入队的视频。')
    choice.addItems([('最新操作' if n==0 else f'前 {n} 次操作')+' · '+summary(r) for n,r in enumerate(reports)])
    choice.currentIndexChanged.connect(display);display(0)
    close=QPushButton('关闭');close.clicked.connect(dialog.close);layout.addWidget(close);dialog.show()
    return dialog

def show_report(parent,result):
    parent.last_enqueue_report=result
    host=parent.window()
    host.last_enqueue_report=result
    host.enqueue_reports=([result]+getattr(host,'enqueue_reports',[]))[:20]
    if hasattr(host,'notify_enqueue_result'):host.notify_enqueue_result(result)
    if getattr(host,'channel','dev')=='dev':return show_details(host)
