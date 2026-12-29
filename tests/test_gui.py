import os
import time
from pathlib import Path
import pytest
from PySide6.QtWidgets import QApplication,QMessageBox
from PySide6.QtCore import Qt,QUrl,QMimeData,QPoint,QPointF
from PySide6.QtGui import QDropEvent,QDragEnterEvent
from PySide6.QtTest import QTest
from video_workbench.domain.models import MediaAsset,PreviewState
from video_workbench.infrastructure.storage import Repository
from video_workbench.application.workbench import Workbench
from video_workbench.ui.main_window import MainWindow

@pytest.fixture(scope='session')
def app():
    application=QApplication.instance() or QApplication([]);yield application

@pytest.fixture
def window(app,tmp_path,monkeypatch):
    # These tests use placeholder bytes and exercise workspace state, not encoding.
    monkeypatch.setattr('video_workbench.application.capabilities.Capabilities.reason',lambda self,config:'')
    # Native execution has separate real-media integration coverage. This fixture
    # uses invalid placeholder bytes: catalog is a recorded real private response.
    import json,copy
    catalog=json.loads((Path(__file__).parent/'fixtures/native_catalog.json').read_text(encoding='utf8'))
    def native_fixture(self,request):
        if request.get('Op')=='catalog':return copy.deepcopy(catalog)
        if request.get('Op')=='shutdown':return {'shutdown':True}
        raise AssertionError('Placeholder GUI test attempted native execution: '+str(request.get('Op')))
    monkeypatch.setattr('video_workbench.adapters.vidcoder.HostClient.invoke',native_fixture)
    repo=Repository(tmp_path/'state');s=Workbench(repo);s.settings.ffmpeg='nonexistent';s.settings.ffprobe='nonexistent';w=MainWindow(s);w.s.encoding.paused=True;w.s.encoding.timer.stop();w.show();QTest.qWait(100);yield w
    # Placeholder media tests never dispatch real encoding. Permit only teardown's
    # explicit close confirmation for tests that deliberately save running states.
    deadline=time.monotonic()+8
    while (s.families.busy or s.edits.busy) and time.monotonic()<deadline:
        app.processEvents();time.sleep(.01)
    assert not s.families.busy and not s.edits.busy,'Unacknowledged isolated metadata operation'
    monkeypatch.setattr(QMessageBox,'question',lambda *args,**kwargs:QMessageBox.StandardButton.Yes)
    w.close();app.processEvents();repo.close()
    # Destroy closed Qt trees so later theme/layout tests do not restyle leaked fixtures.
    if app.workbench_theme.root is w:app.workbench_theme.root=None
    import shiboken6
    shiboken6.delete(w);app.processEvents()

def add(window,tmp_path,name='a.mp4'):
    p=tmp_path/name;p.write_bytes(b'fixture');a=window.s.add(MediaAsset.from_path(str(p)));a.status='测试记录';window.refresh_model();return a

def wait_until(app,condition,seconds=8):
    end=time.monotonic()+seconds
    while not condition() and time.monotonic()<end:QTest.qWait(20)
    assert condition()

def test_click_lock_views_drafts(window,tmp_path,app):
    a=add(window,tmp_path);b=add(window,tmp_path,'b.mp4')
    rect=window.wall.visualRect(window.proxy.index(0,0));QTest.mouseClick(window.wall.viewport(),Qt.MouseButton.LeftButton,pos=rect.center());assert window.s.selection.locked==a.id
    window.panel.controls['quality'].setValue(19);assert window.s.session(a.id).draft['quality']==19
    QTest.mouseClick(window.wall.viewport(),Qt.MouseButton.LeftButton,pos=rect.center());assert window.s.selection.locked is None
    window.set_view(1);window.set_view(2);window.set_view(0);assert window.s.session(a.id).draft['quality']==19;assert window.s.selection.current==a.id
    window.click(window.proxy.index(1,0));assert window.panel.controls['quality'].value()==23
    window.click(window.proxy.index(0,0));QTest.mouseClick(window.panel.apply_button,Qt.MouseButton.LeftButton);assert window.s.session(a.id).preview_state==PreviewState.UNAVAILABLE

