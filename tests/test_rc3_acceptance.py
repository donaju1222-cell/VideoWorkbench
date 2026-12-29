"""RC3 targeted acceptance contracts; isolated Qt, no real media operations."""
from types import SimpleNamespace
import pytest
from PySide6.QtCore import Qt,QRect,QPoint,QSize,QTimer
from PySide6.QtWidgets import QDialog
from PySide6.QtTest import QTest
from test_gui import app,window,add
from video_workbench.ui.filters import FilterDialog
from video_workbench.ui.browse_toolbar import popup_position


def test_unchanged_filter_keeps_exact_values(app):
    original={'kind':'video','min_size':1234567,'created_min':1700000123,'created_max':1700100321}
    d=FilterDialog(original);d.save();assert d.criteria==original and d.result()==QDialog.DialogCode.Accepted


def test_unchanged_ok_does_not_request_projection(window,monkeypatch):
    w=window;generation=w.proxy._generation
    monkeypatch.setattr(FilterDialog,'exec',lambda self: (self.save(),QDialog.DialogCode.Accepted)[1])
    w.advanced_filter();assert w.proxy._generation==generation


def test_projection_reenable_cannot_commit_phantom_all(window,tmp_path,monkeypatch):
    w=window;w.scheduler.stop();items=[add(w,tmp_path,f'item-{n}.mp4') for n in range(8)];w.choose_display(1)
    explicit=[items[0].id,items[3].id];w.s.select(explicit);w.restore_selection();view=w.table;original=view.setEnabled
    def enable(value):
        original(value)
        if value:view.selectAll()  # Adversarial synchronous Qt re-entry at the real boundary.
    monkeypatch.setattr(view,'setEnabled',enable);w.proxy.request_update()
    assert set(w.s.selection.selected)==set(explicit)
    assert set(w.view_selected_ids(view))==set(explicit)
    assert [w.proxy.index(n,0).data(Qt.ItemDataRole.CheckStateRole)==Qt.CheckState.Checked for n in range(w.proxy.rowCount())].count(True)==2


@pytest.mark.parametrize('screen', [QRect(0,0,1920,1080),QRect(-1280,-100,1280,1024),QRect(1920,0,1536,864)])
def test_popup_geometry_in_anchor_monitor(screen):
    top=QPoint(screen.right()-70,screen.bottom()-50);edge=top+QPoint(60,25);size=QSize(280,320);point=popup_position(top,edge,size,screen)
    assert screen.contains(QRect(point,size));assert point.x()+size.width()-1<=edge.x()


@pytest.mark.parametrize('roles',[None,('父本','待审版本')])
def test_static_defaults_smooth_and_switch_is_display_only(app,roles):
    from PySide6.QtGui import QImage
    from video_workbench.ui.static_compare import StaticCompareDialog
    settings=SimpleNamespace(ffmpeg='not-used',ffprobe='not-used')
    d=StaticCompareDialog(settings,lambda:None,lambda:False,role_labels=roles)
    try:
        assert d.sampling.currentData()=='smooth' and d.pair.sampling=='smooth'
        image=QImage(320,180,QImage.Format.Format_RGB32);image.fill(Qt.GlobalColor.red);d.pair.set_images(image,image,(320,180),(320,180),'same')
        d.pair.set_zoom(4);state=d.pair.view_state();cache=[p.item.pixmap().cacheKey() for p in d.pair.panes]
        for mode in ('auto','smooth','nearest'):
            d.sampling.setCurrentIndex(d.sampling.findData(mode));assert d.pair.sampling==mode
            assert d.pair.view_state()['center']==state['center'] and d.pair.view_state()['zoom']==state['zoom']
            assert [p.item.pixmap().cacheKey() for p in d.pair.panes]==cache
        assert d.service.generation==0
    finally:d.close();QTest.qWait(80)

def test_opt_in_timing_observes_idle_and_closes(window):
    from video_workbench.ui.browse_timing import BrowseTiming
    from time import perf_counter
    timing=BrowseTiming(window);records=[];timing.record=records.append
    try:
        timing.pending.clear();timing.last=perf_counter()-.4;timing.tick()
        assert records and records[0]['event']=='gui-heartbeat-gap' and records[0]['pending_requests']==0
        assert len(timing.samples)<=16
    finally:timing.close()
    assert not timing.watcher.is_alive()
