"""RC2 projection contracts: real Qt mappings, final order and bounded request lifecycle."""
from types import SimpleNamespace
import pytest
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt,QItemSelection
from PySide6.QtTest import QTest,QAbstractItemModelTester
from video_workbench.ui.assets import AssetModel,AssetFilter
from video_workbench.ui.sort_options import folder_key,sort_spec
from video_workbench.domain.models import MediaAsset

@pytest.fixture(scope='module')
def app():return QApplication.instance() or QApplication([])

def fixture(count):
    assets={}
    for n in range(count):
        a=MediaAsset(f'F:/indexed/{n%7}/video{n}.mp4',n*13,n,id=str(n),kind='video' if n%2 else 'image',status='已索引')
        assets[a.id]=a
    s=SimpleNamespace(assets=assets,selection=SimpleNamespace(selected=[]),states=lambda key:{'未入队'})
    s.select=lambda ids:setattr(s.selection,'selected',list(ids))
    return s,AssetModel(s)

def wait(p):
    for _ in range(500):
        if not p.busy:return
        QTest.qWait(5)
    raise AssertionError('projection did not settle')

def ids(p):return [p.index(n,0).data(Qt.ItemDataRole.UserRole) for n in range(p.rowCount())]

@pytest.mark.parametrize('option',range(9))
def test_original_order_and_roundtrip(app,option):
    s,m=fixture(61);p=AssetFilter();p.setSourceModel(m);p.setFilterFixedString('');p.sort_by_option(option)
    column,order=sort_spec(option)
    # RC1 ranks include the source-row tie break; descending reverses it too.
    expected=sorted(m.ids,key=lambda k:folder_key(s.assets[k].path,k) if option==8 else (m.sort_values[k][column],m.rows[k]),reverse=order==Qt.SortOrder.DescendingOrder)
    assert ids(p)==expected
    for row,key in enumerate(expected):
        source=p.mapToSource(p.index(row,0));assert source.model() is m and source.row()==m.rows[key]
        assert p.mapFromSource(source)==p.index(row,0)
    selection=QItemSelection(p.index(0,0),p.index(3,2));mapped=p.mapSelectionToSource(selection)
    assert all(i.model() is m for i in mapped.indexes())
    assert len(p.mapSelectionFromSource(mapped).indexes())==12


def test_large_latest_request_and_source_changes(app):
    s,m=fixture(6000);p=AssetFilter();p.setSourceModel(m);p.sort_by_option(8);p.setFilterFixedString('')
    applied=[];p.updated.connect(lambda:applied.append(ids(p)))
    for kind in ('video','image','video'):p.criteria={'kind':kind};p.invalidateFilter()
    wait(p);expected=sorted((k for k,a in s.assets.items() if a.kind=='video'),key=lambda k:folder_key(s.assets[k].path,k))
    assert ids(p)==expected and len(applied)==1
    # Changed indexed metadata invalidates membership, without touching any filesystem.
    a=s.assets[expected[0]];a.kind='image';m.refresh([a.id]);wait(p);assert a.id not in ids(p)
    removed=expected[1];s.assets.pop(removed);m.refresh();wait(p);assert removed not in ids(p)
    new=MediaAsset('F:/indexed/0/video2.mp4',1,1,id='new',kind='video');s.assets[new.id]=new;m.refresh();wait(p);assert 'new' in ids(p)
    p.criteria={'kind':'image'};p.invalidateFilter();p.stop_requests();QTest.qWait(30);assert len(applied)==4


def test_search_criteria_roles_and_noop_sort(app):
    s,m=fixture(50);p=AssetFilter();p.setSourceModel(m);p.allowed={'video'};p.criteria={'min_size':50,'max_size':300};p.setFilterFixedString('video1');p.invalidateFilter();p.sort_by_option(2)
    assert ids(p)==['11','13','15','17','19']
    p.setData(p.index(0,0),Qt.CheckState.Checked,Qt.ItemDataRole.CheckStateRole);assert s.selection.selected==['11']
    assert p.index(0,0).data(Qt.ItemDataRole.CheckStateRole)==Qt.CheckState.Checked
    token=p._generation;p.sort_by_option(2);assert p._generation==token
    p.setFilterRegularExpression('video(11|15)');assert ids(p)==['11','15']
    s.assets['11'].metadata={'codec':'hevc'};m.refresh(['11']);p.criteria={'codec':'hevc'};p.invalidateFilter();assert ids(p)==['11']
    p.independent=True;assert p.index(0,0).data(Qt.ItemDataRole.CheckStateRole) is None


def test_proxy_model_contract(app):
    s,m=fixture(30);p=AssetFilter();p.setSourceModel(m);p.setFilterFixedString('')
    tester=QAbstractItemModelTester(p,QAbstractItemModelTester.FailureReportingMode.Warning)
    p.sort_by_option(3);p.criteria={'kind':'video'};p.invalidateFilter()
    assert p.rowCount()==15


