from types import SimpleNamespace
import pytest
from PySide6.QtCore import Qt,QSize,QRect
from PySide6.QtGui import QImage,QIcon,QColor,QPainter,QPixmap
from PySide6.QtWidgets import QListView,QWidget,QStyleOptionViewItem,QStyle,QStyledItemDelegate
from test_gui import app,window,add,wait_until
from video_workbench.domain.models import MediaAsset
from video_workbench.ui.assets import AssetModel,AssetFilter
from video_workbench.ui.thumbnail_delegate import AssetThumbnailDelegate

@pytest.fixture
def scene(app,tmp_path):
    path=tmp_path/'thumb.png';picture=QImage(96,64,QImage.Format.Format_RGB32);picture.fill(QColor('red'));assert picture.save(str(path))
    a=MediaAsset(str(path),1,1,kind='image',status='分析完成',thumbnail=str(path))
    s=SimpleNamespace(assets={a.id:a},selection=SimpleNamespace(selected=[],current=None,locked=None),states=lambda k:{'未入队'})
    m=AssetModel(s);p=AssetFilter();p.setSourceModel(m);p.sort_by_option(9)
    parent=QWidget();view=QListView(parent);view.setIconSize(QSize(64,40));view.setModel(p);delegate=AssetThumbnailDelegate(view);view.setItemDelegate(delegate)
    yield a,m,p,parent,view,delegate
    p.stop_requests();parent.close()

def render(view,delegate,index,dpr,enabled=False,selected=False,opened=False):
    option=QStyleOptionViewItem();view.initViewItemOption(option);option.widget=view;option.rect=QRect(0,0,180,64)
    option.state=option.state|QStyle.StateFlag.State_Enabled if enabled else option.state & ~QStyle.StateFlag.State_Enabled
    if selected:option.state|=QStyle.StateFlag.State_Selected
    if opened:option.state|=QStyle.StateFlag.State_Open
    styled=QStyleOptionViewItem(option);delegate.initStyleOption(styled,index)
    rect=view.style().subElementRect(QStyle.SubElement.SE_ItemViewItemDecoration,styled,view)
    picture=QImage(round(180*dpr),round(64*dpr),QImage.Format.Format_ARGB32_Premultiplied);picture.setDevicePixelRatio(dpr);picture.fill(Qt.GlobalColor.transparent)
    painter=QPainter(picture);delegate.paint(painter,option,index);painter.end()
    physical=QRect(round(rect.x()*dpr),round(rect.y()*dpr),round(rect.width()*dpr),round(rect.height()*dpr))
    return picture,picture.copy(physical),physical

@pytest.mark.parametrize('dpr',(1.,1.25))
@pytest.mark.parametrize('selected',(False,True))
@pytest.mark.parametrize('opened',(False,True))
def test_only_busy_thumbnail_uses_native_enabled_pixels(scene,dpr,selected,opened):
    a,m,p,parent,v,d=scene;idx=p.index(0,0);original=idx.data(Qt.ItemDataRole.DecorationRole);key=original.cacheKey()
    blue=QPixmap(96,64);blue.fill(QColor('blue'));original.addPixmap(blue,QIcon.Mode.Selected,QIcon.State.Off);m.icons[a.thumbnail]=original;key=original.cacheKey()
    native=QStyledItemDelegate(v);v.setEnabled(True);_,expected,_=render(v,native,idx,dpr,True,selected,opened)
    v._projection_busy_thumbnails=True;v.setEnabled(False);busy_full,busy,rect=render(v,d,idx,dpr,False,selected,opened)
    disabled_full,disabled,_=render(v,native,idx,dpr,False,selected,opened)
    assert busy==expected and busy!=disabled and not v.isEnabled()
    assert all(busy_full.pixel(x,y)==disabled_full.pixel(x,y) for y in range(busy_full.height()) for x in range(busy_full.width()) if not rect.contains(x,y))
    assert original.cacheKey()==key
    # Painting is stateless: it must not add thumbnail-sized pixel caches.
    assert not hasattr(d,'_busy_icons')

@pytest.mark.parametrize('reason',('ordinary','parent','item','offline','recycled'))
def test_real_unavailability_keeps_native_disabled_paint(scene,monkeypatch,reason):
    a,m,p,parent,v,d=scene;idx=p.index(0,0);v._projection_busy_thumbnails=reason!='ordinary';v.setEnabled(False)
    if reason=='parent':parent.setEnabled(False)
    if reason=='item':monkeypatch.setattr(m,'flags',lambda i:Qt.ItemFlag.ItemIsSelectable)
    if reason=='offline':a.status='源文件离线'
    if reason=='recycled':a.status='已回收'
    actual,_,_=render(v,d,idx,1.);expected,_,_=render(v,QStyledItemDelegate(v),idx,1.)
    assert actual==expected

