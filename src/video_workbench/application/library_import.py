"""Normal GUI import: exact-scope manifest or the original 50-item discovery path."""
import time
from video_workbench.application.background import ScanTask


class LibraryImportTask(ScanTask):
    def __init__(self,*args,repository,scope,refresh=False,**kwargs):
        super().__init__(*args,**kwargs);self.repository=repository;self.scope=scope;self.refresh=refresh
        self.session.library_scope=scope;self.session.library_ids=[];self.session.cache_hit=False
    def run(self):
        start=time.perf_counter();session=self.session;buffer=[]
        def error(message):session.errors.append(message);self.signals.error.emit(message)
        try:
            with self.repository.reader() as con:
                state=None
                if not self.refresh:
                    try:state=self.repository.manifest(con,self.scope)
                    except Exception as exc:
                        self.repository.invalidate(self.scope,'manifest:'+type(exc).__name__)
                if state is not None:
                    try:
                        session.cache_hit=True;session.cache_count=state['count'];session.soft_expired=state['soft_expired']
                        for rows in self.repository.pages(con,self.scope,roots=self.roots):
                            if self.cancel.is_set():break
                            self.send(rows);session.discovered+=len(rows);self.repository.cache_metrics['restored']+=len(rows)
                        self.repository.cache_metrics['hits']+=1
                    except Exception as exc:
                        session.cache_hit=False;self.repository.invalidate(self.scope,'payload:'+type(exc).__name__);state=None
                if state is None:
                    self.repository.cache_metrics['misses']+=1
                    for path in self.provider.discover(self.roots,self.cancel,error):
                        if self.cancel.is_set():break
                        try:buffer.append(self.repository.observe(con,path));session.discovered+=1
                        except OSError as exc:error(str(exc))
                        if len(buffer)>=50:self.send(buffer);buffer=[]
                    if buffer:self.send(buffer)
            session.status='扫描失败' if getattr(session,'import_error',False) else '已取消' if self.cancel.is_set() else '扫描完成'
        except Exception as exc:error(str(exc));session.status='扫描失败'
        session.elapsed=time.perf_counter()-start;self.signals.done.emit(session,self.batch)
