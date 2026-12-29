"""Ambiguous TS classification: real streams, evidence lifetime and filtered identities."""
from pathlib import Path
from dataclasses import asdict
from types import SimpleNamespace
import json,subprocess
import pytest
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
from video_workbench.domain.classifier import *
from video_workbench.domain.models import MediaAsset
from video_workbench.application.workbench import Workbench
from video_workbench.application.background import Background,AnalysisTask
from video_workbench.infrastructure.storage import Repository
from video_workbench.adapters.media import MediaTools
from video_workbench.ui.assets import AssetModel,AssetFilter
ROOT=Path(__file__).resolve().parents[1]
TOOLS=ROOT/'download/ffmpeg-9.0.2-full_build/bin'
SOURCE="""export interface Clock { seconds: number; }
export const interval: number = 1000;
export function tick(value: number): number { return value + 1; }
"""
@pytest.fixture(scope='module')
def app():return QApplication.instance() or QApplication([])
@pytest.fixture
def state(app,tmp_path):
 repo=Repository(tmp_path/'db');s=Workbench(repo,False);s.settings.cache=str(tmp_path/'cache');s.settings.ffprobe=str(TOOLS/'ffprobe.exe');s.settings.ffmpeg=str(TOOLS/'ffmpeg.exe');bg=Background(s)
 yield s,bg
 bg.shutdown();app.processEvents();repo.close()
def analyze(s,bg,path):
 a=s.add(MediaAsset.from_path(str(path)));task=AnalysisTask(a,bg.tools);task.signals.analyzed.connect(bg.analyzed);task.run();s.repo.flush();return a
@pytest.mark.parametrize('name,kind',[('m.mp4','video'),('m.MKV','video'),('a.jpg','image'),('sound.mp3','audio'),('m.ts','unknown'),('x.d.ts','other'),('x.d.mts','other'),('x.d.cts','other')])
def test_extension_candidates(name,kind):assert classify(name)==kind

def test_typescript_source_and_unknown_binary(state,tmp_path):
 s,bg=state;p=tmp_path/'clock_engine.ts';p.write_text(SOURCE,encoding='utf8');a=analyze(s,bg,p)
 assert a.kind=='other' and a.status=='已索引' and a.metadata[EVIDENCE_KEY]['evidence']=='typescript-text'
 q=tmp_path/'unknown.ts';q.write_bytes(bytes(range(256))*4);u=analyze(s,bg,q)
 assert u.kind=='unknown' and u.status=='分析失败' and u.metadata[EVIDENCE_KEY]['evidence']=='unconfirmed'
 assert not needs_classification(u)
 # UTF-8, small size, keywords inside comments/strings, and probe failure alone do not prove source.
 for n,text in enumerate(['hello video','export is only a word', 'const x = "export function fake(x: number) { }";', '// export interface X { a:number }\nrandom text']):
  p=tmp_path/f'not-source-{n}.ts';p.write_text(text,encoding='utf8');assert not typescript_source(p)

@pytest.fixture(scope='module')
def media(tmp_path_factory):
 p=tmp_path_factory.mktemp('ts-media');video=p/'video.ts';audio=p/'audio.ts'
 for output,source,codec in ((video,'testsrc2=size=160x90:rate=12',['-c:v','libx264','-preset','ultrafast']),(audio,'sine=frequency=440:sample_rate=48000',['-c:a','aac'])):
  result=subprocess.run([str(TOOLS/'ffmpeg.exe'),'-v','error','-nostdin','-f','lavfi','-i',source,'-t','0.5',*codec,'-f','mpegts',str(output)],capture_output=True,timeout=30,creationflags=0x08000000);assert result.returncode==0,result.stderr
 return video,audio

def test_real_mpegts_video_survives_thumbnail_failure(state,media,monkeypatch):
 s,bg=state
 monkeypatch.setattr(bg.tools,'thumbnail',lambda *a,**k: (_ for _ in ()).throw(ValueError('controlled JPEG failure')))
 a=analyze(s,bg,media[0]);assert a.kind=='video' and a.status=='分析失败'
 assert stream_kind(a.metadata)=='video' and a.metadata[EVIDENCE_KEY]['evidence']=='ffprobe-video'
 assert asset_kind(a)=='video'

