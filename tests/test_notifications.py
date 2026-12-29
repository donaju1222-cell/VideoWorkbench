from pathlib import Path
import time,copy,json,os
import pytest
from PySide6.QtWidgets import QApplication
from video_workbench.infrastructure.storage import Repository
from video_workbench.application.workbench import Workbench
from video_workbench.application.encoding import Encoding
from video_workbench.application.notifications import KIND,TAG
from video_workbench.domain.models import MediaAsset
from video_workbench.application.auto_configs import BUILTINS

@pytest.fixture(scope="module")
def app():return QApplication.instance() or QApplication([])
@pytest.fixture
def ws(tmp_path,app,request):
 repo=Repository(tmp_path);s=Workbench(repo,False);engine=Encoding(s);s.encoding=engine;engine.timer.stop();sent=[];s.notifications.set_sender(lambda ev:sent.append(copy.deepcopy(ev)));s.notifications.timer.stop()
 def pump():
  until=time.monotonic()+2
  while time.monotonic()<until:
   app.processEvents();s.notifications.poll()
   if not s.notifications.tickets:break
   time.sleep(.005)
  assert not s.notifications.tickets
 s.test_sent=sent;s.test_pump=pump;s.test_app=app
 yield s
 evidence=os.environ.get('N1_EVIDENCE_ROOT')
 if evidence:
  with (Path(evidence)/'notification-spy.jsonl').open('a',encoding='utf8') as f:f.write(json.dumps({'test':request.node.nodeid,'requests':sent,'extra_requests':getattr(s,'extra_spy',[]),'groups':list(s.notifications.groups.values())},ensure_ascii=False)+'\n')
 s.notifications.timer.stop();engine.timer.stop()
 if s.host.host is not None:s.host.close()
 repo.close()

def create(s,n=1,auto=False,batch=None):
 ids=[]
 for i in range(n):
  p=s.repo.directory/(str(len(s.assets))+'.mp4');p.write_bytes(b'isolated metadata fixture');a=s.add(MediaAsset.from_path(p));ids.append(a.id)
 config=copy.deepcopy(BUILTINS['daily']) if auto else {'encoder':'libx264','container':'mp4','quality':23,'native_profile':{'VideoEncoder':'x264'}}
 result=s.queue_service.enqueue(ids,'isolated formal submission',config,batch_id=batch or '')
 assert result['added']==n
 end=time.monotonic()+2
 while s.families.busy and time.monotonic()<end:s.test_app.processEvents();time.sleep(.005)
 assert not s.families.busy
 return [next(j for j in s.jobs if j.id==x['job_id']) for x in result['items']]

def finish(s,j,state):
 e=s.encoding;e.active=j;e.temp=None;e.log=None;e.job_handle=None;e.proc=None;e.shared_preparing=False;j.output_verified=state=='已完成';e.complete(state,'isolated final result');s.test_pump()

@pytest.mark.parametrize('auto',[False,True])
def test_three_files_final_only_once_and_internal_signals(ws,auto):
 jobs=create(ws,3,auto);events=[];ws.encoding.changed.connect(lambda:events.append(True))
 finish(ws,jobs[0],'已完成');finish(ws,jobs[1],'已完成');assert not ws.test_sent
 finish(ws,jobs[2],'已完成');assert len(ws.test_sent)==1 and ws.test_sent[0]['counts']['success']==3
 for _ in range(3):ws.encoding.complete('已完成','late');ws.test_pump()
 assert len(ws.test_sent)==1 and len(events)==3
 assert all(x['status']=='已完成' and x['output_verified'] for x in ws.repo.all('job'))

