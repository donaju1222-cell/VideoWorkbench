"""Measure Qt wall wrapping using synthetic in-memory rows; no database or media IO."""
import argparse
import json
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from video_workbench.domain.models import MediaAsset, SelectionState
from video_workbench.ui.assets import AssetFilter, AssetModel, Wall


def measure():
    app = QApplication.instance() or QApplication([])
    service = SimpleNamespace(assets={}, selection=SelectionState(), states=lambda key: set())
    for n in range(80):
        asset = MediaAsset(f'C:/synthetic-layout-only/{n}.mp4', 1, n)
        service.assets[asset.id] = asset
    model = AssetModel(service)
    proxy = AssetFilter(); proxy.setSourceModel(model)
    wall = Wall(); wall.setModel(proxy); wall.resize(1300,600); wall.show()
    QTest.qWait(30)
    results = []
    def record(label):
        wall.scrollToTop(); QTest.qWait(10)
        rectangles = [wall.visualRect(proxy.index(n, 0)) for n in range(80)]
        columns = sum(r.y() == rectangles[0].y() for r in rectangles)
        viewport = wall.viewport().width(); cell = wall.gridSize().width()
        results.append(dict(case=label, viewport=viewport, cell=cell, columns=columns,
                            expected_columns=max(1,viewport//cell),
                            unused_width=viewport-columns*cell,
                            missing_width_for_next=(columns+1)*cell-viewport,
                            vertical_scrollbar=wall.verticalScrollBar().isVisible(),
                            horizontal_scrollbar=wall.horizontalScrollBar().isVisible()))
        results[-1]['matches']=columns == max(1, viewport//cell)
    # Whole-column boundaries with a vertical scrollbar; exact viewport, not window width.
    for cell in (190,250,300,450,720):
        wall.card_width=cell;wall.update_grid()
        for columns in (2,3):
            for delta in (-1,0,1):
                target=cell*columns+delta
                for _ in range(3):
                    wall.resize(wall.width()+target-wall.viewport().width(),600);QTest.qWait(15)
                record(f'threshold-{cell}-{columns}-{delta}')
    wall.resize(1300,600)
    for delta in (120,120,-120,-120,-120,120):
        event=QWheelEvent(QPointF(40,40),QPointF(40,40),QPoint(),QPoint(0,delta),
                          Qt.MouseButton.NoButton,Qt.KeyboardModifier.ControlModifier,
                          Qt.ScrollPhase.NoScrollPhase,False)
        QApplication.sendEvent(wall.viewport(),event);QTest.qWait(15);record(f'wheel-{delta}')
    # Removing rows makes the scrollbar disappear and changes the usable viewport.
    wall.card_width=250;wall.update_grid();record('scrollbar-present')
    proxy.scope=set(list(service.assets)[:6]);proxy.invalidateFilter();QTest.qWait(30)
    rectangles=[wall.visualRect(proxy.index(n,0)) for n in range(proxy.rowCount())]
    columns=sum(r.y()==rectangles[0].y() for r in rectangles)
    assert columns == min(6,wall.viewport().width()//wall.gridSize().width())
    scrollbar_case=dict(case='scrollbar-removed',viewport=wall.viewport().width(),columns=columns,
                        vertical_scrollbar=wall.verticalScrollBar().isVisible())
    assert not scrollbar_case['vertical_scrollbar']
    wall.close()
    return dict(qt_platform=app.platformName(),device_pixel_ratio=app.devicePixelRatio(),
                mismatches=[r for r in results if not r['matches']],
                checks=len(results)+1,rows=results,scrollbar_case=scrollbar_case)


if __name__ == '__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();result=measure()
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,indent=2),encoding='utf8')
    print(json.dumps({'checks':result['checks'],'device_pixel_ratio':result['device_pixel_ratio'],'output':str(args.output)}))
    raise SystemExit(int(bool(result['mismatches'])))
