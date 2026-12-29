"""Full-resolution paired images, driven by one normalized viewport state."""
import math
from PySide6.QtCore import Qt,QPointF,QRectF,Signal,QEvent
from PySide6.QtGui import QPixmap,QTransform,QPen
from PySide6.QtWidgets import QWidget,QHBoxLayout,QVBoxLayout,QLabel,QGraphicsView,QGraphicsScene,QGraphicsPixmapItem,QGraphicsRectItem,QGraphicsItem
from video_workbench.ui.pair_geometry import ViewState,fit_regions,bounded,anchored,panned,image_rect,MIN_ZOOM,MAX_ZOOM

class ImagePane(QGraphicsView):
    def __init__(self,pair):
        super().__init__(pair);self.pair=pair;self.setScene(QGraphicsScene(self));self.clip=QGraphicsRectItem();self.clip.setPen(QPen(Qt.PenStyle.NoPen));self.clip.setFlag(QGraphicsItem.GraphicsItemFlag.ItemClipsChildrenToShape);self.scene().addItem(self.clip)
        self.item=QGraphicsPixmapItem(self.clip);self.item.setShapeMode(QGraphicsPixmapItem.ShapeMode.BoundingRectShape);self.item.setCacheMode(QGraphicsItem.CacheMode.NoCache)
        self.pixel_size=(0,0);self.display_size=(0,0);self.region=QRectF();self.dragging=False;self.last_pointer=None
        self.setAlignment(Qt.AlignmentFlag.AlignLeft|Qt.AlignmentFlag.AlignTop);self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff);self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff);self.setDragMode(QGraphicsView.DragMode.NoDrag);self.setTransformationAnchor(QGraphicsView.ViewportAnchor.NoAnchor);self.viewport().setCursor(Qt.CursorShape.OpenHandCursor)
    def install_pixmap(self,pixmap,display_size):
        self.item.setPixmap(pixmap);self.pixel_size=(pixmap.width(),pixmap.height());self.display_size=tuple(display_size)
    def render_state(self,state,base,region,sampling):
        self.region=QRectF(*region);self.clip.setRect(self.region)
        # Fixed viewport canvas: no centerOn, integer scrolling or accumulated view transforms.
        self.setTransform(QTransform());self.setSceneRect(QRectF(0,0,self.viewport().width(),self.viewport().height()));self.horizontalScrollBar().setValue(0);self.verticalScrollBar().setValue(0)
        x,y,w,h=image_rect(state,base,region);raw=self.item.boundingRect();self.item.setTransform(QTransform(w/raw.width(),0,0,h/raw.height(),x,y))
        dpr=self.viewport().devicePixelRatioF();magnified=max(w*dpr/self.pixel_size[0],h*dpr/self.pixel_size[1])>=1-1e-9
        smooth=sampling=='smooth' or (sampling=='auto' and not magnified)
        self.item.setTransformationMode(Qt.TransformationMode.SmoothTransformation if smooth else Qt.TransformationMode.FastTransformation);self.viewport().update()
    def scene_point(self,point):return self.viewportTransform().inverted()[0].map(point)
    def content_at(self,point,clamp=False):
        scene=self.scene_point(point)
        if clamp:
            area=self.item.sceneBoundingRect().intersected(self.region)
            scene=QPointF(max(area.left(),min(area.right(),scene.x())),max(area.top(),min(area.bottom(),scene.y())))
        local=self.item.sceneTransform().inverted()[0].map(scene);rect=self.item.boundingRect()
        return (local.x()/rect.width(),local.y()/rect.height()),scene
    def visible_content(self):
        transform=self.viewportTransform();a,_=self.content_at(transform.map(self.region.topLeft()));b,_=self.content_at(transform.map(self.region.bottomRight()))
        return (*a,*b)
    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,'pair'):self.pair.relayout()
    def event(self,event):
        result=super().event(event)
        if event.type()==QEvent.Type.DevicePixelRatioChange and hasattr(self,'pair'):self.pair.relayout()
        return result
    def wheelEvent(self,event):
        delta=event.angleDelta().y() or event.pixelDelta().y()
        if not self.item.pixmap().isNull() and delta:self.pair.zoom_at(self,event.position(),2**(delta/480))
        event.accept()
    def mousePressEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton and not self.item.pixmap().isNull() and self.region.contains(self.scene_point(event.position())):
            self.dragging=True;self.last_pointer=event.position();self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor);event.accept();return
        super().mousePressEvent(event)
    def mouseMoveEvent(self,event):
        if self.dragging:
            delta=event.position()-self.last_pointer;self.last_pointer=event.position();self.pair.pan(self,(delta.x(),delta.y()));event.accept();return
        super().mouseMoveEvent(event)
    def mouseReleaseEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton and self.dragging:
            self.dragging=False;self.viewport().setCursor(Qt.CursorShape.OpenHandCursor);event.accept();return
        super().mouseReleaseEvent(event)
    def clear_image(self):self.item.setPixmap(QPixmap());self.pixel_size=(0,0);self.display_size=(0,0)

