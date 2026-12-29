"""Current-format library integration; private files and real Qt event loop only."""
import os,time,json,sqlite3
from pathlib import Path
import pytest
from PySide6.QtWidgets import QApplication
from video_workbench.infrastructure.library import LibraryRepository
from video_workbench.application.workbench import Workbench
from video_workbench.application.background import Background
from video_workbench.domain.models import MediaAsset,FolderBatch
from video_workbench.infrastructure.source_read import SourceRead
from video_workbench.infrastructure.media_reads import active

@pytest.fixture(scope='module')
def app():return QApplication.instance() or QApplication([])

def wait(app,predicate):
    end=time.monotonic()+15
    while not predicate() and time.monotonic()<end:app.processEvents();time.sleep(.002)
    assert predicate()

@pytest.fixture
def library(tmp_path,app):
    root=tmp_path/'media';root.mkdir();files=[]
    for n in range(17):
        p=root/f'{n}.txt';p.write_text(str(n));files.append(p)
    repo=LibraryRepository(tmp_path/'app');s=Workbench(repo,False);bg=Background(s)
    yield app,repo,s,bg,root,files
    bg.shutdown();repo.close()

def imported(lib,roots,**kwargs):
    app,repo,s,bg,*_=lib;bg.scan([str(p) for p in roots],**kwargs);wait(app,lambda:not bg.active);repo.flush()

def test_normal_import_clear_restore_stable_id_and_no_discovery(library,monkeypatch):
    app,repo,s,bg,root,files=library;imported(library,[root]);ids=list(s.assets);assert len(ids)==17
    s.remove(ids);repo.flush();assert not repo.all('asset')
    assert repo.connection.execute('select count(*) from files').fetchone()[0]==17
    def forbidden(*args):raise AssertionError('cache restoration must not discover or stat source')
    monkeypatch.setattr(bg.provider,'discover',forbidden);monkeypatch.setattr(MediaAsset,'from_path',forbidden)
    imported(library,[root]);assert list(s.assets)==ids and repo.cache_metrics['hits']==1

def test_append_overlap_duplicate_and_restart(library):
    app,repo,s,bg,root,files=library;sub=root/'sub';sub.mkdir();(sub/'image.txt').write_text('b')
    imported(library,[sub]);first=list(s.assets);imported(library,[root]);ids=list(s.assets);assert ids[:1]==first and len(ids)==18
    imported(library,[root]);assert list(s.assets)==ids
    s.remove(ids);repo.flush();bg.shutdown();directory=repo.directory.parent;repo.close()
    reopened=LibraryRepository(directory);other=Workbench(reopened,False);second=Background(other)
    try:
        assert not other.assets;second.scan([str(root)]);wait(app,lambda:not second.active);reopened.flush()
        assert set(other.assets)==set(ids) and reopened.cache_metrics['hits']==1
        order=list(other.assets);reopened.flush();again=Workbench(reopened,False);assert list(again.assets)==order
    finally:second.shutdown();reopened.close()
    # Fixture finalizer owns this newly opened replacement, avoiding double-close.
    repo.close=lambda:None

def test_same_stamp_replacement_rejected_and_explicit_refresh_reidentifies(library):
    app,repo,s,bg,root,files=library;imported(library,[root]);a=next(iter(s.assets.values()));p=Path(a.path);old_id=a.id
    st=p.stat();replacement=p.with_suffix('.new');replacement.write_bytes(p.read_bytes());os.utime(replacement,ns=(st.st_atime_ns,st.st_mtime_ns));replacement.replace(p)
    s.remove(list(s.assets));imported(library,[root]);assert old_id in s.assets
    with pytest.raises(ValueError):
        with s.source_read(s.assets[old_id],'test'):pass
    imported(library,[root],refresh=True);assert old_id not in s.assets and s.paths[a.path]!=old_id
    assert not active()

