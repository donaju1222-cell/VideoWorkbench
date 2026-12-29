"""Keyboard -> actual Qt current -> stable ID -> real preparation membership."""
import pytest
from PySide6.QtCore import Qt,QItemSelectionModel
from PySide6.QtWidgets import QDialog,QVBoxLayout,QLineEdit
from PySide6.QtTest import QTest
from test_gui import app,window,add


def ready(w):
    for _ in range(400):
        if not any(getattr(p,"busy",False) for p in (w.wall_proxy,w.list_proxy,w.screening.proxy)):break
        QTest.qWait(5)
    assert not getattr(w.proxy,"busy",False)


def setup(w,tmp_path,view):
    w.scheduler.stop();w.background.analyze=lambda *a:None;w.hover_timer.timeout.disconnect(w.start_hover)
    items=[add(w,tmp_path,f'keyboard-{n}.mp4') for n in range(8)]
    b=w.s.workflow.create('keyboard-preparation',[],{})
    w.auto.refresh();w.auto.batches.setCurrentItem(w.auto.batches.topLevelItem(0));w.mode.setCurrentIndex(1);w.choose_display(view);ready(w)
    w.activateWindow();w.raise_();w.active_view().setFocus();QTest.qWait(50)
    return items,b


@pytest.mark.parametrize('view',[0,1])
def test_mouse_a_arrow_b_equal_minus_routes_actual_member(window,tmp_path,view):
    w=window;items,b=setup(w,tmp_path,view);v=w.active_view();p=w.proxy
    first=p.index(0,0);QTest.mouseClick(v.viewport(),Qt.MouseButton.LeftButton,pos=v.visualRect(first).center())
    a=w.s.selection.current;lock=w.s.selection.locked;assert a==first.data(Qt.ItemDataRole.UserRole)
    QTest.keyClick(v,Qt.Key.Key_Down);QTest.qWait(20)
    target=v.currentIndex().data(Qt.ItemDataRole.UserRole);assert target and target!=a
    assert w.s.selection.current==target and w.s.selection.locked==lock
    QTest.keyClick(v,Qt.Key.Key_Equal);QTest.qWait(20);assert b.asset_ids==[target] and not w.s.jobs
    QTest.keyClick(v,Qt.Key.Key_Equal);QTest.qWait(20);assert b.asset_ids==[target]
    QTest.keyClick(v,Qt.Key.Key_Minus,Qt.KeyboardModifier.KeypadModifier);QTest.qWait(20);assert not b.asset_ids
    w.s.repo.flush();persisted=next(x for x in w.s.repo.all('batch') if x['id']==b.id);assert not persisted['asset_ids']


@pytest.mark.parametrize('view',[0,1])
def test_sort_filter_context_and_hidden_current(window,tmp_path,view):
    w=window;items,b=setup(w,tmp_path,view);v=w.active_view()
    for n in (0,1,8):
        w.sort_box.setCurrentIndex(n);ready(w);v.setFocus();v.setCurrentIndex(w.proxy.index(1,0));QTest.keyClick(v,Qt.Key.Key_Down)
        target=v.currentIndex().data(Qt.ItemDataRole.UserRole);assert w.s.selection.current==target
        QTest.keyClick(v,Qt.Key.Key_Equal);assert target in b.asset_ids
        QTest.keyClick(v,Qt.Key.Key_Minus);assert target not in b.asset_ids
    # A hidden prior current cannot be used by a later command.
    w.search.setText('no-matching-assets');w.flush_search();ready(w);assert w.compression_asset() is None
    v.setFocus();QTest.keyClick(v,Qt.Key.Key_Equal);assert not b.asset_ids
    w.search.clear();w.flush_search();ready(w)
    w.choose_display(1-view);ready(w);v=w.active_view();v.setFocus();v.setCurrentIndex(w.proxy.index(0,0));QTest.keyClick(v,Qt.Key.Key_Down)
    assert w.s.selection.current==v.currentIndex().data(Qt.ItemDataRole.UserRole)


