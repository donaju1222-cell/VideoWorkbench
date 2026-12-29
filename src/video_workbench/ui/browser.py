from pathlib import Path
from PySide6.QtCore import Signal, QDir, QSortFilterProxyModel
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QLineEdit,QPushButton,QTreeView,QSplitter,QFileSystemModel,QAbstractItemView
from video_workbench.adapters.discovery import VIDEO

class DiskFilter(QSortFilterProxyModel):
    def __init__(self,parent=None):super().__init__(parent);self.query='';self.kind=''
    def filterAcceptsRow(self,row,parent):
        from video_workbench.domain.classifier import classify
        source=self.sourceModel();index=source.index(row,0,parent)
        if source.isDir(index):return True
        path=source.filePath(index)
        return self.query.casefold() in Path(path).name.casefold() and (not self.kind or classify(path)==self.kind)
    def lessThan(self,left,right):
        source=self.sourceModel();a=source.fileInfo(left);b=source.fileInfo(right);column=left.column()
        if a.isDir()!=b.isDir():return a.isDir()
        if column==1:return a.size()<b.size()
        if column==3:return a.lastModified()<b.lastModified()
        return str(source.data(left)).casefold()<str(source.data(right)).casefold()

class Browser(QWidget):
    selected = Signal(str)
    opened = Signal(str)
    imported = Signal(list)
    def __init__(self):
        super().__init__()
        self.history, self.cursor = [], -1
        layout = QVBoxLayout(self)
        bar = QHBoxLayout()
        self.address = QLineEdit(str(Path.home()))
        for name, action in [('后退', lambda: self.travel(-1)), ('前进',lambda: self.travel(1)), ('上级',lambda: self.navigate(str(Path(self.address.text()).parent))), ('刷新',self.refresh)]:
            b=QPushButton(name); b.clicked.connect(action); bar.addWidget(b)
        bar.addWidget(self.address,1)
        self.address.returnPressed.connect(lambda: self.navigate(self.address.text()))
        layout.addLayout(bar)
        split=QSplitter()
        self.dirs=QFileSystemModel(self); self.dirs.setFilter(QDir.Filter.AllDirs | QDir.Filter.NoDotAndDotDot | QDir.Filter.Drives); self.dirs.setRootPath('')
        self.tree=QTreeView(); self.tree.setModel(self.dirs)
        for col in range(1,4): self.tree.hideColumn(col)
        self.files=QFileSystemModel(self); self.files.setRootPath('')
        self.filtered=DiskFilter(self);self.filtered.setSourceModel(self.files)
        self.list=QTreeView(); self.list.setModel(self.filtered); self.list.setRootIsDecorated(False); self.list.setSortingEnabled(True)
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        split.addWidget(self.tree); split.addWidget(self.list); split.setSizes([200,500]); layout.addWidget(split,1)
        self.tree.clicked.connect(lambda i:self.navigate(self.dirs.filePath(i)))
        self.list.clicked.connect(self.click)
        self.list.doubleClicked.connect(self.double)
        bottom=QHBoxLayout(); self.filter=QLineEdit(); self.filter.setPlaceholderText('文件过滤，例如 *.mp4')
        self.filter.textChanged.connect(lambda x:self.files.setNameFilters([x] if x else [])); self.files.setNameFilterDisables(False)
        bottom.addWidget(self.filter)
        b=QPushButton('将选中项加入工作区'); b.clicked.connect(self.add); bottom.addWidget(b); layout.addLayout(bottom)
        self.navigate(str(Path.home()))
    def navigate(self,path,remember=True):
        if not Path(path).is_dir(): return
        path=str(Path(path).resolve()); self.address.setText(path); self.list.setRootIndex(self.filtered.mapFromSource(self.files.index(path)))
        if remember:
            self.history=self.history[:self.cursor+1]+[path]; self.cursor=len(self.history)-1
    def travel(self,delta):
        target=self.cursor+delta
        if 0<=target<len(self.history): self.cursor=target; self.navigate(self.history[target],False)
    def refresh(self):
        path=self.address.text(); self.files.setRootPath(''); self.files.setRootPath(path); self.navigate(path,False)
    def click(self,index):
        path=self.file_path(index)
        if Path(path).suffix.lower() in VIDEO: self.selected.emit(path)
    def double(self,index):
        path=self.file_path(index)
        if Path(path).is_dir(): self.navigate(path)
        elif Path(path).suffix.lower() in VIDEO: self.opened.emit(path)
    def add(self): self.imported.emit([self.file_path(i) for i in self.list.selectionModel().selectedRows(0)])

    def file_path(self,index):return self.files.filePath(self.filtered.mapToSource(index))
    def set_file_filter(self,query='',kind=''):
        self.filtered.query=query;self.filtered.kind=kind;self.filtered.invalidateFilter()
