"""Bounded publication lifecycle, failure and stable-identity contracts."""
from types import SimpleNamespace
from threading import Semaphore
import pytest
from PySide6.QtWidgets import QApplication,QWidget
from video_workbench.ui.asset_publication import AssetPublication
from video_workbench.application.background import Background
from video_workbench.domain.models import MediaAsset,ScanSession

@pytest.fixture(scope='module')
def app():return QApplication.instance() or QApplication([])

class Emit:
    def __init__(self):self.values=[]
    def emit(self,*a):self.values.append(a)

@pytest.fixture
def pub(app,monkeypatch):
    import video_workbench.ui.asset_publication as module
    clock=[10.];monkeypatch.setattr(module,'monotonic',lambda:clock[0]);parent=QWidget();calls=[];state={'ready':True,'rows':False}
    p=AssetPublication(parent,lambda:calls.append(clock[0]),lambda:state['ready'],lambda:state['rows'])
    yield p,clock,calls,state
    p.timer.stop();parent.close()

def test_first_result_and_coalescing(pub):
    p,t,c,s=pub
    p.request();assert c==[10.] and not p.pending
    s['rows']=True
    for _ in range(100):p.request()
    assert p.pending and p.timer.isActive()
    p.attempt();assert c==[10.]
    t[0]=10.1;p.request();p.attempt();assert len(c)==1
    t[0]=10.41;p.attempt();assert len(c)==2

def test_fixed_deadline_not_trailing_debounce(pub):
    p,t,c,s=pub;s['rows']=True;s['ready']=False;p.request()
    for i in range(1,15):t[0]=10+i*.1;p.request();p.attempt();assert not c
    t[0]=11.51;p.request();p.attempt();assert c==[11.51]

def test_readable_window_and_ready_gate(pub):
    p,t,c,s=pub;s['rows']=True;p.request();t[0]=10.5;p.activity(False);p.attempt();assert not c
    t[0]=10.69;p.attempt();assert len(c)==1

def test_finish_flush_close_and_late_request(pub):
    p,t,c,s=pub;s['rows']=True;p.request();p.flush();assert len(c)==1
    p.request();p.close();assert len(c)==2 and p.closed
    p.request();p.flush();p.attempt();assert len(c)==2 and not p.timer.isActive()

def test_failure_visible_pending_retry(pub):
    p,t,c,s=pub;s['rows']=True;errors=[];p.failed.connect(errors.append)
    def fail():raise ValueError('injected publication failure')
    p.publish=fail;p.request();p.flush();assert errors and p.pending and not p.timer.isActive()
    p.publish=lambda:c.append(t[0]);p.request();p.flush();assert len(c)==1 and not p.pending

def test_manual_refresh_sync_clears_pending(pub):
    p,t,c,s=pub;s['rows']=True;p.request();p.synced();p.attempt();assert not c and not p.pending

@pytest.mark.parametrize('where',('add','serialize','batch'))
def test_receive_failure_releases_gate_and_marks_partial(where):
    session=ScanSession([]);cancel=[]
    def fail(*a):raise RuntimeError(where)
    owner=SimpleNamespace(_receive_items=fail,cancel_scan=cancel.append,log_error=lambda m:None,progress=Emit(),gate=Semaphore(0),changed=Emit())
    Background.receive(owner,[], 'batch',session)
    assert owner.gate.acquire(False) and not owner.gate.acquire(False)
    assert session.import_error and session.errors and cancel==['batch'] and len(owner.changed.values)==1

def test_receive_even_database_error_remains_observable():
    def fail(*a):raise RuntimeError('writer unavailable')
    o=SimpleNamespace(_receive_items=fail,cancel_scan=lambda a:None,log_error=fail,progress=Emit(),gate=Semaphore(0),changed=Emit())
    Background.receive(o,[],'',None);assert o.gate.acquire(False) and o.progress.values

def test_finish_error_notifies_final_publication():
    def fail(*a):raise RuntimeError('finish write failed')
    o=SimpleNamespace(_finish_scan=fail,log_error=fail,progress=Emit(),scan_finished=Emit());s=ScanSession([])
    Background.finish(o,s,'');assert s.status=='扫描失败' and o.progress.values and o.scan_finished.values

def test_finish_sees_late_receive_failure():
    seen=[];s=ScanSession([]);s.import_error=True;s.status='扫描完成'
    o=SimpleNamespace(_finish_scan=lambda s,b:seen.append(s.status),scan_finished=Emit())
    Background.finish(o,s,'');assert seen==['扫描失败']