class ImagePair(QWidget):
    view_changed=Signal(object)
    geometry_reset=Signal(str)
    def __init__(self,parent=None):
        super().__init__(parent);self.state=ViewState();self.sampling='auto';self.signature=None;self.base=(1.,1.);self._rendering=False
        layout=QHBoxLayout(self);layout.setContentsMargins(0,0,0,0);self.panes=[];self.titles=[]
        for title in ('参考画面','目标画面'):
            column=QVBoxLayout();label=QLabel(title);label.setWordWrap(True);view=ImagePane(self);column.addWidget(label);column.addWidget(view,1);layout.addLayout(column,1);self.panes.append(view);self.titles.append(label)
    def set_images(self,left,right,left_display,right_display,comparison_key=None):
        if left.isNull() or right.isNull():raise ValueError('完整分辨率图像解码失败')
        if not all(len(size)==2 and all(math.isfinite(v) and v>0 for v in size) for size in (left_display,right_display)):raise ValueError('无效显示尺寸')
        pixmaps=(QPixmap.fromImage(left),QPixmap.fromImage(right))
        if any(p.isNull() for p in pixmaps):raise MemoryError('完整图像显示缓冲创建失败')
        signature=(comparison_key,tuple((p.width(),p.height(),p.devicePixelRatio(),tuple(size)) for p,size in zip(pixmaps,(left_display,right_display))))
        changed=self.signature is not None and signature!=self.signature
        if changed:self.state=ViewState()
        self.signature=signature
        for pane,pixmap,size in zip(self.panes,pixmaps,(left_display,right_display)):pane.install_pixmap(pixmap,size)
        self.relayout()
        if changed:self.geometry_reset.emit('比较对象或显示几何已改变，视野已重置为适配窗口。')
    def relayout(self):
        if self._rendering or len(self.panes)!=2 or any(p.item.pixmap().isNull() for p in self.panes):return
        self._rendering=True
        try:
            sizes=[(max(1,p.viewport().width()),max(1,p.viewport().height())) for p in self.panes];self.base,regions=fit_regions(sizes,[p.display_size for p in self.panes]);self.state=bounded(self.state,self.base)
            for pane,region in zip(self.panes,regions):pane.render_state(self.state,self.base,region,self.sampling)
        finally:self._rendering=False
        self.view_changed.emit(self.view_state())
    def set_zoom(self,zoom):self.state=bounded(ViewState(self.state.u,self.state.v,float(zoom)),self.base);self.relayout()
    def reset(self):self.state=ViewState();self.relayout()
    def set_sampling(self,mode):
        if mode not in ('auto','smooth','nearest'):raise ValueError('未知采样模式')
        self.sampling=mode;self.relayout()
    def zoom_at(self,pane,point,factor):
        content,scene=pane.content_at(point,clamp=True);r=pane.region
        self.state=anchored(self.state,self.base,(r.x(),r.y(),r.width(),r.height()),(scene.x(),scene.y()),content,self.state.z*factor);self.relayout()
    def pan(self,pane,delta):
        r=pane.region;self.state=panned(self.state,self.base,(r.x(),r.y(),r.width(),r.height()),delta);self.relayout()
    def view_state(self):return {'center':(self.state.u,self.state.v),'zoom':self.state.z,'mode':'relative-fit','sampling':self.sampling,'signature':self.signature}
    def restore_view_state(self,state):
        if state.get('signature')!=self.signature:self.reset();self.geometry_reset.emit('保存的视野不属于当前图像，已重置。');return
        self.sampling=state['sampling'];self.state=bounded(ViewState(*state['center'],state['zoom']),self.base);self.relayout()
    def clear(self):
        for pane in self.panes:pane.clear_image()
        self.signature=None;self.state=ViewState();self.view_changed.emit(self.view_state())
