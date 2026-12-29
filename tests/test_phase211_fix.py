from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
import time
import pytest
from PySide6.QtCore import Qt,QTimer,QEventLoop
from PySide6.QtWidgets import QMessageBox,QApplication
from test_gui import app,window,add,wait_until
from video_workbench.domain.models import MediaAsset,SidecarAsset,FolderBatch,CompressionJob
from video_workbench.application.workbench import Workbench
from video_workbench.ui.comparison import Comparison


def wait_for_clear(window):
    loop=QEventLoop();poll=QTimer();poll.setInterval(10);poll.timeout.connect(lambda:loop.quit() if not window.clearing else None)
    timeout=QTimer();timeout.setSingleShot(True);timeout.timeout.connect(loop.quit);poll.start();timeout.start(10000);loop.exec();poll.stop();timeout.stop()
    assert not window.clearing, (window._clear_position,window.s.repo.operations.unfinished_tasks,window.s.repo.error)


def test_restore_invalid_lock_without_resetting_valid_lock(window,tmp_path):
    a=add(window,tmp_path);b=add(window,tmp_path,'b.mp4');window.scheduler.stop()
    window.s.selection.current=a.id;window.s.selection.locked=a.id;window.s.persist_settings()
    restored=Workbench(window.s.repo,verify_files=False)
    assert restored.selection.current==a.id and restored.selection.locked==a.id
    window.refresh_panel();index=window.proxy.mapFromSource(window.model.index(window.model.rows[b.id],0))
    window.hover_enter(index);assert not window.hover_timer.isActive()
    window.unlock_button.click();window.hover_enter(index);assert window.hover_timer.isActive();window.stop_hover()
    window.s.selection.current=a.id;window.s.selection.locked='stale';window.s.selection.selected=[a.id,'missing'];window.s.persist_settings()
    restored=Workbench(window.s.repo,verify_files=False)
    assert restored.selection.current==a.id and restored.selection.locked is None and restored.selection.selected==[a.id]
    window.s.selection.locked=b.id;b.status='已回收';window.s.save('asset',b);window.s.persist_settings()
    assert Workbench(window.s.repo,verify_files=False).selection.locked is None


def test_preview_button_uses_existing_comparison_without_preview(window,tmp_path,monkeypatch):
    a=add(window,tmp_path);window.scheduler.stop();window.s.selection.current=a.id;window.refresh_panel();session=window.s.session(a.id);before=deepcopy(session.draft);seen=[]
    class ComparisonCall:
        def __init__(self,asset,edit_session,parent,reference,preview=None):seen.append((asset.id,edit_session is session,edit_session.preview_path,reference))
        def showMaximized(self):seen.append('maximized')
        def exec(self):return 0
        def deleteLater(self):pass
    monkeypatch.setattr('video_workbench.ui.main_window.Comparison',ComparisonCall)
    window.panel.compare_button.click()
    assert seen==[(a.id,True,'',''),'maximized'] and session.draft==before and not window.s.jobs
    assert window.auto.parameters.compare_button.isHidden()


def test_clear_preserves_files_history_and_prevents_sidecar_reappearance(window,tmp_path,monkeypatch,app):
    window.scheduler.stop();a=add(window,tmp_path);sub=add(window,tmp_path,'a.srt');contents={p.path:Path(p.path).read_bytes() for p in (a,sub)}
    side=SidecarAsset(sub.path,'字幕',candidates=[a.id]);window.s.sidecars.append(side);window.s.save('sidecar',side)
    batch=FolderBatch(str(tmp_path),asset_ids=[a.id],selected_ids=[a.id],status='等待确认',discovered=2);window.s.batches.append(batch);window.s.save('batch',batch)
    window.s.apply(a.id);window.s.enqueue([a.id]);job=window.s.jobs[0];job.source_path='';job.fingerprint='';window.s.save('job',job)
    before_job=asdict(job);before_session=deepcopy(window.s.repo.all('session'));window.s.repo.save('file_operation','keep',{'id':'keep','operation':'recycle','status':'成功'})
    history=window.s.repo.all('file_operation');window.s.settings.recent=['keep-preference'];window.s.select([a.id]);window.search.setText('no-match');window.flush_search()
    confirms=[]
    def confirm(*args,**kwargs):confirms.append(args[2]);return QMessageBox.StandardButton.Yes
    monkeypatch.setattr(QMessageBox,'question',confirm);window.clear_all_assets();wait_for_clear(window)
    assert len(confirms)==1 and '全部 2 项' in confirms[0]
    assert not window.s.assets and not window.s.selection.selected and window.s.settings.recent==['keep-preference']
    assert all(Path(p).read_bytes()==data for p,data in contents.items())
    after=asdict(job);assert after.pop('source_path')==a.path;before_job.pop('source_path');assert after==before_job
    assert window.s.repo.all('session')==before_session and window.s.repo.all('file_operation')==history
    assert batch.asset_ids==[a.id] and batch.selected_ids==[] and batch.status=='等待确认'
    assert len(window.s.repo.all('sidecar'))==1 and len(window.s.repo.all('workspace_removed'))==2
    restored=Workbench(window.s.repo,verify_files=False);assert not restored.assets and len(restored.jobs)==1 and len(restored.sidecars)==1 and len(restored.batches)==1
    window.undo();window.s.repo.flush();assert set(window.s.assets)=={a.id,sub.id} and not window.s.repo.all('workspace_removed')
    assert set(Workbench(window.s.repo,verify_files=False).assets)=={a.id,sub.id}


