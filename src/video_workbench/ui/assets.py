from pathlib import Path
from datetime import datetime
from video_workbench.ui.sort_options import folder_key,sort_index,sort_spec,FOLDER_SORT
import os
from time import perf_counter
from video_workbench.ui.asset_projection import AssetProjection
from PySide6.QtCore import Qt,QAbstractTableModel,QModelIndex,QSortFilterProxyModel,QSize,Signal,QTimer,QRegularExpression
from PySide6.QtGui import QPixmap,QIcon,QColor,QPainter,QPen
from PySide6.QtWidgets import QListView,QStyledItemDelegate,QStyle

def media_details(asset):
    size=asset.size
    amount=f'{size/1073741824:.2f} GB' if size>=1073741824 else f'{size/1048576:.1f} MB' if size>=1048576 else f'{size/1024:.1f} KB'
    parts=[amount];m=asset.metadata
    if m.get('width') and m.get('height'):parts.append(f"{m['width']} × {m['height']}")
    if asset.kind=='video' and m.get('duration') is not None:
        seconds=max(0,int(m['duration']));parts.append(f'{seconds//3600:02}:{seconds//60%60:02}:{seconds%60:02}')
    return ' · '.join(parts)

def asset_state(asset):
    if asset.status=='已回收':return '已移入回收站'
    return '正常' if asset.status in ('分析完成','已分析','已索引') else asset.status

