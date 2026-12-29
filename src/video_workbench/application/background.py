from pathlib import Path
from dataclasses import asdict,replace
from threading import Event,Semaphore
from collections import defaultdict
import time,shutil
from PySide6.QtCore import QCoreApplication,QEvent,QObject,Signal,QRunnable,QThreadPool,QTimer,QSize,Qt
from PySide6.QtGui import QImageReader
from video_workbench.domain.models import MediaAsset,SidecarAsset,ScanSession
from video_workbench.adapters.discovery import NativeDiscovery,EverythingDiscovery
from video_workbench.adapters.media import MediaTools

from video_workbench.domain.classifier import is_ambiguous,asset_kind,analysis_candidate,with_evidence,stream_kind,typescript_source

class Signals(QObject):
    found=Signal(object,str,object)
    analyzed=Signal(str,object,str,str,object)
    error=Signal(str)
    done=Signal(object,str)
    refreshed=Signal(object)

class ScanTask(QRunnable):
    def __init__(self,provider,roots,batch,cancel,gate):
        super().__init__();self.provider,self.roots,self.batch,self.cancel,self.gate=provider,roots,batch,cancel,gate;self.signals=Signals();self.session=ScanSession(roots)
    def send(self,buffer):
        while not self.cancel.is_set():
            if self.gate.acquire(timeout=.1):self.signals.found.emit(buffer,self.batch,self.session);return
    def run(self):
        start=time.perf_counter();session=self.session;buffer=[]
        def error(message):session.errors.append(message);self.signals.error.emit(message)
        try:
            for path in self.provider.discover(self.roots,self.cancel,error):
                try:buffer.append(MediaAsset.from_path(path));session.discovered+=1
                except OSError as exc:error(str(exc))
                if len(buffer)>=50:self.send(buffer);buffer=[]
            if buffer:self.send(buffer)
            session.status='扫描失败' if getattr(session,'import_error',False) else '已取消' if self.cancel.is_set() else '扫描完成'
        except Exception as exc:error(str(exc));session.status='扫描失败'
        session.elapsed=time.perf_counter()-start;self.signals.done.emit(session,self.batch)

class AnalysisTask(QRunnable):
    def __init__(self,asset,tools,force_thumbnail=False):super().__init__();self.asset,self.tools,self.signals=replace(asset,metadata=dict(asset.metadata)) if is_ambiguous(asset.path) else asset,tools,Signals();self.force_thumbnail=force_thumbnail
    def run(self):
        guard=getattr(self,'source_guard',None)
        if guard is None:return self._analyze()
        try:
            with guard:self._analyze()
        except Exception as exc:self.signals.analyzed.emit(self.asset.id,{'_analysis_object':self.request_object},'',str(exc),(self.asset.path,self.asset.size,self.asset.mtime))
    def _analyze(self):
        a=self.asset;metadata={};thumbnail='';error=''
        try:
            if is_ambiguous(a.path):
                reason='unconfirmed'
                try:
                    metadata=asdict(self.tools.probe(a,allow_nonvideo=True));kind=stream_kind(metadata)
                    if kind in ('video','audio'):reason='ffprobe-'+kind
                    elif typescript_source(a.path):reason='typescript-text'
                    else:error='未发现可确认的视频或音频流'
                except Exception as exc:
                    error=str(exc)
                    if typescript_source(a.path):reason='typescript-text';error=''
                metadata=with_evidence(a,metadata,reason)
                if reason=='ffprobe-video':thumbnail=self.tools.thumbnail(replace(a,metadata=metadata),force=self.force_thumbnail)
            elif a.kind=='image':
                reader=QImageReader(a.path);reader.setAutoTransform(True);size=reader.size()
                if not size.isValid():raise ValueError(reader.errorString())
                metadata={'width':size.width(),'height':size.height(),'codec':bytes(reader.format()).decode(errors='replace')}
                reader.setScaledSize(size.scaled(QSize(1600,1000),Qt.AspectRatioMode.KeepAspectRatio))
                image=reader.read()
                if image.isNull():raise ValueError(reader.errorString())
                thumbnail=str(self.tools.cache/(self.tools.key(a)+'.jpg'))
                if not image.save(thumbnail):raise ValueError('图片缓存写入失败')
                if self.tools.lifecycle:self.tools.lifecycle.cache(thumbnail)
            elif a.kind=='video':
                metadata=asdict(self.tools.probe(a));thumbnail=self.tools.thumbnail(a,force=self.force_thumbnail)
            else:raise ValueError('普通文件不会提交媒体分析')
        except Exception as exc:
            error=str(exc)
            if self.force_thumbnail:thumbnail=a.thumbnail
        if hasattr(self,'request_object'):metadata['_analysis_object']=self.request_object
        self.signals.analyzed.emit(a.id,metadata,thumbnail,error,(a.path,a.size,a.mtime))

