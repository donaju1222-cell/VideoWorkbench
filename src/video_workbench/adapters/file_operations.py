"""Windows Shell operations. No delete fallback; collisions fail closed."""
from pathlib import Path
import os,ctypes,time
import pythoncom
from win32com.shell import shell,shellcon
from win32com.server.policy import DesignatedWrapPolicy
from win32com.server.exception import COMException

class ProgressSink(DesignatedWrapPolicy):
    _com_interfaces_=[shell.IID_IFileOperationProgressSink]
    _public_methods_=['StartOperations','FinishOperations','PreRenameItem','PostRenameItem','PreMoveItem','PostMoveItem','PreCopyItem','PostCopyItem','PreDeleteItem','PostDeleteItem','PreNewItem','PostNewItem','UpdateProgress','ResetTimer','PauseTimer','ResumeTimer']
    def __init__(self):self._wrap_(self);self.result=None;self.recycle_path=''
    def PreDeleteItem(self,flags,item):
        if not flags & shellcon.TSF_DELETE_RECYCLE_IF_POSSIBLE:raise COMException('拒绝永久删除',scode=-2147467260)
    def PostDeleteItem(self,flags,item,hr,new):
        self.result=hr
        if not (hr & 0x80000000) and new:
            try:self.recycle_path=new.GetDisplayName(shellcon.SIGDN_FILESYSPATH)
            except pythoncom.com_error:pass
    def __getattr__(self,name):
        if name in self._public_methods_:return lambda *args:None
        raise AttributeError(name)

class FileOperationService:
    def execute(self,operation,path,target='',expected_identity=None):
        from video_workbench.infrastructure.media_reads import mutation
        from video_workbench.infrastructure.source_read import validate_identity
        with mutation([target] if operation=='copy' else [path,target]):
            if expected_identity:validate_identity(path,expected_identity)
            self.checked_at=time.perf_counter()
            return self._execute(operation,path,target)
    def _execute(self,operation,path,target=''):
        p=Path(path).absolute()
        if not p.exists() or p.is_symlink() or (hasattr(p,'is_junction') and p.is_junction()):raise ValueError('源文件无效或为链接')
        if p.parent==p:raise ValueError('不能操作磁盘根目录')
        dest=Path(target).absolute() if target else None
        if operation in ('copy','move','rename','restore'):
            if not dest or not dest.parent.is_dir():raise ValueError('目标目录不可用')
            if dest.exists():raise FileExistsError('目标已存在，请选择新名称；不会覆盖')
            if p.is_dir() and (dest==p or p in dest.parents):raise ValueError('不能移动或复制到自身目录')
        if operation=='recycle':
            if str(p).startswith('\\\\') or ctypes.windll.kernel32.GetDriveTypeW(p.anchor)!=3:raise ValueError('此位置不保证支持回收站，拒绝删除')
        pythoncom.CoInitialize()
        try:
            op=pythoncom.CoCreateInstance(shell.CLSID_FileOperation,None,pythoncom.CLSCTX_ALL,shell.IID_IFileOperation)
            op.SetOperationFlags(0x4|0x10|0x40|0x200|0x400|0x100000|0x80000|0x20000000)
            item=shell.SHCreateItemFromParsingName(str(p),None,shell.IID_IShellItem);sink=ProgressSink()
            if operation=='recycle':op.DeleteItem(item,pythoncom.WrapObject(sink,shell.IID_IFileOperationProgressSink))
            elif operation=='copy':op.CopyItem(item,shell.SHCreateItemFromParsingName(str(dest.parent),None,shell.IID_IShellItem),dest.name,None)
            elif operation in ('move','restore'):op.MoveItem(item,shell.SHCreateItemFromParsingName(str(dest.parent),None,shell.IID_IShellItem),dest.name,None)
            elif operation=='rename':op.RenameItem(item,dest.name,None)
            else:raise ValueError('未知文件操作')
            dispatch_gap_ms=(time.perf_counter()-self.checked_at)*1000
            op.PerformOperations()
            if op.GetAnyOperationsAborted():raise RuntimeError('文件操作被取消')
            if operation=='recycle':
                if p.exists() or sink.result is None or (sink.result & 0x80000000):raise RuntimeError(f'回收失败，结果 {sink.result}')
            elif not dest.exists() or (operation!='copy' and p.exists()):raise RuntimeError('文件操作结果校验失败')
            return {'operation':operation,'path':str(p),'target':str(dest) if dest else '', 'recycle_path':sink.recycle_path,'status':'成功','identity_check_to_shell_ms':dispatch_gap_ms}
        finally:pythoncom.CoUninitialize()