@pytest.mark.parametrize('states,counts',[(['已完成'],(1,0,0,0)),(['已完成','已完成','失败'],(2,1,0,0)),(['已完成','已取消','已取消'],(1,0,2,0)),(['失败','失败'],(0,2,0,0)),(['已取消','已取消'],(0,0,2,0)),(['无收益跳过'],(0,0,0,1))])
def test_summary_truth(ws,states,counts):
 jobs=create(ws,len(states))
 for j,state in zip(jobs,states):finish(ws,j,state)
 assert len(ws.test_sent)==1
 event=ws.test_sent[0];assert tuple(event['counts'].values())==counts and event['title']=='压缩批次已结束'
 assert event['warning']==bool(counts[1])

def test_independent_interleaved_submissions_same_organizer(ws):
 a=create(ws,2,batch='same-preparation');b=create(ws,2,batch='same-preparation');assert a[0].config[TAG]!=b[0].config[TAG]
 finish(ws,a[0],'已完成');finish(ws,b[0],'失败');assert not ws.test_sent
 finish(ws,a[1],'已完成');assert len(ws.test_sent)==1
 finish(ws,b[1],'已完成');assert len(ws.test_sent)==2 and ws.test_sent[1]['counts']['failed']==1

def test_retry_before_end_stays_same_submission(ws):
 jobs=create(ws,2);token=jobs[0].config[TAG];finish(ws,jobs[0],'失败');assert not ws.test_sent
 ws.encoding.retry([jobs[0].id]);assert jobs[0].config[TAG]==token
 finish(ws,jobs[1],'已完成');assert not ws.test_sent
 finish(ws,jobs[0],'已完成');assert len(ws.test_sent)==1 and ws.test_sent[0]['counts']['success']==2 and not ws.test_sent[0]['counts']['failed']

def test_explicit_retry_after_summary_is_new_submission(ws):
 j=create(ws)[0];old=j.config[TAG];finish(ws,j,'失败');assert len(ws.test_sent)==1
 ws.encoding.retry([j.id]);assert j.config[TAG]!=old
 finish(ws,j,'已完成');assert len(ws.test_sent)==2 and ws.test_sent[-1]['counts']['success']==1

def test_cancel_waiting_uses_real_queue_status(ws):
 jobs=create(ws,2);ws.queue_service.cancel_selected([j.id for j in jobs]);ws.test_pump();assert len(ws.test_sent)==1 and ws.test_sent[0]['counts']['cancelled']==2

def test_unknown_or_unverified_does_not_finish(ws):
 j=create(ws)[0];j.status='状态待核查';ws.save('job',j);ws.test_pump();assert not ws.test_sent
 j.status='已完成';j.output_verified=False;ws.save('job',j);ws.test_pump();assert not ws.test_sent
 finish(ws,j,'已完成');assert len(ws.test_sent)==1

def test_sender_failure_cannot_change_job_or_repeat(ws):
 j=create(ws)[0]
 def broken(ev):raise RuntimeError('Windows unavailable')
 ws.notifications.set_sender(broken);ws.notifications.timer.stop();finish(ws,j,'已完成');assert j.status=='已完成' and j.output_verified
 ws.notifications.set_sender(ws.test_sent.append);ws.notifications.timer.stop();ws.test_pump();assert not ws.test_sent
 assert next(iter(ws.notifications.groups.values()))['state']=='send_failed'

def test_reopen_pending_group_and_dedup(ws):
 from video_workbench.application.notifications import SubmissionNotifications
 jobs=create(ws,2);finish(ws,jobs[0],'已完成');ws.repo.flush();old=ws.notifications;ws.notifications=SubmissionNotifications(ws);ws.notifications.set_sender(ws.test_sent.append);ws.notifications.timer.stop()
 finish(ws,jobs[1],'已完成');assert len(ws.test_sent)==1;ws.repo.flush();ws.notifications=SubmissionNotifications(ws);ws.notifications.set_sender(ws.test_sent.append);ws.notifications.timer.stop();ws.test_pump();assert len(ws.test_sent)==1

