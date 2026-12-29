"""U-32: actual viewport geometry and existing selection/zoom integration."""
from PySide6.QtCore import Qt,QPoint,QPointF
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from test_gui import app,window
from video_workbench.domain.models import MediaAsset


def test_exact_column_boundaries_and_scrollbar(app):
    import importlib.util
    from pathlib import Path
    path=Path(__file__).resolve().parents[1]/'scripts/diagnose_wall_layout.py'
    spec=importlib.util.spec_from_file_location('wall_diagnostic',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    result=module.measure()
    assert not result['mismatches']


def test_zoom_and_splitter_use_all_complete_columns_without_changing_selection(window,tmp_path):
    window.scheduler.stop()
    for n in range(60):
        a=MediaAsset(str(tmp_path/f'layout-{n}.mp4'),1,n,status='测试记录')
        window.s.assets[a.id]=a
    window.refresh_model();ids=list(window.s.assets)
    window.s.select(ids[:3]);window.s.selection.current=ids[0];window.s.selection.locked=ids[0]
    window.restore_selection();window.wall.card_width=300;window.wall.update_grid()
    for width,panel in [(1440,360),(1920,420),(1400,500),(1920,360)]:
        window.resize(width,920);window.split.setSizes([width-panel,panel]);QTest.qWait(30)
        for delta in (120,-120):
            event=QWheelEvent(QPointF(20,20),QPointF(20,20),QPoint(),QPoint(0,delta),Qt.MouseButton.NoButton,Qt.KeyboardModifier.ControlModifier,Qt.ScrollPhase.NoScrollPhase,False)
            window.hover_key=ids[0];window.hover_timer.start(10000)
            QApplication.sendEvent(window.wall.viewport(),event);QTest.qWait(30)
            assert not window.hover_timer.isActive() and window.hover_key is None
            rects=[window.wall.visualRect(window.wall_proxy.index(n,0)) for n in range(60)]
            columns=sum(r.y()==rects[0].y() for r in rects)
            assert columns==max(1,window.wall.viewport().width()//window.wall.gridSize().width())
            assert set(window.s.selection.selected)==set(ids[:3])
            assert window.s.selection.current==ids[0] and window.s.selection.locked==ids[0]
            assert window.s.settings.ui_preferences['card_width']==window.wall.card_width