def test_real_mpegts_audio_is_not_video(state,media,monkeypatch):
 s,bg=state;monkeypatch.setattr(bg.tools,'thumbnail',lambda *a,**k:pytest.fail('audio must not request thumbnail'))
 a=analyze(s,bg,media[1]);assert a.kind=='audio' and stream_kind(a.metadata)=='audio' and a.status=='分析完成'
 assert bg.tools.probe(a,allow_nonvideo=True).streams
 with pytest.raises(RuntimeError,match='视频轨道'):bg.tools.probe(a)

def test_unreadable_is_unknown_and_does_not_retry(state,tmp_path,monkeypatch):
 s,bg=state;p=tmp_path/'restricted.ts';p.write_bytes(b'not known')
 monkeypatch.setattr(bg.tools,'probe',lambda *a,**k: (_ for _ in ()).throw(PermissionError('controlled permission denied')))
 a=analyze(s,bg,p);assert a.kind=='unknown' and a.status=='分析失败'
 monkeypatch.setattr(bg.media_pool,'start',lambda *a:pytest.fail('ordinary failure must not retry'))
 bg.analyze([a.id]);bg.queue_classification([a.id]);assert not bg.pending

def test_restart_evidence_and_fingerprint_invalidation(app,tmp_path):
 root=tmp_path/'restart';p=tmp_path/'module.ts';p.write_text(SOURCE,encoding='utf8');a=MediaAsset.from_path(str(p));a.metadata=with_evidence(a,{},'typescript-text');a.kind='other';a.status='已索引'
 repo=Repository(root);repo.save('asset',a.id,asdict(a));repo.close()
 repo=Repository(root);s=Workbench(repo,False);assert s.assets[a.id].kind=='other';assert repo.connection.execute('pragma user_version').fetchone()[0]==2
 changed=MediaAsset.from_path(str(p));changed.mtime+=1;changed.metadata=a.metadata
 assert asset_kind(changed)=='unknown' and needs_classification(changed)
 changed.path=str(tmp_path/'renamed.ts');assert asset_kind(changed)=='unknown'
 repo.close()

def test_old_index_streams_upgrade_and_unknown_attempt_survive_restart(app,tmp_path):
 root=tmp_path/'old';repo=Repository(root)
 a=MediaAsset(str(tmp_path/'legacy-video.ts'),10,20,id='video',metadata={'streams':[{'codec_type':'video','codec_name':'h264'}]},kind='video',status='分析失败')
 b=MediaAsset(str(tmp_path/'legacy-code.ts'),12,22,id='code',kind='video',status='分析失败')
 u=MediaAsset(str(tmp_path/'failed.ts'),14,24,id='unknown',kind='unknown',status='分析失败');u.metadata=with_evidence(u,{},'unconfirmed')
 for x in (a,b,u):repo.save('asset',x.id,asdict(x))
 repo.close();repo=Repository(root);s=Workbench(repo,False)
 assert s.assets['video'].kind=='video' and s.assets['video'].status=='分析失败'
 assert s.assets['code'].kind=='unknown' and s.assets['code'].status=='待分析'
 assert s.assets['unknown'].kind=='unknown' and s.assets['unknown'].status=='分析失败';repo.close()

def test_content_change_reimport_clears_evidence(state,tmp_path):
 s,bg=state;p=tmp_path/'changed.ts';p.write_text(SOURCE,encoding='utf8');a=analyze(s,bg,p);key=a.id
 p.write_bytes(bytes(range(256))*8);new=s.add(MediaAsset.from_path(str(p)))
 assert new.id==key and new.kind=='unknown' and not new.metadata and new.status=='待分析'
 t=AnalysisTask(new,bg.tools);t.signals.analyzed.connect(bg.analyzed);t.run();assert new.kind=='unknown'

