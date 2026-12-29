import os
import time
from pathlib import Path
import pytest
from PySide6.QtWidgets import QApplication
from video_workbench.adapters.export import publish, replace_original
from video_workbench.application.encoding import Encoding
from video_workbench.application.workbench import Workbench
from video_workbench.infrastructure.storage import Repository
from video_workbench.domain.models import MediaAsset, default_parameters

@pytest.fixture
def qapp():
    app=QApplication.instance() or QApplication([])
    return app


def test_native_publish_and_backup(tmp_path):
    original=tmp_path/'原片.mkv';original.write_bytes(b'original')
    staged=tmp_path/'temp.mkv';staged.write_bytes(b'encoded')
    collision=tmp_path/'result.mkv';collision.write_bytes(b'existing')
    result=publish(staged,tmp_path,'result','.mkv')
    assert collision.read_bytes()==b'existing'
    backup=replace_original(original,result)
    assert original.read_bytes()==b'encoded'
    assert Path(backup).read_bytes()==b'original'


def wait(app, predicate, timeout=40):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        app.processEvents()
        if predicate():return
        time.sleep(.02)
    raise AssertionError('encoding timeout')


def test_actual_queue(qapp,tmp_path):
    import shutil
    tool=Path('test-output/phase3-modules/ab-av1.exe').resolve()
    sample=Path('test-output/phase3-modules/source.mkv').resolve()
    if not tool.exists() or not sample.exists():pytest.skip('isolated official tool fixture not installed')
    src=tmp_path/'合成样本.mkv';shutil.copy2(sample,src)
    repo=Repository(tmp_path/'db');s=Workbench(repo)
    s.settings.ui_preferences['ab_av1']=str(tool)
    s.settings.ffmpeg='F:/ffmpeg-7.1.1-essentials_build/bin/ffmpeg.exe'
    asset=MediaAsset.from_path(str(src));s.add(asset)
    config=default_parameters();config['container']='mkv'
    s.enqueue([asset.id],config=config)
    engine=Encoding(s)
    try:
        wait(qapp,lambda:s.jobs[0].status in ('失败','已完成'))
        assert s.jobs[0].status=='已完成',s.jobs[0].error
        assert s.jobs[0].output_verified
        assert Path(s.jobs[0].config['_result_path']).exists()
        assert src.read_bytes()==sample.read_bytes()
        rejected=s.enqueue([asset.id],config={'type':'target_size','ratio':50},allow_duplicate=True)
        assert rejected['failed']==1
        s.enqueue([asset.id],config={'type':'quality','level':'允许轻微损失'},allow_duplicate=True)
        wait(qapp,lambda:s.jobs[-1].status in ('失败','已完成'),60)
        assert s.jobs[-2].status=='已完成'
        assert '_prediction' in s.jobs[-1].config
        assert s.jobs[-1].status=='已完成',s.jobs[-1].error
    finally:
        engine.timer.stop();engine.cancel()
        wait(qapp,lambda:engine.active is None)
        repo.close()


def test_cancel_and_pause(qapp,tmp_path):
    import shutil
    tool=Path('test-output/phase3-modules/ab-av1.exe').resolve()
    sample=Path('test-output/phase3-modules/source.mkv').resolve()
    if not tool.exists():pytest.skip('tool fixture absent')
    src=tmp_path/'test.mkv';shutil.copy2(sample,src)
    repo=Repository(tmp_path/'db');s=Workbench(repo)
    s.settings.ui_preferences['ab_av1']=str(tool);s.settings.ffmpeg='F:/ffmpeg-7.1.1-essentials_build/bin/ffmpeg.exe'
    a=MediaAsset.from_path(str(src));s.add(a)
    s.enqueue([a.id],config={'type':'quality','level':'最高保护'})
    engine=Encoding(s);engine.paused=True
    engine.dispatch();assert engine.active is None
    engine.paused=False;engine.dispatch()
    try:
        wait(qapp,lambda:engine.job_handle is not None or engine.active is None)
        engine.cancel();wait(qapp,lambda:engine.active is None)
        assert s.jobs[0].status=='已取消'
        assert not list(tmp_path.glob('*.compressed.*'))
    finally:engine.timer.stop();repo.close()