def test_busy_input_stays_disabled_and_marker_cleans(window,tmp_path,app):
    from PySide6.QtTest import QTest
    w=window;assets=[add(w,tmp_path,n) for n in ('b.mp4','a.mp4')];w.choose_work(1);w.choose_display(1)
    p=w.screening.proxy;wait_until(app,lambda:not p.busy);v=w.screening.list;idx=p.index(0,0);v.setCurrentIndex(idx);v.selectionModel().select(idx,__import__('PySide6.QtCore',fromlist=['QItemSelectionModel']).QItemSelectionModel.SelectionFlag.ClearAndSelect)
    before=w.view_selected_ids(v);p.set_busy(True)
    assert not v.isEnabled() and v.selectionModel().signalsBlocked() and v._projection_busy_thumbnails
    QTest.mouseClick(v.viewport(),Qt.MouseButton.LeftButton,pos=v.visualRect(p.index(1,0)).center())
    QTest.keyClick(v,Qt.Key.Key_Down)
    assert w.view_selected_ids(v)==before
    # Existing window Ctrl+A may change temporary Qt selection; busy target getters
    # and the original restoration remain the safety boundary (baseline-tested).
    QTest.keyClick(v,Qt.Key.Key_A,Qt.KeyboardModifier.ControlModifier)
    assert w.selected_paths()==[]
    QTest.keyClick(w,Qt.Key.Key_Delete)
    p.set_busy(False)
    assert v.isEnabled() and not v.selectionModel().signalsBlocked() and not v._projection_busy_thumbnails
    assert w.view_selected_ids(v)==before
    v.setEnabled(False);p.set_busy(True);assert not v._projection_busy_thumbnails
    p.set_busy(False);assert not v.isEnabled() and not v._projection_busy_thumbnails
    v.setEnabled(True);p.set_busy(True);w.close()
    assert all(not getattr(x,'_projection_busy_thumbnails',False) for x in (w.wall,w.table,w.screening.list,w.screening.wall))


def test_projection_failure_cleans_visual_marker(window,tmp_path,app):
    w=window;a=add(w,tmp_path,'failure.mp4');w.choose_work(1);w.choose_display(1);p=w.screening.proxy
    wait_until(app,lambda:not p.busy);errors=[];p.failed.connect(errors.append)
    a.metadata={'duration':None};w.model.refresh([a.id]);p.criteria={'duration_min':1};p.invalidateFilter()
    wait_until(app,lambda:not p.busy)
    assert errors and w.screening.list.isEnabled() and not w.screening.list._projection_busy_thumbnails
    p.criteria={};p.invalidateFilter();wait_until(app,lambda:not p.busy)
    assert p.rowCount()==1


def test_cancel_and_close_real_import_clean_visual_markers(window,tmp_path,app):
    import time
    from video_workbench.domain.models import MediaAsset
    w=window
    for n in range(1500):
        a=MediaAsset(str(tmp_path/f'indexed-{n}.png'),1,n,kind='image',status='分析完成',metadata={'width':96,'height':64});w.s.add(a)
    w.choose_work(1);w.choose_display(1);w.refresh_model()
    files=[]
    for n in range(500):
        f=tmp_path/f'new-{n}.txt';f.write_text('private');files.append(str(f))
    class Slow:
        def discover(self,roots,cancel,error):
            for path in files:
                if cancel.is_set():break
                time.sleep(.003);yield path
    w.background.provider=Slow();w.background.scan([str(tmp_path)]);w.background.cancel_scan()
    wait_until(app,lambda:not w.background.active and not any(p.busy for p in (w.wall_proxy,w.list_proxy,w.screening.proxy)))
    assert not any(getattr(v,'_projection_busy_thumbnails',False) for v in (w.wall,w.table,w.screening.list,w.screening.wall))
    # Busy can now finish inside one <20ms polling interval. Observe the exact
    # same active+busy invariant at its real Qt signal, without slowing the view.
    observed=[]
    def capture(value):
        if value and w.background.active:
            assert w.background.active and w.screening.proxy.busy
            observed.append(True)
    w.screening.proxy.busy_changed.connect(capture)
    w.background.scan([str(tmp_path)])
    wait_until(app,lambda:bool(observed))
    w.close();app.processEvents()
    assert w.background.active==0 and w.publication.closed
    assert not any(getattr(v,'_projection_busy_thumbnails',False) for v in (w.wall,w.table,w.screening.list,w.screening.wall))
    w.s.repo.flush();assert len(w.s.repo.all('asset'))==len(w.s.assets)==len(w.model.ids)