def test_search_sort_and_filter(window,tmp_path):
    add(window,tmp_path,'z.mp4');add(window,tmp_path,'a.mp4');window.search.setText('a.mp4');window.flush_search();assert window.proxy.rowCount()==1
    window.search.clear();window.flush_search();window.proxy.sort(0,Qt.SortOrder.AscendingOrder);assert window.proxy.index(0,0).data()=='a.mp4'
    window.condition.setCurrentText('离线/错误');assert window.proxy.rowCount()==0

def test_import_drag_background_cancel(window,tmp_path,app):
    p=tmp_path/'media';p.mkdir();(p/'nested').mkdir();(p/'a.mp4').touch();(p/'nested'/'b.mkv').touch();(p/'nested'/'b.srt').touch()
    mime=QMimeData();mime.setUrls([QUrl.fromLocalFile(str(p))]);event=QDropEvent(QPointF(20,20),Qt.DropAction.CopyAction,mime,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier);window.dropEvent(event)
    wait_until(app,lambda:window.background.active==0)
    assert sum(a.kind=='video' for a in window.s.assets.values())==2;assert len(window.s.assets)==3;assert len(window.s.sidecars)==1;assert window.s.sidecars[0].candidates
    window.background.cancel.set();assert window.background.cancel.is_set()

def test_queue_and_batch_persistence(window,tmp_path,app):
    window.s.capabilities.results={'libx264':''}
    window.auto.strategy.setCurrentIndex(2)
    root=tmp_path/'batch';root.mkdir();(root/'a.mp4').touch();window.auto.add_roots([str(root)]);wait_until(app,lambda:window.background.active==0)
    assert window.s.batches[0].status=='等待确认';window.auto.batches.setCurrentRow(0);window.auto.confirm();assert window.s.batches[0].status=='已建立任务';assert len(window.s.jobs)==1
    restored=Workbench(window.s.repo);assert restored.jobs[0].source.startswith('自动批次');assert restored.jobs[0].status=='等待压缩引擎'

def test_command_ids_and_layout(window):
    assert window.actions['params.apply'].objectName()=='params.apply'
    assert len(window.actions)>=35
    window.set_grid(9);assert window.wall.grid_count==9
    window.set_view(1);window.split.setSizes([700,500]);window.set_view(0);window.set_view(1);assert '1' in window.s.settings.ratios

def test_10000_model(window,tmp_path,app):
    start=time.perf_counter()
    for i in range(10000):
        a=MediaAsset(str(tmp_path/f'clip-{i:05}.mp4'),1024,i,status='测试记录');window.s.assets[a.id]=a
    window.refresh_model();window.set_view(1);window.search.setText('09999');window.flush_search();wait_until(app,lambda:not window.proxy.busy);assert window.proxy.rowCount()==1
    elapsed=time.perf_counter()-start
    print(f'10000 records model/filter: {elapsed:.3f}s')
    assert elapsed<10

def test_disk_navigation_does_not_import(window,tmp_path):
    p=tmp_path/'browse.mp4';p.write_bytes(b'fixture')
    window.disk_select(str(p));assert len(window.s.assets)==0;assert window.current().path==str(p).lower()
    window.s.add(MediaAsset.from_path(str(p)));assert len(window.s.assets)==1;assert not window.s.transient

def test_wall_card_geometry(window,tmp_path):
    add(window,tmp_path);QTest.qWait(100)
    rect=window.wall.visualRect(window.proxy.index(0,0));assert rect.width()>190;assert rect.height()>150

def test_stale_analysis_after_relocate(window,tmp_path):
    a=add(window,tmp_path);old=(a.path,a.size,a.mtime)
    p=tmp_path/'replacement.mp4';p.write_bytes(b'different');window.s.relocate(a.id,str(p))
    window.background.analyzed(a.id,{'codec':'stale'},'old.jpg','',old)
    assert window.s.assets[a.id].metadata=={}