def test_media_result_wins_and_stale_marker_never_wins():
 a=MediaAsset('F:/indexed/a.ts',10,20);meta={'streams':[{'codec_type':'video','disposition':{}}]};a.metadata=with_evidence(a,meta,'ffprobe-video');assert asset_kind(a)=='video'
 a.mtime+=1;assert asset_kind(a)=='unknown'
 a.metadata={'streams':[{'codec_type':'video','disposition':{'attached_pic':1}},{'codec_type':'audio'}]};assert asset_kind(a)=='audio'

def test_filters_share_resolved_kind_without_io(state,tmp_path,monkeypatch):
 s,bg=state;p=tmp_path/'text.ts';p.write_text(SOURCE,encoding='utf8');a=analyze(s,bg,p)
 video=MediaAsset('F:/indexed/video.ts',1,2,id='video',kind='video',metadata={'streams':[{'codec_type':'video'}]});unknown=MediaAsset('F:/indexed/unknown.ts',1,2,id='unknown',kind='unknown');s.add(video);s.add(unknown)
 monkeypatch.setattr(bg.tools,'probe',lambda *a,**k:pytest.fail('filter must not probe'))
 monkeypatch.setattr(Path,'open',lambda *a,**k:pytest.fail('filter must not read content'))
 model=AssetModel(s)
 assert model.data(model.index(model.rows['unknown'],8))=='未确认'
 for allowed in ({'video','image'},None):
  projection=AssetFilter();projection.allowed=allowed;projection.criteria={'kind':'video'};projection.setSourceModel(model)
  assert [projection.index(i,0).data(Qt.ItemDataRole.UserRole) for i in range(projection.rowCount())]==['video'];projection.stop_requests()

def test_background_kind_change_updates_membership(state,tmp_path,monkeypatch):
 s,bg=state;p=tmp_path/'pending.ts';p.write_bytes(b'fixture');a=s.add(MediaAsset.from_path(str(p)));model=AssetModel(s);projection=AssetFilter();projection.allowed={'video'};projection.setSourceModel(model);bg.rows_changed.connect(model.refresh)
 assert projection.rowCount()==0
 meta=with_evidence(a,{'streams':[{'codec_type':'video'}]},'ffprobe-video');bg.analyzed(a.id,meta,'','JPEG error',(a.path,a.size,a.mtime));assert projection.rowCount()==1 and a.kind=='video'
 projection.stop_requests()

def test_task_snapshots_ambiguous_identity_and_rejects_stale_result(state,tmp_path,monkeypatch):
 s,bg=state;p=tmp_path/'stale.ts';p.write_text(SOURCE,encoding='utf8');a=s.add(MediaAsset.from_path(str(p)));task=AnalysisTask(a,bg.tools);task.signals.analyzed.connect(bg.analyzed)
 a.mtime+=1;task.run();assert a.kind=='unknown' and a.status=='待分析' and not a.metadata


def test_hidden_ambiguous_items_are_queued_once(state,tmp_path,monkeypatch):
 s,bg=state;p=tmp_path/'hidden.ts';p.write_text(SOURCE,encoding='utf8');a=s.add(MediaAsset.from_path(str(p)));tasks=[];monkeypatch.setattr(bg.media_pool,'start',tasks.append)
 bg.queue_classification([a.id]);bg.queue_classification([a.id]);assert len(tasks)==1 and a.id in bg.pending
 tasks[0].run();assert a.kind=='other' and a.id not in bg.kind_priority and a.id not in bg.pending


def test_valid_ts_video_keeps_original_scan_batch_membership(state,tmp_path,monkeypatch):
 from video_workbench.domain.models import MediaMetadata
 s,bg=state;b=s.workflow.create('source',[],{},root=str(tmp_path));p=tmp_path/'scan-video.ts';p.write_bytes(b'controlled stream probe')
 tasks=[];monkeypatch.setattr(bg.media_pool,'start',tasks.append)
 monkeypatch.setattr(bg.tools,'probe',lambda *a,**k:MediaMetadata(streams=[{'codec_type':'video'}]))
 monkeypatch.setattr(bg.tools,'thumbnail',lambda *a,**k:'fixture.jpg')
 bg.receive([MediaAsset.from_path(str(p))],b.id)
 assert len(tasks)==1;tasks[0].run();a=next(iter(s.assets.values()))
 assert a.kind=='video' and a.id in b.asset_ids


