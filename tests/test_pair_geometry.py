import math
import pytest
from PySide6.QtCore import QPointF,Qt,QEvent
from PySide6.QtGui import QImage,QWheelEvent,QMouseEvent
from PySide6.QtWidgets import QApplication
from video_workbench.ui.image_pair import ImagePair
from video_workbench.ui.pair_geometry import ViewState,fit_regions,bounded,anchored,panned

@pytest.fixture(scope='module')
def qapp():return QApplication.instance() or QApplication([])

@pytest.fixture
def pair(qapp):
 p=ImagePair();p.resize(1100,650);p.show();qapp.processEvents();a=QImage(1080,1920,QImage.Format.Format_RGB32);a.fill(0xff44aa55);b=QImage(608,1080,QImage.Format.Format_RGB32);b.fill(0xff5577aa);p.set_images(a,b,(1080,1920),(607.5,1080),comparison_key='dog');qapp.processEvents();yield p,a,b;p.close();p.deleteLater();qapp.processEvents()

def actual_matches(p):
 a,b=[pane.visible_content() for pane in p.panes]
 assert a==pytest.approx(b,abs=1e-10)
 for pane in p.panes:
  point=pane.viewportTransform().map(pane.region.center());uv,_=pane.content_at(point)
  assert uv==pytest.approx((p.state.u,p.state.v),abs=1e-10)
  assert pane.viewportTransform().m11()==1 and pane.viewportTransform().m22()==1
 return a

def point(pane,rx=.4,ry=.65):
 r=pane.region;return pane.viewportTransform().map(QPointF(r.x()+r.width()*rx,r.y()+r.height()*ry))

def test_pure_common_field_for_different_aspects_and_resolutions():
 base,regions=fit_regions([(500,430),(470,500)],[(1080,1920),(1920,1080)])
 assert base[0]>=1 and base[1]>=1
 state=bounded(ViewState(.4,.65,4),base)
 for region,display in zip(regions,[(1080,1920),(1920,1080)]):
  image_w=region[2]*state.z/base[0];image_h=region[3]*state.z/base[1]
  assert image_w/image_h==pytest.approx(display[0]/display[1])
  assert region[2]/image_w==pytest.approx(base[0]/4)
  assert region[3]/image_h==pytest.approx(base[1]/4)

def test_sar_and_actual_viewport_coordinates(pair):
 p,a,b=pair;p.set_zoom(4);actual_matches(p)
 assert p.panes[0].pixel_size==(1080,1920);assert p.panes[1].pixel_size==(608,1080)
 assert p.panes[1].display_size==(607.5,1080)
 assert p.panes[1].item.sceneBoundingRect().width()/p.panes[1].item.sceneBoundingRect().height()==pytest.approx(9/16)

def test_pointer_anchor_roundtrip_without_pixmap_regeneration(pair):
 p,*_=pair;pane=p.panes[0];at=point(pane,.45,.55);uv,_=pane.content_at(at);keys=[x.item.pixmap().cacheKey() for x in p.panes]
 for _ in range(8):p.zoom_at(pane,at,2**.25)
 assert pane.content_at(at)[0]==pytest.approx(uv,abs=1e-10);actual_matches(p)
 for _ in range(8):p.zoom_at(pane,at,2**-.25)
 assert p.state.z==pytest.approx(1);assert (p.state.u,p.state.v)==pytest.approx((.5,.5),abs=1e-10)
 assert keys==[x.item.pixmap().cacheKey() for x in p.panes]

def test_alternating_sides_zoom_and_pan(pair):
 p,*_=pair;p.set_zoom(4);initial=p.state
 for _ in range(12):
  p.zoom_at(p.panes[0],point(p.panes[0],.4,.65),1.1);actual_matches(p)
  p.zoom_at(p.panes[1],point(p.panes[1],.4,.65),1/1.1);actual_matches(p)
  left=p.panes[0].region;right=p.panes[1].region;p.pan(p.panes[0],(8,5));actual_matches(p);p.pan(p.panes[1],(-8*right.width()/left.width(),-5*right.height()/left.height()));actual_matches(p)
 assert (p.state.u,p.state.v,p.state.z)==pytest.approx((initial.u,initial.v,initial.z),abs=1e-10)

