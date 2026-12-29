"""UI-only member navigation and empty-library guidance; no task execution."""
from pathlib import Path
from time import perf_counter
from PySide6.QtCore import Qt, Signal, QObject, QTimer, QModelIndex, QEvent, QItemSelectionModel, QPersistentModelIndex
from PySide6.QtGui import QCursor, QColor, QPen
from PySide6.QtWidgets import (QTreeWidget, QStyleOptionViewItem, QStyle, QStyledItemDelegate,
    QAbstractItemView, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QMessageBox, QFileDialog)
from video_workbench.ui.visual import colors
from video_workbench.ui.thumbnail_delegate import AssetThumbnailDelegate


class MemberTree(QTreeWidget):
    locate_requested = Signal(str)

    def __init__(self):
        super().__init__(); self._pressed_member = None

    def check_rect(self, index):
        option = QStyleOptionViewItem(); option.initFrom(self.viewport())
        self.itemDelegate(index).initStyleOption(option, index)
        option.rect = self.visualRect(index)
        return self.style().subElementRect(QStyle.SubElement.SE_ItemViewItemCheckIndicator, option, self.viewport())

    def mousePressEvent(self, event):
        self._pressed_member = None
        index = self.indexAt(event.position().toPoint()); item = self.itemFromIndex(index)
        if (event.button() == Qt.MouseButton.LeftButton and event.modifiers() == Qt.KeyboardModifier.NoModifier
                and item and item.parent() and not self.check_rect(index).contains(event.position().toPoint())):
            self._pressed_member = (QPersistentModelIndex(index), item.data(0, Qt.ItemDataRole.UserRole))
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        pending = self._pressed_member; self._pressed_member = None
        super().mouseReleaseEvent(event)
        if pending and event.button() == Qt.MouseButton.LeftButton and event.modifiers() == Qt.KeyboardModifier.NoModifier:
            index = self.indexAt(event.position().toPoint())
            if pending[0].isValid() and index == pending[0]: self.locate_requested.emit(pending[1])

    def mouseDoubleClickEvent(self, event):
        self._pressed_member = None
        super().mouseDoubleClickEvent(event)


class LocatedRowDelegate(AssetThumbnailDelegate):
    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        if self.parent().property('locatedAsset') == index.data(Qt.ItemDataRole.UserRole):
            painter.save(); painter.setPen(QPen(QColor(colors(self.parent())['accent']), 2))
            painter.setBrush(Qt.BrushStyle.NoBrush); painter.drawRect(option.rect.adjusted(1, 1, -1, -1)); painter.restore()


