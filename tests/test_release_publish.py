"""Publication failure preserves existing releases and staged artifacts."""
from pathlib import Path
import importlib.util
import pytest
spec=importlib.util.spec_from_file_location('release_builder',Path(__file__).resolve().parents[1]/'scripts/prepare_release.py')
builder=importlib.util.module_from_spec(spec);spec.loader.exec_module(builder)

def stage(tmp_path):
    p=tmp_path/'stage';p.mkdir();(p/'payload').write_bytes(b'complete');return p,tmp_path/'release'

def test_transient_lock_retries_atomic_rename(tmp_path,monkeypatch):
    source,dest=stage(tmp_path);original=Path.rename;calls=[]
    def rename(path,target):
        calls.append(1)
        if len(calls)==1:
            exc=PermissionError('controlled sharing violation');exc.winerror=32;raise exc
        return original(path,target)
    monkeypatch.setattr(Path,'rename',rename);monkeypatch.setattr(builder.time,'sleep',lambda _:None)
    builder.publish_directory(source,dest)
    assert len(calls)==2 and not source.exists() and (dest/'payload').read_bytes()==b'complete'

def test_persistent_lock_keeps_stage_and_no_partial_release(tmp_path,monkeypatch):
    source,dest=stage(tmp_path);calls=[]
    def locked(*args):
        calls.append(1);exc=PermissionError('controlled denied rename');exc.winerror=5;raise exc
    monkeypatch.setattr(Path,'rename',locked);monkeypatch.setattr(builder.time,'sleep',lambda _:None)
    with pytest.raises(PermissionError):builder.publish_directory(source,dest,retries=3)
    assert len(calls)==3 and not dest.exists() and (source/'payload').read_bytes()==b'complete'

def test_existing_release_never_overwritten(tmp_path):
    source,dest=stage(tmp_path);dest.mkdir();(dest/'old').write_bytes(b'retain')
    with pytest.raises(FileExistsError):builder.publish_directory(source,dest)
    assert (dest/'old').read_bytes()==b'retain' and (source/'payload').read_bytes()==b'complete'


def test_license_paths_are_short_and_notice_bytes_preserved(tmp_path):
    import json,hashlib
    source=tmp_path/'notices';original=source/'component'/'nested'/'COPYING'
    original.parent.mkdir(parents=True);original.write_bytes(b'Original copyright\r\nLicense text\r\n')
    dest=tmp_path/'runtime'/'tools'/'licenses'
    builder.copy_license_materials(source,dest)
    record=json.loads((dest/'INDEX.json').read_text(encoding='utf8'))[0]
    assert record['source_path']=='component/nested/COPYING'
    assert len(record['file'])<20 and (dest/record['file']).read_bytes()==original.read_bytes()
    assert record['sha256']==hashlib.sha256(original.read_bytes()).hexdigest()


def test_candidate_window_identity_does_not_change_version_or_appid(monkeypatch):
    from types import SimpleNamespace
    from video_workbench import distribution
    from PySide6.QtWidgets import QApplication
    app=QApplication.instance() or QApplication([])
    title=[];icons=[]
    monkeypatch.setattr(distribution,'metadata',lambda:{'version':'0.5.0','candidate':'rc2','app_user_model_id':distribution.APP_ID,'preflight':False})
    w=SimpleNamespace(actions={},setWindowTitle=title.append,setWindowIcon=icons.append)
    distribution.configure_window(w,'release')
    assert title==['VideoWorkbench · 视频工作台 · 0.5.0 RC2']
    assert distribution.metadata()['version']=='0.5.0' and distribution.metadata()['app_user_model_id']=='VideoWorkbench.Desktop'