def test_bad_indexed_value_reports_failure_and_can_recover(app):
    s,m=fixture(2);p=AssetFilter();p.setSourceModel(m);errors=[];p.failed.connect(errors.append)
    s.assets['0'].metadata={'duration':None};p.criteria={'duration_min':1};p.invalidateFilter()
    assert errors and not p.busy and p.rowCount()==0
    p.criteria={};p.invalidateFilter();assert p.rowCount()==2


def test_disk_source_lookup_uses_index_without_enumerating_library(app):
    from video_workbench.ui.main_window import MainWindow
    from video_workbench.domain.models import normalize
    class Indexed(dict):
        def values(self):raise AssertionError('Disk focus must not traverse the full asset library')
    a=MediaAsset('F:/indexed/video.mp4',1,1,id='indexed');calls=[]
    service=SimpleNamespace(assets=Indexed({a.id:a}),paths={normalize(a.path):a.id},transient={},selection=SimpleNamespace(current=None),persist_settings=lambda:None)
    window=SimpleNamespace(s=service,refresh_panel=lambda:None,background=SimpleNamespace(analyze=calls.append),message=lambda text:pytest.fail(text))
    MainWindow.disk_select(window,a.path)
    assert service.selection.current==a.id and calls==[[a.id]] and not service.transient


def test_flat_fast_paths_preserve_roles_and_stable_identity(app):
    from PySide6.QtCore import QModelIndex,QPersistentModelIndex
    s,m=fixture(45);p=AssetFilter();p.setSourceModel(m);p.setFilterFixedString('')
    assert not m.index(-1,0).isValid() and not m.index(0,99).isValid()
    assert not m.index(0,0,m.index(0,0)).isValid()
    assert not p.parent(p.index(0,0)).isValid()
    assert p.rowCount(p.index(0,0))==p.columnCount(p.index(0,0))==0
    assert not p.mapToSource(QModelIndex()).isValid()
    key=p.index(4,0).data(Qt.ItemDataRole.UserRole)
    persistent=QPersistentModelIndex(p.index(4,0))
    p.sort_by_option(1)
    assert persistent.data(Qt.ItemDataRole.UserRole)==key
    for row in range(p.rowCount()):
        for col in range(p.columnCount()):
            i=p.index(row,col);source=p.mapToSource(i)
            assert p.flags(i)==m.flags(source)
            for role in (Qt.ItemDataRole.FontRole,Qt.ItemDataRole.SizeHintRole,Qt.ItemDataRole.AccessibleTextRole,Qt.ItemDataRole.AccessibleDescriptionRole):
                assert p.data(i,role)==m.data(source,role) is None
    # Data is never cached: offline/recycled/type and check-state changes remain live.
    a=s.assets[key];a.status='已回收';a.kind='image';m.refresh([key])
    i=p.mapFromSource(m.index(m.rows[key],0))
    assert p.data(i,Qt.ItemDataRole.ForegroundRole)==m.data(p.mapToSource(i),Qt.ItemDataRole.ForegroundRole)
    assert p.flags(i)==m.base_flags
    p.criteria={'kind':'video'};p.invalidateFilter();assert key not in ids(p)
    s.assets.pop(key);m.refresh();assert not persistent.isValid()
    a=MediaAsset('F:/indexed/new.mp4',1,2,id='imported');s.assets[a.id]=a;m.refresh()
    assert p.mapFromSource(m.index(m.rows[a.id],0)).data(Qt.ItemDataRole.UserRole)=='imported'


def test_natural_order_avoids_rank_writes_and_can_switch_back(app,monkeypatch):
    from PySide6.QtGui import QStandardItemModel
    s,m=fixture(2400);p=AssetFilter();writes=[];original=QStandardItemModel.setData
    def record(self,*args):
        if self is p.rank_items:writes.append(1)
        return original(self,*args)
    monkeypatch.setattr(QStandardItemModel,'setData',record)
    p.sort_by_option(9);p.setSourceModel(m);p.setFilterFixedString('');wait(p)
    assert ids(p)==m.ids and not writes
    p.criteria={'kind':'video'};p.invalidateFilter();wait(p)
    assert ids(p)==[k for k in m.ids if s.assets[k].kind=='video']
    p.sort_by_option(1);wait(p);assert writes
    p.sort_by_option(9);wait(p);before=len(writes)
    a=MediaAsset('F:/indexed/append.mp4',1,2,id='append',kind='video');s.assets[a.id]=a;m.refresh();wait(p)
    assert ids(p)[-1]=='append' and len(writes)==before
    for k in ids(p):
        source=m.index(m.rows[k],0);assert p.mapToSource(p.mapFromSource(source))==source


def test_unfiltered_membership_shortcut_keeps_real_filters(app,monkeypatch):
    s,m=fixture(2400);p=AssetFilter();p.sort_by_option(9);p.setSourceModel(m);wait(p)
    calls=[];orig=p.accepts_asset_row
    def observed(*args):calls.append(1);return orig(*args)
    monkeypatch.setattr(p,'accepts_asset_row',observed);p.setFilterFixedString('');wait(p)
    assert ids(p)==m.ids and not calls
    p.allowed={'image'};p.invalidateFilter();wait(p)
    assert calls and ids(p)==[k for k in m.ids if s.assets[k].kind=='image']
