import time,subprocess,shutil
from pathlib import Path
import pytest
from PySide6.QtCore import Qt,QPoint,QItemSelectionModel
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from PySide6.QtMultimedia import QMediaPlayer
from test_gui import app,window,add,wait_until
from video_workbench.domain.models import MediaAsset,normalize
from video_workbench.application.workbench import Workbench

def test_manual_focus_ignores_hidden_batch_and_again_snapshot(window,tmp_path):
    a=add(window,tmp_path,'a.mp4');b=add(window,tmp_path,'b.mp4');image=add(window,tmp_path,'x.png')
    window.s.selection.current=a.id;window.s.select([a.id,b.id,image.id]);window.search.setText('a.mp4');window.flush_search();window.s.apply(a.id)
    window.enqueue();assert [j.asset_id for j in window.s.jobs]==[a.id]
    assert window.last_enqueue_report['total']==1 and window.last_enqueue_report['added']==1
    assert '不可见 1' in window.selection_label.text()
    window.s.edit(a.id,{'quality':18});window.s.apply(a.id);window.enqueue(True)
    assert len(window.s.jobs)==2 and window.s.jobs[0].config['quality']==23 and window.s.jobs[1].config['quality']==18
    window.auto.strategy.setCurrentIndex(2)
    window.auto.enqueue();r=window.auto.last_enqueue_report
    assert r['total']==2 and r['added']==1 and r['skipped']==1 and r['failed']==0

def test_enqueue_item_accounting_and_missing_applied(window,tmp_path):
    a=add(window,tmp_path);b=add(window,tmp_path,'b.mp4');c=add(window,tmp_path,'plain.txt');window.s.apply(a.id)
    r=window.s.enqueue([a.id,a.id,b.id,c.id,'missing'])
    assert r['total']==4==sum(r[k] for k in ('added','skipped','failed'))
    assert r['added']==1 and r['failed']==3
    assert [i['id'] for i in r['items']]==[a.id,b.id,c.id,'missing']
    assert next(i for i in r['items'] if i['id']==b.id)['reason']=='尚未应用参数'
    assert all(i['path'] for i in r['items'][:-1])

def test_filter_sort_routing_and_all_semantics(window,tmp_path):
    add(window,tmp_path,'z.mp4');add(window,tmp_path,'a.mp4');add(window,tmp_path,'photo.png');add(window,tmp_path,'plain.txt')
    window.set_view(1);window.filetype.setCurrentIndex(2);assert window.proxy.rowCount()==1
    window.set_view(0);assert window.filetype.currentIndex()==0 and window.proxy.rowCount()==2
    window.set_scope(set());assert window.proxy.rowCount()==0
    window.set_view(3);window.filetype.setCurrentIndex(0);assert window.proxy.rowCount()==3
    window.sort_box.setCurrentIndex(1);assert window.screening.proxy.index(0,0).data().splitlines()[0]=='z.mp4'
    window.search.setText('photo');window.flush_search();assert window.screening.proxy.rowCount()==1
    window.search.clear();window.flush_search();window.set_view(2);assert not window.condition.isEnabled() and not window.filter_button.isEnabled()
    assert not window.sort_box.model().item(6).isEnabled()
    window.sort_box.setCurrentIndex(3);assert window.browser.filtered.sortColumn()==1 and window.browser.filtered.sortOrder()==Qt.SortOrder.DescendingOrder
    window.set_scope(None);window.set_view(1);window.filetype.setCurrentIndex(0);assert window.proxy.rowCount()==4

def test_file_targets_exclude_hidden_batch_and_screen_wall(window,tmp_path):
    a=add(window,tmp_path);b=add(window,tmp_path,'b.mp4');window.wall.selectAll();window.search.setText('a.mp4');window.flush_search()
    assert window.selected_paths()==[a.path];window.active_view().clearSelection();assert window.selected_paths()==[]
    assert b.id in window.s.selection.selected
    window.search.clear();window.flush_search();window.set_view(3);window.screening.layout_choice.setCurrentIndex(1)
    index=window.screening.proxy.mapFromSource(window.model.index(window.model.rows[b.id],0));window.screening.wall.setCurrentIndex(index)
    assert window.selected_ids()==[b.id];window.copy_paths();assert QApplication.clipboard().text()==b.path

def test_native_double_click_keeps_focus_and_lock(window,tmp_path,monkeypatch):
    a=add(window,tmp_path);window.scheduler.stop();calls=[];monkeypatch.setattr(window,'compare',lambda:calls.append(window.current().id))
    pos=window.wall.visualRect(window.proxy.index(0,0)).center()
    for prior in (None,a.id):
        window.s.selection.locked=prior
        QTest.mouseClick(window.wall.viewport(),Qt.MouseButton.LeftButton,pos=pos)
        QTest.mouseDClick(window.wall.viewport(),Qt.MouseButton.LeftButton,pos=pos)
        QTest.mouseRelease(window.wall.viewport(),Qt.MouseButton.LeftButton,pos=pos);QApplication.processEvents()
        assert window.current().id==a.id and window.s.selection.locked==a.id
    assert calls==[a.id,a.id]

