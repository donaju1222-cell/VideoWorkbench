import json,time
from pathlib import Path
from threading import Event
import pytest
from PySide6.QtCore import Qt,QTimer,QModelIndex
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest,QSignalSpy
from test_gui import app,window,add,wait_until
from video_workbench.domain.classifier import classify
from video_workbench.domain.models import MediaAsset,CompressionJob,FolderBatch
from video_workbench.application.background import AnalysisTask
from video_workbench.application.workbench import Workbench
from video_workbench.infrastructure.storage import Repository
from video_workbench.adapters.file_operations import FileOperationService,ProgressSink

def test_classifier():
    assert classify('index.d.ts')=='other';assert classify('movie.ts')=='unknown';assert classify('PHOTO.JPG')=='image';assert classify('script.py')=='other'

def test_import_types_and_probe_routing(window,tmp_path,app):
    image=QImage(32,32,QImage.Format.Format_RGB32);image.fill(Qt.GlobalColor.red);image.save(str(tmp_path/'photo.png'))
    for name in ['a.d.ts','code.txt','broken.avi','audio.flac']:(tmp_path/name).write_bytes(b'bad')
    window.import_paths([str(tmp_path/x) for x in ['photo.png','a.d.ts','code.txt','broken.avi','audio.flac']]);wait_until(app,lambda:window.background.active==0)
    assert len(window.s.assets)==5;window.set_view(0);assert window.proxy.rowCount()==1
    window.set_view(1);assert window.proxy.rowCount()==5
    image_asset=next(a for a in window.s.assets.values() if a.kind=='image')
    window.background.analyze([image_asset.id]);wait_until(app,lambda:image_asset.status!='待分析');assert image_asset.metadata['width']==32;assert Path(image_asset.thumbnail).exists()
    for a in window.s.assets.values():
        if a.kind not in ('image','video'):assert a.id not in window.background.pending;assert a.status=='已索引'

def test_local_update_no_model_reset(window,tmp_path):
    a=add(window,tmp_path);spy=QSignalSpy(window.model.modelReset);changed=QSignalSpy(window.model.dataChanged)
    window.background.analyzed(a.id,{'width':100},'','',(a.path,a.size,a.mtime))
    assert spy.count()==0;assert changed.count()==1;assert changed.at(0)[0].row()==0

def test_wall_remove_and_cross_mode_selection(window,tmp_path):
    a=add(window,tmp_path);b=add(window,tmp_path,'b.mp4');window.wall.selectAll();assert set(window.s.selection.selected)=={a.id,b.id}
    window.mode.setCurrentIndex(1);assert set(window.s.selection.selected)=={a.id,b.id};assert window.views.currentWidget()==window.wall
    window.select_filtered(False);assert window.s.selection.selected==[]
    window.mode.setCurrentIndex(0);window.wall.selectAll();window.remove();assert not window.s.assets;assert Path(a.path).exists()

def test_filters_combinations(window,tmp_path):
    a=add(window,tmp_path);a.size=2_000_000;a.created=100;a.imported=200;a.metadata={'duration':50,'width':1920,'codec':'h264'}
    add(window,tmp_path,'other.mp4');window.proxy.criteria={'min_size':1_000_000,'created_min':90,'created_max':110,'duration_min':30,'codec':'264'};window.proxy.invalidate();assert window.proxy.rowCount()==1
    window.s.apply(a.id);window.s.enqueue([a.id]);window.filter_changed('已入队');assert window.proxy.rowCount()==1;window.filter_changed('已完成');assert window.proxy.rowCount()==0

def test_batch_template_snapshot_and_dedup(window,tmp_path):
    from copy import deepcopy
    from video_workbench.application.auto_configs import DAILY
    a=add(window,tmp_path);b=add(window,tmp_path,'b.mp4');window.s.select([a.id,b.id]);config=deepcopy(DAILY);config['min_vmaf']=88;window.auto.load_config(config)
    before=dict(window.s.session(a.id).draft);report=window.s.enqueue([a.id,b.id],'batch',window.auto.config());assert report['added']==2
    config['min_vmaf']=95;window.auto.load_config(config);assert window.s.jobs[0].config['min_vmaf']==88;assert window.s.session(a.id).draft==before
    assert window.s.enqueue([a.id],config=window.auto.config())['skipped']==1
    # Repeat-history permission never bypasses a currently active source task.
    assert window.s.enqueue([a.id],config=window.auto.config(),allow_duplicate=True)['skipped']==1
    window.s.queue_service.cancel([window.s.jobs[0].id]);assert window.s.enqueue([a.id],config=window.auto.config(),allow_duplicate=True)['added']==1
    window.s.queue_service.cancel([window.s.jobs[-1].id]);assert window.s.enqueue([a.id],config=window.auto.config())['added']==1