def test_wall_retains_its_existing_custom_painter(scene,app):
    from video_workbench.ui.assets import Wall,WallDelegate
    a,m,p,parent,v,d=scene;wall=Wall();wall.setModel(p);wall.resize(500,350);wall.show();app.processEvents()
    assert isinstance(wall.itemDelegate(),WallDelegate)
    normal=wall.viewport().grab().toImage();wall._projection_busy_thumbnails=True;wall.setEnabled(False);app.processEvents();busy=wall.viewport().grab().toImage()
    # Sample the middle of the original full-colour thumbnail, not focus/border pixels.
    rect=wall.visualRect(p.index(0,0));point=rect.center();point.setY(rect.top()+40)
    assert normal.pixelColor(point).red()>normal.pixelColor(point).blue()*2
    assert normal.pixelColor(point)==busy.pixelColor(point)
    wall.close()


def test_actual_table_keeps_location_delegate_and_busy_support(window):
    from video_workbench.ui.asset_navigation import LocatedRowDelegate
    assert isinstance(window.table.itemDelegate(),LocatedRowDelegate)
    assert isinstance(window.table.itemDelegate(),AssetThumbnailDelegate)
    assert isinstance(window.screening.list.itemDelegate(),AssetThumbnailDelegate)


def test_located_row_border_survives_busy_render(window,tmp_path,app):
    from video_workbench.ui.visual import colors
    w=window;a=add(w,tmp_path,'located.mp4');thumb=tmp_path/'located.png';im=QImage(96,64,QImage.Format.Format_RGB32);im.fill(QColor('red'));assert im.save(str(thumb));a.thumbnail=str(thumb);w.model.refresh([a.id])
    w.choose_work(0);w.choose_display(1);p=w.list_proxy;wait_until(app,lambda:not p.busy);v=w.table;v.clearSelection();v.setProperty('locatedAsset',a.id)
    index=p.mapFromSource(w.model.index(w.model.rows[a.id],0));rect=v.visualRect(index);expected=QColor(colors(v)['accent'])
    def border():
        image=v.viewport().grab().toImage();dpr=image.devicePixelRatio();return image.pixelColor(round((rect.x()+15)*dpr),round((rect.y()+1)*dpr))
    assert border()==expected
    p.set_busy(True);assert not v.isEnabled() and v._projection_busy_thumbnails and border()==expected
    p.set_busy(False);assert border()==expected and not v._projection_busy_thumbnails


def test_busy_preserves_native_checkbox_text_geometry(scene):
    a,m,p,parent,v,d=scene;a.kind='video';idx=p.index(0,0);v._projection_busy_thumbnails=True;v.setEnabled(False)
    actual,_,rect=render(v,d,idx,1.25);native,_,_=render(v,QStyledItemDelegate(v),idx,1.25)
    assert all(actual.pixel(x,y)==native.pixel(x,y) for y in range(actual.height()) for x in range(actual.width()) if not rect.contains(x,y))


def test_close_on_actual_busy_signal_preserves_import_and_visual_state(window,tmp_path,app):
    from PySide6.QtCore import QTimer
    from video_workbench.domain.models import MediaAsset
    w=window
    for n in range(1500):w.s.add(MediaAsset(str(tmp_path/f'cached-{n}.txt'),1,n,kind='other'))
    w.choose_work(1);w.choose_display(1);w.sort_box.setCurrentIndex(9);w.refresh_model()
    wait_until(app,lambda:not any(p.busy for p in (w.wall_proxy,w.list_proxy,w.screening.proxy)))
    files=[]
    for n in range(100):
        path=tmp_path/f'new-{n}.txt';path.write_text('private');files.append(str(path))
    class Scope:
        def discover(self,roots,cancel,error):
            for path in files:
                if cancel.is_set():return
                yield path
    seen=[]
    def busy(value):
        if value and w.background.active and not seen:
            seen.append(True);w.close()
    w.screening.proxy.busy_changed.connect(busy);w.background.provider=Scope();w.background.scan([str(tmp_path)])
    wait_until(app,lambda:bool(seen) and w.publication.closed)
    assert w.background.active==0 and not any(getattr(v,'_projection_busy_thumbnails',False) for v in (w.wall,w.table,w.screening.list,w.screening.wall))
    w.s.repo.flush();assert len(w.s.repo.all('asset'))==len(w.s.assets)==len(w.model.ids)
