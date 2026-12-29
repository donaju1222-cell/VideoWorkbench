from dataclasses import asdict
from pathlib import Path
from copy import deepcopy
from contextlib import nullcontext
from video_workbench.domain.models import CompressionJob,normalize

WAITING={'等待压缩引擎','等待执行'}
RUNNING={'处理中','编码中','分析中','等待恢复查询'}
NATIVE_BACKENDS={'vidcoder-v1','vidcoder-read-v1'}
SUPPORTED_BACKENDS=NATIVE_BACKENDS|{'ab-auto-v1','ab-shared-v1'}

class JobQueueService:
    def __init__(self,workspace):self.s=workspace
    def reindex(self):
        states={}
        for j in self.s.jobs:
            state='已入队' if j.status in WAITING else '处理中' if j.status in RUNNING else '已完成' if j.status=='已完成' and j.output_verified else '未验证结果' if j.status=='已完成' else j.status
            display=getattr(self.s,'job_display_key',None)
            states.setdefault(display(j) if display else j.asset_id,set()).add(state)
        self.s.job_states=states
    def enqueue(self,ids,source,config=None,allow_duplicate=False,batch_id='',dry_run=False,output=None,allow_history_repeat=False):
        from video_workbench.application.batch_workflow import active
        repeat=allow_history_repeat or allow_duplicate
        participants=list(dict.fromkeys(ids));submission_id=None;created=[]
        report={'total':len(participants),'added':0,'skipped':0,'failed':0,'changed':0,'reasons':[],'items':[]}
        for key in participants:
            a=self.s.assets.get(key)
            item={'id':key,'path':a.path if a else '', 'result':'failed','reason':'素材不存在','changed':False}
            report['items'].append(item)
            if not a or a.kind!='video':
                item['reason']='非视频不能加入压缩队列' if a else '素材不存在'
                continue
            if not Path(a.path).is_file():item['reason']='源文件不存在';continue
            if a.status in ('已回收','源文件离线'):item['reason']='源文件已回收或离线';continue
            fingerprint=f'{normalize(a.path)}|{a.size}|{a.mtime}'
            identity_lookup=getattr(self.s,'job_identity',None)
            expected=identity_lookup(a) if identity_lookup else None
            related=[j for j in self.s.jobs if (j.asset_id==key or j.fingerprint==fingerprint) and
                     (expected is None or (j.config.get('_read_identity') or j.config.get('_family_source',{}).get('identity'))==expected)]
            item['changed']=any(j.fingerprint and j.fingerprint!=fingerprint for j in related)
            conflicts=[j for j in self.s.jobs if j.asset_id==key or j.fingerprint==fingerprint or (j.source_path and normalize(j.source_path)==normalize(a.path))]
            if any(active(j) for j in conflicts) or getattr(getattr(self.s,'edits',None),'busy',False):
                item.update(result='skipped',reason='存在活动、恢复、未确认任务或记录写入，不能重复压缩');continue
            if not repeat and batch_id and key in self.s.workflow.meta.get(batch_id,{}).get('removed_members',[]):
                item.update(result='skipped',reason='此成员的历史已移除；允许重复压缩可再次提交');continue
            if not repeat and batch_id and any(j.batch_id==batch_id and j.asset_id==key for j in related):
                item.update(result='skipped',reason='本批次已有历史任务；可勾选允许重复压缩');continue
            if not repeat and any(j.status=='已完成' and j.output_verified for j in related if not j.fingerprint or j.fingerprint==fingerprint):
                item.update(result='skipped',reason='同一源文件已有验证完成历史；可勾选允许重复压缩');continue
            item['history_repeat']=bool(repeat and (related or (batch_id and key in self.s.workflow.meta.get(batch_id,{}).get('removed_members',[]))))
            snapshot=config if config is not None else self.s.session(key).applied
            if snapshot is None:item['reason']='尚未应用参数';continue
            if snapshot.get('type')=='target_size':item['reason']='模式 A 尚未实现，不能提交';continue
            capability=getattr(self.s,'capabilities',None)
            if capability and capability.reason(snapshot):item['reason']=capability.reason(snapshot);continue
            params=snapshot.get('parameters',{}) if snapshot.get('type')=='fixed' else snapshot
            if params.get('container')=='webm' and params.get('encoder') in ('libx264','libx265'):
                item['reason']='WebM 不支持所选 H.264/HEVC 编码器';continue
            snapshot=deepcopy(snapshot)
            if snapshot.get('type')=='gpu_fixed':
                from video_workbench.application.gpu_auto import freeze
                snapshot=freeze(self.s,snapshot)
            if snapshot.get('type')=='quality' and not snapshot.get('_auto_config_v'):
                from video_workbench.application.auto_policy import POLICY
                snapshot.setdefault('_auto_policy',deepcopy(POLICY));snapshot.setdefault('max_encoded_percent',80)
                if 'min_vmaf' not in snapshot and 'level' not in snapshot:snapshot['min_vmaf']=88
            if snapshot.get('_shared_crf_mode') and (not batch_id or not dry_run and not snapshot.get('_shared_id')):
                item['reason']='共享寻优必须通过已指定参照的准备批次提交';continue
            if dry_run:item.update(result='added',reason='允许重复历史任务' if item.get('history_repeat') else '可新增任务');continue
            if submission_id is None:
                import uuid
                submission_id=uuid.uuid4().hex
            snapshot['_notification_submission']=submission_id
            admission=getattr(self.s,'job_source',None)
            guard=admission(a,snapshot) if admission else nullcontext((a,snapshot))
            try:source_asset,snapshot=guard.__enter__()
            except (OSError,ValueError) as exc:
                item['reason']='来源身份准入失败：'+str(exc);continue
            try:
                j=CompressionJob(source_asset.id,source,deepcopy(snapshot),priority=len(self.s.jobs),source_path=a.path,fingerprint=fingerprint,output=self.s.settings.output if output is None else output,batch_id=batch_id)
                j.config['_backend']='ab-shared-v1' if snapshot.get('_shared_crf_mode') else 'ab-auto-v1' if snapshot.get('type')=='quality' else ('vidcoder-read-v1' if j.config.get('_read_identity') else 'vidcoder-v1')
                self.s.jobs.append(j);created.append(j);self.s.save('job',j)
                self.s.families.bind_job(j,source_asset.metadata)
            finally:guard.__exit__(None,None,None)
            item.update(result='added',reason='已创建独立配置快照',job_id=j.id)
        for item in report['items']:
            report[item['result']]+=1;report['changed']+=int(item['changed'])
            if item['result']!='added':report['reasons'].append(f"{item['path'] or item['id']}：{item['reason']}")
        report['repeat_allowed']=sum(item['result']=='added' and item.get('history_repeat',False) for item in report['items'])
        if not dry_run:
            self.reindex()
            if created and hasattr(self.s,'notifications'):self.s.notifications.register(submission_id,created)
        return report
    def reorder(self,ids,target):
        if self.s.edits.busy:return
        chosen=[j for j in self.s.jobs if j.id in ids and j.status in WAITING]
        if not chosen:return
        waiting=[j for j in self.s.jobs if j.status in WAITING];remaining=[j for j in waiting if j not in chosen]
        target=max(0,min(target,len(remaining)));waiting=remaining[:target]+chosen+remaining[target:];it=iter(waiting)
        self.s.jobs=[next(it) if j.status in WAITING else j for j in self.s.jobs];self.s.reorder_jobs()
    def cancel(self,ids):
        for j in self.s.jobs:
            if j.id not in self.s.edits.pending_ids and j.id in ids and j.status in WAITING:j.status='已取消';self.s.save('job',j)
        self.reindex()
    def cancel_selected(self,ids):
        if self.s.edits.busy:return
        ids=set(ids)-self.s.edits.pending_ids
        # Mark every waiting member first, before the active executor can finish.
        waiting_ids={j.id for j in self.s.jobs if j.id in ids and j.status in WAITING}
        self.cancel(ids)
        engine=getattr(self.s,'encoding',None)
        if engine and hasattr(engine,'shared'):engine.shared.cancel_pending_references(engine,waiting_ids)
        if engine and engine.active and not getattr(engine,'cancelled',False) and (engine.active.id in ids or hasattr(engine,'shared') and engine.shared.cancelling_reference(engine,ids)):engine.cancel()
    def remove(self,ids):return self.s.edits.remove_jobs(ids,history=False)
