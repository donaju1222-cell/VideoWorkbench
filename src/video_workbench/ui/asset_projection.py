"""Native integer-rank bridge for indexed assets; never stores media or business state.

Qt sorts a small QStandardItemModel instead of making O(n log n) Python
lessThan/model-boundary calls. Public mappings still refer to AssetModel.
"""
from PySide6.QtCore import Qt, QModelIndex, QSortFilterProxyModel, QItemSelection
from PySide6.QtGui import QStandardItemModel


class AssetProjection(QSortFilterProxyModel):
    def __init__(self):
        super().__init__()
        self._asset_model = None
        self._invalid_index = QModelIndex()
        self.rank_items = QStandardItemModel(self)
        QSortFilterProxyModel.setSourceModel(self, self.rank_items)
        self.setSortRole(Qt.ItemDataRole.UserRole + 1)
        self.setDynamicSortFilter(False)
        QSortFilterProxyModel.sort(self, 0, Qt.SortOrder.AscendingOrder)

    def sourceModel(self):
        return self._asset_model

    def setSourceModel(self, model):
        self._asset_model = model
        self.rank_items.clear()
        if model is not None:
            self.rank_items.setColumnCount(model.columnCount())

    def parent(self,index):
        # Both the asset table and the integer-rank bridge are flat.
        return self._invalid_index

    def columnCount(self,parent=QModelIndex()):
        return 0 if parent.isValid() else self.rank_items.columnCount()

    def rowCount(self,parent=QModelIndex()):
        return 0 if parent.isValid() else QSortFilterProxyModel.rowCount(self,parent)

    def mapToSource(self, index):
        # Qt asks for the invalid root repeatedly while resolving accessible
        # children. It has no source identity; avoid a native proxy round trip.
        if not index.isValid():return self._invalid_index
        mapped = QSortFilterProxyModel.mapToSource(self, index)
        model = self._asset_model
        return model.index(mapped.row(), mapped.column()) if model is not None and mapped.isValid() else QModelIndex()

    def mapFromSource(self, index):
        if not index.isValid() or index.model() is not self._asset_model:
            return QModelIndex()
        return QSortFilterProxyModel.mapFromSource(self, self.rank_items.index(index.row(), index.column()))

    def mapSelectionToSource(self, selection):
        result=QItemSelection()
        for part in selection:
            for row in range(part.top(),part.bottom()+1):
                first=self.mapToSource(self.index(row,part.left()));last=self.mapToSource(self.index(row,part.right()))
                if first.isValid():result.select(first,last)
        return result

    def mapSelectionFromSource(self, selection):
        result=QItemSelection()
        for part in selection:
            for row in range(part.top(),part.bottom()+1):
                first=self.mapFromSource(self._asset_model.index(row,part.left()));last=self.mapFromSource(self._asset_model.index(row,part.right()))
                if first.isValid():result.select(first,last)
        return result

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        supported = getattr(self._asset_model,'supported_roles',None)
        if supported is not None and role not in supported:return None
        mapped = self.mapToSource(index)
        return self._asset_model.data(mapped, role) if mapped.isValid() else None

    def setData(self, index, value, role=Qt.ItemDataRole.EditRole):
        mapped = self.mapToSource(index)
        return self._asset_model.setData(mapped, value, role) if mapped.isValid() else False

    def flags(self, index):
        mapped = self.mapToSource(index)
        return self._asset_model.flags(mapped) if mapped.isValid() else Qt.ItemFlag.NoItemFlags

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        model = self._asset_model
        return model.headerData(section, orientation, role) if model is not None else None

    def relay_data(self, top, bottom, roles):
        # Original indexes remain authoritative; only notify visible result rows.
        for row in range(top.row(), bottom.row() + 1):
            first = self.mapFromSource(top.model().index(row, 0))
            if first.isValid():
                self.dataChanged.emit(first, self.index(first.row(), self.columnCount() - 1), roles)
