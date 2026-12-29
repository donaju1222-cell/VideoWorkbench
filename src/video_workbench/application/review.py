"""Persisted pairwise elimination, using the existing family writer and snapshots."""
from copy import deepcopy
import time
from video_workbench.application.families import digest, same_file

class ReviewWorkflow:
    def __init__(self, families): self.f = families
    @staticmethod
    def status(batch):
        if batch.get('phase')=='abandoned': return '已放弃'
        if all(f.get('conclusion') and not f.get('redo') for f in batch['families'].values()): return '已完成 · 待整理（文件未删除）'
        return '已暂停' if batch.get('phase')=='paused' else '审核中'
    @staticmethod
    def alive(family):
        alive=list(family['candidates'])
        for c in family.get('choices',[]):
            pair=alive[:2]
            if c['pair']!=pair or c['winner'] not in pair or c['loser'] not in pair or c['winner']==c['loser']:
                raise ValueError('审核选择事实不一致，未继续比较')
            alive.remove(c['loser'])
        return alive
    @staticmethod
    def working(f): return f.get('redo') or f
    @staticmethod
    def unfinished(f): return not f.get('conclusion') or bool(f.get('redo'))
    def state(self,batch_id,family_id,data=None):
        d=data or self.f.data;b=d['review_batch'][batch_id];f=b['families'][family_id];w=self.working(f)
        completed=bool(f.get('conclusion') and not f.get('redo'))
        alive=self.alive(w)
        pair=list(f['candidates'][:2]) if completed and len(f['candidates'])>1 else [] if completed else alive[:2] if len(alive)>1 else []
        token=digest([batch_id,family_id,f['revision'],w['revision'],pair,completed]) if pair else ''
        selected=f.get('choices',[{}])[0].get('winner') if completed and f.get('choices') else None
        return {'alive':alive,'pair':pair,'token':token,'revision':w['revision'],'conclusion':deepcopy(f.get('conclusion')),'selected':selected,'completed':completed,'redo':bool(f.get('redo'))}
    def guard_redo(self,data,batch_id,family_id):
        if getattr(self.f.s,'review_files_busy',False):raise ValueError('文件整理进行中，请稍后修改审核')
        b=data['review_batch'][batch_id];f=b['families'][family_id];family=data['video_family'][family_id]
        if b.get('phase')=='abandoned':raise ValueError('已放弃批次仅可查看')
        if family['review_revision']!=f['family_revision']+1:
            raise ValueError('家族已有后续审核修订，不能改写本批次旧结论')
        for other in data['review_batch'].values():
            if other['id']==batch_id or other.get('phase')=='abandoned':continue
            g=other['families'].get(family_id)
            if g and (self.unfinished(g) or g['family_revision']>=family['review_revision']):
                raise ValueError('后续审核已依赖或占用该家族，请先处理后续审核')
        self.valid(data,f)
    def start_redo(self,data,batch_id,family_id):
        b=data['review_batch'][batch_id];f=b['families'][family_id]
        self.guard_redo(data,batch_id,family_id)
        if not f.get('redo'):
            f['revision']+=1
            f['redo']={'candidates':list(f['candidates']),'choices':[],'revision':f['revision'],'family_revision':data['video_family'][family_id]['review_revision']}
        b['phase']='active';b['current_family_id']=family_id
        return f['redo']
    def clear_selection(self,batch_id,family_id,pair_token):
        def build(data):
            state=self.state(batch_id,family_id,data)
            if state['token']!=pair_token or not state['completed']:raise ValueError('比较对已改变')
            self.start_redo(data,batch_id,family_id)
            return family_id
        return self.f.mutate(build)
    def discard_redo(self,batch_id,family_id):
        def build(data):
            f=data['review_batch'][batch_id]['families'][family_id]
            if not f.get('redo'):raise ValueError('当前家族没有未完成的修改')
            del f['redo'];f['revision']+=1
            return family_id
        return self.f.mutate(build)
    def valid(self,data,f):
        for key in f['candidates']:
            v=data['video_version'][key]
            if not self.f.live(v) or not same_file(v['identity'],f['identities'][key]):
                raise ValueError('候选文件缺失、身份变化或不可用：'+v['path'])
    @staticmethod
    def advance(batch):
        remaining=[fid for fid,f in batch['families'].items() if ReviewWorkflow.unfinished(f) and fid not in batch.get('skipped',[])]
        batch['current_family_id']=remaining[0] if remaining else None
    def choose(self,batch_id,family_id,winner,pair_token):
        def build(data):
            b=data['review_batch'][batch_id];f=b['families'][family_id]
            if b.get('phase','active')!='active' and not f.get('conclusion'):raise ValueError('请先继续该审核批次')
            if b.get('phase')=='abandoned':raise ValueError('已放弃批次只可查看')
            state=self.state(batch_id,family_id,data)
            if pair_token!=state['token'] or winner not in state['pair']:raise ValueError('比较对已改变，忽略旧画面或重复点击')
            w=self.start_redo(data,batch_id,family_id) if state['completed'] else self.working(f)
            if f.get('redo'):self.guard_redo(data,batch_id,family_id)
            self.valid(data,f);pair=state['pair'];loser=next(k for k in pair if k!=winner)
            b['choice_seq']=b.get('choice_seq',0)+1
            w.setdefault('choices',[]).append({'pair':pair,'winner':winner,'loser':loser,'seq':b['choice_seq'],'at':time.time()})
            w['revision']+=1
            if w is not f:f['revision']+=1
            b['current_family_id']=family_id
            alive=self.alive(w)
            if len(alive)==1:
                if f.get('redo'):
                    f['choices']=w['choices'];f['family_revision']=w['family_revision'];f['conclusion']=None;del f['redo']
                self.f.conclude(data,batch_id,family_id,alive[0],[k for k in f['candidates'] if k!=alive[0]],f['revision'])
                self.advance(b)
            return {'winner':winner,'loser':loser,'family_id':family_id}
        return self.f.mutate(build)
    def undo(self,batch_id):
        def build(data):
            b=data['review_batch'][batch_id]
            if b.get('phase')=='abandoned':raise ValueError('已放弃批次不可撤销，请新建审核')
            options=[(c['seq'],fid) for fid,f in b['families'].items() for c in self.working(f).get('choices',[])]
            if not options:raise ValueError('没有可以撤销的选择')
            _,fid=max(options);f=b['families'][fid];family=data['video_family'][fid]
            if f.get('redo'):
                self.guard_redo(data,batch_id,fid);f['redo']['choices'].pop();f['redo']['revision']+=1;f['revision']+=1;b['phase']='active';b['current_family_id']=fid;return fid
            if f.get('conclusion'):
                if family['review_revision']!=f['family_revision']+1 or 'prior_fact' not in f:
                    raise ValueError('家族已有后续审核修订，不能撤销旧结论')
                for other in data['review_batch'].values():
                    if other['id']!=batch_id and other.get('phase')!='abandoned' and fid in other['families'] and self.unfinished(other['families'][fid]):
                        raise ValueError('家族已被后续审核占用，请先放弃后续未完成审核')
                family.update(deepcopy(f['prior_fact']));family['review_revision']+=1
                f['family_revision']=family['review_revision'];f['conclusion']=None
            elif family['review_revision']!=f['family_revision']:raise ValueError('审核修订已失效')
            f['choices'].pop();f['revision']+=1;b['phase']='active';b['current_family_id']=fid
            b['skipped']=[k for k in b.get('skipped',[]) if k!=fid]
            return fid
        return self.f.mutate(build)
    def complete_single(self,batch_id,family_id,revision):
        def build(data):
            b=data['review_batch'][batch_id];f=b['families'][family_id]
            if b.get('phase','active')!='active':raise ValueError('请先继续审核')
            if len(f['candidates'])!=1:raise ValueError('此家族需要两两比较')
            self.valid(data,f);self.f.conclude(data,batch_id,family_id,f['candidates'][0],[],revision);self.advance(b)
            return family_id
        return self.f.mutate(build)
    def navigate(self,batch_id,family_id):
        def build(data):
            b=data['review_batch'][batch_id]
            if b.get('phase')=='abandoned':raise ValueError('已放弃批次只可查看记录')
            if family_id not in b['families']:raise ValueError('不属于当前审核批次')
            b['current_family_id']=family_id;b['skipped']=[k for k in b.get('skipped',[]) if k!=family_id];return family_id
        return self.f.mutate(build)
    def skip(self,batch_id,family_id):
        def build(data):
            b=data['review_batch'][batch_id]
            if b.get('phase','active')!='active':raise ValueError('请先继续审核')
            if not self.unfinished(b['families'][family_id]):raise ValueError('该家族已完成')
            skipped=b.setdefault('skipped',[])
            if family_id not in skipped:skipped.append(family_id)
            self.advance(b);return b['current_family_id']
        return self.f.mutate(build)
    def set_phase(self,batch_id,phase):
        if phase not in ('active','paused','abandoned'):raise ValueError('无效审核操作')
        def build(data):
            b=data['review_batch'][batch_id]
            if b.get('phase')=='abandoned':raise ValueError('已放弃批次不能继续，请重新创建')
            if phase=='abandoned':
                if all(not self.unfinished(f) for f in b['families'].values()):raise ValueError('已完成批次应保留结果，不需要放弃')
                b['abandoned_at']=time.time();b['current_family_id']=None
                for f in b['families'].values():
                    if f.pop('redo',None):f['revision']+=1
            elif phase=='active' and not b.get('current_family_id'):
                self.advance(b)
                if not b.get('current_family_id'):
                    b['current_family_id']=next((fid for fid,f in b['families'].items() if self.unfinished(f)),None)
            if phase=='active' and b.get('current_family_id'):
                b['skipped']=[k for k in b.get('skipped',[]) if k!=b['current_family_id']]
            b['phase']=phase;return phase
        return self.f.mutate(build)