@pytest.mark.parametrize('frozen',[False,True])
def test_delayed_membership_does_not_cross_batch_or_frozen_boundary(state,tmp_path,frozen):
 s,bg=state;b=s.workflow.create('source',[],{});other=s.workflow.create('other',[],{})
 if frozen:
  data=s.workflow.data(b);data['shared_submissions']=['existing'];s.workflow.save(b,data)
 p=tmp_path/'from-scan.ts';p.write_bytes(b'fixture');a=s.add(MediaAsset.from_path(str(p)));a.metadata={'_classification_batches':[b.id]}
 meta=with_evidence(a,{'streams':[{'codec_type':'video'}]},'ffprobe-video');bg.analyzed(a.id,meta,'','',(a.path,a.size,a.mtime))
 assert (a.id in b.asset_ids)==(not frozen) and a.id not in other.asset_ids
 assert '_classification_batches' not in a.metadata


def test_invalid_evidence_and_stream_records_are_unknown():
 a=MediaAsset('F:/a.ts',1,2,metadata={'streams':None});assert asset_kind(a)=='unknown'
 a.metadata=with_evidence(a,{},'invented');assert needs_classification(a)


@pytest.mark.parametrize('kind,reason,streams',[('video','ffprobe-video',[{'codec_type':'video'}]),('audio','ffprobe-audio',[{'codec_type':'audio'}]),('other','typescript-text',[]),('unknown','unconfirmed',[])])
def test_all_evidence_verdicts_survive_restart(app,tmp_path,kind,reason,streams):
 root=tmp_path/'persist';a=MediaAsset(str(tmp_path/'value.ts'),20,30,kind=kind,status='分析失败' if kind in ('video','unknown') else '已索引')
 a.metadata=with_evidence(a,{'streams':streams},reason);repo=Repository(root);repo.save('asset',a.id,asdict(a));repo.close()
 repo=Repository(root);s=Workbench(repo,False);assert s.assets[a.id].kind==kind
 if kind=='unknown':assert s.assets[a.id].status=='分析失败' and not needs_classification(s.assets[a.id])
 repo.close()


def test_real_refresh_invalidates_text_identity_and_requeues(state,tmp_path,monkeypatch):
 from video_workbench.application.background import RefreshTask
 s,bg=state;p=tmp_path/'refresh.ts';p.write_text(SOURCE,encoding='utf8');a=analyze(s,bg,p);old=a.metadata[EVIDENCE_KEY]['fingerprint']
 snapshot=bg.refresh_snapshot(a);p.write_bytes(bytes(range(256))*8);tasks=[];monkeypatch.setattr(bg.media_pool,'start',tasks.append)
 refresh=RefreshTask([snapshot],bg.refresh_generation);refresh.signals.refreshed.connect(bg.refreshed);refresh.run()
 assert a.kind=='unknown' and a.status=='待分析' and len(tasks)==1
 tasks[0].run();assert a.kind=='unknown' and a.metadata[EVIDENCE_KEY]['fingerprint']!=old


def test_startup_does_not_probe_all_hidden_legacy_ts(app,tmp_path,monkeypatch):
 from PySide6.QtCore import QThreadPool
 root=tmp_path/'many';repo=Repository(root)
 for n in range(40):
  a=MediaAsset(str(tmp_path/f'old{n}.ts'),10,20,id=str(n),kind='video',status='已索引');repo.save('asset',a.id,asdict(a))
 repo.close();repo=Repository(root);s=Workbench(repo,False);tasks=[];monkeypatch.setattr(QThreadPool,'start',lambda self,task,*args:tasks.append(task))
 bg=Background(s);assert not tasks and all(a.kind=='unknown' for a in s.assets.values())
 bg.queue_classification(['0']);assert len(tasks)==1
 bg.shutdown();app.processEvents();repo.close()
