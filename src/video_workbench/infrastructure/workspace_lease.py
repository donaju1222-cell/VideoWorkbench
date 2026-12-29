"""Exclusive new-version writer lease; refuses detected legacy writers at startup."""
from pathlib import Path
import os

class WorkspaceLease:
    def __init__(self,directory):
        self.file=None
        directory=Path(directory).resolve();db=os.path.normcase(str(directory/'workspace.sqlite3'))
        import psutil
        for process in psutil.process_iter(['pid','name']):
            if process.pid==os.getpid():continue
            name=(process.info['name'] or '').lower()
            if not (name.startswith('videoworkbench') or name.startswith('python')):continue
            try:
                if any(os.path.normcase(f.path)==db for f in process.open_files()):
                    raise RuntimeError('此数据目录正被其他工作台进程使用，请先退出旧版本')
            except (psutil.NoSuchProcess,psutil.AccessDenied):pass
        self.file=open(directory/'.workbench-writer.lock','a+b')
        try:
            import msvcrt
            if self.file.tell()==0:self.file.write(b'0');self.file.flush()
            self.file.seek(0);msvcrt.locking(self.file.fileno(),msvcrt.LK_NBLCK,1)
        except Exception:
            self.file.close();self.file=None
            raise RuntimeError('同一数据目录只允许一个新版工作台写入')
    def close(self):
        if self.file:
            import msvcrt
            self.file.seek(0);msvcrt.locking(self.file.fileno(),msvcrt.LK_UNLCK,1);self.file.close();self.file=None