def test_queue_running_immovable_and_restart(window,tmp_path,app):
    ids=[add(window,tmp_path,f'{i}.mp4').id for i in range(4)]
    window.s.enqueue(ids,config={'quality':20});jobs=window.s.jobs;running=jobs[1];running.status='处理中';window.s.save('job',running)
    last=jobs[-1].id;window.s.queue_service.reorder([last],0);assert window.s.jobs[0].id==last;assert window.s.jobs[1].id==running.id
    # Normal close waits for metadata transactions and their latest-state receipt.
    wait_until(app,lambda:not window.s.families.busy);window.s.repo.flush()
    restored=Workbench(window.s.repo);assert [j.id for j in restored.jobs]==[j.id for j in window.s.jobs]
    window.s.queue_service.reorder([running.id],0);assert window.s.jobs[1].id==running.id

def test_completed_requires_verified_output(window,tmp_path):
    a=add(window,tmp_path);j=CompressionJob(a.id,'test',{},status='已完成');window.s.jobs.append(j);window.s.queue_service.reindex();assert '已完成' not in window.s.states(a.id)
    j.output_verified=True;window.s.queue_service.reindex();assert '已完成' in window.s.states(a.id)

def test_batch_restart_and_failure_isolation(window,tmp_path,app):
    root=tmp_path/'good';root.mkdir();(root/'a.mp4').touch();window.auto.add_roots([str(tmp_path/'missing'),str(root)]);wait_until(app,lambda:not window.background.active)
    assert window.s.batches[0].failures>0;assert window.s.batches[1].asset_ids
    restored=Workbench(window.s.repo);assert [b.id for b in restored.batches]==[b.id for b in window.s.batches]
    assert restored.batches[1].selected_ids==window.s.batches[1].selected_ids

def test_view_bottom_panels_and_locked_hover(window,tmp_path):
    a=add(window,tmp_path);window.click(window.proxy.index(0,0));assert window.hover_key==a.id
    window.set_view(1);assert window.bottom.isVisible();window.set_view(2);assert not window.bottom.isVisible();window.set_view(3);assert not window.sidebars.isVisible();assert window.screening.history.isVisible();window.set_view(0);assert window.bottom.isVisible()

def test_migration_backup_preserves_sessions(tmp_path):
    import sqlite3
    con=sqlite3.connect(tmp_path/'workspace.sqlite3');con.execute('CREATE TABLE records(kind TEXT,id TEXT,data TEXT,PRIMARY KEY(kind,id))');con.execute('PRAGMA user_version=1');con.execute('INSERT INTO records VALUES(?,?,?)',('session','x',json.dumps({'asset_id':'x','draft':{'quality':18}})));con.commit();con.close()
    repo=Repository(tmp_path);assert repo.all('session')[0]['draft']['quality']==18;assert (tmp_path/'workspace.v1-backup.sqlite3').exists();assert repo.connection.execute('PRAGMA user_version').fetchone()[0]==2;repo.close()

def test_shell_copy_move_rename_collision(tmp_path):
    backend=FileOperationService();p=tmp_path/'original.txt';p.write_text('safe test');copy=tmp_path/'copy.txt';backend.execute('copy',str(p),str(copy));assert copy.read_text()=='safe test';assert p.exists()
    with pytest.raises(FileExistsError):backend.execute('copy',str(p),str(copy))
    renamed=tmp_path/'renamed.txt';backend.execute('rename',str(copy),str(renamed));assert renamed.exists() and not copy.exists()
    moved=tmp_path/'moved.txt';backend.execute('move',str(renamed),str(moved));assert moved.exists() and not renamed.exists()

def test_shell_recycle_only_dedicated_test_file(tmp_path):
    p=tmp_path/'video-workbench-disposable-recycle-test.txt';p.write_text('disposable test only')
    backend=FileOperationService();result=backend.execute('recycle',str(p));assert not p.exists();assert result['status']=='成功'
    if result['recycle_path']:
        backend.execute('restore',result['recycle_path'],str(p));assert p.read_text()=='disposable test only'

def test_reject_permanent_delete_callback():
    from win32com.server.exception import COMException
    with pytest.raises(COMException):ProgressSink().PreDeleteItem(0,None)

def test_automatic_sidebar_visible_and_shared_types(window,tmp_path):
    add(window,tmp_path);p=tmp_path/'plain.txt';p.write_text('text');window.s.add(MediaAsset.from_path(str(p)));window.refresh_model();window.set_view(1);assert window.proxy.rowCount()==2
    window.mode.setCurrentIndex(1);QTest.qWait(80);assert window.proxy.rowCount()==2;assert window.sidebars.isVisible();assert window.sidebars.width()>=350
    # Phase 2.1: All in detailed view includes indexed non-video files in both modes.
    window.filetype.setCurrentIndex(1);assert window.proxy.rowCount()==1
    window.filetype.setCurrentIndex(0);window.mode.setCurrentIndex(0);assert window.proxy.rowCount()==2

def test_filter_preserves_hidden_selection(window,tmp_path):
    a=add(window,tmp_path,'a.mp4');b=add(window,tmp_path,'b.mp4');window.wall.selectAll();window.search.setText('a.mp4');window.flush_search();assert set(window.s.selection.selected)=={a.id,b.id}
    window.search.clear();window.flush_search();assert len(window.s.selection.selected)==2
