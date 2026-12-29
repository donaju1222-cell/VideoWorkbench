from pathlib import Path
from threading import Event
from copy import deepcopy
import pytest
from video_workbench.domain.models import *
from video_workbench.infrastructure.storage import Repository,data_directory
from video_workbench.application.workbench import Workbench
from video_workbench.adapters.discovery import NativeDiscovery,EverythingDiscovery
from video_workbench.adapters.media import MediaTools

@pytest.fixture
def service(tmp_path):
    repo=Repository(tmp_path/'data');s=Workbench(repo);yield s;repo.close()

def asset(tmp_path,name='a.mp4'):
    p=tmp_path/name;p.write_bytes(b'original');return MediaAsset.from_path(str(p))

def test_normalize_deduplicate(service,tmp_path):
    a=asset(tmp_path);assert service.add(a).id==service.add(MediaAsset.from_path(str(tmp_path/'.'/'a.mp4'))).id
    assert len(service.assets)==1

def test_recursive_sidecars_exclusions(tmp_path):
    (tmp_path/'deep'/'nested').mkdir(parents=True);(tmp_path/'out').mkdir()
    for p in [tmp_path/'a.mp4',tmp_path/'deep'/'nested'/'b.mkv',tmp_path/'deep'/'nested'/'b.en.srt',tmp_path/'deep'/'song.flac',tmp_path/'out'/'skip.mp4']:p.touch()
    errors=[];found=list(NativeDiscovery([str(tmp_path/'out')]).discover([str(tmp_path)],Event(),errors.append))
    assert len(found)==4;assert not errors

def test_everything_fallback(tmp_path):
    a=asset(tmp_path);errors=[]
    provider=EverythingDiscovery('missing-es-command',[str(tmp_path)],NativeDiscovery())
    assert list(provider.discover([str(tmp_path)],Event(),errors.append))==[a.path]
    assert '回退' in errors[0]

def test_scan_cancel_and_missing(tmp_path):
    stop=Event();stop.set();assert list(NativeDiscovery().discover([str(tmp_path)],stop,print))==[]
    errors=[];list(NativeDiscovery().discover([str(tmp_path/'absent')],Event(),errors.append));assert errors

def test_cancel_mid_scan(tmp_path):
    for i in range(8):(tmp_path/f'{i}.mp4').touch()
    stop=Event();iterator=iter(NativeDiscovery().discover([str(tmp_path)],stop,print));next(iterator);stop.set();assert list(iterator)==[]

def test_permission_error(monkeypatch,tmp_path):
    def denied(*args):raise PermissionError('denied')
    monkeypatch.setattr('os.scandir',denied);errors=[]
    assert list(NativeDiscovery().discover([str(tmp_path)],Event(),errors.append))==[];assert 'denied' in errors[0]

def test_selection_lock():
    s=SelectionState();s.click('a');assert (s.current,s.locked)==('a','a');s.click('a');assert (s.current,s.locked)==('a',None);s.click('b');assert s.locked=='b'

def test_preview_version():
    s=EditSession('a');s.change({'quality':20});assert s.preview_state==PreviewState.DIRTY
    first=s.apply(True);s.change({'quality':21});second=s.apply(True)
    assert not s.accept_preview(first,'old.mp4');assert s.accept_preview(second,'new.mp4');assert s.preview_path=='new.mp4'
    s.change({'quality':22});assert not s.preview_path;assert not s.accept_preview(second,'late.mp4')

def test_apply_unavailable_and_snapshot():
    s=EditSession('a');s.apply();assert s.preview_state==PreviewState.UNAVAILABLE;s.draft['quality']=44;assert s.applied['quality']==23

def test_queue_restart_profiles_and_drafts(service,tmp_path):
    a=service.add(asset(tmp_path));b=service.add(asset(tmp_path,'b.mp4'));service.edit(a.id,{'quality':18});service.apply(a.id);service.enqueue([a.id]);service.edit(a.id,{'quality':30})
    p=CompressionProfile('test',{'quality':21});service.save_profile(p)
    from copy import deepcopy
    submitted=deepcopy(service.jobs[0].config);assert submitted['quality']==18
    restored=Workbench(service.repo)
    assert restored.jobs[0].config==submitted;assert restored.session(a.id).draft=={'quality':30};assert restored.session(b.id).draft['quality']==23;assert restored.profiles[0].name=='test'

def test_preset_import_export_default(service,tmp_path):
    p=CompressionProfile('p',{'quality':20},default=True);service.save_profile(p);service.save_profile(CompressionProfile('q',{'quality':24},default=True))
    assert sum(p.default for p in service.profiles)==1
    p.default=True;service.save_profile(p);assert next(x for x in service.profiles if x.id==p.id).default
    path=str(tmp_path/'presets.json');service.export_profiles(path);service.import_profiles(path);assert len(service.profiles)==4
    (tmp_path/'invalid.json').write_text('[{"name":"bad","kind":"fixed","config":3}]')
    with pytest.raises(ValueError):service.import_profiles(str(tmp_path/'invalid.json'))
    assert len(service.profiles)==4

def test_source_safe_undo_relocate(service,tmp_path):
    a=service.add(asset(tmp_path));service.edit(a.id,{'quality':19});service.remove([a.id]);assert Path(a.path).read_bytes()==b'original';service.undo();assert service.session(a.id).draft=={'quality':19}
    p=tmp_path/'new.mp4';p.write_bytes(b'new');service.relocate(a.id,str(p));assert service.assets[a.id].path==normalize(str(p));assert Path(a.path).read_bytes()==b'original'

def test_offline_restore(service,tmp_path):
    a=service.add(asset(tmp_path));service.edit(a.id,{'quality':19});Path(a.path).unlink();s=Workbench(service.repo);assert s.assets[a.id].status=='源文件离线';assert s.session(a.id).draft=={'quality':19}

def test_data_isolation(tmp_path):
    assert data_directory('dev',tmp_path)!=data_directory('release',tmp_path)
    a=Repository(data_directory('dev',tmp_path));b=Repository(data_directory('release',tmp_path));a.save('test','x',{'value':1});assert b.all('test')==[];a.close();b.close()

def test_missing_media_tools(tmp_path):
    tools=MediaTools(tmp_path/'cache','nonexistent-probe','nonexistent-ffmpeg');a=asset(tmp_path)
    with pytest.raises(FileNotFoundError):tools.probe(a)
    with pytest.raises(FileNotFoundError):tools.thumbnail(a)

def test_cache_invalidation(tmp_path):
    tools=MediaTools(tmp_path/'cache');a=asset(tmp_path);key=tools.key(a);Path(a.path).write_bytes(b'changed file');assert key!=tools.key(MediaAsset.from_path(a.path))

def test_database_migration(tmp_path):
    import sqlite3
    tmp_path.mkdir(exist_ok=True);con=sqlite3.connect(tmp_path/'workspace.sqlite3');con.execute('PRAGMA user_version=99');con.close()
    with pytest.raises(RuntimeError):Repository(tmp_path)