class AssetModel(QAbstractTableModel):
    supported_roles=frozenset((Qt.ItemDataRole.DisplayRole,Qt.ItemDataRole.UserRole,Qt.ItemDataRole.UserRole+1,Qt.ItemDataRole.CheckStateRole,Qt.ItemDataRole.ForegroundRole,Qt.ItemDataRole.ToolTipRole,Qt.ItemDataRole.DecorationRole))
    checks_changed=Signal()
    sort_keys_changed=Signal(object)
    headers=['名称','路径','大小 (MB)','时长 (秒)','分辨率','帧率','编码','状态','类型','创建日期','修改日期','导入时间']
    def __init__(self,service):
        super().__init__();self.service=service;self.sort_revisions=[0]*len(self.headers);self.ids=list(service.assets);self.rows={k:n for n,k in enumerate(self.ids)};self.icons={};self.values={};self.sort_values={};self.details={}
        self.folder_keys={};self.folder_ranks=[];self.folder_rank_revision=-1
        for key in self.ids:self.cache_values(key)
    def cache_values(self,key):
        a=self.service.assets[key];m=a.metadata
        if key in self.values and self.values[key][1]!=a.path:self.folder_keys.pop(key,None)
        values=[os.path.basename(a.path),a.path,round(a.size/1048576,2),m.get('duration'),(m.get('width',0),m.get('height',0)),m.get('fps'),m.get('codec',''),'/'.join(sorted(self.service.states(key))),a.kind,a.created,a.mtime/1e9,a.imported]
        self.details[key]=media_details(a);self.values[key]=values
        self.sort_values[key]=[v.casefold() if isinstance(v,str) else -1 if v is None else v for v in values]
    def folder_sort_ranks(self):
        revision=self.sort_revisions[1]
        if self.folder_rank_revision==revision and len(self.folder_ranks)==len(self.ids):return self.folder_ranks
        for key in self.ids:
            if key not in self.folder_keys:self.folder_keys[key]=folder_key(self.values[key][1],key)
        ordered=sorted(range(len(self.ids)),key=lambda row:self.folder_keys[self.ids[row]])
        ranks=[0]*len(self.ids)
        for rank,row in enumerate(ordered):ranks[row]=rank
        self.folder_ranks=ranks;self.folder_rank_revision=revision
        return ranks
    def refresh(self,keys=None):
        if keys is not None:
            changed_columns=set()
            for key in dict.fromkeys(keys):
                if key not in self.service.assets:continue
                old=self.sort_values.get(key);self.cache_values(key);new=self.sort_values[key]
                if old is None:changed_columns.update(range(len(self.headers)))
                else:changed_columns.update(c for c,(a,b) in enumerate(zip(old,new)) if a!=b)
                row=self.rows.get(key)
                if row is not None:self.dataChanged.emit(self.index(row,0),self.index(row,len(self.headers)-1),[Qt.ItemDataRole.DisplayRole,Qt.ItemDataRole.DecorationRole,Qt.ItemDataRole.ToolTipRole])
            if changed_columns:
                for column in changed_columns:self.sort_revisions[column]+=1
                self.sort_keys_changed.emit(changed_columns)
            return False
        if len(self.ids)==len(self.service.assets) and all(k in self.service.assets for k in self.ids):return False
        new=list(self.service.assets)
        if not new:
            self.values.clear();self.sort_values.clear();self.details.clear();self.icons.clear();self.folder_keys.clear();self.folder_ranks=[];self.folder_rank_revision=-1
        for key in self.folder_keys.keys()-self.service.assets.keys():self.folder_keys.pop(key,None)
        self.sort_revisions=[n+1 for n in self.sort_revisions]
        for key in new:
            if key not in self.values or key not in self.rows or self.values[key][1]!=self.service.assets[key].path:self.cache_values(key)
        if new[:len(self.ids)]==self.ids and len(new)>len(self.ids):
            self.beginInsertRows(QModelIndex(),len(self.ids),len(new)-1);self.ids=new;self.rows={k:n for n,k in enumerate(new)};self.endInsertRows()
        else:
            self.beginResetModel();self.ids=new;self.rows={k:n for n,k in enumerate(new)};self.endResetModel()
        return True
    def index(self,row,column,parent=QModelIndex()):
        # Flat indexed assets: one bounds check instead of native hasIndex()
        # calling Python rowCount/columnCount for every accessibility query.
        if not parent.isValid() and 0<=row<len(self.ids) and 0<=column<len(self.headers):return self.createIndex(row,column)
        return QModelIndex()
    def rowCount(self,parent=QModelIndex()):return 0 if parent.isValid() else len(self.ids)
    def columnCount(self,parent=QModelIndex()):return len(self.headers)
    def headerData(self,section,orientation,role=Qt.ItemDataRole.DisplayRole):
        if role==Qt.ItemDataRole.DisplayRole and orientation==Qt.Orientation.Horizontal:return self.headers[section]
    base_flags=Qt.ItemFlag.ItemIsEnabled|Qt.ItemFlag.ItemIsSelectable
    video_flags=base_flags|Qt.ItemFlag.ItemIsUserCheckable
    def flags(self,index):
        if not index.isValid() or not 0<=index.row()<len(self.ids):return Qt.ItemFlag.NoItemFlags
        asset=self.service.assets.get(self.ids[index.row()])
        if asset is None:return Qt.ItemFlag.NoItemFlags
        return self.video_flags if index.column()==0 and asset.kind=='video' else self.base_flags
    def setData(self,index,value,role=Qt.ItemDataRole.EditRole):
        if role!=Qt.ItemDataRole.CheckStateRole:return False
        key=self.ids[index.row()];selected=set(self.service.selection.selected)
        if value==Qt.CheckState.Checked.value or value==Qt.CheckState.Checked:selected.add(key)
        else:selected.discard(key)
        self.service.select(selected);self.dataChanged.emit(index,index,[Qt.ItemDataRole.CheckStateRole]);self.checks_changed.emit();return True
    def data(self,index,role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0<=index.row()<len(self.ids):return None
        key=self.ids[index.row()]
        if role==Qt.ItemDataRole.UserRole:return key
        a=self.service.assets.get(key)
        if a is None:return None
        m=a.metadata;c=index.column()
        if role==Qt.ItemDataRole.CheckStateRole and c==0 and a.kind=='video':return Qt.CheckState.Checked if a.id in self.service.selection.selected else Qt.CheckState.Unchecked
        if role==Qt.ItemDataRole.ForegroundRole and a.status=='已回收':return QColor('#8593a3')
        if role==Qt.ItemDataRole.ToolTipRole:return a.path+'\n'+asset_state(a)+'\n'+a.error
        if role==Qt.ItemDataRole.DecorationRole and c==0 and a.thumbnail:
            if a.thumbnail not in self.icons:
                if len(self.icons)>=200:self.icons.pop(next(iter(self.icons)))
                self.icons[a.thumbnail]=QIcon(a.thumbnail)
            return self.icons[a.thumbnail]
        if role not in (Qt.ItemDataRole.DisplayRole,Qt.ItemDataRole.UserRole+1):return None
        if role==Qt.ItemDataRole.UserRole+1:return self.sort_values[a.id][c]
        value=self.values[a.id][c]
        if c==8 and value=='unknown':return '未确认'
        if c==7 and a.status=='已回收':return asset_state(a)
        if c==4:return f'{value[0]} × {value[1]}' if m else '待分析' if a.kind in ('video','image') else '—'
        if c>=9:return datetime.fromtimestamp(value).strftime('%Y-%m-%d %H:%M:%S') if value else '未知'
        return '待分析' if value is None and a.kind=='video' else '—' if value is None else value

class AssetFilter(AssetProjection):
    busy_changed=Signal(bool)
    updated=Signal()
    failed=Signal(str)
    def __init__(self):
        super().__init__();self.condition='全部';self.allowed=None;self.criteria={};self.scope=None;self.independent=False;self.literal_query=None;self.sort_dirty=True;self._rank_model=None;self._rank_column=-1;self._rank_revision=-1;self._ranks=[];self.folder_sort=False;self._rank_folder=False
        self.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive);self.setFilterKeyColumn(0)
        self.closed=False;self.busy=False;self._accept=[];self._column=-1;self._order=Qt.SortOrder.AscendingOrder;self._generation=0;self._work=None
        self._timer=QTimer(self);self._timer.setSingleShot(True);self._timer.timeout.connect(self._advance)
    def mark_sort_dirty(self,*args):
        self.sort_dirty=True;self.request_update()
    def source_reset(self,*args):
        # Remove mappings before source row identities change.
        self.set_busy(True);self._accept=[];self.rank_items.setRowCount(0)
    def set_busy(self,value):
        if self.busy!=value:self.busy=value;self.busy_changed.emit(value)
    def stop_requests(self):
        self.closed=True;self._timer.stop();self._generation+=1;self._work=None
    def request_update(self):
        if self.closed:return
        self._generation+=1;self._work=None;self.sort_dirty=True
        model=self.sourceModel()
        if model is None:self._timer.stop();self.set_busy(False);return
        self.set_busy(True)
        if len(model.ids)<1000:self._advance(synchronous=True)
        else:self._timer.start(0)
    def _advance(self,synchronous=False):
        if self.closed:return
        try:self._advance_work(synchronous)
        except Exception as exc:
            self._timer.stop();self._work=None;self._accept=[]
            QSortFilterProxyModel.invalidate(self);self.set_busy(False)
            self.failed.emit('筛选 / 排序未完成：'+type(exc).__name__+' · '+str(exc))
    def _advance_work(self,synchronous=False):
        model=self.sourceModel()
        if model is None:return
        token=self._generation
        if self._work is None:
            self._work={'token':token,'row':0,'accept':[],'phase':'filter','size':len(model.ids)}
        work=self._work;began=perf_counter();size=work['size']
        if work['phase']=='filter':
            if (self.literal_query=='' and self.allowed is None and self.scope is None
                    and not self.criteria and self.condition=='全部'):
                # Unfiltered membership is known, with no per-row model crossing.
                work['accept']=[True]*size;work['row']=size
            while work['row']<size:
                row=work['row'];key=model.ids[row]
                work['accept'].append(self.accepts_asset_row(row,QModelIndex()))
                if self.folder_sort and key not in model.folder_keys:model.folder_keys[key]=folder_key(model.values[key][1],key)
                work['row']+=1
                if not synchronous and work['row']%128==0 and perf_counter()-began>.005:break
            if work['row']==size:
                if self._column>=0:self.prepare_sort_ranks(self._column)
                work.update(phase='ranks',row=0)
                if self.rank_items.rowCount()!=size:
                    self._accept=[];self.rank_items.setRowCount(size)
        if work['phase']=='ranks':
            # Default order is the source admission order. Qt can expose it
            # directly; do not manufacture N integer sort items for each append.
            natural=self._column<0 and self._order==Qt.SortOrder.AscendingOrder
            if natural:work['row']=size
            self.rank_items.blockSignals(True)
            try:
                while work['row']<size:
                    row=work['row'];rank=self._ranks[row] if self._column>=0 else row
                    if self._order==Qt.SortOrder.DescendingOrder:rank=size-1-rank
                    self.rank_items.setData(self.rank_items.index(row,0),rank,Qt.ItemDataRole.UserRole+1)
                    work['row']+=1
                    if not synchronous and work['row']%128==0 and perf_counter()-began>.005:break
            finally:self.rank_items.blockSignals(False)
            if work['row']==size:
                if token!=self._generation:return
                self._accept=work['accept'];QSortFilterProxyModel.sort(self,-1 if natural else 0,Qt.SortOrder.AscendingOrder);QSortFilterProxyModel.invalidate(self)
                self._work=None;self.sort_dirty=False;self.set_busy(False);self.updated.emit();return
        self._timer.start(0)
    def sortColumn(self):return self._column
    def sortOrder(self):return self._order
    def changed_sort_keys(self,columns):
        if self.sortColumn() in columns or 1 in columns:self.sort_dirty=True
        # Filter membership changes still require a real proxy refresh; repaint-only updates do not.
        relevant={8} if self.allowed is not None else set()
        if self.literal_query or self.literal_query is None:relevant.add(0)
        if self.condition!='全部':relevant.add(7)
        fields={'kind':8,'path':1,'min_size':2,'max_size':2,'codec':6,'duration_min':3,'width_min':4,'height_min':4}
        for key in self.criteria:
            if key in fields:relevant.add(fields[key])
            for name,column in (('created',9),('modified',10),('imported',11)):
                if key.startswith(name+'_'):relevant.add(column)
        if columns & (relevant|{self.sortColumn()}|({1} if self.folder_sort else set())):self.request_update()
    def setSourceModel(self,model):
        old=self.sourceModel()
        if old is not None:
            for signal in (old.modelReset,old.rowsInserted,old.rowsRemoved,old.layoutChanged):
                try:signal.disconnect(self.mark_sort_dirty)
                except (RuntimeError,TypeError):pass
            try:old.sort_keys_changed.disconnect(self.changed_sort_keys)
            except (AttributeError,RuntimeError,TypeError):pass
            old.modelAboutToBeReset.disconnect(self.source_reset);old.dataChanged.disconnect(self.relay_data)
        self._rank_model=model;self._rank_column=-1;self._rank_revision=-1;self._ranks=[];self.folder_sort=False;self._rank_folder=False
        super().setSourceModel(model);self.sort_dirty=True
        if model is not None:
            for signal in (model.modelReset,model.rowsInserted,model.rowsRemoved,model.layoutChanged):signal.connect(self.mark_sort_dirty)
            model.sort_keys_changed.connect(self.changed_sort_keys)
            model.modelAboutToBeReset.connect(self.source_reset);model.dataChanged.connect(self.relay_data)
            self.request_update()
    def sort_by_option(self,option):
        option=sort_index(option);column,order=sort_spec(option)
        self._sort(column,order,option==FOLDER_SORT)
    def sort(self,column,order=Qt.SortOrder.AscendingOrder):
        # Real table-header sorts leave the special mode; option calls use _sort directly.
        self._sort(column,order,False)
    def _sort(self,column,order,folder):
        same=(self._column,self._order,self.folder_sort)==(column,order,folder)
        if same and not self.sort_dirty:return
        self._column=column;self._order=order;self.folder_sort=folder;self.request_update()
    def invalidateFilter(self):self.request_update()
    def invalidate(self):self.request_update()
    def setFilterFixedString(self,text):
        query=text.casefold()
        if self.literal_query==query:return
        self.literal_query=query;self.request_update()
    def setFilterRegularExpression(self,expression):
        self._expression=QRegularExpression(expression);self._expression.setPatternOptions(QRegularExpression.PatternOption.CaseInsensitiveOption)
        self.literal_query=None;self.request_update()
    def data(self,index,role=Qt.ItemDataRole.DisplayRole):
        if self.independent and role==Qt.ItemDataRole.CheckStateRole:return None
        if self.independent and index.isValid() and index.column()==0 and role==Qt.ItemDataRole.DisplayRole:
            model=self.sourceModel();key=model.ids[self.mapToSource(index).row()]
            return model.values[key][0]+'\n'+model.details[key]+' · '+asset_state(model.service.assets[key])
        return super().data(index,role)
    def prepare_sort_ranks(self,column):
        model=self._rank_model
        if model is None:return
        revision=model.sort_revisions[1 if self.folder_sort else column]
        if self._rank_folder==self.folder_sort and self._rank_column==column and self._rank_revision==revision and len(self._ranks)==len(model.ids):return
        if self.folder_sort:
            self._ranks=model.folder_sort_ranks();self._rank_column=column;self._rank_revision=revision;self._rank_folder=True;return
        self._rank_folder=False
        # Python's stable key sort computes each key once, preserving the original source-row tie break.
        ids=model.ids;values=model.sort_values
        ordered=sorted(range(len(ids)),key=lambda row:values[ids[row]][column])
        ranks=[0]*len(ids)
        for rank,row in enumerate(ordered):ranks[row]=rank
        self._ranks=ranks;self._rank_column=column;self._rank_revision=model.sort_revisions[column]
    def filterAcceptsRow(self,row,parent):
        return row<len(self._accept) and self._accept[row]
    def accepts_asset_row(self,row,parent):
        model=self.sourceModel();key=model.ids[row];a=model.service.assets[key];c=self.criteria
        if self.literal_query is None:
            expression=getattr(self,'_expression',None)
            if expression is not None and not expression.match(model.values[key][0]).hasMatch():return False
        elif self.literal_query not in model.sort_values[key][0]:return False
        if self.allowed is not None and a.kind not in self.allowed:return False
        if self.scope is not None and a.id not in self.scope:return False
        if not c and self.condition=='全部':return True
        if c.get('kind') and a.kind!=c['kind']:return False
        if c.get('path','').casefold() not in a.path.casefold():return False
        if not c.get('min_size',0)<=a.size<=c.get('max_size',float('inf')):return False
        for field,value in [('created',a.created),('modified',a.mtime/1e9),('imported',a.imported)]:
            if not c.get(field+'_min',0)<=value<=c.get(field+'_max',float('inf')):return False
        for field in ('duration','width','height'):
            if field+'_min' in c and a.metadata.get(field,-1)<c[field+'_min']:return False
        if c.get('codec','').casefold() not in a.metadata.get('codec','').casefold():return False
        if self.condition=='全部':return True
        if self.condition=='离线/错误':return bool(model.service.states(a.id)&{'失败','文件失效'})
        return self.condition in model.service.states(a.id)