class RefreshTask(QRunnable):
    def __init__(self,assets,generation=0,cancel=None):
        super().__init__();self.assets=assets;self.generation=generation;self.cancel=cancel or Event();self.signals=Signals()
    def run(self):
        buffer=[]
        for snapshot in self.assets:
            if self.cancel.is_set():break
            key,path,size,mtime,*_=snapshot;identity=None
            try:
                st=Path(path).stat();observed_size,observed_mtime=st.st_size,st.st_mtime_ns
                identity=(st.st_dev,st.st_ino) if st.st_ino else None;error=''
            except OSError as exc:observed_size,observed_mtime,error=size,mtime,str(exc)
            buffer.append((self.generation,snapshot,observed_size,observed_mtime,error,identity))
            if len(buffer)>=100:
                if not self.cancel.is_set():self.signals.refreshed.emit(buffer)
                buffer=[]
        if buffer and not self.cancel.is_set():self.signals.refreshed.emit(buffer)

class Background(QObject):
    changed=Signal()
    rows_changed=Signal(object)
    progress=Signal(str)
    batch_changed=Signal()
    scan_finished=Signal()
    def __init__(self,service):
        super().__init__();self.service=service;self.scan_pool=QThreadPool(self);self.scan_pool.setMaxThreadCount(1);self.media_pool=QThreadPool(self)
        self.cancel=Event();self.active=0;self.pending=set();self.tasks=set();self.tokens={};self.gate=Semaphore(4);self.sidecar_paths={s.path for s in service.sidecars}
        self.metrics={'receive_s':0.,'analyzed_s':0.,'refresh_s':0.,'scan_s':0.};self.priority=[];self.force_thumbnails=set();self.closed=False;self.space_retried=set();self.tool_retried=set();self.space_checked=-10.;self.cache_space_ok=False;self.held_paths=set()
        self.kind_priority=set();self.refresh_generation=0;self.refresh_cancel=Event();self.file_identities={}
        self.batch_timer=QTimer(self);self.batch_timer.setSingleShot(True);self.batch_timer.timeout.connect(self.batch_changed)
        self.cache_capacity=lambda session:True;self.deferred_imports=[];self.import_epoch=0
        self.import_timer=QTimer(self);self.import_timer.setInterval(20);self.import_timer.timeout.connect(self.drain_imports)
        self.analysis_tokens={};self.cached_thumbnail=lambda a:False;self.broken_thumbnail=lambda a:False
        self.configure()
        # Old hidden ambiguous entries stay unknown until requested; do not
        # launch thousands of probes just because a source-code tree is indexed.
        if service.selection.current:self.queue_classification([service.selection.current])
    def queue_classification(self,ids):
        for key in ids:
            a=self.service.assets.get(key) or self.service.transient.get(key)
            if a and is_ambiguous(a.path) and a.status=='待分析':self.kind_priority.add(key)
        self.dispatch()
    def configure(self):
        s=self.service.settings;self.media_pool.setMaxThreadCount(s.workers)
        self.tools=MediaTools(Path(s.cache) if s.cache else self.service.repo.directory/'cache',s.ffprobe,s.ffmpeg,self.service.lifecycle)
        import threading
        threading.Thread(target=self.service.lifecycle.evict_cache,daemon=True).start()
        native=NativeDiscovery([str(self.tools.cache),str(self.service.repo.directory)],all_files=True,directory_excluded=[s.output])
        self.provider=EverythingDiscovery(s.everything,s.indexed_roots,native) if s.scan_backend=='everything' else native
    def scan(self,roots,batch='',refresh=False):
        roots=list(dict.fromkeys(roots));self.last_roots=roots
        if not self.active:self.cancel.clear()
        token=self.cancel if not batch else Event();self.tokens[batch]=token
        if getattr(self.service.repo,'library',False):
            from video_workbench.application.library_import import LibraryImportTask
            from video_workbench.infrastructure.library import scope_key
            policy={'provider_scope':getattr(self.provider,'cache_scope',None),'backend':self.service.settings.scan_backend,'excluded':[str(self.tools.cache),str(self.service.repo.directory),self.service.settings.output],'indexed_roots':list(self.service.settings.indexed_roots),'everything':self.service.settings.everything}
            task=LibraryImportTask(self.provider,roots,batch,token,self.gate,repository=self.service.repo,scope=scope_key(roots,policy),refresh=refresh)
        else:task=ScanTask(self.provider,roots,batch,token,self.gate)
        task.session.library_refresh=refresh
        if refresh and getattr(self.service.repo,'library',False):
            from video_workbench.domain.models import normalize
            normalized=[normalize(p) for p in roots]
            task.session.prior_scope={a.id:a.path for a in self.service.assets.values() if any(a.path==p or a.path.startswith(p+'\\') for p in normalized)}
        task.session.import_epoch=self.import_epoch
        task.signals.found.connect(self.receive);task.signals.error.connect(self.log_error);task.signals.done.connect(self.finish)
        self.tasks.add(task);self.active+=1;self.scan_pool.start(task)
    def cancel_scan(self,batch=None):
        if batch is None:
            self.cancel.set()
            for token in self.tokens.values():token.set()
        elif batch in self.tokens:self.tokens[batch].set()
    def log_error(self,message):
        self.service.repo.save('log',str(time.time_ns()),{'message':message})
        self.progress.emit(message)
    def receive(self,items,batch_id,session=None):
        if session is not None and getattr(session,'cache_hit',False) and not self.closed and not self.cache_capacity(session):
            self.deferred_imports.append((items,batch_id,session));self.import_timer.start();return
        Background.accept_import(self,items,batch_id,session)
    def drain_imports(self):
        while self.deferred_imports:
            items,batch_id,session=self.deferred_imports[0]
            if not self.closed and not self.cancel.is_set() and not self.cache_capacity(session):break
            self.deferred_imports.pop(0);self.accept_import(items,batch_id,session)
        if not self.deferred_imports:self.import_timer.stop()
    def accept_import(self,items,batch_id,session=None):
        try:
            if getattr(self,'closed',False) or (session is not None and getattr(session,'import_epoch',getattr(self,'import_epoch',0))!=getattr(self,'import_epoch',0)):return
            self._receive_items(items,batch_id,session)
        except Exception as exc:
            # Preserve accepted assets, stop further discovery, surface partial failure.
            if session is not None:
                session.import_error=True
                session.errors.append('素材接收失败：'+str(exc))
            self.cancel_scan(batch_id or None)
            try:self.log_error('素材接收失败，已停止扫描；部分数据可能尚未持久化：'+str(exc))
            except Exception:self.progress.emit('素材接收失败；数据库不可用，请保留现场并核查')
        finally:
            self.gate.release()
            self.changed.emit()

    def _receive_items(self,items,batch_id,session=None):
        from contextlib import nullcontext
        admission=getattr(self.service.repo,'admissions',nullcontext)
        with admission():self._admit_items(items,batch_id,session)
    def _admit_items(self,items,batch_id,session=None):
        start=time.perf_counter();batch=next((b for b in self.service.batches if b.id==batch_id),None);new=[];updated=[];selected=set(self.service.selection.selected)
        for item in items:
            was_new=item.path not in self.service.paths;asset=self.service.add(item)
            if session is not None and hasattr(session,'library_ids'):session.library_ids.append(asset.id)
            if was_new:new.append(asset.id)
            else:updated.append(asset.id)
            if batch:
                if is_ambiguous(asset.path) and asset.kind=='unknown':
                    origins=asset.metadata.setdefault('_classification_batches',[])
                    if batch.id not in origins:origins.append(batch.id);self.service.save('asset',asset)
                batch.discovered+=1
                if asset.kind=='video' and asset.id not in batch.asset_ids:
                    batch.asset_ids.append(asset.id);batch.selected_ids.append(asset.id);selected.add(asset.id)
            if asset.kind in ('audio','subtitle') and asset.path not in self.sidecar_paths:
                side=SidecarAsset(asset.path,'字幕' if asset.kind=='subtitle' else '音轨');self.service.sidecars.append(side);self.sidecar_paths.add(asset.path);self.service.save('sidecar',side)
        if session is not None:
            session.import_added=getattr(session,'import_added',0)+len(new)
            session.import_existing=getattr(session,'import_existing',0)+len(updated)
        self.service.selection.selected=list(selected)
        if batch:self.service.save('batch',batch);self.service.workflow.capture(batch)
        self.queue_classification(new+updated)
        if updated:self.rows_changed.emit(updated)
        if not self.batch_timer.isActive():self.batch_timer.start(200)
        origin='历史清单恢复（使用文件时校验）' if session is not None and getattr(session,'cache_hit',False) else self.service.settings.scan_backend
        self.progress.emit(f'{origin} · 活动素材 {len(self.service.assets)} 项 · 导入任务 {self.active}')
        self.metrics['receive_s']+=time.perf_counter()-start
    def finish(self,session,batch_id):
        if any(s is session for _,_,s in getattr(self,'deferred_imports',[])):
            QTimer.singleShot(20,lambda:self.finish(session,batch_id));return
        if getattr(session,'import_error',False):session.status='扫描失败'
        try:self._finish_scan(session,batch_id)
        except Exception as exc:
            session.status='扫描失败'
            try:self.log_error('扫描收尾失败，未确认持久化：'+str(exc))
            except Exception:self.progress.emit('扫描收尾失败；请核查数据库，未确认保存成功')
        finally:self.scan_finished.emit()

    def _finish_scan(self,session,batch_id):
        if hasattr(session,'library_scope') and not session.cache_hit and session.status=='扫描完成' and not session.errors:
            self.service.repo.snapshot(session.library_scope,session.library_ids)
            missing=[];present=set(session.library_ids)
            for key,path in getattr(session,'prior_scope',{}).items():
                a=self.service.assets.get(key)
                if a is not None and key not in present:
                    a.status='源文件离线';a.error='显式刷新未在该范围发现；未改写文件或历史任务';self.service.save('asset',a);missing.append(key)
            if missing:self.rows_changed.emit(missing)
        self.metrics['scan_s']+=session.elapsed;self.active-=1;self.service.save('scan',session);batch=next((b for b in self.service.batches if b.id==batch_id),None)
        if batch:
            batch.status='扫描失败' if not session.discovered and session.errors else '等待确认' if session.status=='扫描完成' else session.status;batch.failures=len(session.errors);batch.discovered=session.discovered;self.service.save('batch',batch)
        # Indexed stem lookup replaces the original sidecars × videos cross product.
        stems=defaultdict(list)
        for a in self.service.assets.values():
            if a.kind=='video':p=Path(a.path);stems[(str(p.parent),p.stem)].append(a.id)
        for side in self.service.sidecars:
            p=Path(side.path);stem=p.stem;candidates=[]
            while stem:
                candidates+=stems.get((str(p.parent),stem),[])
                if '.' not in stem:break
                stem=stem.rsplit('.',1)[0]
            if candidates!=side.candidates:side.candidates=candidates;self.service.save('sidecar',side)
        self.service.persist_settings()
        summary=f'{session.status} · 发现 {session.discovered} · 新增 {getattr(session,"import_added",0)} · 已在库 {getattr(session,"import_existing",0)} · 错误/跳过 {len(session.errors)}'
        if getattr(session,'cache_hit',False):summary=f'历史清单恢复完成 · {session.discovered} 项 · 未全量核对磁盘；F5显式刷新'+(' · 清单已软过期' if getattr(session,'soft_expired',False) else '')
        if session.errors:summary+='；'+session.errors[0]
        self.progress.emit(summary);self.batch_changed.emit()
        if not self.active:self.tasks.clear()
    def path_held(self,path):
        from video_workbench.domain.models import normalize
        path=normalize(path)
        return any(path==p or path.startswith(p+'\\') for p in self.held_paths)
    def regenerate_thumbnails(self,ids):
        ids=[key for key in dict.fromkeys(ids) if key in self.service.assets and self.service.assets[key].kind=='video']
        self.force_thumbnails.update(ids);self.analyze(ids)
    def analyze(self,ids):
        ids=list(dict.fromkeys(ids))
        if getattr(self.service.repo,'library',False):
            for key in ids:
                a=self.service.assets.get(key) or self.service.transient.get(key)
                # Check only the requested representation, never source identity for browsing.
                # A live in-memory icon remains usable even after disk eviction.
                if a and a.kind in ('video','image') and a.status=='分析完成' and not self.cached_thumbnail(a) and (not a.thumbnail or not Path(a.thumbnail).is_file() or self.broken_thumbnail(a)):
                    if a.kind=='video' and a.thumbnail:self.force_thumbnails.add(key)
                    a.thumbnail='';a.status='待分析'
        self.priority=ids;self.dispatch()
    def retry_failed_analysis(self,ids):
        keys=[]
        for key in dict.fromkeys(ids):
            a=self.service.assets.get(key) or self.service.transient.get(key)
            if a and a.status=='分析失败' and analysis_candidate(a) and key not in self.pending and not self.path_held(a.path):
                a.error='';a.status='待分析';self.service.save('asset',a);keys.append(key)
        if keys:
            self.rows_changed.emit(keys);self.analyze(keys)
    def recoverable_tool_failure(self,a):
        if a.status!='分析失败' or not ('[WinError 2]' in a.error or a.error.startswith('分析工具不可用：')):return False
        identity=(a.id,a.path,a.size,a.mtime,self.tools.ffprobe,self.tools.ffmpeg)
        if identity in self.tool_retried:return False
        if not all(shutil.which(x) for x in (self.tools.ffprobe,self.tools.ffmpeg)):return False
        self.tool_retried.add(identity)
        return True
    def recoverable_space_failure(self,asset):
        # A persisted ENOSPC is a transient analysis failure, not a decode verdict.
        # Only visible-priority items, once per fingerprint per app run; no full scan.
        identity=(asset.id,asset.path,asset.size,asset.mtime)
        if asset.status!='分析失败' or '[Errno 28]' not in asset.error or identity in self.space_retried:return False
        now=time.monotonic()
        if now-self.space_checked>=5:
            self.space_checked=now
            try:self.cache_space_ok=shutil.disk_usage(self.tools.cache).free>=512*1024**2
            except OSError:self.cache_space_ok=False
        return self.cache_space_ok and Path(asset.path).is_file()
    def dispatch(self):
        if self.closed:return
        for key in dict.fromkeys([*self.priority,*self.kind_priority]):
            if len(self.pending)>=self.service.settings.workers:break
            a=self.service.assets.get(key) or self.service.transient.get(key)
            if key in self.kind_priority and (not a or a.status!='待分析'):self.kind_priority.discard(key)
            if a and analysis_candidate(a) and key not in self.pending and not self.path_held(a.path) and (a.status=='待分析' or key in self.force_thumbnails or self.recoverable_space_failure(a) or self.recoverable_tool_failure(a)):
                if a.status=='分析失败':self.space_retried.add((a.id,a.path,a.size,a.mtime))
                force=key in self.force_thumbnails;self.force_thumbnails.discard(key)
                self.pending.add(key);task=AnalysisTask(a,self.tools,force)
                if getattr(self.service.repo,'library',False):
                    task.asset=replace(a,metadata=dict(a.metadata));task.source_guard=self.service.source_read(a,'analysis');task.request_object=id(a);self.analysis_tokens[key]=id(a)
                task.signals.analyzed.connect(self.analyzed);self.media_pool.start(task)
    def analyzed(self,key,meta,thumbnail,error,fingerprint):
        meta=dict(meta);request=meta.pop('_analysis_object',None)
        if request is not None:
            a=self.service.assets.get(key) or self.service.transient.get(key)
            if request!=self.analysis_tokens.get(key):return
            self.analysis_tokens.pop(key,None);self.pending.discard(key)
            if a is None or id(a)!=request:
                if not self.closed:self.dispatch()
                return
        start=time.perf_counter();self.pending.discard(key);a=self.service.assets.get(key) or self.service.transient.get(key)
        if a and (a.path,a.size,a.mtime)==fingerprint:
            self.kind_priority.discard(key)
            a.metadata,a.thumbnail,a.error=meta,thumbnail,error;a.kind=asset_kind(a);a.status='分析完成' if meta and not error else '分析失败'
            if is_ambiguous(a.path) and a.kind=='other' and not error:a.status='已索引'
            # Preserve only the exact discovery batch recorded before probing.
            # Already submitted/frozen/history batches never acquire late members.
            origins=a.metadata.get('_classification_batches',[])
            if origins and a.kind!='unknown':
                for batch in self.service.batches:
                    if batch.id not in origins or a.kind!='video':continue
                    record=self.service.workflow.data(batch)
                    if batch.status not in ('扫描中','等待确认') or self.service.workflow.jobs(batch) or record.get('shared_submissions') or record.get('archived'):continue
                    if key not in batch.asset_ids:
                        batch.asset_ids.append(key);batch.selected_ids.append(key)
                        if key not in self.service.selection.selected:self.service.selection.selected.append(key)
                        self.service.save('batch',batch);self.service.workflow.capture(batch);self.service.persist_settings()
                a.metadata.pop('_classification_batches',None)
                if not self.batch_timer.isActive():self.batch_timer.start(200)
            if key in self.service.assets:self.service.save('asset',a)
            self.rows_changed.emit([key])
        if error:
            self.log_error(error)
            for b in self.service.batches:
                if key in b.asset_ids:b.failures+=1;self.service.save('batch',b)
            if not self.batch_timer.isActive():self.batch_timer.start(200)
        self.metrics['analyzed_s']+=time.perf_counter()-start;self.dispatch()
    def refresh_snapshot(self,a):
        session=self.service.sessions.get(a.id)
        return (a.id,a.path,a.size,a.mtime,a.status,a.error,id(a),session.version if session else None)
    def refresh_files(self):
        if self.closed:return
        if getattr(self.service.repo,'library',False):
            roots=list(dict.fromkeys(r for x in self.tasks for r in x.roots))
            if not roots:roots=list(getattr(self,'last_roots',[])) or list(self.service.settings.recent)
            if not roots:roots=[a.path for a in self.service.assets.values()]
            if roots and not self.active:self.scan(roots,refresh=True)
            return
        self.refresh_cancel.set();self.refresh_cancel=Event();self.refresh_generation+=1
        task=RefreshTask([self.refresh_snapshot(a) for a in self.service.assets.values()],self.refresh_generation,self.refresh_cancel)
        task.signals.refreshed.connect(self.refreshed);self.scan_pool.start(task)
    def refreshed(self,rows):
        start=time.perf_counter();keys=[];unconfirmed=0
        for generation,snapshot,size,mtime,error,identity in rows:
            key,path,*_=snapshot;a=self.service.assets.get(key)
            if self.closed or generation!=self.refresh_generation or not a or self.refresh_snapshot(a)!=snapshot:continue
            if a.status=='已回收' or self.path_held(path):continue
            changed=False;previous=self.file_identities.get(key)
            if not error and previous and previous[0]==path and identity and previous[1]!=identity:
                a.status='源文件离线';a.error='原路径文件身份已变化，未认定为原素材；请核对或重新导入';changed=True;unconfirmed+=1
            elif not error and a.status=='源文件离线' and not (previous and previous[0]==path and previous[1]==identity and (a.size,a.mtime)==(size,mtime)):
                # A reappearing path is not proof of the original file. Explicit restore has its own receipt checks.
                message='路径已重新出现，但原文件身份尚未确认；请核对或通过原还原记录恢复'
                if a.error!=message:a.error=message;changed=True
                unconfirmed+=1
            elif error:
                if a.status!='源文件离线' or a.error!=error:a.status='源文件离线';a.error=error;changed=True
            elif (a.size,a.mtime)!=(size,mtime) or a.status=='源文件离线':
                a.size=size;a.mtime=mtime;a.metadata={};a.thumbnail='';a.error='';a.kind=asset_kind(a);a.status='待分析' if analysis_candidate(a) else '已索引';changed=True
                session=self.service.sessions.get(key)
                if session:session.version+=1;session.preview_path='';session.preview_state='参数待应用';self.service.save('session',session,key)
            if not error and identity and a.status!='源文件离线':self.file_identities[key]=(path,identity)
            if changed:self.service.save('asset',a);keys.append(key)
        if keys:self.rows_changed.emit(keys);self.queue_classification(keys)
        if unconfirmed:self.progress.emit(f'刷新：{unconfirmed} 项路径或身份需核对，未自动恢复原素材身份')
        self.metrics['refresh_s']+=time.perf_counter()-start
    def shutdown(self):
        self.closed=True;self.import_epoch+=1;self.drain_imports();self.import_timer.stop();self.refresh_cancel.set();self.cancel_scan();self.media_pool.clear();self.scan_pool.waitForDone();self.media_pool.waitForDone()
        # Drain our own already-posted results before the owning window is destroyed.
        QCoreApplication.sendPostedEvents(self,QEvent.Type.MetaCall)

