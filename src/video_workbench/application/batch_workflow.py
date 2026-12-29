"""Queries and organization only. Encoding remains the state authority."""
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
import time
from video_workbench.domain.models import FolderBatch
DONE={'已完成','已取消','无收益跳过'}
FAIL={'失败','已中断'}
def active(j):
 state=j.config.get('_native_projection',{}).get('state')
 if state and state not in ('Succeeded','Canceled','Failed','Interrupted'):return True
 return (j.status=='已完成' and not j.output_verified) or j.status not in DONE and not (j.status in FAIL and j.config.get('_history_dismissed'))
class BatchWorkflow:
 def __init__(self,s):self.s=s;self.meta={x['id']:x for x in s.repo.all('batch_meta')}
 def data(self,b):return self.meta.get(b.id,{'id':b.id,'name':Path(b.root).name or '命名批次','members':{}})
 def save(self,b,m):
  if hasattr(self.s,'edits') and b.id in self.s.edits.pending_batches:return
  self.meta[b.id]=m;self.s.repo.save('batch_meta',b.id,deepcopy(m))
 def name(self,b):return self.data(b).get('name') or Path(b.root).name or '批次'
 def jobs(self,b):return [j for j in self.s.jobs if j.batch_id==b.id]
 def capture(self,b):
  m=deepcopy(self.data(b));members=m.setdefault('members',{})
  for key in b.asset_ids:
   if key in self.s.assets:members[key]=asdict(self.s.assets[key])
  self.save(b,m)
 def members(self,b):
  m=self.data(b).get('members',{});rows=[]
  for key in b.asset_ids:
   a=self.s.assets.get(key);row=asdict(a) if a else deepcopy(m.get(key,{'id':key,'path':'未知（历史成员信息缺失）','metadata':{}}))
   jobs=[j for j in self.jobs(b) if j.asset_id==key]
   if not a and not row.get('size') and jobs:
    row['path']=jobs[-1].source_path or row['path'];row['size']=jobs[-1].config.get('_actual',{}).get('source_bytes')
   row['history_removed']=key in self.data(b).get('removed_members',[]);row['jobs']=jobs;row['submission']=self.data(b).get('submission',{}).get(key);rows.append(row)
  return rows
 def busy(self,b):return b.status in ('扫描中','已中断，可恢复') or any(active(j) for j in self.jobs(b))
 def historical(self,b):
  jobs=self.jobs(b)
  pending=any(k not in self.data(b).get('removed_members',[]) and k in self.s.assets and not any(j.asset_id==k for j in jobs) and self.data(b).get('submission',{}).get(k,{}).get('result')!='skipped' for k in b.asset_ids)
  return not self.busy(b) and (self.data(b).get('archived',False) or (bool(jobs) and not pending))
 def summary(self,b):
  jobs=self.jobs(b);waiting=sum(j.status in ('等待执行','等待压缩引擎') for j in jobs);done=sum(j.status=='已完成' and j.output_verified for j in jobs);failed=sum(j.status in FAIL for j in jobs);running=sum(active(j) and j.status not in ('等待执行','等待压缩引擎') and j.status not in FAIL for j in jobs)
  return f'成员 {len(b.asset_ids)} · 任务 {len(jobs)} · 等待 {waiting} / 运行或待核查 {running} / 完成 {done} / 失败 {failed} · '+('历史' if self.historical(b) else '需处理失败' if failed else '处理中' if running else '等待执行' if waiting else b.status)
 def create(self,name,ids,config,root=''):
  ids=list(dict.fromkeys(k for k in ids if k in self.s.assets and self.s.assets[k].kind=='video'))
  b=FolderBatch(root,asset_ids=ids,selected_ids=list(ids),status='等待确认' if not root else '扫描中',strategy=deepcopy(config),order=len(self.s.batches));self.s.batches.append(b);self.s.save('batch',b);self.save(b,{'id':b.id,'name':name,'members':{},'output':self.s.settings.output});self.capture(b);return b
 def rename(self,b,name):m=deepcopy(self.data(b));m['name']=name;self.save(b,m)
 def change_members(self,b,ids,remove=False):
  if self.data(b).get('shared_submissions'):raise ValueError('共享批次已提交，成员及参照已冻结；请创建新准备批次')
  if b.status=='扫描中':raise ValueError('请先结束扫描')
  submitted={j.asset_id for j in self.jobs(b)}
  for key in ids:
   if key in submitted:raise ValueError('已提交成员不能修改；原任务和身份必须保留')
  if remove:b.asset_ids=[k for k in b.asset_ids if k not in ids];b.selected_ids=[k for k in b.selected_ids if k not in ids]
  else:
   for key in ids:
    if key in self.s.assets and self.s.assets[key].kind=='video' and key not in b.asset_ids:b.asset_ids.append(key);b.selected_ids.append(key)
  m=deepcopy(self.data(b));m['references']=[k for k in m.get('references',[]) if k in b.asset_ids];self.save(b,m)
  b.status='等待确认';self.s.save('batch',b);self.capture(b)
 def set_references(self,b,ids):
  if self.s.edits.busy or self.jobs(b) or self.data(b).get('shared_submissions') or b.status in ('扫描中','已中断，可恢复'):raise ValueError('已提交、扫描或记录操作中的批次不能修改参照')
  if len(set(ids))!=len(ids) or any(k not in b.asset_ids or k not in self.s.assets for k in ids):raise ValueError('请选择当前批次的有效成员')
  if any(self.s.assets[k].kind!='video' or self.s.assets[k].status in ('已回收','源文件离线') or not Path(self.s.assets[k].path).is_file() for k in ids):raise ValueError('参照成员不是可用视频')
  m=deepcopy(self.data(b));m['references']=[k for k in b.asset_ids if k in ids];self.save(b,m)
 def submit(self,b,allow_history_repeat=False):
  from video_workbench.application.auto_configs import validate
  reason=validate(b.strategy)
  if reason:raise ValueError(reason)
  if b.status=='扫描中':raise ValueError('扫描期间不能提交')
  config=deepcopy(b.strategy)
  if config.get('_shared_crf_mode'):
   from video_workbench.application.shared_crf import freeze
   preview=self.preview(b,allow_history_repeat);ids=[x['id'] for x in preview['items'] if x['result']=='added']
   if not ids:raise ValueError('本次没有可提交成员')
   try:record=freeze(self.s,b,ids)
   except (OSError,RuntimeError) as exc:raise ValueError('无法安全保存共享批次快照，未启动寻优：'+str(exc)) from exc
   config.update(_shared_id=record['id'],_shared_seal=record['seal'])
  self.capture(b);result=self.s.queue_service.enqueue(list(b.asset_ids),'自动批次：'+self.name(b),config,batch_id=b.id,output=self.output(b),allow_history_repeat=allow_history_repeat)
  m=deepcopy(self.data(b));m['archived']=False;m.setdefault('submission',{}).update({x['id']:{'result':x['result'],'reason':x['reason'],'job_id':x.get('job_id')} for x in result['items']});self.save(b,m)
  if config.get('_shared_crf_mode') and result['added']:
   m=deepcopy(self.data(b));m.setdefault('shared_submissions',[]).append(config['_shared_id']);self.save(b,m)
  b.status='已建立任务' if result['added'] and not result['failed'] else '等待确认';self.s.save('batch',b);return result
 def output(self,b):return self.data(b).get('output',self.s.settings.output)
 def set_output(self,b,path):m=deepcopy(self.data(b));m['output']=path;self.save(b,m)
 def preview(self,b,allow_history_repeat=False):
  if b.strategy.get('_shared_crf_mode'):
   from video_workbench.application.shared_crf import references
   references(self.s,b)
  return self.s.queue_service.enqueue(list(b.asset_ids),'自动批次：'+self.name(b),b.strategy,batch_id=b.id,dry_run=True,output=self.output(b),allow_history_repeat=allow_history_repeat)
 def archive(self,b):
  if self.busy(b):raise ValueError('批次仍在扫描、等待恢复或有需处理任务，不能归档')
  m=deepcopy(self.data(b));m['archived']=True;self.save(b,m)
 def delete(self,b):return self.s.edits.delete_batch(b)
 def job_batch_name(self,j):
  b=next((b for b in self.s.batches if b.id==j.batch_id),None)
  return self.name(b) if b else self.meta.get(j.batch_id,{}).get('name','历史批次 '+j.batch_id[:8])
