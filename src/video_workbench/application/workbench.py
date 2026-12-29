from dataclasses import asdict
from copy import deepcopy
from pathlib import Path
import json
from video_workbench.domain.models import *
from video_workbench.infrastructure.storage import Repository

class Workbench:
    def __init__(self, repository: Repository, verify_files: bool = True):
        self.repo = repository
        from video_workbench.infrastructure.lifecycle import Lifecycle
        self.lifecycle=Lifecycle(repository.directory)
        import threading
        threading.Thread(target=self.lifecycle.recover,daemon=True).start();self.lifecycle.periodic()
        # REPLACE changes rowid. Preserve legacy timestamp ties with one small
        # ordering record, never rewrite thousands of full media snapshots.
        records=repository.all('asset')
        order=next(iter(repository.all('asset_order')),{}).get('ids',[])
        ranks={key:n for n,key in enumerate(order)}
        rows=sorted(enumerate(records),key=lambda pair:(pair[1].get('imported',0),ranks.get(pair[1]['id'],len(ranks)+pair[0])))
        self.assets={record['id']:MediaAsset(**record) for _,record in rows}
        times=[a.imported for a in self.assets.values()]
        if order or len(set(times))!=len(times):
            ids=list(self.assets)
            if ids!=order:repository.save('asset_order','main',{'ids':ids})
        self._last_imported=max((a.imported for a in self.assets.values()),default=0)
        self.sessions = {x['asset_id']: EditSession(**x) for x in repository.all('session')}
        self.jobs = [CompressionJob(**x) for x in repository.all('job')]
        self.jobs.sort(key=lambda x: x.priority)
        self.profiles = [CompressionProfile(**x) for x in repository.all('profile')]
        self.batches = sorted([FolderBatch(**x) for x in repository.all('batch')],key=lambda b:b.order)
        for b in self.batches:
            if b.status=='扫描中':b.status='已中断，可恢复'
        self.sidecars = [SidecarAsset(**x) for x in repository.all('sidecar')]
        import hashlib
        self.lifecycle.protected_keys={hashlib.sha256(f'{a.path}|{a.size}|{a.mtime}'.encode()).hexdigest() for a in self.assets.values()}
        self.settings = AppSettings(**next(iter(repository.all('settings')), {}))
        from video_workbench.adapters.vidcoder import tool_root
        from video_workbench.adapters.tool_paths import resolve_media_tool
        for name in ('ffmpeg','ffprobe'):
            setattr(self.settings,name,resolve_media_tool(getattr(self.settings,name),name,tool_root()))
        self.selection = SelectionState(**next(iter(repository.all('selection')), {}))
        self.paths = {normalize(a.path): a.id for a in self.assets.values()}
        self.removed_paths={normalize(x['path']):x['id'] for x in repository.all('workspace_removed')}
        self.undo_stack = []
        self.transient = {}
        self.job_states = {}
        from video_workbench.application.jobs import JobQueueService
        self.queue_service = JobQueueService(self)
        self.queue_service.reindex()
        from video_workbench.domain.classifier import classify,asset_kind,needs_classification,analysis_candidate
        for a in self.assets.values():
            before=(a.kind,a.status);a.kind=asset_kind(a)
            if needs_classification(a) and a.status not in ('已回收','源文件离线'):a.status='待分析'
            elif not analysis_candidate(a) and a.status=='待分析':a.status='已索引'
            if before!=(a.kind,a.status):self.save('asset',a)
        for sidecar in ([] if getattr(repository,'library',False) else self.sidecars):
            if normalize(sidecar.path) not in self.paths and normalize(sidecar.path) not in self.removed_paths:
                a=MediaAsset(sidecar.path,0,0,kind=classify(sidecar.path),status='已索引');self.add(a)
        for a in self.assets.values():
            if verify_files and a.status!='已回收' and not Path(a.path).exists():
                a.status = '源文件离线'
        from video_workbench.application.batch_workflow import BatchWorkflow
        self.workflow=BatchWorkflow(self)
        from video_workbench.application.record_edits import RecordEdits
        self.edits=RecordEdits(self)
        from video_workbench.application.families import VideoFamilies
        self.families=VideoFamilies(self)
        self.repair_selection()
        from video_workbench.application.notifications import SubmissionNotifications
        self.notifications=SubmissionNotifications(self)

    def save(self, kind: str, obj, key: str | None = None):
        if kind=='job' and hasattr(self,'families') and (key or obj.id) in self.families.pending_jobs:return
        if kind=='job' and hasattr(self,'edits') and (key or obj.id) in self.edits.pending_ids:return
        if kind=='batch' and hasattr(self,'edits') and obj.id in self.edits.pending_batches:return
        data=asdict(obj)
        if kind=='settings':
            from video_workbench.adapters.vidcoder import tool_root
            from video_workbench.adapters.tool_paths import portable_settings
            data=portable_settings(data,tool_root())
        self.repo.save(kind, key or obj.id, data)

    def persist_settings(self):
        self.save('settings', self.settings, 'main')
        self.save('selection', self.selection, 'main')

    def add(self, asset: MediaAsset) -> MediaAsset:
        key = normalize(asset.path)
        marker=self.removed_paths.pop(key,None)
        if marker:self.repo.delete('workspace_removed',marker)
        if key in self.paths:
            existing=self.assets[self.paths[key]]
            if getattr(self.repo,'library',False):
                if existing.identity==asset.identity:
                    if getattr(asset,'_observed_now',False) and existing.status=='源文件离线':
                        existing.status=asset.status;existing.error=asset.error;self.save('asset',existing)
                    return existing
                # A changed file is a new current identity; old jobs retain their own ID and source snapshot.
                self.assets.pop(existing.id);self.paths.pop(key);self.repo.delete('asset',existing.id)
                self.repair_selection()
                return self.add(asset)
            if (existing.size,existing.mtime)!=(asset.size,asset.mtime):
                existing.size=asset.size;existing.mtime=asset.mtime;existing.kind=asset.kind;existing.created=asset.created;existing.metadata={};existing.thumbnail='';existing.error='';existing.status=asset.status;self.save('asset',existing)
            return existing
        existing = None if getattr(self.repo,'library',False) else next((a for a in self.transient.values() if normalize(a.path) == key), None)
        if existing:
            asset.id = existing.id
            self.transient.pop(existing.id, None)
        # Assign order at admission, not worker construction; duplicate adds keep it.
        import time
        asset.imported=max(time.time(),self._last_imported+0.000001)
        self._last_imported=asset.imported
        self.assets[asset.id] = asset
        self.paths[key] = asset.id
        if getattr(self.repo,'library',False) and getattr(asset,'_library_cached',False):self.repo.activate(asset)
        else:self.save('asset', asset)
        return asset

    def source_read(self,asset,purpose):
        if not getattr(self.repo,'library',False):return None
        if self.assets.get(asset.id) is not asset and self.transient.get(asset.id) is not asset:raise ValueError('素材请求已失效')
        from video_workbench.infrastructure.source_read import SourceRead
        return SourceRead(asset.path,asset.identity)

    def playback_read(self,path):
        if not getattr(self.repo,'library',False):return None
        key=self.paths.get(normalize(path));a=self.assets.get(key) or next((x for x in self.transient.values() if normalize(x.path)==normalize(path)),None)
        if a is None:raise ValueError('播放目标不属于当前素材集合')
        return self.source_read(a,'playback')

    def validate_path(self,path,expected=None):
        """Check only the explicitly requested target, never the displayed collection."""
        from video_workbench.infrastructure.source_read import observed_identity,validate_identity
        if expected is None:
            key=self.paths.get(normalize(path));asset=self.assets.get(key)
            if asset:expected=asset.identity
        return validate_identity(path,expected) if expected else observed_identity(path)

    def preview_identity(self,asset):return dict(asset.identity) if getattr(self.repo,'library',False) else None
    def job_identity(self,asset):return dict(asset.identity) if getattr(self.repo,'library',False) else None

    def job_source(self,asset,config):
        from contextlib import contextmanager
        @contextmanager
        def admitted():
            if not getattr(self.repo,'library',False):yield asset,config;return
            with self.source_read(asset,'queue'):
                snapshot=deepcopy(config)
                # A new submission never inherits another attempt, result or family qualification.
                for key in ('_external_id','_staged','_attempt','_finished_at','_family_source','_family_result_version','_result_path','_log_path','_original_backup','_candidate_observation','_history_dismissed','_backend','_auto_plan'):
                    snapshot.pop(key,None)
                snapshot['_read_identity']=dict(asset.identity)
                # Unified current ID, including automatic fixed-parameter batches.
                yield asset,snapshot
        return admitted()

    def comparison_read(self,data,path):
        from contextlib import contextmanager,ExitStack
        @contextmanager
        def admitted():
            if not getattr(self.repo,'library',False):yield;return
            from video_workbench.infrastructure.source_read import SourceRead
            with ExitStack() as stack:
                if data.get('source_identity'):stack.enter_context(SourceRead(data['source'],data['source_identity']))
                else:stack.enter_context(self.playback_read(data['source']))
                expected=data.get('output_identity')
                if not expected:raise ValueError('比较输出缺少可信文件身份')
                stack.enter_context(SourceRead(path,expected));yield
        return admitted()

    def session(self, asset_id: str) -> EditSession:
        if asset_id not in self.sessions:
            profile = next((p for p in self.profiles if p.default and p.kind == 'fixed'), None)
            self.sessions[asset_id] = EditSession(asset_id, deepcopy(profile.config) if profile else default_parameters())
        return self.sessions[asset_id]

    def edit(self, asset_id: str, config: dict):
        session = self.session(asset_id)
        session.change(config)
        self.save('session', session, asset_id)

    def apply(self, asset_id: str):
        session = self.session(asset_id)
        session.apply()
        self.save('session', session, asset_id)

    def enqueue(self, ids: list[str], source: str = '手动', config: dict | None = None, allow_duplicate=False, batch_id=''):
        return self.queue_service.enqueue(ids,source,config,allow_duplicate,batch_id)

    def select(self, ids):
        self.selection.selected=list(dict.fromkeys(ids))
        selected=set(self.selection.selected)
        for b in self.batches:
            b.selected_ids=[key for key in b.asset_ids if key in selected]
            self.save('batch',b)
        self.persist_settings()

    def states(self,key):
        a=self.assets.get(key)
        result=set(self.job_states.get(key,set()))
        if not result.intersection({'已入队','处理中'}):result.add('未入队')
        if a:
            if a.status=='待分析':result.add('待分析')
            if a.status in ('源文件离线','已回收'):result.add('文件失效')
            if a.error or a.status=='分析失败':result.add('失败')
        return result

    def repair_selection(self, persist=True):
        old=(self.selection.current,self.selection.locked,list(self.selection.selected))
        if self.selection.current not in self.assets and self.selection.current not in self.transient:self.selection.current=None
        lock=self.assets.get(self.selection.locked) or self.transient.get(self.selection.locked)
        if not lock or lock.kind!='video' or lock.status in ('源文件离线','已回收'):self.selection.locked=None
        self.selection.selected=[k for k in self.selection.selected if k in self.assets]
        changed=old!=(self.selection.current,self.selection.locked,self.selection.selected)
        if changed and persist:self.save('selection',self.selection,'main')
        return changed

    def unlock(self):
        self.selection.locked=None;self.save('selection',self.selection,'main')

    def removal_plan(self, ids, all_assets=False):
        from video_workbench.application.jobs import RUNNING
        ids=set(ids);fills=[]
        if all_assets:ids.update(job.asset_id for job in self.jobs)
        for job in self.jobs:
            if job.asset_id not in ids:continue
            if job.status in RUNNING:raise ValueError('存在执行中的关联任务，暂不能移除素材。任务状态未改变。')
            if job.source_path:continue
            a=self.assets.get(job.asset_id)
            if not a or not Path(a.path).is_absolute() or self.paths.get(normalize(a.path))!=a.id:
                raise ValueError('旧任务缺少源路径，且不能唯一对应素材：'+job.id)
            fingerprint=f'{normalize(a.path)}|{a.size}|{a.mtime}'
            if job.fingerprint and job.fingerprint!=fingerprint:
                raise ValueError('旧任务指纹与当前素材不一致，无法安全补齐源路径：'+job.id)
            fills.append((job,a.path))
        return fills

    def remove(self, ids: list[str], *, undo_group=None, finalize=True, captured_batches=None, write_receipts=None, defer_membership=None):
        ids=list(dict.fromkeys(k for k in ids if k in self.assets))
        # Resolve all legacy links before changing any records in this call.
        fills=self.removal_plan(ids)
        for job,path in fills:job.source_path=path;self.save('job',job)
        if undo_group is None:
            undo_group=[]
            if ids:self.undo_stack.append(undo_group)
        removing=set(ids)
        for b in self.batches:
            if captured_batches is not None and b.id in captured_batches:continue
            if any(k in removing for k in b.asset_ids):
                self.workflow.capture(b)
                if captured_batches is not None:captured_batches.add(b.id)
        operations=[]
        for key in ids:
            asset=self.assets.pop(key);undo_group.append(asset);path=normalize(asset.path)
            self.paths.pop(path,None)
            if getattr(self.repo,'library',False):
                if defer_membership is not None:defer_membership.append(asset.id)
                elif write_receipts is None:self.repo.delete('asset',asset.id)
                else:operations.append(('asset',asset.id,None))
                continue
            self.removed_paths[path]=asset.id
            # Preserve sidecar history, but never implicitly recreate an explicitly removed index.
            removed={'id':asset.id,'path':path}
            if write_receipts is None:
                self.repo.save('workspace_removed',asset.id,removed);self.repo.delete('asset',asset.id)
            else:operations.extend([('workspace_removed',asset.id,removed),('asset',asset.id,None)])
        if operations:write_receipts.append(self.repo.atomic(operations))
        if finalize:self.finish_removal()
        return len(ids)

    def finish_removal(self):
        self.repair_selection(persist=False)
        # Batch discovery history stays intact; only live batch selection is reconciled.
        self.select(self.selection.selected)

    def undo(self):
        if self.undo_stack:
            for a in self.undo_stack.pop():
                self.add(a)

    def relocate(self, asset_id: str, path: str):
        old = self.assets[asset_id]
        new = MediaAsset.from_path(path)
        if normalize(path) in self.paths and self.paths[normalize(path)] != asset_id:
            raise ValueError('该文件已在工作区中')
        self.paths.pop(normalize(old.path), None)
        new.id = asset_id
        new.imported = old.imported
        self.assets[asset_id] = new
        self.paths[normalize(path)] = asset_id
        session = self.session(asset_id)
        session.version += 1
        session.preview_path = ''
        session.preview_state = PreviewState.DIRTY.value
        self.save('asset', new)
        self.save('session', session, asset_id)

    def reorder_jobs(self):
        for n, job in enumerate(self.jobs):
            job.priority = n
            self.save('job', job)

    def save_profile(self, profile: CompressionProfile):
        if profile.kind not in ('fixed', 'smart') or not isinstance(profile.config, dict):
            raise ValueError('预设格式无效')
        if profile.default:
            for p in self.profiles:
                if p.kind == profile.kind and p.id != profile.id:
                    p.default = False
                    self.save('profile', p)
        self.profiles = [p for p in self.profiles if p.id != profile.id] + [profile]
        self.save('profile', profile)

    def import_profiles(self, path: str):
        data = json.loads(Path(path).read_text(encoding='utf-8-sig'))
        if not isinstance(data, list):
            raise ValueError('JSON 顶层必须为预设数组')
        profiles = []
        for x in data:
            if not isinstance(x.get('config'), dict) or x.get('kind') not in ('fixed', 'smart') or not isinstance(x.get('name'), str):
                raise ValueError('预设数据不完整')
            profiles.append(CompressionProfile(x['name'], x['config'], x['kind']))
        for p in profiles:
            self.save_profile(p)

    def export_profiles(self, path: str):
        Path(path).write_text(json.dumps([asdict(p) for p in self.profiles], ensure_ascii=False, indent=2), encoding='utf8')