def test_soft_expiry_and_missing_payload_fallback(library):
    app,repo,s,bg,root,files=library;imported(library,[root]);s.remove(list(s.assets));repo.flush()
    repo.connection.execute('update directories set observed=0');repo.connection.commit();imported(library,[root]);assert repo.cache_metrics['hits']==1
    s.remove(list(s.assets));repo.flush();key=repo.connection.execute('select id from files limit 1').fetchone()[0]
    repo.connection.execute('delete from files where id=?',(key,));repo.connection.commit();imported(library,[root]);assert len(s.assets)==17
    assert 'manifest:ValueError' in repo.cache_metrics['reasons']

def test_canceled_scan_not_complete_snapshot(library):
    app,repo,s,bg,root,files=library
    bg.scan([str(root)]);bg.cancel_scan();wait(app,lambda:not bg.active);repo.flush()
    assert not repo.connection.execute('select * from directories').fetchall()

def test_clear_late_analysis_rejected(library):
    app,repo,s,bg,root,files=library;imported(library,[root]);a=next(iter(s.assets.values()));bg.pending.add(a.id);bg.analysis_tokens[a.id]=id(a)
    s.remove(list(s.assets));imported(library,[root]);current=s.assets[a.id];assert current is not a
    bg.analyzed(a.id,{'_analysis_object':id(a),'width':999},'','',(a.path,a.size,a.mtime))
    assert current.metadata=={}

def test_unified_fixed_batch_identity_and_queue_to_execute_replacement(library):
    app,repo,s,bg,root,files=library;p=root/'fake.mp4';p.write_bytes(b'isolated')
    imported(library,[root]);a=next(a for a in s.assets.values() if a.kind=='video');batch=FolderBatch(str(root),asset_ids=[a.id]);s.batches.append(batch)
    report=s.enqueue([a.id],source='自动',config={'type':'fixed','parameters':{'container':'mp4'}},batch_id=batch.id)
    assert report['added']==1 and s.jobs[0].asset_id==a.id and s.jobs[0].batch_id==batch.id
    wait(app,lambda:not s.families.busy);assert s.jobs[0].config['_family_source']['identity']==a.identity
    q=p.with_suffix('.new');q.write_bytes(p.read_bytes());st=p.stat();os.utime(q,ns=(st.st_atime_ns,st.st_mtime_ns));q.replace(p)
    with pytest.raises(ValueError):
        with SourceRead(p,s.jobs[0].config['_read_identity']):pass
    assert not active()

def test_read_admission_does_not_lock_parent_or_source(library):
    app,repo,s,bg,root,files=library;imported(library,[root]);a=next(iter(s.assets.values()))
    with s.source_read(a,'test'):
        renamed=root.with_name('swapped');root.rename(renamed);renamed.rename(root)
        Path(a.path).write_bytes(b'changed')
    with pytest.raises(ValueError,match='文件已变化'):
        with s.source_read(a,'test'):pass
    assert not active()

def test_legacy_namespace_left_untouched(tmp_path):
    old=tmp_path/'workspace.sqlite3';old.write_bytes(b'old-private-test');before=old.read_bytes()
    repo=LibraryRepository(tmp_path);assert repo.all('asset')==[];repo.close();assert old.read_bytes()==before

def test_preview_interrupted_does_not_release_qualified_source(library):
    from video_workbench.application.native_preview import Preview
    app,repo,s,bg,root,files=library;imported(library,[root]);a=next(iter(s.assets.values()));v=Preview(s)
    g=v.generation;guard=s.source_read(a,'preview');guard.__enter__();v.source_reads[g]=guard;v.submitted=True
    v.reply({'state':'Interrupted'},g);assert active() and g in v.source_reads
    v.release_source(g);assert not active()