def test_common_edges_and_zoom_limits(pair):
 p,*_=pair;p.set_zoom(999);assert p.state.z==16
 p.pan(p.panes[0],(1e6,1e6));edges=actual_matches(p);assert (p.state.u,p.state.v)==(0,0);assert edges[0]<0 and edges[1]<0
 p.pan(p.panes[1],(-1e6,-1e6));edges=actual_matches(p);assert (p.state.u,p.state.v)==(1,1);assert edges[2]>1 and edges[3]>1
 p.reset();assert p.state==ViewState();actual_matches(p)

def test_resize_and_frame_replacement_preserve_shared_state(pair,qapp):
 p,a,b=pair;p.set_zoom(4);p.pan(p.panes[1],(15,-10));state=p.state;views=[id(v) for v in p.panes]
 for w,h in [(900,560),(1400,850),(1100,650)]:p.resize(w,h);qapp.processEvents();actual_matches(p);assert p.state==state
 p.set_images(a,b,(1080,1920),(607.5,1080),comparison_key='dog');assert p.state==state;assert views==[id(v) for v in p.panes]
 saved=p.view_state();p.reset();p.restore_view_state(saved);assert p.state==state;actual_matches(p)

def test_identity_or_geometry_reset_and_sampling(pair):
 p,a,b=pair;notices=[];p.geometry_reset.connect(notices.append);p.set_zoom(4);p.set_images(a,b,(1080,1920),(607.5,1080),comparison_key='other');assert p.state==ViewState() and notices
 p.set_zoom(4);p.set_images(a,b,(1080,1920),(1080,607.5),comparison_key='other');assert p.state==ViewState()
 p.set_sampling('nearest');assert all(x.item.transformationMode()==Qt.TransformationMode.FastTransformation for x in p.panes)

def test_real_qt_wheel_and_drag_events(pair,qapp):
 p,*_=pair;pane=p.panes[1];at=point(pane,.5,.5);event=QWheelEvent(at,pane.viewport().mapToGlobal(at.toPoint()),QPointF(0,0).toPoint(),QPointF(0,480).toPoint(),Qt.MouseButton.NoButton,Qt.KeyboardModifier.NoModifier,Qt.ScrollPhase.NoScrollPhase,False)
 QApplication.sendEvent(pane.viewport(),event);assert p.state.z==pytest.approx(2);actual_matches(p)
 start=point(pane,.5,.5);end=start+QPointF(15,10)
 for event_type,pos,button,buttons in [(QEvent.Type.MouseButtonPress,start,Qt.MouseButton.LeftButton,Qt.MouseButton.LeftButton),(QEvent.Type.MouseMove,end,Qt.MouseButton.NoButton,Qt.MouseButton.LeftButton),(QEvent.Type.MouseButtonRelease,end,Qt.MouseButton.LeftButton,Qt.MouseButton.NoButton)]:
  QApplication.sendEvent(pane.viewport(),QMouseEvent(event_type,pos,pane.viewport().mapToGlobal(pos.toPoint()),button,buttons,Qt.KeyboardModifier.NoModifier))
 assert not pane.dragging;actual_matches(p)


def test_mixed_display_aspects_and_intrinsic_image_dpr(pair,qapp):
 p,a,b=pair;a.setDevicePixelRatio(2);p.set_images(a,b,(1080,1920),(1080,607.5),comparison_key='mixed');qapp.processEvents();p.set_zoom(4);actual_matches(p)
 assert p.panes[0].pixel_size==(1080,1920)
 assert p.panes[0].item.sceneBoundingRect().width()/p.panes[0].item.sceneBoundingRect().height()==pytest.approx(9/16)
 assert p.panes[1].item.sceneBoundingRect().width()/p.panes[1].item.sceneBoundingRect().height()==pytest.approx(16/9)


def test_wheel_in_letterbox_anchors_nearest_visible_content(pair):
 p,*_=pair;pane=p.panes[0];outside=QPointF(1,pane.viewport().height()/2);uv,scene=pane.content_at(outside,clamp=True)
 assert uv[0]==pytest.approx(0,abs=1e-10)
 anchor=pane.viewportTransform().map(scene);p.zoom_at(pane,outside,4)
 assert pane.content_at(anchor)[0]==pytest.approx(uv,abs=1e-10);actual_matches(p)