def test_real_auto_submit_twice_not_one_folder_group(ws):
 from video_workbench.application.auto_configs import BUILTINS
 p=ws.repo.directory/'source.mp4';p.write_bytes(b'fixture');a=ws.add(MediaAsset.from_path(p));b=ws.workflow.create('organizer',[a.id],BUILTINS['daily']);one=ws.workflow.submit(b);j=next(j for j in ws.jobs if j.id==one['items'][0]['job_id']);finish(ws,j,'已完成')
 two=ws.workflow.submit(b,allow_history_repeat=True);k=next(j for j in ws.jobs if j.id==two['items'][0]['job_id']);assert k.config[TAG]!=j.config[TAG];finish(ws,k,'已完成');assert len(ws.test_sent)==2

def test_preview_internal_success_failure_cancel_no_formal_group(ws):
 from video_workbench.application.native_preview import Preview
 p=Preview(ws);ready=[];fail=[];messages=[];p.ready.connect(lambda *a:ready.append(a));p.failed.connect(lambda:fail.append(True));p.message.connect(messages.append)
 for i in range(3):
  file=ws.repo.directory/('preview'+str(i)+'.mp4');file.write_bytes(b'preview fixture');p.output=file;p.identity=str(i);p.cache_key=('preview',i);p.directory=ws.repo.directory;p.data={'source':'fixture'};p.offset=0;p.started=time.monotonic();p.finish_output({});ws.test_pump();assert p.complete
 p.reply({'state':'Failed','error':'preview failure'},p.generation);p.reply({'state':'Canceled','error':'preview cancelled'},p.generation);ws.test_pump()
 assert len(ready)==3 and len(fail)==2 and any('preview failure' in x for x in messages) and not ws.test_sent and not ws.notifications.groups


def test_claim_is_durable_before_sender_and_real_repository_reopen(ws,tmp_path):
 import sqlite3
 from video_workbench.application.notifications import SubmissionNotifications
 jobs=create(ws,2);finish(ws,jobs[0],'已完成');ws.repo.flush()
 directory=tmp_path/'reopen';directory.mkdir();target=sqlite3.connect(directory/'workspace.sqlite3');ws.repo.connection.backup(target);target.close()
 repo=Repository(directory);other=Workbench(repo,False);sent=[]
 def observe(event):
  raw=repo.connection.execute('SELECT data FROM records WHERE kind=? AND id=?',(KIND,event['id'])).fetchone()[0]
  assert json.loads(raw)['state']=='claimed';sent.append(event)
 ws.extra_spy=sent
 other.notifications.set_sender(observe);other.notifications.timer.stop();second=next(j for j in other.jobs if j.id==jobs[1].id);second.status='已完成';second.output_verified=True;other.save('job',second)
 end=time.monotonic()+2
 while not sent and time.monotonic()<end:other.notifications.poll();ws.test_app.processEvents();time.sleep(.005)
 assert len(sent)==1
 repo.flush();again=SubmissionNotifications(other);again.set_sender(sent.append);again.timer.stop();again.poll();assert len(sent)==1
 other.notifications.timer.stop();repo.close()

def test_missing_member_never_guessed_as_success(ws):
 jobs=create(ws,2);ws.jobs.remove(jobs[0]);finish(ws,jobs[1],'失败');ws.test_pump();assert not ws.test_sent and next(iter(ws.notifications.groups.values()))['state']=='pending'


def test_submission_annotation_does_not_change_encoder_requests(tmp_path):
 from video_workbench.adapters.compression import command
 from video_workbench.adapters.vidcoder import native_request
 from video_workbench.domain.models import default_parameters
 src=tmp_path/'source.mp4';src.write_bytes(b'fixture');output=tmp_path/'output.mp4';params=default_parameters();config={'type':'fixed','parameters':params}
 expected=command('ab-av1',src,output,config);config[TAG]='internal submission identity';assert command('ab-av1',src,output,config)==expected
 native=dict(params,native_profile={'VideoEncoder':'x264'},native_preset='Fast 1080p30');expected=native_request('id',src,output,native);native[TAG]='internal submission identity';assert native_request('id',src,output,native)==expected
