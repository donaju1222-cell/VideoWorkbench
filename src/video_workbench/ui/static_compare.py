"""One static comparison session; frame service is asynchronous and widget-independent."""
from pathlib import Path
from fractions import Fraction
from dataclasses import replace
from concurrent.futures import CancelledError
import weakref
from PySide6.QtCore import Qt,QObject,Signal,QTimer,QThreadPool
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QDialog,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QComboBox,QToolButton,QWidget,QScrollArea,QSizePolicy
from shiboken6 import isValid
from video_workbench.ui.image_pair import ImagePair
from video_workbench.ui.control_layout import ControlFlow
from video_workbench.ui.visual import role
from video_workbench.adapters.vidcoder import Call
from video_workbench.adapters.frame_decode import NoNeighbor
from video_workbench.application.frame_match import FrameCompareService
from video_workbench.infrastructure.media_reads import identity

class ResultBridge(QObject):completed=Signal(int,object,object)

class StaticCompareDialog(QDialog):
    def __init__(self,settings,request_builder,context_valid,parent=None,*,role_labels=None,context_note=''):
        super().__init__(parent);self.setWindowFlags(Qt.WindowType.Dialog|Qt.WindowType.WindowMinMaxButtonsHint|Qt.WindowType.WindowCloseButtonHint);self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose);self.setWindowModality(Qt.WindowModality.WindowModal);self.setWindowTitle('静态画质比较 · SDR参考');self.resize(1120,760)
        self.role_labels=tuple(role_labels or ('参考','压缩'));self.header_labels=tuple(role_labels or ('参考素材（本次编码输入）','压缩预览'));self.context_note=context_note
        self.service=FrameCompareService(settings.ffmpeg,settings.ffprobe);self.context_valid=context_valid;self.disposed=False;self.invalidated=False;self.busy=True;self.result=None;self.request=None;self.serial=0;self.last_identity_check=0
        self.destroyed.connect(lambda obj=None,service=self.service:service.close(wait=False))
        layout=QVBoxLayout(self);layout.setContentsMargins(12,12,12,12);layout.setSpacing(8)
        heading=role(QLabel('静态画质比较'),'heading');layout.addWidget(heading)
        self.header=role(QLabel('正在冻结媒体身份…'),'muted');self.header.setWordWrap(True);self.header.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred);layout.addWidget(self.header)
        self.pair=ImagePair(self)
        zoom_row=ControlFlow();layout.addLayout(zoom_row)
        self.fit_button=QPushButton('适配 / 重置');self.zoom_two=QPushButton('2×');self.zoom_four=QPushButton('4×');self.zoom_label=QLabel('相对适配 1.00×');self.sampling=QComboBox()
        for text,value in [('自动','auto'),('始终平滑','smooth'),('像素边缘','nearest')]:self.sampling.addItem(text,value)
        self.sampling.setToolTip('自动：缩小时平滑，达到原生像素尺度附近时最近邻（含DPR）。始终平滑：所有倍率均平滑。像素边缘：始终最近邻。仅影响显示采样。')
        self.zoom_label.setToolTip('1–16×，相对于适配窗口；不是原生像素100%。')
        for button in (self.fit_button,self.zoom_two,self.zoom_four):button.setAutoDefault(False);zoom_row.addWidget(button)
        zoom_row.addWidget(self.zoom_label);zoom_row.addWidget(self.sampling)
        self.fit_button.clicked.connect(self.pair.reset);self.zoom_two.clicked.connect(lambda:self.pair.set_zoom(2));self.zoom_four.clicked.connect(lambda:self.pair.set_zoom(4));self.sampling.currentIndexChanged.connect(lambda i:self.pair.set_sampling(self.sampling.itemData(i)))
        self.sampling.setCurrentIndex(self.sampling.findData('smooth'))
        self.pair.view_changed.connect(lambda state:self.zoom_label.setText(f"相对适配 {state['zoom']:.2f}×"));self.view_notice='';self.pair.geometry_reset.connect(self.view_reset)
        layout.addWidget(self.pair,1);self.zoom_controls(False)
        self.status=role(QLabel('正在准备，动态比较已暂停；解码后显示完整分辨率画面。'),'summary');self.status.setWordWrap(True);layout.addWidget(self.status)
        caution=role(QLabel('匹配不证明编码来源 · 未知裁剪时位置仅近似 · SDR参考，HDR/10bit未校准'),'muted');caution.setWordWrap(True);layout.addWidget(caution)
        self.details_toggle=QToolButton();self.details_toggle.setText('帧与匹配详情');self.details_toggle.setCheckable(True);self.details_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon);self.details_toggle.setArrowType(Qt.ArrowType.RightArrow)
        layout.addWidget(self.details_toggle,0,Qt.AlignmentFlag.AlignLeft)
        self.details=QScrollArea();self.details.setWidgetResizable(True);self.details.setMaximumHeight(130);self.details.setMinimumHeight(70);self.details.hide()
        details_body=QWidget();details_layout=QVBoxLayout(details_body);details_layout.setContentsMargins(6,4,6,4)
        self.times=QLabel('等待提取真实显示帧');self.times.setWordWrap(True);self.times.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse);details_layout.addWidget(self.times)
        self.match_details=role(QLabel(''),'muted');self.match_details.setWordWrap(True);details_layout.addWidget(self.match_details);self.details.setWidget(details_body);layout.addWidget(self.details)
        self.details_toggle.toggled.connect(self.show_details)
        row=QHBoxLayout();layout.addLayout(row);self.previous=QPushButton('上一帧');self.next=QPushButton('下一帧');self.close_button=QPushButton('关闭');row.addWidget(self.previous);row.addWidget(self.next);row.addStretch();row.addWidget(self.close_button)
        for b in (self.previous,self.next,self.close_button):b.setAutoDefault(False)
        self.previous.setEnabled(False);self.next.setEnabled(False);self.previous.clicked.connect(lambda:self.navigate(-1));self.next.clicked.connect(lambda:self.navigate(1));self.close_button.clicked.connect(self.reject)
        self.bridge=ResultBridge(self);self.bridge.completed.connect(self.received,Qt.ConnectionType.QueuedConnection)
        self.monitor=QTimer(self);self.monitor.setInterval(150);self.monitor.timeout.connect(self.check_context);self.monitor.start()
        self.preparer=Call(lambda:{'request':request_builder()});self.preparer.signals.done.connect(self.prepared);QThreadPool.globalInstance().start(self.preparer)
    def show_details(self,visible):
        self.details.setVisible(visible);self.details_toggle.setArrowType(Qt.ArrowType.DownArrow if visible else Qt.ArrowType.RightArrow)
    def prepared(self,data):
        if self.disposed:return
        if data.get('error'):self.failure(data['error']);return
        if not self.context_valid():self.invalidate('比较对象已变化');return
        self.request=data['request'];self.header.setText(self.header_labels[0]+'：'+Path(self.request.reference.path).name+'\n'+self.header_labels[1]+'：'+Path(self.request.target.path).name+('\n'+self.context_note if self.context_note else ''));self.header.setToolTip(self.request.reference.path+'\n'+self.request.target.path);self.submit(self.request)
    def submit(self,request):
        if self.disposed or self.invalidated:return
        self.busy=True;self.previous.setEnabled(False);self.next.setEnabled(False);self.status.setText('正在解码与匹配…'+(' 当前仍显示上一对画面。' if self.result else ''))
        self.serial+=1;serial=self.serial;job=self.service.submit(request);bridge_ref=weakref.ref(self.bridge)
        def done(future):
            # Called on completion only; never waits for an unfinished future on GUI.
            try:value=future.result();error=None
            except Exception as exc:value=None;error=exc
            bridge=bridge_ref()
            if bridge is not None and isValid(bridge):
                try:bridge.completed.emit(serial,value,error)
                except RuntimeError:pass
        job.future.add_done_callback(done)
    def identities_valid(self):
        if not self.request:return True
        try:return all(identity(spec.path)==spec.expected_identity for spec in (self.request.reference,self.request.target))
        except OSError:return False
    def check_context(self):
        if self.disposed or self.invalidated:return
        if not self.context_valid():self.invalidate('比较对象、预览或文件操作状态已变化');return
        import time
        if time.monotonic()-self.last_identity_check>.5:
            self.last_identity_check=time.monotonic()
            if not self.identities_valid():self.invalidate('媒体文件已失效或身份发生变化')
    def received(self,serial,value,error):
        if self.disposed or self.invalidated or serial!=self.serial:return
        if not self.context_valid() or not self.identities_valid():self.invalidate('对象或文件身份已变化，未显示旧结果');return
        if error is not None:
            self.busy=False
            if isinstance(error,CancelledError):return
            if isinstance(error,NoNeighbor) and self.result:
                self.previous.setEnabled(self.last_direction>0);self.next.setEnabled(self.last_direction<0);self.status.setText(str(error));return
            self.failure(str(error));return
        if not self.service.is_current(value) or value['context_token']!=self.request.context_token:return
        try:
            frames=value['frames'];a,b=frames['reference'],frames['target'];left=QImage.fromData(a['png']);right=QImage.fromData(b['png'])
            if left.isNull() or right.isNull():raise ValueError('完整PNG解码失败')
            if self.disposed or not self.context_valid() or not self.identities_valid() or not self.service.is_current(value):
                self.invalidate('绘制前身份或会话校验失败');return
            comparison_key=tuple((role,tuple(sorted(frames[role]['identity'].items())),frames[role]['locator'].stream_index,str(frames[role]['stream'].get('side_data_list',[]))) for role in ('reference','target'))
            self.view_notice='';self.pair.set_images(left,right,a['display_size'],b['display_size'],comparison_key=comparison_key)
        except (ValueError,MemoryError) as exc:self.failure(str(exc));return
        self.result=value;self.busy=False;self.zoom_controls(True);self.previous.setEnabled(True);self.next.setEnabled(True)
        labels=[]
        for label,role in zip(self.role_labels,('reference','target')):
            f=frames[role];loc=f['locator'];w,h=f['pixel_size'];labels.append(f'{label} PTS {float(loc.seconds):.6f}s（{loc.pts} × {loc.time_base}），{w}×{h}')
            self.pair.titles[0 if role=='reference' else 1].setText(label+' · '+Path(f['identity']['path']).name)
        self.times.setText('\n'.join(labels)+'\n按目标显示时间区间定位；非mpv单侧实时帧回执。')
        match=value['match'];names={'high-content-match':'高可信内容匹配','approximate':'近似匹配','unreliable':'无法可靠匹配'}
        self.status.setText(f"{names[match['state']]} · {self.role_labels[0]} {float(a['locator'].seconds):.6f}s / {self.role_labels[1]} {float(b['locator'].seconds):.6f}s")
        self.match_details.setText(f"NCC {match['best_ncc']:.6f} · 内容时间差 {match['delta_seconds']*1000:+.3f}ms\n"+' '.join(match['notes'])+' 按完整画幅归一化同步；未知裁剪时不保证同一物体位置。SDR静态视觉参考；HDR/10bit色彩未校准。'+self.view_notice)
    def zoom_controls(self,enabled):
        for control in (self.fit_button,self.zoom_two,self.zoom_four,self.sampling):control.setEnabled(enabled)
    def view_reset(self,text):self.view_notice=text
    def navigate(self,direction):
        if self.busy or self.disposed or self.invalidated or self.result is None:return
        if not self.context_valid() or not self.identities_valid():self.invalidate('对象或文件身份已变化');return
        frame=self.result['frames']['target'];loc=frame['locator'];position=float(loc.seconds-Fraction(frame['stream']['start_time'])-Fraction(str(self.request.target_start)));self.last_direction=direction
        request=replace(self.request,position=position,target_locator=loc,direction=direction);self.submit(request)
    def failure(self,text):
        self.busy=False;self.status.setText('未更新画面：'+text)
        self.previous.setEnabled(self.result is not None);self.next.setEnabled(self.result is not None)
    def invalidate(self,text):
        self.invalidated=True;self.serial+=1;self.service.close(wait=False);self.result=None;self.pair.clear();self.zoom_controls(False);self.previous.setEnabled(False);self.next.setEnabled(False);self.times.setText('当前比较对象已失效');self.status.setText('静态会话已失效：'+text+'。请关闭后重新打开。')
    def shutdown(self):
        if self.disposed:return
        self.disposed=True;self.serial+=1;self.monitor.stop();self.service.close(wait=False);self.result=None;self.pair.clear();self.zoom_controls(False)
    def done(self,result):self.shutdown();super().done(result)
    def closeEvent(self,event):self.shutdown();super().closeEvent(event)