class WallDelegate(QStyledItemDelegate):
    def sizeHint(self, option, index):
        return self.parent().gridSize()
    def paint(self, painter, option, index):
        painter.save()
        r = option.rect.adjusted(5,5,-5,-5)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        source_model=index.model().sourceModel()
        asset=source_model.service.assets[index.data(Qt.ItemDataRole.UserRole)]
        from video_workbench.ui.visual import colors
        c=colors(option.widget);recycled=asset.status=='已回收';hover=bool(option.state & QStyle.StateFlag.State_MouseOver)
        current=source_model.service.selection.current==asset.id or option.widget.property('locatedAsset')==asset.id
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(QColor(c['recycled'] if recycled else c['selected'] if selected else c['panel']))
        painter.setPen(QPen(QColor(c['accent'] if selected or current else c['hover'] if hover else c['border']),2 if selected else 1))
        painter.drawRoundedRect(r,7,7)
        if not hasattr(self,'pictures'):self.pictures={}
        image_rect = r.adjusted(8,8,-8,-60)
        cache_key=(asset.thumbnail,image_rect.width(),image_rect.height())
        if asset.thumbnail and cache_key not in self.pictures:
            if len(self.pictures)>=100:self.pictures.pop(next(iter(self.pictures)))
            self.pictures[cache_key]=QPixmap(asset.thumbnail).scaled(image_rect.size(),Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation)
        pixmap=self.pictures.get(cache_key)
        if pixmap is not None and not pixmap.isNull():
            painter.drawPixmap(image_rect.center().x()-pixmap.width()//2, image_rect.center().y()-pixmap.height()//2, pixmap)
        else:
            painter.setPen(Qt.GlobalColor.gray)
            painter.drawText(image_rect, Qt.AlignmentFlag.AlignCenter, 'VIDEO')
        model = index.model().sourceModel()
        a = model.service.assets[index.data(Qt.ItemDataRole.UserRole)]
        painter.setPen(QColor(c['recycled_text'] if recycled else c['text']))
        painter.drawText(r.adjusted(10,r.height()-53,-8,-30), Qt.AlignmentFlag.AlignLeft, painter.fontMetrics().elidedText(Path(a.path).name, Qt.TextElideMode.ElideMiddle, r.width()-20))
        flags = ' · 已移入回收站' if recycled else ' · '+ '/'.join(sorted(model.service.states(a.id) - {'未入队'}))
        if model.service.selection.locked == a.id: flags += ' · 锁定'
        painter.setPen(QColor(c['recycled_text'] if recycled else c['muted']))
        painter.drawText(r.adjusted(10,r.height()-29,-8,-5), model.details[a.id]+flags)
        badge='已回收' if recycled else '离线' if a.status=='源文件离线' else '分析失败' if a.status=='分析失败' else ''
        if badge:
            width=painter.fontMetrics().horizontalAdvance(badge)+16;badge_rect=r.adjusted(r.width()-width-12,12,-12,-r.height()+36)
            painter.setPen(Qt.PenStyle.NoPen);painter.setBrush(QColor('#536071' if recycled else '#854c43'));painter.drawRoundedRect(badge_rect,4,4);painter.setPen(QColor('white'));painter.drawText(badge_rect,Qt.AlignmentFlag.AlignCenter,badge)
        if a.id in model.service.selection.selected:
            painter.setBrush(Qt.BrushStyle.NoBrush);painter.setPen(QColor(c['accent']));painter.drawRect(r.adjusted(1,1,-1,-1));painter.drawText(r.adjusted(r.width()-38,8,-8,-r.height()+34),'✓')
        painter.restore()

class Wall(QListView):
    hover = Signal(object)
    exited = Signal()
    size_changed = Signal(int)
    layout_changing = Signal()
    def __init__(self):
        super().__init__()
        self.grid_count = 4;self.card_width=0
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setUniformItemSizes(True)
        self.setMovement(QListView.Movement.Static)
        self.setMouseTracking(True)
        self.setItemDelegate(WallDelegate(self))
        self.setSelectionMode(QListView.SelectionMode.ExtendedSelection)
        self.entered.connect(lambda index: self.hover.emit(index))
    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.update_grid()
    def update_grid(self):
        if self.card_width:
            width=self.card_width
            columns=self.viewport().width()//width
            # Qt IconMode wraps one column early at an exact viewport multiple.
            # Leave one logical pixel at the row edge; keep the saved zoom target.
            if columns>1:width=min(width,(self.viewport().width()-1)//columns)
            size=QSize(width,max(150,int(self.card_width*.68)))
        else:
            columns=2 if self.grid_count==4 else 3;rows=3 if self.grid_count==9 else 2
            size=QSize(max(190,(self.viewport().width()-18)//columns),max(150,self.viewport().height()//rows))
        if size!=self.gridSize():self.layout_changing.emit();self.setGridSize(size)
    def wheelEvent(self,event):
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            delta=event.angleDelta().y() or event.pixelDelta().y()
            if delta:
                self.card_width=max(190,min(720,(self.card_width or self.gridSize().width())+(30 if delta>0 else -30)))
                self.update_grid();self.size_changed.emit(self.card_width)
            event.accept();return
        super().wheelEvent(event)
    def leaveEvent(self,event):
        self.exited.emit(); super().leaveEvent(event)