def test_source_mutation_admitted_without_readonly_policy(library,monkeypatch):
    from video_workbench.application.file_operations import FileOperations
    app,repo,s,bg,root,files=library;imported(library,[root]);ops=FileOperations(s);calls=[]
    monkeypatch.setattr(ops,'start',lambda request:calls.append(request))
    messages=[];s.families.warning.connect(messages.append);ops.run('recycle',[str(files[0])])
    assert calls and calls[0][0]['_expected_identity'] and files[0].is_file() and ops.inflight
    ops.completed({**calls[0][0],'status':'失败','error':'isolated admission spy'})
    ops.shutdown()

def test_partial_failure_does_not_certify_complete_scope(library,monkeypatch):
    app,repo,s,bg,root,files=library
    class Partial:
        def discover(self,roots,cancel,error):
            yield str(files[0]);error('isolated inaccessible child')
    bg.provider=Partial();imported(library,[root]);assert len(s.assets)==1
    assert not repo.connection.execute('select * from directories').fetchall()

def test_unknown_library_format_closes_and_refuses(tmp_path):
    repo=LibraryRepository(tmp_path);path=repo.path;repo.close()
    with sqlite3.connect(path) as con:con.execute('update library_format set version=99')
    with pytest.raises(ValueError,match='持久素材格式'):LibraryRepository(tmp_path)
    with sqlite3.connect(path) as con:assert con.execute('select version from library_format').fetchone()[0]==99

def test_writer_failure_surfaces_and_close_releases_lease(tmp_path):
    repo=LibraryRepository(tmp_path);repo.error='injected isolated writer failure'
    with pytest.raises(RuntimeError,match='数据库写入失败'):repo.flush()
    with pytest.raises(RuntimeError):repo.close()
    assert not repo.writer.is_alive()
    fresh=LibraryRepository(tmp_path);fresh.close()

def test_explicit_refresh_addition_deletion_and_restart_f5(library):
    app,repo,s,bg,root,files=library;imported(library,[root]);old=s.paths[str(files[0]).lower()]
    files[0].unlink();extra=root/'new-file.txt';extra.write_text('new private fixture')
    bg.refresh_files();wait(app,lambda:not bg.active);repo.flush()
    assert s.assets[old].status=='源文件离线' and str(extra).lower() in s.paths
    s.remove(list(s.assets));imported(library,[root]);assert len(s.assets)==17 and old not in s.assets
    # An explicit refresh still works when the process-local last_roots is absent.
    bg.last_roots=[];s.settings.recent=[str(root)];bg.refresh_files();wait(app,lambda:not bg.active);assert len(s.assets)==17

