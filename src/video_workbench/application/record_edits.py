"""Acknowledged history/organization edits using the existing ordered writer."""
from copy import deepcopy
from dataclasses import asdict
import time
from PySide6.QtCore import QObject,Signal,QTimer
from video_workbench.application.batch_workflow import active
class RecordEdits(QObject):
 changed=Signal()
 finished=Signal(bool,str)
 def __init__(self,s):super().__init__();self.s=s;self.busy=False;self.pending_ids=set();self.pending_batches=set();self.timer=QTimer(self);self.timer.setInterval(30);self.timer.timeout.connect(self.poll)
 def begin(self,ops,apply,ids=(),batches=()):
  if self.busy:raise ValueError('记录管理正在写入，请稍后重试')
  self.busy=True;self.pending_ids=set(ids);self.pending_batches=set(batches);self.apply=apply;self.ticket=self.s.repo.atomic(ops);self.timer.start();self.changed.emit();return self.ticket
 def poll(self):
  if not self.ticket.done.is_set():return
  self.timer.stop();error=self.ticket.error
  if not error:self.apply()
  self.busy=False;self.pending_ids.clear();self.pending_batches.clear();self.changed.emit();self.finished.emit(not bool(error),'记录操作已持久化完成' if not error else '写入失败，整次操作未提交，内存记录保留：'+error)
 def delete_batch(self,b):
  if self.busy:raise ValueError('记录管理正在写入')
  if self.s.workflow.busy(b):raise ValueError('批次仍在扫描、执行、恢复或有需处理任务，不能删除组织')
  m=deepcopy(self.s.workflow.data(b));m.update(name=self.s.workflow.name(b),deleted=True,deleted_at=time.time());m.pop('members',None);m.pop('submission',None)
  def apply():self.s.workflow.meta[b.id]=m;self.s.batches.remove(b)
  return self.begin([('batch_meta',b.id,m),('batch',b.id,None)],apply,batches=[b.id])
 def remove_jobs(self,ids,whole_batches=(),history=True):
  if self.busy:raise ValueError('记录管理正在写入')
  if self.s.families.busy:raise ValueError('视频来源正在保存，请稍后再移除记录')
  ids=set(ids);whole_batches=set(whole_batches)
  for b in self.s.batches:
   if b.id in whole_batches and self.s.workflow.busy(b):raise ValueError('整批操作已拒绝：批次有扫描、恢复或活动任务')
  ids.update(j.id for j in self.s.jobs if j.batch_id in whole_batches)
  jobs=[j for j in self.s.jobs if j.id in ids]
  if not jobs:raise ValueError('请先选择任务或含历史任务的批次')
  engine=getattr(self.s,'encoding',None)
  for j in jobs:
   safe=not active(j) if history else (not active(j) or j.status in ('等待执行','等待压缩引擎'))
   if not safe or (engine and engine.active is j):raise ValueError('整次操作已拒绝：含活动、恢复、失败待处理或状态未确认任务 '+j.id)
  remaining=[j for j in self.s.jobs if j.id not in ids];ops=[('job',j.id,None) for j in jobs];updates={};removed_batches=set();affected={j.batch_id for j in jobs if j.batch_id} if history else set()
  for key in affected:
   b=next((b for b in self.s.batches if b.id==key),None);m=deepcopy(self.s.workflow.meta.get(key,{'id':key}));removed=set(m.get('removed_members',[]));removed.update(j.asset_id for j in jobs if j.batch_id==key);m['removed_members']=list(removed)
   if b and not any(j.batch_id==key for j in remaining):
    ever={j.asset_id for j in self.s.jobs if j.batch_id==key}|removed|set(m.get('submission',{}));pending=set(b.asset_ids)-ever
    if not pending and b.status not in ('扫描中','已中断，可恢复'):
     m.update(name=self.s.workflow.name(b),deleted=True,deleted_at=time.time());m.pop('members',None);m.pop('submission',None);ops.append(('batch',key,None));removed_batches.add(key)
   updates[key]=m;ops.append(('batch_meta',key,m))
  version_ops,version_updates=self.s.families.unlink_jobs(ids);ops.extend(version_ops)
  def apply():
   self.s.families.versions.update(version_updates)
   self.s.jobs[:]=[j for j in self.s.jobs if j.id not in ids];self.s.batches[:]=[b for b in self.s.batches if b.id not in removed_batches];self.s.workflow.meta.update(updates);self.s.queue_service.reindex()
  return self.begin(ops,apply,ids=ids,batches=affected)