def test_clear_cancel_or_running_task_never_mutates_records(window,tmp_path,monkeypatch):
    a=add(window,tmp_path);window.scheduler.stop();window.s.apply(a.id);window.s.enqueue([a.id]);messages=[];questions=[]
    monkeypatch.setattr(window,'message',messages.append)
    monkeypatch.setattr(QMessageBox,'question',lambda *args,**kwargs:questions.append(1) or QMessageBox.StandardButton.No)
    window.clear_all_assets();assert len(questions)==1 and a.id in window.s.assets and not window.s.repo.all('workspace_removed')
    window.s.jobs[0].status='处理中';window.clear_all_assets();assert len(questions)==1 and messages and a.id in window.s.assets
    with pytest.raises(ValueError):window.s.remove([a.id])
    assert window.s.jobs[0].status=='处理中' and Path(a.path).exists()


def test_unresolvable_legacy_job_blocks_before_confirmation(window,tmp_path,monkeypatch):
    a=add(window,tmp_path);window.scheduler.stop();job=CompressionJob('missing','legacy',{'quality':18},source_path='');window.s.jobs.append(job);window.s.save('job',job)
    errors=[];monkeypatch.setattr(window,'message',errors.append)
    monkeypatch.setattr(QMessageBox,'question',lambda *args,**kwargs:pytest.fail('must not confirm an unsafe plan'))
    window.clear_all_assets();assert errors and a.id in window.s.assets and not window.s.repo.all('workspace_removed') and job.source_path==''
    job.asset_id=a.id;job.fingerprint='different-source';errors.clear();window.clear_all_assets()
    assert errors and job.source_path=='' and Path(a.path).exists()


def test_chunked_clear_yields_and_does_not_start_media_or_shell(window,tmp_path,monkeypatch,app):
    window.scheduler.stop()
    for n in range(2400):
        a=MediaAsset(str(tmp_path/f'{n}.mp4'),10,n,status='测试记录');window.s.add(a)
    window.refresh_model();window.s.repo.flush();ticks=[];timer=QTimer();timer.setInterval(1);timer.timeout.connect(lambda:ticks.append(time.monotonic()))
    monkeypatch.setattr(window.file_operations,'run',lambda *args:pytest.fail('reference removal must never call Shell'))
    monkeypatch.setattr(window.background,'analyze',lambda *args:None)
    monkeypatch.setattr(QMessageBox,'question',lambda *args,**kwargs:QMessageBox.StandardButton.Yes)
    timer.start();window.clear_all_assets();wait_for_clear(window);timer.stop()
    assert len(ticks)>=2 and not window.s.assets and len(window.s.repo.all('workspace_removed'))==2400
    assert window.proxy.sourceModel() is window.model and window.proxy.rowCount()==0
    assert Workbench(window.s.repo,verify_files=False).assets=={}


def test_clear_selection_is_not_remove_or_unlock(window,tmp_path):
    a=add(window,tmp_path);window.s.selection.current=a.id;window.s.selection.locked=a.id;window.s.select([a.id]);window.restore_selection();window.clear_selection()
    assert a.id in window.s.assets and Path(a.path).exists() and window.s.selection.current==a.id and window.s.selection.locked==a.id
    assert window.s.selection.selected==[] and not window.s.repo.all('workspace_removed')
