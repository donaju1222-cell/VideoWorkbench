"""Small menu-shape/dispatch checks; no database, sorting or file-operation changes."""
from types import SimpleNamespace
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMenu,QWidgetAction,QAbstractButton,QApplication
from PySide6.QtTest import QTest
from test_gui import app,window,add

NAMES=('edit.all','edit.none','media.info','view.reset','edit.copy')

def test_more_is_original_actions_and_keeps_conditions(window):
    w=window;t=w.browse_toolbar;w.resize(1440,900);QTest.qWait(50)
    assert isinstance(t.more_menu,QMenu) and isinstance(t.sort_menu,QMenu)
    assert t.more_menu.actions()[:5]==[w.actions[k] for k in NAMES]
    assert not any(isinstance(a,QWidgetAction) for a in t.more_menu.actions())
    assert not t.more_menu.findChildren(QAbstractButton)
    w.actions['edit.copy'].setEnabled(False);assert not t.more_menu.actions()[4].isEnabled()


def test_all_five_original_dispatches(window,tmp_path,monkeypatch):
    w=window;t=w.browse_toolbar;w.scheduler.stop();items=[add(w,tmp_path,f'menu-{n}.mp4') for n in range(3)];w.choose_display(1)
    w.actions['edit.all'].trigger();assert set(w.s.selection.selected)=={a.id for a in items}
    w.actions['edit.none'].trigger();assert not w.s.selection.selected and not w.view_selected_ids(w.table)
    w.s.selection.current=items[0].id;messages=[];monkeypatch.setattr(w,'message',messages.append);t.more_menu.actions()[2].trigger();assert len(messages)==1 and items[0].path in messages[0]
    w.s.settings.ratios={'1':[300,700]};t.more_menu.actions()[3].trigger();assert not w.s.settings.ratios
    w.s.select([items[0].id]);w.restore_selection();copies=[];monkeypatch.setattr(QApplication,'clipboard',lambda:SimpleNamespace(setText=copies.append));t.more_menu.actions()[4].trigger();assert copies==[items[0].path]


def test_narrow_choices_use_original_combo(window):
    w=window;t=w.browse_toolbar;w.resize(850,850);QTest.qWait(80);assert t.tier!=0
    assert t.source_menu.menuAction().isVisible() and t.mode_menu.menuAction().isVisible()
    assert not t.source_box.isVisible() and not t.mode_box.isVisible()
    changed=[];w.mode.currentIndexChanged.connect(changed.append);target=1-w.mode.currentIndex();t.mode_menu.actions()[target].trigger();assert changed==[target] and w.mode.currentIndex()==target
    w.mode.setEnabled(False);t.more_menu.aboutToShow.emit();assert not t.mode_menu.menuAction().isEnabled();w.mode.setEnabled(True)
    w.choose_work(1);assert not t.mode_menu.menuAction().isVisible();w.choose_work(0)
    w.resize(1440,850);QTest.qWait(80);assert not t.source_menu.menuAction().isVisible() and not t.mode_menu.menuAction().isVisible()


def test_more_keyboard_rows_and_escape(window):
    w=window;t=w.browse_toolbar;w.resize(1440,850);w.activateWindow();QTest.qWait(50)
    # Real native toolbutton opening: QMenu, including its keyboard popup route.
    t.more.setFocus();QTest.keyPress(t.more,Qt.Key.Key_Space);QTest.keyRelease(t.more,Qt.Key.Key_Space);QTest.qWait(30);assert t.more_menu.isVisible()
    QTest.keyClick(t.more_menu,Qt.Key.Key_Down);assert t.more_menu.activeAction() is w.actions['edit.all']
    QTest.keyClick(t.more_menu,Qt.Key.Key_Down);assert t.more_menu.activeAction() is w.actions['edit.none']
    QTest.keyClick(t.more_menu,Qt.Key.Key_Escape);QTest.qWait(30);assert not t.more_menu.isVisible()
