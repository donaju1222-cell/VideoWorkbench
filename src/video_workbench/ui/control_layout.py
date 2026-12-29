"""Natural-width player controls; wrap at available width without stretching buttons."""
from PySide6.QtCore import Qt,QRect,QSize
from PySide6.QtWidgets import QLayout

class ControlFlow(QLayout):
    def __init__(self,parent=None):
        super().__init__(parent);self.items=[];self.setContentsMargins(0,0,0,0);self.setSpacing(6)
    def __del__(self):
        while self.takeAt(0) is not None:pass
    def addItem(self,item):self.items.append(item)
    def count(self):return len(self.items)
    def itemAt(self,index):return self.items[index] if 0<=index<len(self.items) else None
    def takeAt(self,index):return self.items.pop(index) if 0<=index<len(self.items) else None
    def expandingDirections(self):return Qt.Orientation.Horizontal
    def hasHeightForWidth(self):return True
    def heightForWidth(self,width):return self.arrange(QRect(0,0,width,0),False)
    def setGeometry(self,rect):super().setGeometry(rect);self.arrange(rect,True)
    def minimumSize(self):
        size=QSize()
        for item in self.items:
            if not item.isEmpty():size=size.expandedTo(item.sizeHint())
        return size
    def sizeHint(self):
        visible=[i.sizeHint() for i in self.items if not i.isEmpty()]
        return QSize(sum(s.width() for s in visible)+max(0,len(visible)-1)*self.spacing(),max((s.height() for s in visible),default=0))
    def arrange(self,rect,apply):
        # One layout owns all positions; unused horizontal space remains blank.
        lines=[];line=[];width=0
        for item in self.items:
            if item.isEmpty():continue
            size=item.sizeHint();gap=self.spacing() if line else 0
            if line and width+gap+size.width()>rect.width():
                lines.append(line);line=[];width=0;gap=0
            line.append((item,size));width+=gap+size.width()
        if line:lines.append(line)
        y=rect.y()
        for line in lines:
            height=max(size.height() for item,size in line);x=rect.x()
            for item,size in line:
                if apply:item.setGeometry(QRect(x,y+(height-size.height())//2,size.width(),size.height()))
                x+=size.width()+self.spacing()
            y+=height+self.spacing()
        return y-rect.y()-(self.spacing() if lines else 0)
