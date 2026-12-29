"""Batch-scoped search results. Encoding owns processes, cancellation and output publication."""
from copy import deepcopy
from decimal import Decimal,ROUND_HALF_UP
from functools import lru_cache
from pathlib import Path
import hashlib,json,math,uuid,time
from video_workbench.domain.models import normalize
from video_workbench.application.jobs import WAITING
from video_workbench.application.auto_policy import prepare

def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()
def strategy(c):return {k:deepcopy(c.get(k)) for k in ('encoder','preset','min_vmaf','max_encoded_percent','_auto_policy','_native_defaults','_shared_crf_mode')}
def identity(path):
 p=Path(path).resolve(strict=True);s=p.stat()
 if not p.is_file():raise ValueError('参照或成员不是普通文件')
 return {'path':str(p),'fingerprint':f'{normalize(str(p))}|{s.st_size}|{s.st_mtime_ns}','device':s.st_dev,'file_id':s.st_ino}
@lru_cache(maxsize=12)
def binary_hash(path,size,mtime,inode):
 with open(path,'rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def tools(s,ab):
 out={}
 for name,path in [('ab',ab),('ffmpeg',s.settings.ffmpeg),('ffprobe',s.settings.ffprobe)]:
  import shutil
  p=Path(shutil.which(str(path)) or str(path)).resolve(strict=True);st=p.stat();out[name]={'path':str(p),'sha256':binary_hash(str(p),st.st_size,st.st_mtime_ns,st.st_ino)}
 return out

def mean_crf(values):
 if not values:raise ValueError('没有成功参照结果，不能计算平均CRF')
 nums=[Decimal(str(v)) for v in values]
 if any(not x.is_finite() or x<0 or x>51 for x in nums):raise ValueError('参照CRF无效')
 value=(sum(nums)/len(nums)).quantize(Decimal('.1'),rounding=ROUND_HALF_UP)
 return float(value)
def successful(result,config):
 return (result.get('type')=='crf-search-done' and all(type(result.get(k)) in (int,float) and math.isfinite(result[k]) for k in ('crf','vmaf','predicted_encode_percent')) and 0<=result['crf']<=51 and result['vmaf']>=float(config['min_vmaf']) and result['predicted_encode_percent']<=float(config['max_encoded_percent']))

def references(s,b):
 refs=s.workflow.data(b).get('references',[])
 if not refs:raise ValueError('尚未指定参照视频，请从当前批次中勾选至少一个视频并设为参照。')
 if len(set(refs))!=len(refs) or any(k not in b.asset_ids or k not in s.assets for k in refs):raise ValueError('参照视频不属于当前批次或已经失效')
 return list(refs)
def freeze(s,b,ids):
 refs=references(s,b)
 if not set(refs)<=set(ids):raise ValueError('参照视频未能加入本次新任务，请检查活动任务，或明确允许重复压缩历史视频')
 members=[]
 for key in ids:
  a=s.assets[key];item=identity(a.path)
  if item['fingerprint']!=f'{normalize(a.path)}|{a.size}|{a.mtime}':raise ValueError('成员身份变化，请刷新后重新提交')
  if getattr(s.repo,'library',False):s.validate_path(a.path,a.identity)
  members.append(dict(item,asset_id=key,read_identity=dict(a.identity)))
 gid=uuid.uuid4().hex;frozen={'batch_id':b.id,'members':members,'references':refs,'strategy':strategy(b.strategy),'algorithm':'mean-crf-v1'}
 record={'id':gid,'frozen':frozen,'seal':digest(frozen),'state':'pending','results':{},'reference_states':{k:'等待寻优' for k in refs},'reference_task_ids':{k:gid+'-'+k for k in refs},'created':time.time()}
 s.repo.save('shared_search',gid,record);s.repo.flush();return record

def encode_command(executable,source,output,config):
 from video_workbench.application.auto_configs import validate
 error=validate(config)
 if error:raise ValueError(error)
 if '_shared_crf' not in config or not config.get('_shared_id'):raise ValueError('共享批次尚未取得有效平均CRF，禁止退回auto-encode')
 value=Decimal(str(config['_shared_crf']))
 if not value.is_finite() or not 0<=value<=51:raise ValueError('共享CRF无效')
 plan=config.get('_auto_plan')
 if not plan:raise ValueError('共享成员缺少独立规格分析')
 args=[str(executable),'encode','-i',str(source),'-o',str(output),'-e',config['encoder'],'--preset',str(config['preset']),'--crf',format(value.quantize(Decimal('.1')),'f'),'--verify','--fail-fast']
 if plan['filter']:args+=['--vfilter',plan['filter']]
 return args+['--enc','fps_mode=vfr']

class SharedSearch:
 def __init__(self,s):
  self.s=s;self.records={x['id']:x for x in s.repo.all('shared_search')};self.generation=0
 def get(self,gid):
  if gid not in self.records:self.records.update({x['id']:x for x in self.s.repo.all('shared_search')})
  if gid not in self.records:raise ValueError('缺少共享批次持久化身份，请重新提交')
  return self.records[gid]
 def save(self,record):self.s.repo.save('shared_search',record['id'],deepcopy(record));self.s.repo.flush()
 def recover(self):
  for record in self.records.values():
   if record['state'] in ('planning','searching'):
    record['state']='interrupted';self.save(record)
    for j in self.s.jobs:
     if j.config.get('_shared_id')==record['id'] and j.status in WAITING:
      j.status='已中断';j.error='参照寻优中断，已成功结果保留；请重试需要继续的成员';self.s.save('job',j)
 def begin(self,engine,job,ab,src):
  record=self.get(job.config['_shared_id']);frozen=record['frozen']
  if record['seal']!=digest(frozen) or job.config.get('_shared_seal')!=record['seal'] or strategy(job.config)!=frozen['strategy'] or job.batch_id!=frozen['batch_id']:raise ValueError('共享快照身份或配置不匹配，拒绝复用')
  member=next((x for x in frozen['members'] if x['asset_id']==job.asset_id),None)
  if not member or member['fingerprint']!=job.fingerprint:raise ValueError('共享任务不属于冻结成员')
  engine.shared_preparing=True;engine.preparing_auto=True;engine.phase='校验参照视频与共享参数';job.status='分析中';self.s.save('job',job)
  self.generation+=1;generation=self.generation;copy=deepcopy(record)
  if record['state']!='ready':
   record['state']='planning'
   if 'error' in record:record['last_error']=record.pop('error')
   self.save(record)
  def check():
   current_tools=tools(self.s,ab)
   if copy.get('tools') and copy['tools']!=current_tools:raise ValueError('寻优工具身份变化；请重新提交共享批次，不能沿用旧结果')
   plans=copy.get('plans',{})
   required=frozen['members'] if copy['state']!='ready' else [x for x in frozen['members'] if x['asset_id'] in frozen['references'] or x['asset_id']==job.asset_id]
   for x in required:
    now=identity(x['path'])
    if any(now[k]!=x[k] for k in ('path','fingerprint','device','file_id')):raise ValueError('参照或成员文件身份已改变：'+x['path'])
    if x['asset_id'] not in plans:plans[x['asset_id']]=prepare(x['path'],current_tools['ffprobe']['path'],job.config['_auto_policy'])
   if any(not p['compatibility'][0] or p['compatibility'][1]!='sdr' for p in plans.values()):raise ValueError('共享寻优目前只验证SDR，HDR或未知像素格式请使用其他已有方案')
   compatible={tuple(p['compatibility']) for p in plans.values()}
   if len(compatible)!=1:raise ValueError('批次包含不兼容的像素格式/位深、HDR或色彩配置；不能共享CRF')
   for k,v in copy['results'].items():
    if k not in frozen['references'] or copy.get('reference_states',{}).get(k)!='寻优成功' or not successful(v,job.config):raise ValueError('已保存参照结果无效，拒绝复用')
   if copy['state']=='ready' and set(copy['results'])!=set(frozen['references']):raise ValueError('已完成共享记录缺少必要参照结果')
   return {'tools':current_tools,'plans':plans}
  def checked(data):
   if engine.active is not job or generation!=self.generation:return
   if data.get('error'):engine.complete('失败',data['error']);return
   try:
    if record['state']!='ready':record.update(tools=data['tools'],plans=data['plans']);record['state']='planning';self.save(record)
    if any(digest(job.config['_auto_plan'].get(k))!=digest(data['plans'][job.asset_id].get(k)) for k in ('filter','reference_filter','target','compatibility')):raise ValueError('成员规格在准备期间变化，拒绝混用')
    engine.preparing_auto=False;self.advance(engine,job,ab,src,record)
   except Exception as exc:engine.complete('失败',str(exc))
  self.s.host.work(check,checked)
 def advance(self,engine,job,ab,src,record):
  if tools(self.s,ab)!=record['tools']:raise ValueError('寻优/编码工具身份发生变化，请重新提交或恢复原工具后重试')
  refs=record['frozen']['references'];remaining=[k for k in refs if k not in record['results']]
  if remaining:
   key=remaining[0];member=next(x for x in record['frozen']['members'] if x['asset_id']==key);cfg=deepcopy(job.config);cfg['_auto_plan']=record['plans'][key]
   from video_workbench.adapters.compression import search_command
   record.update(state='searching',current_reference=key);record['reference_states'][key]='正在寻优';self.save(record)
   engine.searching=True;engine.search_text='';engine.phase=f'正在寻优参照视频（{refs.index(key)+1}/{len(refs)}）：'+Path(member['path']).name
   engine._launch_ab(job,ab,member['path'],search_command(ab,member['path'],engine.temp,cfg));return
  for member in record['frozen']['members']:
   if member['asset_id'] in refs and identity(member['path'])!={k:member[k] for k in ('path','fingerprint','device','file_id')}:raise ValueError('参照文件在寻优期间发生变化，拒绝聚合')
  engine.phase='正在计算平均 CRF';engine.changed.emit();average=mean_crf([record['results'][k]['crf'] for k in refs])
  if 'average' in record and record['average']!=average:raise ValueError('平均CRF与持久化参照结果不一致')
  if record['state']!='ready':record.update(state='ready',average=average);record.setdefault('completed',time.time());self.save(record)
  for j in self.s.jobs:
   if j.config.get('_shared_id')==record['id'] and (j.config.get('_shared_crf')!=average or '_shared_summary' not in j.config):
    j.config['_shared_crf']=average;j.config['_shared_summary']={'references':refs,'reference_crfs':[record['results'][k]['crf'] for k in refs],'average':average};self.s.save('job',j)
  self.s.repo.flush();engine.shared_preparing=False;engine.searching=False;engine.preparing_auto=False;engine.phase=f'使用共享 CRF {average:g} 编码';engine.changed.emit();engine._launch_ab(job,ab,src)
 def finished(self,engine,code,status):
  from PySide6.QtCore import QProcess
  from video_workbench.application.auxiliary import json_events
  if engine.cancelled:engine.complete('已取消','参照寻优已取消；成功结果保留，依赖成员需重试');return
  if code!=0 or status!=QProcess.ExitStatus.NormalExit or not engine.job_handle:engine.complete('失败','参照寻优失败；等待重试，详见任务日志');return
  try:
   results=[v for v in json_events(engine.search_text) if v.get('type')=='crf-search-done']
   if len(results)!=1 or not successful(results[0],engine.active.config):raise ValueError('缺少满足约束的最终结构化参照结果')
   job=engine.active;record=self.get(job.config['_shared_id']);key=record['current_reference'];member=next(x for x in record['frozen']['members'] if x['asset_id']==key)
   if identity(member['path'])!={k:member[k] for k in ('path','fingerprint','device','file_id')}:raise ValueError('参照文件在搜索期间变化，结果无效')
   record['results'][key]=results[0];record['reference_states'][key]='寻优成功';self.save(record)
   engine.proc.readyReadStandardOutput.disconnect();engine.proc.finished.disconnect();engine.proc.errorOccurred.disconnect();engine.proc.deleteLater();engine.proc=None
   if engine.job_handle:engine.job_handle.Close();engine.job_handle=None
   if engine.log:engine.log.close();engine.log=None
   engine.searching=False;self.advance(engine,job,engine.executable(),job.source_path,record)
  except Exception as exc:engine.complete('失败',str(exc))
 def stop(self,engine,state,detail):
  self.generation+=1
  record=self.get(engine.active.config['_shared_id']);record['state']='cancelled' if state=='已取消' else 'failed';record['error']=detail
  key=record.get('current_reference')
  if key and key not in record['results']:record['reference_states'][key]=record['state']
  self.save(record)
  for j in self.s.jobs:
   if j is not engine.active and j.config.get('_shared_id')==record['id'] and j.status in WAITING:j.status='失败';j.error='参照寻优未完成，等待重试：'+detail;self.s.save('job',j)
 def protected_sources(self,engine):
  if not engine.active or not getattr(engine,'shared_preparing',False):return []
  record=self.get(engine.active.config['_shared_id']);return [x['path'] for x in record['frozen']['members'] if x['asset_id'] in record['frozen']['references']]
 def cancelling_reference(self,engine,ids):
  if not engine.active or not getattr(engine,'shared_preparing',False):return False
  record=self.get(engine.active.config['_shared_id']);refs=set(record['frozen']['references'])
  return any(j.id in ids and j.config.get('_shared_id')==record['id'] and j.asset_id in refs for j in self.s.jobs)
 def cancel_pending_references(self,engine,ids):
  for gid in {j.config.get('_shared_id') for j in self.s.jobs if j.id in ids}-{None}:
   record=self.get(gid)
   if record['state']=='ready' or engine.active and engine.active.config.get('_shared_id')==gid:continue
   if not any(j.id in ids and j.config.get('_shared_id')==gid and j.asset_id in record['frozen']['references'] for j in self.s.jobs):continue
   record['state']='cancelled';record['error']='必要参照任务已取消，依赖成员需明确重试';self.save(record)
   for j in self.s.jobs:
    if j.config.get('_shared_id')==gid and j.status in WAITING:j.status='失败';j.error=record['error'];self.s.save('job',j)