def test_real_window_import_cancel_then_clear_keeps_durable_records(tmp_path,app,monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    from video_workbench.ui.main_window import MainWindow
    root=tmp_path/'private-media';root.mkdir()
    paths=[]
    for n in range(300):
        p=root/f'{n}.txt';p.write_text('private');paths.append(str(p))
    repo=LibraryRepository(tmp_path/'gui');s=Workbench(repo,False);w=MainWindow(s);w.s.encoding.paused=True;w.s.encoding.timer.stop();w.show()
    class Slow:
        def discover(self,roots,cancel,error):
            for path in paths:
                if cancel.is_set():break
                time.sleep(.004);yield path
    w.background.provider=Slow();monkeypatch.setattr(QMessageBox,'question',lambda *args,**kwargs:QMessageBox.StandardButton.Yes)
    try:
        w.import_paths([str(root)]);wait(app,lambda:len(s.assets)>=50);assert w.background.active
        w.clear_all_assets();wait(app,lambda:not w.background.active and not w.clearing and not s.assets);repo.flush()
        assert not repo.all('asset') and repo.connection.execute('select count(*) from files').fetchone()[0]>=50
        assert all(Path(p).is_file() for p in paths) and not w._clear_after_import
        assert not w.screening.player.source_read and not active()
    finally:
        wait(app,lambda:not s.families.busy);w.close();app.processEvents();repo.close()
        import shiboken6
        if app.workbench_theme.root is w:app.workbench_theme.root=None
        shiboken6.delete(w);app.processEvents()

def test_external_media_open_does_not_bypass_read_admission(library,monkeypatch):
    from types import SimpleNamespace
    from video_workbench.ui.main_window import MainWindow
    from video_workbench.ui.result_links import open_result
    from PySide6.QtWidgets import QWidget,QMessageBox
    from PySide6.QtGui import QDesktopServices
    app,repo,s,bg,root,files=library;calls=[];messages=[]
    monkeypatch.setattr(QDesktopServices,'openUrl',lambda *args:calls.append(args));monkeypatch.setattr(QMessageBox,'warning',lambda *args:messages.append(args))
    imported(library,[root]);owner=SimpleNamespace(s=s,message=messages.append,selected_paths=lambda:[str(files[0])]);MainWindow.open_system(owner)
    from win32com.shell import shell
    monkeypatch.setattr(shell,'ShellExecuteEx',lambda **kwargs:calls.append(kwargs));MainWindow.properties(owner)
    parent=QWidget();parent.s=s;open_result(parent,str(files[0]));parent.close()
    assert not messages and len(calls)==3
    files[0].write_bytes(b'changed content')
    MainWindow.open_system(owner);assert len(calls)==3 and messages and '文件已变化' in messages[-1]

def test_copied_legacy_database_inside_new_namespace_is_refused(tmp_path):
    folder=tmp_path/'library-v1';folder.mkdir();p=folder/'workspace.sqlite3'
    with sqlite3.connect(p) as con:
        con.execute('create table records(kind text,id text,data text,primary key(kind,id))')
        con.execute('insert into records values(?,?,?)',('job','old',json.dumps({'source_path':'old-private-source'})))
        con.execute('pragma user_version=2')
    before=p.read_bytes()
    with pytest.raises(ValueError,match='不是当前持久素材格式'):LibraryRepository(tmp_path)
    assert p.read_bytes()==before

def test_cache_restore_is_labeled_as_historical(library):
    app,repo,s,bg,root,files=library;imported(library,[root]);s.remove(list(s.assets));repo.flush();messages=[];bg.progress.connect(messages.append)
    imported(library,[root]);assert any('历史清单恢复完成' in text and '未全量核对磁盘' in text for text in messages)

def test_relative_private_data_directory_is_normalized(tmp_path,monkeypatch):
    monkeypatch.chdir(tmp_path);repo=LibraryRepository(Path('relative-app'));assert repo.directory.is_absolute();repo.close()
    reopened=LibraryRepository(Path('relative-app'));reopened.close()

def test_win32_read_denial_is_reported_by_preview(library,monkeypatch):
    import win32file,pywintypes
    from video_workbench.application.native_preview import Preview
    app,repo,s,bg,root,files=library;imported(library,[root]);a=next(iter(s.assets.values()))
    def denied(*args,**kwargs):raise pywintypes.error(32,'CreateFile','isolated sharing violation')
    monkeypatch.setattr(win32file,'CreateFile',denied)
    v=Preview(s);errors=[];v.failed.connect(lambda:errors.append(True));v.start(a,{'native_profile':{}})
    assert errors and not v.source_reads and not active()

def test_historical_import_does_not_inherit_old_classification_batch(library):
    app,repo,s,bg,root,files=library;imported(library,[root]);a=next(iter(s.assets.values()));key=a.id
    a.metadata['_classification_batches']=['old-active-import'];s.save('asset',a);repo.flush();s.remove(list(s.assets));imported(library,[root])
    assert key in s.assets and '_classification_batches' not in s.assets[key].metadata

def test_malformed_observation_and_out_of_scope_member_fall_back(library):
    app,repo,s,bg,root,files=library;imported(library,[root]);s.remove(list(s.assets));repo.flush()
    key,payload=repo.connection.execute('select id,payload from files limit 1').fetchone();row=json.loads(payload);row['metadata']=None
    repo.connection.execute('update files set payload=? where id=?',(json.dumps(row),key));repo.connection.commit();imported(library,[root]);assert len(s.assets)==17
    outside=root.parent/'outside.txt';outside.write_text('private outside scope');other=s.add(MediaAsset.from_path(str(outside)));repo.flush();s.remove(list(s.assets));repo.flush()
    repo.connection.execute('update directory_members set id=? where ordinal=0',(other.id,));repo.connection.commit();imported(library,[root])
    assert len(s.assets)==17 and other.id not in s.assets and repo.cache_metrics['reasons'].get('payload:ValueError',0)>=2

def test_missing_disk_representation_regenerates_on_existing_demand(library):
    from PySide6.QtGui import QImage
    app,repo,s,bg,root,files=library;p=root/'actual-private.png';image=QImage(24,16,QImage.Format.Format_RGB32);image.fill(0x55aa77);assert image.save(str(p))
    imported(library,[root]);a=next(a for a in s.assets.values() if a.kind=='image');bg.analyze([a.id]);wait(app,lambda:a.status=='分析完成' and a.thumbnail and not bg.pending)
    thumb=Path(a.thumbnail);thumb.unlink();bg.cached_thumbnail=lambda a:True;bg.analyze([a.id]);assert a.status=='分析完成' and not bg.pending
    bg.cached_thumbnail=lambda a:False;bg.analyze([a.id]);wait(app,lambda:a.status=='分析完成' and thumb.is_file() and not bg.pending)
    assert a.metadata['width']==24 and a.metadata['height']==16 and not active()

def test_active_identity_uses_sql_primary_key_not_payload_copy(library):
    app,repo,s,bg,root,files=library;imported(library,[root]);key=next(iter(s.assets));repo.flush();payload=repo.connection.execute('select payload from files where id=?',(key,)).fetchone()[0]
    row=json.loads(payload);row['id']='invalid-payload-copy';repo.connection.execute('update files set payload=? where id=?',(json.dumps(row),key));repo.connection.commit()
    loaded=Workbench(repo,False);assert key in loaded.assets and 'invalid-payload-copy' not in loaded.assets

def test_requested_corrupt_image_representation_recovers(library):
    from PySide6.QtGui import QImage
    app,repo,s,bg,root,files=library;p=root/'private-picture.png';image=QImage(20,12,QImage.Format.Format_RGB32);image.fill(0x448866);assert image.save(str(p))
    imported(library,[root]);a=next(a for a in s.assets.values() if a.kind=='image');bg.analyze([a.id]);wait(app,lambda:a.status=='分析完成' and not bg.pending)
    thumb=Path(a.thumbnail);thumb.write_bytes(b'corrupt private cache');bg.broken_thumbnail=lambda a:True;bg.analyze([a.id]);wait(app,lambda:a.status=='分析完成' and not bg.pending)
    assert not QImage(str(thumb)).isNull() and a.metadata['width']==20 and not active()

def test_new_submission_drops_old_attempt_and_result_qualification(library):
    app,repo,s,bg,root,files=library;p=root/'qualified.mp4';p.write_bytes(b'private input');imported(library,[root]);a=next(x for x in s.assets.values() if x.kind=='video')
    cfg={'type':'fixed','parameters':{'container':'mp4'},'_external_id':'old-task','_staged':'old-output','_family_source':{'version_id':'old-version'},'_result_path':'old-result','_attempt':'old-attempt'}
    report=s.enqueue([a.id],config=cfg);assert report['added']==1;job=s.jobs[-1];wait(app,lambda:not s.families.busy)
    assert not {'_external_id','_staged','_result_path','_attempt'}.intersection(job.config)
    assert job.config['_family_source']['version_id']!='old-version' and job.config['_read_identity']==a.identity
    with s.job_source(a,{'type':'fixed','_shared_id':'restored-reference'}) as (_,snapshot):
        assert snapshot['_shared_id']=='restored-reference' and snapshot['_read_identity']==a.identity
