from pathlib import Path
from types import SimpleNamespace
from video_workbench.adapters.tool_paths import resolve_media_tool, portable_settings
from video_workbench.application.background import Background
from video_workbench.domain.models import MediaAsset


def test_saved_defaults_survive_bundle_move(tmp_path):
    first=tmp_path/'VideoWorkbench-rc5'/'tools';first.mkdir(parents=True)
    second=tmp_path/'moved'/'tools';second.mkdir(parents=True)
    for root in (first,second):
        for name in ('ffmpeg','ffprobe'):(root/(name+'.exe')).touch()
    runtime={n:resolve_media_tool(n,n,first) for n in ('ffmpeg','ffprobe')}
    saved=portable_settings(runtime,first)
    assert saved=={'ffmpeg':'ffmpeg','ffprobe':'ffprobe'}
    assert resolve_media_tool(saved['ffmpeg'],'ffmpeg',second)==str(second/'ffmpeg.exe')


def test_missing_legacy_release_recovers_but_explicit_custom_does_not(tmp_path):
    root=tmp_path/'new'/'tools';root.mkdir(parents=True);(root/'ffmpeg.exe').touch()
    old=str(tmp_path/'VideoWorkbench-0.5.0-rc5'/'tools'/'ffmpeg.exe')
    assert resolve_media_tool(old,'ffmpeg',root)==str(root/'ffmpeg.exe')
    custom=str(tmp_path/'custom'/'ffmpeg.exe')
    assert resolve_media_tool(custom,'ffmpeg',root)==custom
    Path(old).parent.mkdir(parents=True);Path(old).touch()
    assert resolve_media_tool(old,'ffmpeg',root)==old


def test_missing_bundle_keeps_error_visible(tmp_path):
    assert resolve_media_tool('ffprobe','ffprobe',tmp_path)=='ffprobe'


def test_explicit_retry_only_resets_failed_eligible_unheld_items():
    assets={}
    for key,status in [('failed','分析失败'),('done','分析完成'),('offline','源文件离线'),('held','分析失败'),('pending','分析失败')]:
        a=MediaAsset(key+'.mp4',1,1,status=status,error='old error');assets[key]=a
    saved=[];notified=[];requested=[]
    fake=SimpleNamespace(service=SimpleNamespace(assets=assets,transient={},save=lambda *x:saved.append(x)),pending={'pending'},path_held=lambda path:path=='held.mp4',rows_changed=SimpleNamespace(emit=notified.append),analyze=requested.append)
    Background.retry_failed_analysis(fake,list(assets))
    assert assets['failed'].status=='待分析' and assets['failed'].error==''
    assert all(assets[k].status==status for k,status in [('done','分析完成'),('offline','源文件离线'),('held','分析失败'),('pending','分析失败')])
    assert requested==[['failed']] and notified==[['failed']] and len(saved)==1


def test_automatic_tool_retry_is_once_per_source_and_tool_configuration(monkeypatch):
    monkeypatch.setattr('video_workbench.application.background.shutil.which',lambda value:value)
    a=MediaAsset('clip.mp4',1,1,status='分析失败',error='[WinError 2] missing')
    fake=SimpleNamespace(tool_retried=set(),tools=SimpleNamespace(ffmpeg='new-ffmpeg',ffprobe='new-probe'))
    assert Background.recoverable_tool_failure(fake,a)
    assert not Background.recoverable_tool_failure(fake,a)
    fake.tools.ffmpeg='replacement'
    assert Background.recoverable_tool_failure(fake,a)
    a.error='decoder rejected input'
    assert not Background.recoverable_tool_failure(fake,a)


def test_workbench_restart_uses_new_bundle_and_keeps_custom_override(tmp_path,monkeypatch):
    from video_workbench.infrastructure.storage import Repository
    from video_workbench.application.workbench import Workbench
    roots=[tmp_path/'first'/'tools',tmp_path/'second'/'tools']
    for root in roots:
        root.mkdir(parents=True)
        for name in ('ffmpeg','ffprobe'):(root/(name+'.exe')).touch()
    custom=tmp_path/'custom-probe.exe';custom.touch()
    monkeypatch.setattr('video_workbench.adapters.vidcoder.tool_root',lambda:roots[0])
    repo=Repository(tmp_path/'data')
    try:
        s=Workbench(repo,False);s.settings.ffprobe=str(custom);s.persist_settings();repo.flush()
        stored=repo.all('settings')[0]
        assert stored['ffmpeg']=='ffmpeg' and stored['ffprobe']==str(custom)
    finally:repo.close()
    monkeypatch.setattr('video_workbench.adapters.vidcoder.tool_root',lambda:roots[1])
    repo=Repository(tmp_path/'data')
    try:
        s=Workbench(repo,False)
        assert s.settings.ffmpeg==str(roots[1]/'ffmpeg.exe') and s.settings.ffprobe==str(custom)
    finally:repo.close()


def test_existing_native_host_reconnects_without_launching_another(tmp_path,monkeypatch):
    from video_workbench.adapters.vidcoder import HostClient
    import win32file
    import subprocess
    paths=[];closed=[]
    def connect(path,*args):
        paths.append(path)
        assert path==chr(92)*2+'.'+chr(92)+'pipe'+chr(92)+'VidCoderWorkbench.private-test'
        return SimpleNamespace(Close=lambda:closed.append(True))
    monkeypatch.setattr(win32file,'CreateFile',connect)
    monkeypatch.setattr('video_workbench.adapters.vidcoder.tool',lambda *args:str(tmp_path/'VidCoder.exe'))
    monkeypatch.setattr(subprocess,'Popen',lambda *args,**kwargs:(_ for _ in ()).throw(AssertionError('must reconnect instead of launching')))
    obj=SimpleNamespace(s=None,env={'WORKBENCH_HOST_KEY':'private-test'},host=None)
    HostClient.start(obj)
    assert len(paths)==1 and closed==[True]