def test_operation_gate_waits_for_analysis_and_preserves_failure(window,tmp_path,monkeypatch,app):
    a=add(window,tmp_path);window.scheduler.stop();window.background.pending.add(a.id)
    operations=window.file_operations;started=[];monkeypatch.setattr(operations,'start',lambda requests:started.extend(requests))
    operations.run('recycle',[a.path]);QTest.qWait(300);assert not started and window.background.path_held(a.path)
    operations.run('recycle',[a.path]);assert len(operations.waiting)==1
    window.background.pending.clear();wait_until(app,lambda:bool(started))
    operations.completed({**started[0],'status':'失败','error':'external lock'})
    assert Path(a.path).exists() and a.status=='测试记录' and not operations.busy_path(a.path)
    assert not window.background.path_held(a.path)
    assert window.screening.history.count()==1 and 'external lock' in window.screening.message.text()

def test_viewport_priority_and_persisted_ui_preferences(window,tmp_path,app):
    window.scheduler.stop()
    for n in range(120):
        a=MediaAsset(str(tmp_path/f'{n:03}.mp4'),1,n,status='测试记录');window.s.assets[a.id]=a
    window.refresh_model();window.wall.scrollToBottom();QTest.qWait(60)
    ids=window.visible_ids(window.wall,window.proxy);assert window.proxy.index(119,0).data(Qt.ItemDataRole.UserRole) in ids
    window.wall.card_width=270;window.save_card_size(270);window.s.settings.ui_preferences['bottom_height']=300;window.bottom_change(2)
    window.close();restored=Workbench(window.s.repo,verify_files=False)
    assert restored.settings.ui_preferences['card_width']==270 and restored.settings.ui_preferences['bottom_height']==300 and restored.settings.bottom_mode==2

def test_playing_recycle_external_lock_then_restore(window,tmp_path,app):
    import win32file,win32con
    ffmpeg=shutil.which('ffmpeg');assert ffmpeg,'FFmpeg required for dedicated playback/recycle integration'
    p=tmp_path/'disposable-phase21-playback.mp4'
    subprocess.run([ffmpeg,'-v','error','-f','lavfi','-i','color=c=blue:s=160x90:r=10','-t','3','-c:v','libx264','-pix_fmt','yuv420p',str(p)],check=True,timeout=20)
    a=window.s.add(MediaAsset.from_path(str(p)));a.status='测试记录';window.refresh_model();window.scheduler.stop();window.set_view(3)
    index=window.screening.proxy.index(0,0);window.screening.list.setCurrentIndex(index);window.screening.open(index)
    wait_until(app,lambda:window.screening.player.player.duration()>0)
    handle=win32file.CreateFile(str(p),win32con.GENERIC_READ,win32con.FILE_SHARE_READ,None,win32con.OPEN_EXISTING,0,None)
    try:
        window.actions['edit.delete'].trigger();wait_until(app,lambda:len(window.file_operations.history)==1)
        assert window.file_operations.history[-1]['status']=='失败' and p.exists() and a.status=='测试记录'
        assert window.screening.player.player.source().isEmpty()
    finally:handle.Close()
    window.screening.open(index);wait_until(app,lambda:window.screening.player.player.duration()>0)
    window.actions['edit.delete'].trigger();wait_until(app,lambda:len(window.file_operations.history)==2)
    record=window.file_operations.history[-1];assert record['status']=='成功' and not p.exists() and a.status=='已回收'
    assert record.get('recycle_path'),'Local fixture must produce a reliable restore path'
    window.file_operations.restore(record);wait_until(app,lambda:p.exists() and len(window.file_operations.history)==3)
    assert a.status=='待分析' and window.file_operations.history[-1]['status']=='成功'

def test_disk_transient_rename_updates_reference_without_import(window,tmp_path,app):
    p=tmp_path/'browse-only.mp4';p.write_bytes(b'disposable');window.disk_select(str(p));window.scheduler.stop();a=window.current()
    session=window.s.session(a.id);session.preview_path='old-preview';session.version=2
    target=tmp_path/'renamed-only.mp4';window.file_operations.run('rename',[a.path],str(target))
    wait_until(app,lambda:len(window.file_operations.history)==1)
    assert target.exists() and not p.exists() and window.current().path==normalize(str(target))
    assert not window.s.assets and not window.s.paths and window.s.repo.all('asset')==[]
    assert session.preview_path=='' and session.version==3
