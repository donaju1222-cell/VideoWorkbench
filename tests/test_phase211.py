from pathlib import Path
from PySide6.QtCore import Qt,QItemSelectionModel
from PySide6.QtWidgets import QDialog,QFileDialog
from PySide6.QtTest import QTest,QSignalSpy
from test_gui import app,window,add,wait_until
from video_workbench.domain.models import MediaAsset,normalize
from video_workbench.application.workbench import Workbench
from video_workbench.ui.comparison import Comparison,time_text
from video_workbench.ui.assets import media_details
from video_workbench.infrastructure.storage import data_directory


def test_search_coalesces_latest_enter_and_view_switch(window,tmp_path,app,monkeypatch):
    window.scheduler.stop();add(window,tmp_path,'a[1].mp4');add(window,tmp_path,'ab.mp4');add(window,tmp_path,'photo.png')
    calls=[];original=window.proxy.setFilterFixedString
    def capture(text):calls.append(text);original(text)
    monkeypatch.setattr(window.proxy,'setFilterFixedString',capture)
    window.search.setFocus();QTest.keyClicks(window.search,'a[1]');assert calls==[]
    wait_until(app,lambda:len(calls)==1)
    assert calls==['a[1]'] and window.proxy.rowCount()==1
    window.search.setText('ab');window.search.returnPressed.emit();assert calls[-1]=='ab' and window.proxy.rowCount()==1
    QTest.qWait(250);assert calls==['a[1]','ab']
    window.search.setText('photo');window.set_view(3);QTest.qWait(250)
    assert window.proxy is window.screening.proxy and window.proxy.rowCount()==1 and window.proxy.literal_query=='photo'


def test_bulk_selection_single_save_hidden_and_focus(window,tmp_path,monkeypatch):
    window.scheduler.stop()
    ids=[]
    for n in range(600):
        a=MediaAsset(str(tmp_path/f'clip-{n:04}.mp4'),1024,n,status='测试记录');window.s.assets[a.id]=a;ids.append(a.id)
    window.refresh_model();window.set_view(1);window.s.selection.current=ids[10];calls=[];select=window.s.select
    def capture(values):calls.append(1);select(values)
    monkeypatch.setattr(window.s,'select',capture);reset=QSignalSpy(window.model.modelReset)
    window.table.setFocus();QTest.keyClick(window.table,Qt.Key.Key_A,Qt.KeyboardModifier.ControlModifier)
    assert len(calls)==1 and set(window.s.selection.selected)==set(ids)
    window.search.setText('clip-05');window.search.returnPressed.emit()
    assert len(window.selected_ids())==100 and '不可见 500' in window.selection_label.text()
    assert window.s.selection.current==ids[10] and len(calls)==1
    window.select_all();assert len(window.s.selection.selected)==600
    before=len(calls);window.clear_selection();assert len(calls)==before+1 and not window.s.selection.selected and not window.selected_ids()
    assert reset.count()==0


def test_hover_unloaded_before_grid_layout_change(window,tmp_path):
    a=add(window,tmp_path);window.scheduler.stop();window.hover.load(a.path);window.hover.widget.show();window.hover_key=a.id;window.hover_timer.start(10000)
    window.wall.card_width=270;window.wall.update_grid()
    assert window.hover.player.source().isEmpty() and window.hover.widget.isHidden() and window.hover_key is None and not window.hover_timer.isActive()


def test_bottom_valid_height_survives_shrink_and_restart(window):
    window.resize(1400,1000);QTest.qWait(30);window.s.settings.ui_preferences['bottom_expanded_height']=420;window.bottom_change(2);QTest.qWait(30)
    title,compact,expanded=window.bottom_limits();assert window.vertical.sizes()[1]>=expanded
    window.bottom_change(0);assert window.bottom.maximumHeight()==title and window.queue_panel.isHidden()
    window.toggle_bottom();assert window.s.settings.bottom_mode==2 and window.vertical.sizes()[1]>=expanded
    window.resize(900,470);QTest.qWait(40);assert window.s.settings.ui_preferences['bottom_expanded_height']==420
    window.bottom_change(0);window.toggle_bottom();window.resize(1400,1000);QTest.qWait(40)
    assert window.vertical.sizes()[1]>=expanded and window.s.settings.ui_preferences['bottom_expanded_height']==420
    window.vertical.setSizes([700,compact+8]);window.bottom_dragged();assert window.s.settings.bottom_mode==1
    window.bottom_change(0);window.toggle_bottom();assert window.s.settings.bottom_mode==1 and window.vertical.sizes()[1]>=compact
    window.close();restored=Workbench(window.s.repo,verify_files=False);assert restored.settings.ui_preferences['bottom_expanded_height']==420 and restored.settings.bottom_mode==1


def test_screening_details_from_metadata_no_analysis(window,tmp_path,monkeypatch):
    a=add(window,tmp_path,'clip.mp4');a.size=3*1073741824;a.metadata={'duration':65,'width':1920,'height':1080};window.model.refresh([a.id]);window.scheduler.stop()
    monkeypatch.setattr(window.background,'analyze',lambda ids:(_ for _ in ()).throw(AssertionError('display must not analyze')))
    window.set_view(3);text=window.proxy.index(0,0).data()
    assert text.startswith('clip.mp4\n') and '3.00 GB' in text and '1920 × 1080' in text and '00:01:05' in text
    a.kind='image';a.size=2048;assert media_details(a)=='2.0 KB · 1920 × 1080'
    a.size=2*1048576;assert media_details(a).startswith('2.0 MB')


