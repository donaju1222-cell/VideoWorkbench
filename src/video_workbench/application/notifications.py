"""Submission-level desktop policy; counts actual jobs, never native preview events."""
import time,uuid
from PySide6.QtCore import QObject,QTimer
from video_workbench.infrastructure.lifecycle import BoundedLog

KIND='notification_submission'
TAG='_notification_submission'

class SubmissionNotifications(QObject):
    def __init__(self,s):
        super().__init__();self.s=s;self.groups={x['id']:x for x in s.repo.all(KIND)};self.sender=None;self.tickets={};self.warned=set()
        self.timer=QTimer(self);self.timer.setInterval(500);self.timer.timeout.connect(self.poll)
    def log(self,text):
        try:BoundedLog(self.s.repo.directory/'notification-errors.log').write((str(text)+'\n').encode('utf8'))
        except Exception:pass
    def set_sender(self,sender):self.sender=sender;self.timer.start()
    def register(self,submission_id,jobs):
        if not jobs:return
        try:
            group={'id':submission_id,'jobs':[j.id for j in jobs],'state':'pending','created':time.time()};self.groups[submission_id]=group;self.s.repo.save(KIND,submission_id,group)
        except Exception as exc:self.log('register '+str(exc))
    def retry(self,jobs):
        try:self._retry(jobs)
        except Exception as exc:self.log('retry '+str(exc))
    def _retry(self,jobs):
        # Retry before the group ends remains the same file in the same submission.
        # Explicit retry after a claimed terminal summary is a new execution submission.
        fresh=[j for j in jobs if self.groups.get(j.config.get(TAG),{}).get('state')!='pending']
        if not fresh:return
        token=uuid.uuid4().hex
        for j in fresh:j.config[TAG]=token;self.s.save('job',j)
        self.register(token,fresh)
    @staticmethod
    def terminal(j):
        native=j.config.get('_native_projection',{}).get('state')
        if native and native not in ('Succeeded','Canceled','Failed','Interrupted'):return False
        return (j.status=='已完成' and j.output_verified) or j.status in ('失败','已中断','已取消','无收益跳过')
    @staticmethod
    def summary(group,jobs):
        counts={'success':0,'failed':0,'cancelled':0,'skipped':0}
        for j in jobs:
            key='success' if j.status=='已完成' and j.output_verified else 'failed' if j.status in ('失败','已中断') else 'cancelled' if j.status=='已取消' else 'skipped';counts[key]+=1
        message=f"成功 {counts['success']} 个，失败 {counts['failed']} 个"
        if counts['cancelled']:message+=f"，取消 {counts['cancelled']} 个"
        if counts['skipped']:message+=f"，无收益跳过 {counts['skipped']} 个"
        return dict(id=group['id'],title='压缩批次已结束',message=message,counts=counts,warning=bool(counts['failed']))
    def poll(self):
        if self.sender is None:return
        try:self._poll()
        except Exception as exc:self.log('poll '+str(exc))
    def _poll(self):
        for token,(ticket,event) in list(self.tickets.items()):
            if not ticket.done.is_set():continue
            del self.tickets[token];group=self.groups[token]
            if ticket.error:group['state']='claim_failed';self.log('claim '+str(ticket.error));continue
            # Atomic durable claim precedes OS call: refresh/restart cannot send twice.
            try:
                self.sender(event);group['state']='requested'
            except Exception as exc:group['state']='send_failed';self.log('send '+str(exc))
            self.s.repo.save(KIND,token,group)
        pending=[g for g in self.groups.values() if g['state']=='pending']
        if not pending:return
        jobs={j.id:j for j in self.s.jobs}
        for group in pending:
            if any(k not in jobs for k in group['jobs']):
                if group['id'] not in self.warned:self.warned.add(group['id']);self.log('submission '+group['id']+': member record missing; no guessed result')
                continue
            members=[jobs[k] for k in group['jobs']]
            if not all(self.terminal(j) for j in members):continue
            event=self.summary(group,members);group.update(state='claimed',summary=event,claimed=time.time())
            ticket=self.s.repo.atomic([(KIND,group['id'],group)])
            self.tickets[group['id']]=(ticket,event)