class AssetNavigation(QObject):
    def __init__(self, window):
        super().__init__(window); self.w = window; self.counts_dirty = True; self.counts = {}; self.scope_counts = None
        self.timer = QTimer(self); self.timer.setSingleShot(True); self.timer.timeout.connect(self.update_empty)
        self.last_navigation = None; self.pending_paint = None; self.request = 0
        window.table.setItemDelegate(LocatedRowDelegate(window.table))
        for view in (window.wall, window.table):
            view.viewport().installEventFilter(self); view.clicked.connect(self.clear_location)
        self.empty = QWidget(window.asset_surface); self.empty.setObjectName('assetEmptyState')
        box = QVBoxLayout(self.empty); box.setContentsMargins(24, 24, 24, 24)
        self.title = QLabel(); self.title.setWordWrap(True); self.title.setProperty('visualRole', 'heading'); self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message = QLabel(); self.message.setWordWrap(True); self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box.addWidget(self.title); box.addWidget(self.message)
        self.imports = QWidget(); row = QHBoxLayout(self.imports); row.setContentsMargins(0, 8, 0, 0)
        for text, folder in [('选择视频文件', False), ('选择文件夹', True)]:
            button = QPushButton(text); button.clicked.connect(lambda checked=False, folder=folder: self.choose_import(folder)); row.addWidget(button)
        box.addWidget(self.imports); self.reset = QPushButton('清除筛选'); box.addWidget(self.reset); self.reset.clicked.connect(self.empty_action)
        window.asset_surface.installEventFilter(self); self.empty.hide()
        model = window.model
        for signal in (model.modelReset, model.rowsInserted, model.rowsRemoved): signal.connect(self.structure_changed)
        model.sort_keys_changed.connect(self.keys_changed)
        self.pending_location=None
        for proxy in (window.wall_proxy, window.list_proxy, window.screening.proxy):
            proxy.updated.connect(lambda p=proxy:self.projection_updated(p))
            for signal in (proxy.modelReset, proxy.rowsInserted, proxy.rowsRemoved, proxy.layoutChanged): signal.connect(self.schedule)
        window.background.changed.connect(self.schedule); window.background.batch_changed.connect(self.schedule)
        window.background.progress.connect(self.schedule)
        self.schedule()

    def empty_geometry(self):
        surface = self.w.asset_surface; width = min(max(0, surface.width() - 24), 460)
        height = min(max(0, surface.height() - 24), max(170, self.empty.layout().heightForWidth(width)))
        self.empty.setGeometry((surface.width()-width)//2, (surface.height()-height)//2, width, height)

    def eventFilter(self, obj, event):
        if obj is self.w.asset_surface and event.type() == QEvent.Type.Resize: self.empty_geometry()
        if self.pending_paint and obj is self.pending_paint['viewport'] and event.type() == QEvent.Type.Paint:
            pending = self.pending_paint; self.pending_paint = None
            QTimer.singleShot(0, lambda: self.finish_paint(pending))
        return False

    def finish_paint(self, pending):
        if pending['request'] != self.request: return
        self.last_navigation = {k: v for k, v in pending.items() if k not in ('viewport', 'began', 'request')}
        self.last_navigation['first_paint_ms'] = round((perf_counter() - pending['began']) * 1000, 3)

    def schedule(self, *args):
        if not self.timer.isActive(): self.timer.start(0)

    def structure_changed(self, *args):
        self.counts_dirty = True; self.scope_counts = None; self.schedule()

    def keys_changed(self, columns):
        if 8 in columns: self.structure_changed()

    def clear_location(self, *args):
        for view in (self.w.wall, self.w.table):
            key = view.property('locatedAsset'); view.setProperty('locatedAsset', None)
            if key: self.repaint_key(view, key)

    def repaint_key(self, view, key):
        row = self.w.model.rows.get(key)
        if row is None: return
        index = view.model().mapFromSource(self.w.model.index(row, 0))
        if index.isValid():
            rect = view.visualRect(index)
            if view is self.w.table: rect.setWidth(view.viewport().width())
            view.viewport().update(rect)

    def unavailable(self, text): self.w.statusBar().showMessage(text, 10000)

    def wait_for_projection(self,proxy,key,token):
        self.pending_location=(proxy,key,token,proxy._generation)
        self.w.statusBar().showMessage('正在筛选 / 排序，完成后定位…')

    def projection_updated(self,proxy):
        pending=self.pending_location
        if not pending or pending[0] is not proxy:return
        self.pending_location=None
        _,key,token,generation=pending
        if token==self.request and generation==proxy._generation and self.w.isVisible() and proxy is self.w.proxy and self.w.view_index in (0,1):self.locate(key)

    def locate(self, key):
        w = self.w; self.request += 1; token = self.request; began = perf_counter()
        if key not in w.s.assets or key not in w.model.rows:
            self.unavailable('该队列成员当前不在素材库中，无法定位。'); return
        if w.mode.currentIndex() != 1 or w.view_index not in (0, 1):
            self.unavailable('请返回视频压缩的素材墙或列表后定位；不会自动切换模式或播放。'); return
        proxy=w.active_view().model()
        if proxy.busy:self.wait_for_projection(proxy,key,token);return
        row = w.model.rows[key]; index = proxy.mapFromSource(w.model.index(row, 0)); adjusted = False
        if not index.isValid():
            plan = self.adjustment(key, proxy)
            if plan is None:
                self.unavailable('该素材被复杂筛选条件隐藏，无法安全自动调整，请手动修改筛选。'); return
            box = QMessageBox(QMessageBox.Icon.Question, '定位队列视频', '该视频被当前素材筛选条件隐藏，是否调整筛选条件并定位？', parent=w)
            box.setInformativeText('仅调整：' + '、'.join(plan['reasons']))
            go = box.addButton('调整筛选并定位', QMessageBox.ButtonRole.AcceptRole)
            box.addButton('保持当前视图', QMessageBox.ButtonRole.RejectRole); box.exec()
            if box.clickedButton() is not go: return
            if token != self.request or key not in w.s.assets or w.view_index not in (0, 1) or w.active_view().model() is not proxy: return
            # Recompute after the modal event loop; no stale source row or filter plan.
            plan = self.adjustment(key, proxy)
            if plan is None: self.unavailable('筛选条件已变化，请重试定位。'); return
            self.apply_adjustment(proxy, plan); row = w.model.rows.get(key)
            if row is None: self.unavailable('素材索引已变化，请重试定位。'); return
            if proxy.busy:self.wait_for_projection(proxy,key,token);return
            index = proxy.mapFromSource(w.model.index(row, 0)); adjusted = True
        if not index.isValid(): self.unavailable('当前范围仍无法显示该素材，请手动修改筛选。'); return
        w.stop_hover(); w._navigation_hover_guard = QCursor.pos()
        view = w.active_view(); self.clear_location(); view.setProperty('locatedAsset', key)
        view.selectionModel().setCurrentIndex(index, QItemSelectionModel.SelectionFlag.NoUpdate)
        view.scrollTo(index, QAbstractItemView.ScrollHint.EnsureVisible); self.repaint_key(view, key)
        self.pending_paint = {'viewport': view.viewport(), 'began': began, 'request': token, 'asset_id': key, 'adjusted': adjusted}
        if not view.visualRect(index).intersects(view.viewport().rect()):
            QTimer.singleShot(0, lambda: self.retry_scroll(key, token, view))
        w.statusBar().showMessage('已定位：' + Path(w.s.assets[key].path).name + '（未改变勾选、锁定或参照）', 6000)
        self.schedule()

    def retry_scroll(self, key, token, view):
        if token != self.request or view is not self.w.active_view(): return
        row = self.w.model.rows.get(key)
        if row is None: return
        index = view.model().mapFromSource(self.w.model.index(row, 0))
        if index.isValid(): view.scrollTo(index, QAbstractItemView.ScrollHint.EnsureVisible); self.repaint_key(view, key)

    def adjustment(self, key, proxy):
        a = self.w.s.assets[key]; c = dict(proxy.criteria); remove = []; reasons = []
        if proxy.allowed is not None and a.kind not in proxy.allowed: return None
        literal = proxy.literal_query; query = self.w.search.text()
        if literal is None: return None  # No guessed rewrite of arbitrary regular expressions.
        if literal not in Path(a.path).name.casefold(): reasons.append('名称搜索'); query = ''
        scope = proxy.scope
        if scope is not None and key not in scope: scope = None; reasons.append('素材范围')
        condition = proxy.condition
        if condition == '离线/错误': matches = bool(self.w.s.states(key) & {'失败', '文件失效'})
        else: matches = condition == '全部' or condition in self.w.s.states(key)
        if not matches: condition = '全部'; reasons.append('任务/素材状态')
        checks = {'kind': lambda v: a.kind == v, 'path': lambda v: v.casefold() in a.path.casefold(),
                  'codec': lambda v: v.casefold() in a.metadata.get('codec', '').casefold(),
                  'min_size': lambda v: a.size >= v, 'max_size': lambda v: a.size <= v}
        for name, value in [('created', a.created), ('modified', a.mtime / 1e9), ('imported', a.imported)]:
            checks[name + '_min'] = lambda v, value=value: value >= v
            checks[name + '_max'] = lambda v, value=value: value <= v
        for name in ('duration', 'width', 'height'):
            checks[name + '_min'] = lambda v, name=name: a.metadata.get(name, -1) >= v
        for name, value in c.items():
            if name not in checks: return None
            if not checks[name](value): remove.append(name)
        for name in remove: c.pop(name)
        if remove: reasons.append('组合条件（' + '、'.join(remove) + '）')
        return {'query': query, 'criteria': c, 'scope': scope, 'condition': condition, 'reasons': reasons or ['当前显示范围']}

    def apply_adjustment(self, proxy, plan):
        w = self.w; w.search_timer.stop(); w.stop_hover(); w.restoring = True
        try:
            for control, value in ((w.search, plan['query']), (w.condition, plan['condition'])):
                control.blockSignals(True)
                try: control.setText(value) if control is w.search else control.setCurrentText(value)
                finally: control.blockSignals(False)
            old_scope = proxy.scope; proxy.criteria = dict(plan['criteria']); proxy.condition = plan['condition']; proxy.scope = plan['scope']
            for other in (w.wall_proxy, w.list_proxy):
                if other is not proxy and old_scope is not None and other.scope is old_scope and plan['scope'] is None:
                    other.scope = None; other.invalidateFilter()
            if proxy.literal_query != plan['query'].casefold(): proxy.setFilterFixedString(plan['query'])
            else: proxy.invalidateFilter()
            w.sync_type_control(); w.s.settings.filters = dict(proxy.criteria)
            if w.feature_group in w.browse_context:
                w.browse_context[w.feature_group].update(criteria=dict(proxy.criteria), query=plan['query'], condition=plan['condition'])
            w.s.persist_settings(); w.browse_toolbar.refresh_state()
        finally: w.restoring = False
        self.schedule()

    def reset_filters(self):
        w = self.w
        self.apply_adjustment(w.proxy, {'query': '', 'criteria': {}, 'condition': '全部', 'scope': w.proxy.scope})

    def empty_action(self):
        if self.empty.property('state') == 'scope':
            p = self.w.proxy; self.apply_adjustment(p, {'query': self.w.search.text(), 'criteria': dict(p.criteria), 'condition': p.condition, 'scope': None})
        else: self.reset_filters()

    def choose_import(self, folder=False):
        w = self.w
        if folder:
            path = QFileDialog.getExistingDirectory(w, '选择文件夹导入素材库'); paths = [path] if path else []
        else:
            from video_workbench.adapters.discovery import VIDEO
            paths, _ = QFileDialog.getOpenFileNames(w, '选择视频文件', '', '视频文件 (' + ' '.join('*' + x for x in sorted(VIDEO)) + ');;所有文件 (*)')
        self.import_library(paths)

    def import_library(self, paths):
        paths = [str(p) for p in paths if p]
        if not paths: return
        w = self.w; w.background.scan(paths, batch='')
        w.s.settings.recent = list(dict.fromkeys(paths + w.s.settings.recent))[:12]
        w.s.persist_settings(); w.update_recent(); self.schedule()

    def update_empty(self):
        w = self.w
        if w.view_index not in (0, 1) or w.clearing:
            self.empty.hide(); return
        p = w.active_view().model()
        if p.rowCount(): self.empty.hide(); return
        if w.background.active:
            self.empty.setProperty('state', 'loading'); self.title.setText('正在加载/扫描…'); self.message.setText('正在读取所选素材，请稍候。')
            self.imports.hide(); self.reset.hide(); self.empty_geometry(); self.empty.show(); self.empty.raise_(); return
        if self.counts_dirty:
            self.counts = {'all': len(w.s.assets), 'video': sum(a.kind == 'video' for a in w.s.assets.values())}
            self.counts_dirty = False; self.scope_counts = None
        state = 'filter'; count = self.counts['video' if w.view_index == 0 else 'all']
        if w.background.active: state = 'loading'
        elif not count: state = 'empty'
        elif p.scope is not None:
            signature = (id(p.scope), w.view_index)
            if self.scope_counts is None or self.scope_counts[0] != signature:
                n = sum(k in w.s.assets and (w.view_index != 0 or w.s.assets[k].kind == 'video') for k in p.scope)
                self.scope_counts = (signature, n)
            if not self.scope_counts[1]: state = 'scope'
        messages = {'empty': ('暂无视频素材', '选择本地视频文件或文件夹，开始浏览与整理。'),
                    'filter': ('当前筛选条件下没有匹配的视频', '素材仍在库中，可清除筛选后继续浏览。'),
                    'scope': ('当前范围暂无视频', '其他素材范围可能仍有视频，可返回全部素材范围。'),
                    'loading': ('正在加载/扫描…', '正在读取所选素材，请稍候。')}
        self.empty.setProperty('state', state); self.title.setText(messages[state][0]); self.message.setText(messages[state][1])
        self.imports.setVisible(state == 'empty'); self.reset.setVisible(state in ('filter', 'scope'))
        self.reset.setText('返回全部素材范围' if state == 'scope' else '清除筛选')
        self.empty_geometry(); self.empty.show(); self.empty.raise_()
