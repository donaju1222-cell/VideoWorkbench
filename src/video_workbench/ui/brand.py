"""Approved artwork and two-tone wordmark; presentation only."""
from pathlib import Path
from PySide6.QtCore import Qt,QSize,QRect,QPointF
from PySide6.QtGui import QPainter,QFont,QFontMetrics,QColor,QIcon,QPen
from PySide6.QtWidgets import QWidget
from video_workbench.ui.visual import colors

class BrandMark(QWidget):
    def __init__(self,parent=None):
        super().__init__(parent);self.setObjectName('productWordmark');self.setAccessibleName('VideoWorkbench');self.setToolTip('VideoWorkbench')
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus);self.brand_font=QFont('Segoe UI');self.brand_font.setPixelSize(16);self.brand_font.setWeight(QFont.Weight.DemiBold)
        self.icon=QIcon(str(Path(__file__).parent/'icons/app.ico'));self.setFixedSize(self.sizeHint())
    def sizeHint(self):return QSize(42+QFontMetrics(self.brand_font).horizontalAdvance('VideoWorkbench')+8,36)
    def paintEvent(self,event):
        video,blue,line=('#E9F1FF','#6AA9FF','#487EC4') if self.window().property('visualTheme')=='dark' else ('#1C2B40','#2563B8','#397ED2')
        p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing);self.icon.paint(p,QRect(6,5,24,24));p.setFont(self.brand_font)
        p.setPen(QColor(video));p.drawText(QPointF(40,23),'Video');x=40+QFontMetrics(self.brand_font).horizontalAdvance('Video')
        p.setPen(QColor(blue));p.drawText(QPointF(x,23),'Workbench');p.setPen(QPen(QColor(line),1));p.drawLine(QPointF(40,30),QPointF(92,30))
