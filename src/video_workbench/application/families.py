"""Stable file-version provenance and frozen review scopes; no encoding or deletion."""
from collections import deque
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
import hashlib
import json
import os
import stat
import threading
import time
import uuid
from PySide6.QtCore import QObject, QTimer, Signal
from video_workbench.domain.models import normalize, uid

KINDS = ('video_family', 'video_version', 'review_batch', 'version_publication')
NAMESPACE = uuid.UUID('6d70d67b-54ad-47c3-9322-19caf32fbc0a')

def file_identity(path):
    p = Path(path)
    st = p.lstat()
    if not stat.S_ISREG(st.st_mode) or getattr(st, 'st_file_attributes', 0) & 1024:
        raise ValueError('版本文件不是普通文件或为重解析点：' + str(p))
    if st.st_nlink != 1:
        raise ValueError('多重硬链接文件暂不建立可确认版本：' + str(p))
    return {'size': st.st_size, 'mtime_ns': st.st_mtime_ns,
            'device': st.st_dev, 'file_id': st.st_ino, 'created_ns': st.st_ctime_ns}

def same_file(a, b):
    return a == b and bool(a.get('file_id'))

def fingerprint(path, identity):
    return f"{normalize(str(path))}|{identity['size']}|{identity['mtime_ns']}"

def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()

class FamilyReceipt:
    def __init__(self):
        self.done = threading.Event(); self.error = None; self.value = None