@pytest.mark.parametrize('state',('removed','changed','valid'))
def test_analysis_result_never_recreates_removed_or_changed_asset(state):
    a=MediaAsset('F:/private-test.mp4',10,20,id='a');assets={} if state=='removed' else {'a':a};saved=[]
    service=SimpleNamespace(assets=assets,transient={},batches=[],save=lambda *a:saved.append(a))
    o=SimpleNamespace(service=service,pending={'a'},kind_priority=set(),rows_changed=Emit(),metrics={'analyzed_s':0},dispatch=lambda:None)
    Background.analyzed(o,'a',{'duration':1},'thumb','',(a.path,11 if state=='changed' else 10,20))
    assert not o.pending and len(saved)==(1 if state=='valid' else 0)
    assert bool(a.metadata)==(state=='valid') and (state!='removed' or not service.assets)

def test_hidden_analysis_does_not_restart_published_projection():
    from video_workbench.ui.main_window import MainWindow
    o=SimpleNamespace(model=SimpleNamespace(rows={'published':0}))
    MainWindow.media_rows_changed(o,['not-published'])


def test_projection_does_not_persist_ancestor_disabled_state(app):
    from PySide6.QtWidgets import QListView
    from video_workbench.ui.main_window import MainWindow
    parent=QWidget();views=[QListView(parent) for _ in range(4)]
    from PySide6.QtGui import QStandardItemModel
    proxy=QStandardItemModel();proxy.independent=False;views[0].setModel(proxy)
    o=SimpleNamespace(wall=views[0],table=views[1],screening=SimpleNamespace(list=views[2],wall=views[3]),proxy=object(),_projection_state={},restoring=False)
    parent.setEnabled(False)
    MainWindow.projection_busy(o,proxy,True);MainWindow.projection_busy(o,proxy,False)
    parent.setEnabled(True)
    assert views[0].isEnabled()
    parent.close()


from test_gui import window

def test_close_active_import_drains_and_stops_updates(window,tmp_path,app):
    import time
    from PySide6.QtTest import QTest
    files=[]
    for n in range(160):
        p=tmp_path/f'item-{n}.txt';p.write_text('fixture',encoding='utf8');files.append(str(p))
    class Slow:
        def discover(self,roots,cancel,error):
            for path in files:
                if cancel.is_set():break
                time.sleep(.002)
                yield path
    w=window;w.background.provider=Slow();w.background.scan([str(tmp_path)]);QTest.qWait(140)
    assert w.background.active
    w.close();app.processEvents()
    assert w.background.closed and w.background.active==0 and w.publication.closed
    assert set(w.model.ids)==set(w.s.assets)
    assert w.screening.player.player.source().isEmpty() and w.single.player.player.source().isEmpty()
    count=len(w.model.ids);QTest.qWait(50);assert len(w.model.ids)==count
    w.s.repo.flush();assert len(w.s.repo.all('asset'))==len(w.s.assets)

def test_database_failure_is_visible_without_starting_analysis(window):
    w=window;old=w.s.repo.error
    try:
        w.s.repo.error='injected writer error';w.analyze_visible()
        assert '数据库写入失败' in w.statusBar().currentMessage()
    finally:w.s.repo.error=old


def test_model_failure_restores_input_guard():
    from video_workbench.ui.main_window import MainWindow
    def fail():raise RuntimeError('injected model failure')
    w=SimpleNamespace(restoring=False,model=SimpleNamespace(refresh=fail))
    with pytest.raises(RuntimeError):MainWindow.refresh_model(w)
    assert not w.restoring


def test_cache_producer_backpressure_keeps_deadlines_and_safety(pub):
    p,t,c,s=pub
    assert p.accepts_more(0) and p.accepts_more(1999) and not p.accepts_more(2000)
    s['ready']=False;assert not p.accepts_more(0)
    s['ready']=True;s['rows']=True;p.request();assert p.pending
    assert not p.accepts_more(2000) and not c
    t[0]+=p.interval+p.readable_window;p.attempt();assert len(c)==1 and not p.pending
    p.close();assert not p.accepts_more(0)


def test_small_cache_keeps_existing_production_rate(pub):
    p,t,c,s=pub;s['ready']=False
    assert p.accepts_more(5000,known_rows=5000)
    assert not p.accepts_more(5000,known_rows=20000)
    p.close();assert not p.accepts_more(0,known_rows=1000)
