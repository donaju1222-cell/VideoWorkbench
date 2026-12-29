from pathlib import Path
import time
from PySide6.QtCore import QObject,Signal,QRunnable,QThreadPool,QTimer,QCoreApplication,QEvent
from video_workbench.adapters.file_operations import FileOperationService
from video_workbench.domain.models import normalize,uid
from video_workbench.domain.classifier import classify,analysis_candidate
class OperationSignals(QObject):done=Signal(object)
class OperationTask(QRunnable):
    def __init__(self,requests,owner):super().__init__();self.requests=requests;self.owner=owner;self.signals=OperationSignals()
    def run(self):
        backend=FileOperationService()
        for request in self.requests:
            request=dict(request);context=request.pop('_family_context',[]);review=request.pop('_review',None);restore_of=request.pop('_restore_of',None);action_id=request.pop('_action_id');expected=request.pop('_expected_identity',None)
            size=None
            try:size=Path(request['path']).stat().st_size
            except OSError:pass
            try:
                self.owner.journal({'id':action_id,'operation':request['operation'],'path':request['path'],'target':request['target'],'status':'待核查','at':time.time(),'restore_of':restore_of,'review':review})
                if self.owner.s.repo.error:raise RuntimeError('操作意图未能持久化')
                if review:
                    self.owner.review_guard(*review)
                    import win32file
                    handle=win32file.CreateFile(request['path'],0x80000000,0,None,3,0,None);handle.Close()
                result=backend.execute(**request,**({'expected_identity':expected} if expected else {}))
            except Exception as exc:result={**request,'status':'失败','error':str(exc)}
            result.update(id=action_id,at=time.time(),size=size,_family_context=context,restore_of=restore_of,review=review)
            try:self.owner.journal(result)
            except Exception as exc:result['persistence_error']=str(exc)
            result['_family_context']=context
            self.signals.done.emit(result)