class VideoFamilies(QObject):
    changed = Signal()
    warning = Signal(str)
    def __init__(self, s):
        super().__init__(); self.s = s
        self.data = {k: {x['id']: x for x in s.repo.all(k)} for k in KINDS}
        self.queue = deque(); self.current = None; self.pending_jobs = set(); self.blocked_jobs = set()
        self.last_error = ''; self.timer = QTimer(self); self.timer.setInterval(20)
        self.timer.timeout.connect(self.poll)
        self.validate(self.data)
    @property
    def busy(self): return bool(self.current or self.queue)
    @property
    def versions(self): return self.data['video_version']
    @property
    def families(self): return self.data['video_family']
    @property
    def reviews(self): return self.data['review_batch']
    def diagnostic(self, text):
        self.last_error = text; self.warning.emit(text)
        try:
            from video_workbench.infrastructure.lifecycle import BoundedLog
            BoundedLog(self.s.repo.directory/'family-errors.log').write((str(time.time())+' '+text+'\n').encode())
        except Exception: pass
    def mutate(self, build, after=None, extra=None):
        receipt = FamilyReceipt(); self.queue.append((receipt, build, after, extra))
        self.timer.start(); return receipt
    def poll(self):
        if self.current:
            receipt, working, value, ticket, after = self.current
            if not ticket.done.is_set(): return
            error = ticket.error
            if not error:
                self.data = working; receipt.value = deepcopy(value)
            self.current = None; receipt.error = error
            if after:
                try: after(receipt)
                except Exception as exc:
                    self.diagnostic('家族写入已提交，但界面回执处理失败：'+str(exc))
            if error: self.diagnostic('家族数据未提交：'+str(error))
            receipt.done.set(); self.changed.emit()
        if not self.current and self.queue and not self.s.edits.busy:
            receipt, build, after, extra = self.queue.popleft()
            try:
                working = deepcopy(self.data); value = build(working); self.validate(working)
                ops = [(kind, key, val) for kind in KINDS for key, val in working[kind].items()
                       if self.data[kind].get(key) != val]
                if extra: ops.extend(extra(value))
                ticket = self.s.repo.atomic(ops)
                self.current = (receipt, working, value, ticket, after)
            except Exception as exc:
                receipt.error = str(exc)
                if after: after(receipt)
                receipt.done.set(); self.diagnostic('家族操作拒绝：'+str(exc)); self.changed.emit()
        if not self.busy: self.timer.stop()
    @staticmethod
    def validate(data):
        versions = data['video_version']; families = data['video_family']
        for key, v in versions.items():
            if v['id'] != key or v['family_id'] not in families: raise ValueError('无效版本/家族身份')
            seen = {key}; parent = v.get('parent_version_id')
            while parent:
                if parent in seen or parent not in versions: raise ValueError('版本来源存在循环或缺失')
                seen.add(parent); p = versions[parent]
                if p['family_id'] != v['family_id']: raise ValueError('禁止跨家族来源连接')
                parent = p.get('parent_version_id')
        locks = set()
        for b in data['review_batch'].values():
            for fid, f in b['families'].items():
                ids = f['candidates']
                if len(set(ids)) != len(ids) or not ids: raise ValueError('审核候选为空或重复')
                if any(x not in versions or versions[x]['family_id'] != fid for x in ids):
                    raise ValueError('审核包含跨家族或不存在版本')
                if (not f.get('conclusion') or f.get('redo')) and b.get('phase')!='abandoned':
                    if fid in locks: raise ValueError('同一家族已有未结束审核批次')
                    locks.add(fid)
    def _find(self, data, path, identity):
        matches = [v for v in data['video_version'].values()
                   if normalize(v['path']) == normalize(str(path)) and same_file(v['identity'], identity)]
        if len(matches) > 1: raise ValueError('同文件存在多个版本身份，需人工核查')
        return matches[0] if matches else None
    def _source(self, data, path, identity, metadata=None):
        v = self._find(data, path, identity)
        if v: return v
        fid, vid = uid(), uid()
        data['video_family'][fid] = {'id': fid, 'created': time.time(), 'review_revision': 0,
                                    'kept_version_id': None, 'eliminated': []}
        v = {'id': vid, 'family_id': fid, 'parent_version_id': None, 'path': normalize(str(path)),
             'identity': identity, 'created': time.time(), 'job_ids': [], 'batch_ids': [],
             'metadata': deepcopy(metadata or {}), 'evidence': 'observed-source'}
        data['video_version'][vid] = v; return v
    def bind_job(self, job, metadata=None, retry=False):
        if job.id in self.pending_jobs: return
        if job.id in self.blocked_jobs and not retry: return
        self.blocked_jobs.discard(job.id); self.pending_jobs.add(job.id)
        # Capture at the caller's enqueue boundary, not at a later timer tick.
        try: expected_identity=file_identity(job.source_path); capture_error=None
        except (OSError,ValueError) as exc: expected_identity=None; capture_error=str(exc)
        def build(data):
            if capture_error:raise ValueError(capture_error)
            identity = file_identity(job.source_path)
            if not same_file(identity,expected_identity):raise ValueError('入队后来源文件身份变化，未提交版本绑定')
            if fingerprint(job.source_path, identity) != job.fingerprint:
                raise ValueError('源文件已改变，不能绑定入队版本：'+job.id)
            old = job.config.get('_family_source')
            if old:
                v = data['video_version'].get(old['version_id'])
                if not v or not same_file(v['identity'], identity) or normalize(v['path']) != normalize(job.source_path):
                    raise ValueError('入队版本身份失效；不会静默改绑')
            else: v = self._source(data, job.source_path, identity, metadata)
            return {'family_id': v['family_id'], 'version_id': v['id'], 'identity': deepcopy(identity)}
        def extra(ref):
            value = asdict(job); value['config']['_family_source'] = ref
            return [('job', job.id, value)]
        def after(r):
            self.pending_jobs.discard(job.id)
            if r.error: self.blocked_jobs.add(job.id)
            else: job.config['_family_source'] = r.value
            # Preserve cancellation/priority changes made during the metadata transaction.
            self.s.save('job', job)
        return self.mutate(build, after, extra)
    def ensure_bound(self, job):
        if job.id in self.pending_jobs or job.id in self.blocked_jobs: return False
        if job.config.get('_family_source'): return True
        self.bind_job(job); return False
    def assert_source(self, job):
        ref = job.config.get('_family_source') or {}
        v = self.versions.get(ref.get('version_id'))
        if not v or not same_file(v['identity'], file_identity(job.source_path)):
            raise ValueError('来源版本身份不一致，拒绝执行')
    def prepare_publication(self, job, staged, callback):
        attempt = job.config.get('_attempt', 'initial'); pid = job.id+':'+attempt
        vid = uuid.uuid5(NAMESPACE, pid).hex
        def build(data):
            self.assert_source(job)
            existing = data['version_publication'].get(pid)
            if existing: return existing
            ref = job.config['_family_source']
            p = {'id': pid, 'version_id': vid, 'job_id': job.id, 'batch_id': job.batch_id,
                 'source': deepcopy(ref), 'staged': str(staged), 'identity': file_identity(staged),
                 'receipt_path': str(Path(staged).parent/'family-publication.json'),
                 'state': 'intent', 'created': time.time()}
            data['version_publication'][pid] = p; return p
        return self.mutate(build, callback)
    def commit_publication(self, job, publication_id, callback=None):
        return self._commit_output(publication_id, job, callback)
    def _commit_output(self, publication_id, job=None, callback=None):
        def build(data):
            p = data['version_publication'][publication_id]
            if p['state'] == 'committed': return p['version_id']
            receipt_path=Path(p['receipt_path'])
            if receipt_path.parent != Path(p['staged']).parent:raise ValueError('发布回执不在已知私有目录')
            file_identity(receipt_path)
            receipt = json.loads(receipt_path.read_text(encoding='utf8'))
            path = receipt['target']
            if Path(path).parent.resolve()!=Path(p['staged']).parent.parent.resolve():raise ValueError('发布目标越出已登记输出目录')
            identity = file_identity(path)
            if receipt.get('publication_id') != p['id'] or not same_file(identity, p['identity']):
                raise ValueError('发布回执与实际文件身份不一致，保留待核查')
            parent = data['video_version'][p['source']['version_id']]
            existing = self._find(data, path, identity)
            if existing and existing['id'] != p['version_id']: raise ValueError('发布结果已有其他版本身份')
            config = job.config if job else {}
            summary = {k: deepcopy(config[k]) for k in ('encoder','quality','preset','resolution','fps','container','type') if k in config}
            native = config.get('native_profile',{})
            if native: summary['native'] = {k:native[k] for k in ('VideoEncoder','VideoQuality','VideoEncodeRateType','VideoPreset') if k in native}
            data['video_version'][p['version_id']] = {
                'id': p['version_id'], 'family_id': parent['family_id'], 'parent_version_id': parent['id'],
                'path': normalize(path), 'identity': identity, 'created': time.time(), 'job_ids': [job.id] if job else [],
                'batch_ids': [p['batch_id']] if p['batch_id'] else [], 'metadata': {},
                'encoding_summary': summary, 'evidence': 'verified-publication', 'publication_id': p['id']}
            p.update(state='committed', result_path=normalize(path), committed=time.time())
            return p['version_id']
        def extra(vid):
            if not job: return []
            snapshot = asdict(job); snapshot['status'] = '已完成'; snapshot['output_verified'] = True
            snapshot['config']['_family_result_version'] = vid
            return [('job', job.id, snapshot)]
        def after(r):
            if job and not r.error: job.config['_family_result_version'] = r.value
            if callback: callback(r)
        return self.mutate(build, after, extra)
    def recovery_preview(self):
        rows = []
        for p in self.data['version_publication'].values():
            if p['state'] != 'intent': continue
            row = {'publication_id': p['id'], 'job_id': p['job_id'], 'status': '证据不足'}
            try:
                r = json.loads(Path(p['receipt_path']).read_text(encoding='utf8'))
                if r.get('publication_id') == p['id'] and same_file(file_identity(r['target']), p['identity']):
                    row.update(status='已发布文件可确认，等待明确恢复关联', path=r['target'])
            except (OSError,ValueError,KeyError): pass
            rows.append(row)
        return rows
    def confirm_recovery(self, publication_id):
        # Recover provenance only; do not resubmit or silently change task execution state.
        return self._commit_output(publication_id)
    def unlink_jobs(self, ids):
        updates = {}
        for key, version in self.versions.items():
            if set(version.get('job_ids',[])) & set(ids):
                v = deepcopy(version); v['job_ids'] = [j for j in v['job_ids'] if j not in ids]; updates[key] = v
        return [('video_version', k, v) for k,v in updates.items()], updates
    def live(self, version):
        try: return same_file(file_identity(version['path']), version['identity']) and version.get('file_state','online') == 'online'
        except (OSError, ValueError): return False
    def pending_review(self):
        covered = {v for b in self.reviews.values() for f in b['families'].values() if f.get('conclusion') or b.get('phase')!='abandoned' for v in f['candidates']}
        return [deepcopy(v) for v in self.versions.values() if v.get('parent_version_id') and v['id'] not in covered
                and v['id'] not in self.families[v['family_id']]['eliminated'] and self.live(v)]
    def review_draft(self,data,name,source_batch_ids=(),family_ids=(),version_ids=(),include_eliminated=False):
        selected_batches=set(source_batch_ids);selected_families=set(family_ids);selected_versions=set(version_ids)
        outputs = [v for v in data['video_version'].values() if v.get('parent_version_id')
                   and (not selected_batches or selected_batches & set(v['batch_ids']))
                   and (not selected_families or v['family_id'] in selected_families)
                   and (not selected_versions or v['id'] in selected_versions)]
        fids = selected_families or {v['family_id'] for v in outputs}
        if not fids: raise ValueError('没有可冻结的已发布版本')
        row = {'id': uid(), 'name': name, 'created': time.time(), 'source_batch_ids': sorted(selected_batches), 'families': {}}
        for fid in sorted(fids):
            family = data['video_family'][fid]; chosen = {v['id'] for v in outputs if v['family_id']==fid}
            if not selected_batches and not selected_versions: chosen.update(v['id'] for v in data['video_version'].values() if v['family_id']==fid)
            else: chosen.update(data['video_version'][v]['parent_version_id'] for v in list(chosen))
            if family.get('kept_version_id'): chosen.add(family['kept_version_id'])
            candidates = [v for v in data['video_version'].values() if v['id'] in chosen and (include_eliminated or v['id'] not in family['eliminated']) and self.live(v)]
            candidates.sort(key=lambda v:(v['created'],v['id']))
            if not candidates: raise ValueError('家族无有效候选：'+fid)
            row['families'][fid] = {'candidates': [v['id'] for v in candidates],
                'identities': {v['id']:deepcopy(v['identity']) for v in candidates},
                'family_revision': family['review_revision'], 'revision': 0, 'conclusion': None, 'choices': []}
        row.update(reconsidered=include_eliminated,phase='active',current_family_id=next(iter(row['families'])),skipped=[],choice_seq=0)
        row['scope_token']=digest(row['families'])
        return row
    def preview_review(self,name,source_batch_ids=(),family_ids=(),version_ids=(),include_eliminated=False):
        data=deepcopy(self.data);row=self.review_draft(data,name,source_batch_ids,family_ids,version_ids,include_eliminated)
        data['review_batch'][row['id']]=row;self.validate(data);return row
    def freeze_review(self,name,source_batch_ids=(),family_ids=(),version_ids=(),expected_scope=None,include_eliminated=False):
        def build(data):
            row=self.review_draft(data,name,source_batch_ids,family_ids,version_ids,include_eliminated)
            if expected_scope is not None and row['scope_token']!=expected_scope:raise ValueError('候选或审核修订已变化，请重新预览')
            data['review_batch'][row['id']]=row;return row['id']
        return self.mutate(build)
    def candidates(self, batch_id, family_id):
        frozen = self.reviews[batch_id]['families'][family_id]
        return [dict(deepcopy(self.versions[k]), valid=self.live(self.versions[k]) and
                     same_file(self.versions[k]['identity'], frozen['identities'][k])) for k in frozen['candidates']]
    def conclude(self,data,batch_id,family_id,kept,eliminated,expected_revision):
        f = data['review_batch'][batch_id]['families'][family_id]; family = data['video_family'][family_id]
        if f['conclusion'] or f['revision'] != expected_revision or family['review_revision'] != f['family_revision']:
            raise ValueError('审核修订已失效或已经完成')
        if kept in eliminated or set(eliminated)|{kept} != set(f['candidates']) or len(set(eliminated)) != len(eliminated):
            raise ValueError('结论必须恰好覆盖冻结候选且仅保留一个版本')
        for k in f['candidates']:
            v = data['video_version'][k]
            if not self.live(v) or not same_file(v['identity'], f['identities'][k]): raise ValueError('候选已失效，不能确认审核结论')
        f['prior_fact']={k:deepcopy(family[k]) for k in ('kept_version_id','eliminated')}
        f['conclusion'] = {'kept': kept, 'eliminated': list(eliminated), 'at': time.time()}; f['revision'] += 1
        family['kept_version_id'] = kept; family['eliminated'] = sorted((set(family['eliminated'])|set(eliminated))-{kept}); family['review_revision'] += 1
        return f['conclusion']
    def finish_family(self,batch_id,family_id,kept,eliminated,expected_revision):
        return self.mutate(lambda data:self.conclude(data,batch_id,family_id,kept,eliminated,expected_revision))
    def capture_paths(self, paths):
        result = []
        for v in self.versions.values():
            matched=next((p for p in paths if normalize(v['path'])==normalize(p) or normalize(v['path']).startswith(normalize(p)+os.sep)),None)
            recycled=next((p for p in paths if v.get('recycle_path') and normalize(v['recycle_path'])==normalize(p)),None)
            if matched or recycled:
                observed=file_identity(recycled or v['path'])
                result.append({'id':v['id'], 'path':v['path'], 'identity':deepcopy(v['identity']), 'observed':observed})
        return result
    def record_path_result(self, result, captured):
        if result['status'] != '成功': return
        def build(data):
            for item in captured:
                v = data['video_version'].get(item['id'])
                if not v or not same_file(v['identity'], item['identity']): continue
                operation = result['operation']
                observed=item.get('observed',item['identity'])
                if (observed['device'],observed['file_id'],observed['size'],observed['mtime_ns']) != (v['identity']['device'],v['identity']['file_id'],v['identity']['size'],v['identity']['mtime_ns']):
                    v['file_state']='path-change-unconfirmed';continue
                if operation in ('move','rename'):
                    rel = Path(item['path']).relative_to(Path(normalize(result['path'])))
                    dest = Path(result['target'])/rel if str(rel)!='.' else Path(result['target'])
                    now = file_identity(dest)
                    # Cross-volume copy/move cannot prove continuity with the current Shell receipt.
                    if now['device'] != item['identity']['device'] or now['file_id'] != item['identity']['file_id']:
                        v.update(file_state='path-change-unconfirmed',observed_target=str(dest)); continue
                    v.update(path=normalize(str(dest)), identity=now, file_state='online')
                elif operation=='restore':
                    now=file_identity(result['target'])
                    if (now['device'],now['file_id'],now['size'],now['mtime_ns']) != (observed['device'],observed['file_id'],observed['size'],observed['mtime_ns']):
                        v['file_state']='restore-unconfirmed';continue
                    v.update(path=normalize(result['target']),identity=now,file_state='online',file_action_id=result['id']);v.pop('recycle_path',None)
                elif operation=='recycle':
                    v.update(file_state='recycled', recycle_path=result.get('recycle_path',''), file_action_id=result['id'])
            return len(captured)
        return self.mutate(build)
    def record_replacement(self, captured, source, output, backup):
        def build(data):
            for item in captured:
                v = data['video_version'].get(item['id'])
                if not v or not same_file(v['identity'],item['identity']): continue
                dest = backup if normalize(item['path'])==normalize(source) else source if normalize(item['path'])==normalize(output) else None
                if not dest: continue
                now = file_identity(dest)
                if (now['device'],now['file_id']) != (item['identity']['device'],item['identity']['file_id']):
                    v['file_state']='replacement-unconfirmed'; continue
                v.update(path=normalize(str(dest)), identity=now, file_state='online')
            return True
        return self.mutate(build)
    def legacy_preview(self, job_ids=None):
        rows=[]
        for j in self.s.jobs:
            if job_ids is not None and j.id not in job_ids: continue
            row={'job_id':j.id, 'status':'证据不足'}
            try:
                if j.status!='已完成' or not j.output_verified or j.config.get('_original_backup'): raise ValueError('任务未验证成功或曾替换原片')
                source=file_identity(j.source_path); output=j.config['_result_path']; out=file_identity(output)
                if fingerprint(j.source_path,source)!=j.fingerprint or [out['size'],out['mtime_ns']]!=j.config.get('_result_stamp'):
                    raise ValueError('输入/输出快照不符')
                if same_file(source,out): raise ValueError('输入输出为同一文件')
                row.update(status='可确认候选，需用户确认',source_path=normalize(j.source_path),source_identity=source,
                           result_path=normalize(output),result_identity=out,batch_id=j.batch_id)
                row['token']=digest({**row,'config_digest':digest(j.config)})
            except (OSError,ValueError,KeyError) as exc: row['reason']=str(exc)
            rows.append(row)
        return rows
    def confirm_legacy(self, preview, job_ids):
        selected=set(job_ids); frozen={r['job_id']:r for r in deepcopy(preview)}
        def build(data):
            current={r['job_id']:r for r in self.legacy_preview(selected)}
            if selected-set(current): raise ValueError('部分历史已删除，请重新预览')
            rows=[]
            for key in selected:
                r=current[key]
                if not r.get('token') or frozen.get(key,{}).get('token')!=r['token']: raise ValueError('旧历史证据已变化，请重新确认')
                rows.append(r)
            ordered=[]
            while rows:
                ready=[r for r in rows if not any(other is not r and other['result_path']==r['source_path'] and same_file(other['result_identity'],r['source_identity']) for other in rows)]
                if not ready: raise ValueError('历史来源形成循环或歧义')
                for r in ready: rows.remove(r);ordered.append(r)
            for r in ordered:
                parent=self._source(data,r['source_path'],r['source_identity'])
                output=self._find(data,r['result_path'],r['result_identity'])
                if output:
                    if output['family_id']!=parent['family_id'] or output.get('parent_version_id')!=parent['id']: raise ValueError('已有身份与导入关系冲突，未强行合并')
                    if r['job_id'] not in output['job_ids']:output['job_ids'].append(r['job_id'])
                    continue
                vid=uuid.uuid5(NAMESPACE,'legacy:'+r['job_id']).hex
                data['video_version'][vid]={'id':vid,'family_id':parent['family_id'],'parent_version_id':parent['id'],
                    'path':r['result_path'],'identity':r['result_identity'],'created':time.time(),'job_ids':[r['job_id']],
                    'batch_ids':[r['batch_id']] if r['batch_id'] else [],'metadata':{},'evidence':'user-confirmed-legacy'}
            return len(ordered)
        return self.mutate(build)
