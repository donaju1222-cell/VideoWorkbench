"""Indexed-asset sorting options. Existing persisted indices 0..7 stay unchanged."""
import ntpath
import re
from PySide6.QtCore import Qt

SORT_LABELS=('名称 ↑','名称 ↓','大小 ↑','大小 ↓','修改日期 ↑','修改日期 ↓','导入顺序 ↑','导入顺序 ↓','按文件夹排列','默认')
SORT_COLUMNS=(0,0,2,2,10,10,11,11,0,-1)
FOLDER_SORT=8
DEFAULT_SORT=9
_DIGITS=re.compile(r'([0-9]+)')

def sort_index(value):
    return value if type(value) is int and 0<=value<len(SORT_LABELS) else 0

def sort_spec(value):
    index=sort_index(value)
    return SORT_COLUMNS[index],Qt.SortOrder.DescendingOrder if index<8 and index%2 else Qt.SortOrder.AscendingOrder

def folder_key(path,asset_id):
    # Pure lexical Windows normalization: no resolve/stat or directory enumeration.
    parent,name=ntpath.split(ntpath.normpath(path).casefold())
    natural=tuple((1,int(part)) if part and part.isascii() and part.isdecimal() else (0,part) for part in _DIGITS.split(name))
    # Numeric ties (e.g. 02/2), case aliases and identical paths remain deterministic.
    return parent,natural,name,str(asset_id)
