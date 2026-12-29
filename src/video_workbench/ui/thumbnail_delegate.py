"""Keep busy thumbnails coloured without changing item flags or caching new rasters."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QStyledItemDelegate, QStyle, QStyleOptionViewItem


class AssetThumbnailDelegate(QStyledItemDelegate):
    def paint(self, painter, option, index):
        view = self.parent()
        keep_color = (getattr(view, '_projection_busy_thumbnails', False)
                      and not view.isEnabled() and index.isValid() and index.column() == 0)
        parent = view.parentWidget()
        if keep_color and parent is not None:
            keep_color = parent.isEnabled()
        if keep_color:
            source = getattr(index.model(), 'sourceModel', lambda: None)()
            asset = getattr(getattr(source, 'service', None), 'assets', {}).get(
                index.data(Qt.ItemDataRole.UserRole))
            keep_color = (bool(index.flags() & Qt.ItemFlag.ItemIsEnabled) and asset is not None
                          and asset.status not in ('已回收', '源文件离线'))
        if not keep_color:
            return super().paint(painter, option, index)
        styled = QStyleOptionViewItem(option)
        self.initStyleOption(styled, index)
        if styled.icon.isNull():
            return super().paint(painter, option, index)
        style = view.style()
        rect = style.subElementRect(QStyle.SubElement.SE_ItemViewItemDecoration, styled, view)
        icon = QIcon(styled.icon)
        # Keep HasDecoration/decorationSize: native text/check/focus geometry is unchanged.
        # Only the icon is drawn separately, at the native rectangle and painter DPR.
        styled.icon = QIcon()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, styled, painter, view)
        mode = QIcon.Mode.Selected if styled.state & QStyle.StateFlag.State_Selected else QIcon.Mode.Normal
        state = QIcon.State.On if styled.state & QStyle.StateFlag.State_Open else QIcon.State.Off
        icon.paint(painter, rect, styled.decorationAlignment, mode, state)
