"""Small in-process C2 read gate plus Windows no-write/no-delete handles."""
from contextlib import contextmanager
from pathlib import Path
import os, threading

class ReadBusy(OSError):pass
_lock=threading.RLock()
_readers={}
_writers={}

def key(path):return os.path.normcase(os.path.abspath(path)).rstrip('\\/')
def overlaps(a,b):return a==b or a.startswith(b+os.sep) or b.startswith(a+os.sep)
def busy(path):
    k=key(path)
    with _lock:return any(overlaps(k,p) for paths in _readers.values() for p in paths)
def active():
    with _lock:return {owner:tuple(paths) for owner,paths in _readers.items()}

def identity(path):
    st=Path(path).stat()
    return {'path':key(path),'device':st.st_dev,'file_id':st.st_ino,'size':st.st_size,'mtime_ns':st.st_mtime_ns}

@contextmanager
def reading(paths,owner,*,protect=True):
    import win32file,win32con
    handles=[];registered=False;paths=tuple(dict.fromkeys(key(p) for p in paths))
    try:
        with _lock:
            if owner in _readers:raise ValueError('Duplicate read owner')
            if any(overlaps(p,w) for p in paths for ws in _writers.values() for w in ws):raise ReadBusy('文件操作进行中，未开始静态提帧')
            _readers[owner]=paths;registered=True
        for p in paths if protect else ():
            handles.append(win32file.CreateFile(p,win32con.GENERIC_READ,win32con.FILE_SHARE_READ,None,win32con.OPEN_EXISTING,win32con.FILE_ATTRIBUTE_NORMAL,None))
        yield {p:identity(p) for p in paths}
    finally:
        for h in handles:h.Close()
        with _lock:
            if registered:_readers.pop(owner,None)

@contextmanager
def mutation(paths):
    token=object();paths=tuple(key(p) for p in paths if p)
    with _lock:
        if any(overlaps(p,x) for p in paths for ps in _readers.values() for x in ps):raise ReadBusy('静态画质检查正在读取文件，请等待读取释放后重试')
        if any(overlaps(p,x) for p in paths for ps in _writers.values() for x in ps):raise ReadBusy('相关文件操作进行中')
        _writers[token]=paths
    try:yield
    finally:
        with _lock:_writers.pop(token,None)
