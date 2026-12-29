"""On-demand file identity checks with cooperative in-process read registration.

Windows pathname consumers retain their normal semantics. No ancestor locks or
no-delete handles are held to close the check-to-open race.
"""
from contextlib import ExitStack
from pathlib import Path
import uuid
from video_workbench.infrastructure.media_reads import reading


def observed_identity(path):
    s=Path(path).stat()
    return dict(size=s.st_size,mtime_ns=s.st_mtime_ns,device=s.st_dev,
                file_id=s.st_ino,created_ns=s.st_ctime_ns)


def validate_identity(path,expected):
    actual=observed_identity(path)
    if not expected or 'size' not in expected or 'mtime_ns' not in expected:
        raise ValueError('缺少文件观察信息，请刷新素材后重试')
    keys=['size','mtime_ns']
    keys += [k for k in ('device','file_id','created_ns') if expected.get(k)]
    if any(actual[k]!=expected[k] for k in keys):
        raise ValueError('文件已变化；未执行本次操作。请刷新素材（F5），确认后重新播放或提交任务')
    return actual


class SourceRead:
    def __init__(self,path,expected):
        self.path=str(path);self.expected=dict(expected or {});self.stack=None
    def __enter__(self):
        if self.stack is not None:raise ValueError('重复登记读取')
        if not Path(self.path).is_file():raise ValueError('源文件不可用，请刷新素材后重试')
        stack=ExitStack()
        try:
            # Coordinate VW's own active tasks; this takes no filesystem locks.
            stack.enter_context(reading([self.path],'source-'+uuid.uuid4().hex,protect=False))
            validate_identity(self.path,self.expected)
            self.stack=stack;return self
        except BaseException:stack.close();raise
    def __exit__(self,*args):
        stack,self.stack=self.stack,None
        if stack is not None:stack.close()