def test_release_feedback_inline_details_preserve_context(window,tmp_path):
    a=add(window,tmp_path);window.wall.setCurrentIndex(window.proxy.mapFromSource(window.model.index(window.model.rows[a.id],0)));window.s.selection.current=a.id;window.s.apply(a.id);window.channel='release';window.enqueue()
    assert window.result_notice.isVisible() and '成功 1' in window.result_label.text() and '任务 1' in window.queue_panel.summary.text()
    assert not [d for d in window.findChildren(QDialog) if d.objectName()=='enqueueDetails']
    b=add(window,tmp_path,'not-applied.mp4');window.wall.setCurrentIndex(window.proxy.mapFromSource(window.model.index(window.model.rows[b.id],0)));window.s.selection.current=b.id;window.enqueue()
    assert '入队失败' in window.result_label.text() and len(window.enqueue_reports)==2
    dialog=window.show_enqueue_details();assert dialog and not dialog.isModal();dialog.close()
    assert data_directory('dev')!=data_directory('release')
    window.channel='dev';window.wall.setCurrentIndex(window.proxy.mapFromSource(window.model.index(window.model.rows[a.id],0)));window.s.selection.current=a.id;window.enqueue(True)
    assert any(d.isVisible() for d in window.findChildren(QDialog) if d.objectName()=='enqueueDetails')


def test_comparison_native_window_controls_time_and_escape(window,tmp_path,app):
    a=add(window,tmp_path);dialog=Comparison(a,window.s.session(a.id),window)
    dialog.showMaximized();QTest.qWait(30)
    assert dialog.isMaximized() and dialog.windowFlags() & Qt.WindowType.WindowCloseButtonHint
    assert dialog.controls_widget.minimumHeight()>=156 and dialog.slider.minimumHeight()>=40
    dialog.set_duration(125000);dialog.position(65000);assert dialog.time_label.text()=='00:01:05 / 00:02:05'
    assert time_text(3600000)=='01:00:00'
    QTest.keyClick(dialog,Qt.Key.Key_Escape);app.processEvents()
    assert not dialog.isVisible() and dialog.left.player.source().isEmpty() and not dialog.timer.isActive()


def test_detail_screen_viewports_replace_pending_priorities(window,tmp_path,monkeypatch):
    window.scheduler.stop()
    for n in range(300):
        a=MediaAsset(str(tmp_path/f'clip-{n:03}.mp4'),1024,n,status='待分析');window.s.assets[a.id]=a
    window.refresh_model();started=[];monkeypatch.setattr(window.background.media_pool,'start',lambda task:started.append(task))
    window.set_view(1);window.table.scrollToBottom();QTest.qWait(30);window.analyze_visible()
    first=set(window.background.pending);assert len(first)==window.s.settings.workers and all(window.model.rows[k]>250 for k in first)
    window.set_view(3);window.screening.list.scrollToTop();QTest.qWait(30);window.analyze_visible()
    latest=list(window.background.priority);assert window.model.rows[latest[0]]==0
    window.analyze_visible();assert len(started)==len(first)
    key=next(iter(first));a=window.s.assets[key];reset=QSignalSpy(window.model.modelReset);changed=QSignalSpy(window.model.dataChanged)
    window.background.analyzed(key,{'width':160},'','',(a.path,a.size,a.mtime))
    assert started[-1].asset.id==latest[0] and changed.count()==1 and reset.count()==0
    window.background.pending.clear();window.background.priority=[]


def test_real_copy_move_and_collision_through_shared_entry(window,tmp_path,monkeypatch,app):
    a=add(window,tmp_path,'disposable.mp4');original=Path(a.path);payload=original.read_bytes();window.scheduler.stop();window.set_view(1);window.table.setCurrentIndex(window.proxy.index(0,0))
    copy_dir=tmp_path/'copies';copy_dir.mkdir();move_dir=tmp_path/'moved';move_dir.mkdir()
    destination=[str(copy_dir)];monkeypatch.setattr(QFileDialog,'getExistingDirectory',lambda *args,**kwargs:destination[0])
    window.file_action('copy');wait_until(app,lambda:len(window.file_operations.history)==1)
    assert (copy_dir/original.name).read_bytes()==payload and original.read_bytes()==payload
    (copy_dir/original.name).write_bytes(b'keep existing')
    window.file_action('copy');wait_until(app,lambda:len(window.file_operations.history)==2)
    assert window.file_operations.history[-1]['status']=='失败' and original.read_bytes()==payload and (copy_dir/original.name).read_bytes()==b'keep existing'
    destination[0]=str(move_dir);window.file_action('move');wait_until(app,lambda:len(window.file_operations.history)==3)
    target=move_dir/original.name;assert not original.exists() and target.read_bytes()==payload
    assert window.s.assets[a.id].path==normalize(str(target)) and window.s.paths[normalize(str(target))]==a.id