class FileOperations(QObject):
    changed=Signal(object)
    finished=Signal(object)
    def __init__(self,service):
        super().__init__();self.s=service;self.pool=QThreadPool(self);self.pool.setMaxThreadCount(1);self.history=self.s.repo.all('file_operation');self.background=None;self.players=[];self.inflight=set();self.waiting=[];self.closed=False
        import json
        for receipt in (self.s.repo.directory/'file-receipts').glob('*.json'):
            try:
                record=json.loads(receipt.read_text(encoding='utf8'))
                if record.get('id')==receipt.stem:
                    self.history=[x for x in self.history if x['id']!=record['id']];self.history.append(record)
            except (OSError,ValueError):pass
        self.timer=QTimer(self);self.timer.setInterval(100);self.timer.timeout.connect(self.dispatch_ready)
    def journal(self,result):
        import json,os
        root=self.s.repo.directory/'file-receipts';root.mkdir(exist_ok=True)
        path=root/(result['id']+'.json');temp=path.with_suffix('.new')
        payload={k:v for k,v in result.items() if k!='_family_context'}
        if result.get('_family_context'):payload['version_context']=result['_family_context']
        with temp.open('w',encoding='utf8') as stream:
            json.dump(payload,stream,ensure_ascii=False);stream.flush();os.fsync(stream.fileno())
        os.replace(temp,path)
        ticket=self.s.repo.atomic([('file_operation',payload['id'],payload)]);ticket.done.wait()
        if ticket.error:raise RuntimeError('文件动作记录写入失败：'+ticket.error)
    def run(self,operation,paths,target='',review=None,restore_of=None):
        if self.s.families.busy:
            self.s.families.diagnostic('来源信息正在保存，暂未执行文件操作，请稍后重试');return
        requests=[]
        for path in dict.fromkeys(paths):
            engine=getattr(self.s,'encoding',None)
            if engine and engine.active:
                source=normalize(engine.active.source_path);root=normalize(path)
                if hasattr(engine,'shared') and any(normalize(p)==root or normalize(p).startswith(root+'\\') for p in engine.shared.protected_sources(engine)):
                    self.s.families.diagnostic('参照视频正在寻优，暂未执行文件操作');continue
                if source==root or source.startswith(root+'\\'):continue
            if self.busy_path(path):continue
            try:
                expected=self.s.validate_path(path) if hasattr(self.s,'validate_path') else None
                context=self.s.families.capture_paths([path])
            except (OSError,ValueError) as exc:
                self.s.families.diagnostic('未执行文件操作，版本身份无法核实：'+str(exc));continue
            self.inflight.add(normalize(path));self.s.review_files_busy=True
            destination=str(Path(target)/Path(path).name) if operation in ('copy','move') else target
            action_id=uid();request={'operation':operation,'path':path,'target':destination,'_family_context':context,'_action_id':action_id,'_review':review,'_restore_of':restore_of,'_expected_identity':expected}
            requests.append(request)
        if not requests:return
        from video_workbench.infrastructure.media_reads import busy as reading
        if operation in ('recycle','move','rename','restore') and (self.background or any(reading(r['path']) or (r['target'] and reading(r['target'])) for r in requests)):
            if self.background:self.background.held_paths.update(normalize(r['path']) for r in requests)
            for player in self.players:
                source=player.player.source().toLocalFile()
                if source and self.busy_path(source):player.release()
            self.waiting.append((time.monotonic(),requests));self.timer.start()
        else:self.start(requests)
    def review_guard(self,batch_id,version_id):
        from video_workbench.application.review_cleanup import eligible
        return eligible(self.s,self,batch_id,version_id)
    def busy_path(self,path):
        path=normalize(path)
        return any(path==p or path.startswith(p+'\\') or p.startswith(path+'\\') for p in self.inflight)
    def start(self,requests):
        # Writer acknowledgement is checked off-thread before any Shell operation.
        task=OperationTask(requests,self);task.signals.done.connect(self.completed);self.pool.start(task)
    def dispatch_ready(self):
        for started,requests in list(self.waiting):
            elapsed=time.monotonic()-started
            active=[self.s.assets.get(k) or self.s.transient.get(k) for k in self.background.pending] if self.background else []
            roots=[normalize(r['path']) for r in requests]
            busy=any(a and any(normalize(a.path)==p or normalize(a.path).startswith(p+'\\') for p in roots) for a in active)
            from video_workbench.infrastructure.media_reads import busy as reading
            busy=busy or any(reading(r['path']) or (r['target'] and reading(r['target'])) for r in requests)
            if elapsed<.2 or busy and elapsed<30:continue
            self.waiting.remove((started,requests))
            if busy:
                for r in requests:self.completed({**r,'status':'失败','error':'等待本程序媒体读取释放文件超时；未执行文件操作'})
            else:self.start(requests)
        if not self.waiting:self.timer.stop()
    def shutdown(self):
        self.closed=True;self.timer.stop()
        for _,requests in self.waiting:
            for r in requests:self.completed({**r,'status':'失败','error':'关闭程序，已取消尚未开始的文件操作'})
        self.waiting.clear();self.pool.waitForDone();QCoreApplication.sendPostedEvents(self,QEvent.Type.MetaCall)
    def completed(self,result):
        path=normalize(result['path']);self.inflight.discard(path);self.s.review_files_busy=bool(self.inflight)
        if self.background:self.background.held_paths.discard(path)
        result.setdefault('id',uid());result.setdefault('at',time.time());self.history=[r for r in self.history if r['id']!=result['id']];self.history.append(result);changed=[]
        if result['status']=='成功' and result['operation']!='copy':
            old=normalize(result['path'])
            for a in [*self.s.assets.values(),*self.s.transient.values()]:
                path=normalize(a.path)
                if result['operation']=='restore' and path==normalize(result['target']):
                    a.status='待分析' if analysis_candidate(a) else '已索引';a.error=''
                    from video_workbench.infrastructure.source_read import observed_identity
                    a.identity=observed_identity(a.path);a.size=a.identity['size'];a.mtime=a.identity['mtime_ns']
                    if a.id in self.s.assets:self.s.save('asset',a)
                    changed.append(a.id)
                elif path==old or path.startswith(old+'\\'):
                    if result['operation']=='recycle':a.status='已回收'
                    else:
                        suffix=Path(a.path).relative_to(Path(result['path'])) if path!=old else Path('.')
                        self.s.paths.pop(path,None);a.path=normalize(str(Path(result['target'])/suffix));
                        if a.id in self.s.assets:self.s.paths[a.path]=a.id
                        a.kind=classify(a.path);a.status='待分析' if analysis_candidate(a) else '已索引';a.thumbnail='';a.metadata={}
                    if result['operation']!='recycle':
                        from video_workbench.infrastructure.source_read import observed_identity
                        a.identity=observed_identity(a.path);a.size=a.identity['size'];a.mtime=a.identity['mtime_ns']
                    session=self.s.sessions.get(a.id)
                    if session:session.version+=1;session.preview_path='';session.preview_state='参数待应用';self.s.save('session',session,a.id)
                    if a.id in self.s.assets:self.s.save('asset',a)
                    changed.append(a.id)
        context=result.pop('_family_context',[])
        if context:result['version_context']=context
        if context:self.s.families.record_path_result(result,context)
        self.s.repo.save('file_operation',result['id'],result);self.changed.emit(changed);self.finished.emit(result)
    def restore(self,record):
        if any(r.get('restore_of')==record['id'] and r['status']=='成功' for r in self.history):raise ValueError('此记录已还原，不重复执行')
        source=record.get('recycle_path');dest=record['path']
        if source and record.get('version_context'):
            from video_workbench.application.families import file_identity
            now=file_identity(source)
            for context in record['version_context']:
                old=context.get('observed',context['identity'])
                if any(now[k]!=old[k] for k in ('device','file_id','size','mtime_ns')):raise ValueError('回收文件身份不符，未还原')
        if not source or not Path(source).exists() or Path(dest).exists():raise ValueError('无法可靠恢复；请在系统回收站中检查')
        self.run('restore',[source],dest,restore_of=record['id'])