@pytest.mark.parametrize('view',[0,1])
def test_editors_modal_and_manual_are_protected(window,tmp_path,view):
    w=window;items,b=setup(w,tmp_path,view);v=w.active_view();v.setCurrentIndex(w.proxy.index(0,0))
    for editor in (w.search,w.panel.output_path):
        if not isinstance(editor,QLineEdit):continue
        editor.setFocus();QTest.keyClick(editor,Qt.Key.Key_Equal);QTest.keyClick(editor,Qt.Key.Key_Minus);assert not b.asset_ids
    w.search.clear();w.flush_search();ready(w)
    w.mode.setFocus();QTest.keyClick(w.mode,Qt.Key.Key_Equal);assert not b.asset_ids
    modal=QDialog(w);modal.setModal(True);QVBoxLayout(modal).addWidget(QLineEdit());modal.open();QTest.qWait(30)
    QTest.keyClick(modal,Qt.Key.Key_Equal);assert not b.asset_ids;modal.close();QTest.qWait(30)
    w.mode.setCurrentIndex(0);v.setFocus();QTest.keyClick(v,Qt.Key.Key_Equal);assert not b.asset_ids


def test_native_range_selection_stays_native(window,tmp_path):
    w=window;items,b=setup(w,tmp_path,1);v=w.table;v.setCurrentIndex(w.proxy.index(0,0));QTest.keyClick(v,Qt.Key.Key_Down,Qt.KeyboardModifier.ShiftModifier)
    assert len(w.view_selected_ids(v))==2
    QTest.keyClick(v,Qt.Key.Key_A,Qt.KeyboardModifier.ControlModifier);assert len(w.view_selected_ids(v))==8
    assert not b.asset_ids


def test_large_keyboard_chain_and_pending_request_are_safe(window,tmp_path):
    from video_workbench.domain.models import MediaAsset
    w=window;items,b=setup(w,tmp_path,1)
    for n in range(1800):
        a=MediaAsset(str(tmp_path/f'indexed-only-{n}.mp4'),1,n,id=f'indexed-{n}',kind='video',status='已索引');w.s.assets[a.id]=a
    w.refresh_model();ready(w);v=w.table;v.setFocus();v.setCurrentIndex(w.proxy.index(0,0))
    for _ in range(20):
        QTest.keyClick(v,Qt.Key.Key_Down)
        target=v.currentIndex().data(Qt.ItemDataRole.UserRole);assert w.s.selection.current==target
    QTest.keyClick(v,Qt.Key.Key_Equal);assert b.asset_ids==[target]
    # A pending replacement cannot use the old current as an operation target.
    w.proxy.setFilterFixedString('no-match');assert w.proxy.busy
    QTest.keyClick(v,Qt.Key.Key_Equal);assert b.asset_ids==[target]
    ready(w);assert w.proxy.rowCount()==0 and w.compression_asset() is None


def test_recycle_history_focus_cannot_recycle_other_selected_file(window,tmp_path,monkeypatch):
    from PySide6.QtWidgets import QListWidgetItem
    w=window;items,b=setup(w,tmp_path,1);w.choose_work(1);w.choose_display(1);ready(w)
    record=QListWidgetItem('isolated historical receipt');record.setData(Qt.ItemDataRole.UserRole,{'id':'receipt','path':'not-a-media-path','status':'失败'})
    w.screening.history.addItem(record);w.screening.history.setCurrentItem(record);QTest.mouseClick(w.screening.history.viewport(),Qt.MouseButton.LeftButton,pos=w.screening.history.visualItemRect(record).center());QTest.qWait(20)
    from PySide6.QtWidgets import QApplication
    assert QApplication.focusWidget() is w.screening.history
    calls=[];monkeypatch.setattr(w,'file_action',lambda *args,**kwargs:calls.append((args,kwargs)))
    QTest.keyClick(w.screening.history,Qt.Key.Key_Delete);assert not calls


def test_removing_selected_file_index_has_no_late_role_errors(window,tmp_path,monkeypatch):
    import sys
    w=window;items,b=setup(w,tmp_path,1);w.choose_work(1);w.choose_display(1);ready(w)
    v=w.screening.list;v.setCurrentIndex(w.proxy.index(0,0));key=v.currentIndex().data(Qt.ItemDataRole.UserRole)
    errors=[];monkeypatch.setattr(sys,'excepthook',lambda *args:errors.append(args[1]))
    w.s.remove([key]);w.refresh_model();ready(w)
    assert not errors
    assert w.proxy.rowCount()==7 and key not in w.s.assets and w.s.selection.current!=key
    assert all((tmp_path/f'keyboard-{n}.mp4').is_file() for n in range(8))
