import json
import shutil
import subprocess
import time
from pathlib import Path
import pytest
from PySide6.QtWidgets import QApplication
from video_workbench.application.auxiliary import Prediction, video_filters, json_events, prediction_text
from video_workbench.application.workbench import Workbench
from video_workbench.infrastructure.storage import Repository
from video_workbench.domain.models import MediaAsset, default_parameters
from video_workbench.ui.main_window import MainWindow
from video_workbench.ui.comparison import Comparison

FF='F:/ffmpeg-7.1.1-essentials_build/bin/ffmpeg.exe'


@pytest.fixture(scope='module')
def app():return QApplication.instance() or QApplication([])


def wait(app, predicate, seconds=50):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        app.processEvents()
        if predicate():return
        time.sleep(.02)
    raise AssertionError('Timed out waiting for real process / video frame')


@pytest.fixture
def real_window(app,tmp_path):
    tool=Path('test-output/phase3-modules/ab-av1.exe').resolve()
    sample=Path('test-output/phase311/source720.mkv').resolve()
    if not tool.exists() or not sample.exists():pytest.skip('isolated tools/sample absent')
    repo=Repository(tmp_path/'db');s=Workbench(repo)
    s.settings.ffmpeg=FF;s.settings.ffprobe=FF.replace('ffmpeg.exe','ffprobe.exe')
    s.settings.ui_preferences['ab_av1']=str(tool)
    w=MainWindow(s);w.s.encoding.paused=True;w.show()
    src=tmp_path/'source.mkv';shutil.copy2(sample,src)
    a=s.add(MediaAsset.from_path(str(src)));a.status='已分析';s.selection.current=a.id;w.refresh_model();w.refresh_panel()
    yield w,a
    w.close();app.processEvents();repo.close()


def test_parameter_semantics():
    p=default_parameters();p['resolution']='1280x720'
    assert 'min(iw,1280)' in video_filters(p)
    p['resolution_mode']='主动调整分辨率'
    assert 'scale=1280:720:' in video_filters(p)
    data=list(json_events('noise\n{"type":"sample-encode-done","predicted_encode_size":1024,"predicted_encode_seconds":2}\n'))[0]
    assert '视频部分' in prediction_text(data) and '不是最终文件大小' in prediction_text(data)


def test_prediction_gui_and_invalidation(app,real_window):
    w,a=real_window;result=[];w.refinement.prediction.result.connect(result.append)
    w.panel.predict_button.click()
    wait(app,lambda:result or '失败' in w.panel.prediction.text())
    assert result,w.panel.prediction.text()
    assert '预计视频部分' in w.panel.prediction.text()
    w.panel.controls['quality'].setValue(25)
    assert '重新预测' in w.panel.prediction.text()
    w.panel.predict_button.click();w.panel.cancel_predict_button.click()
    assert w.refinement.prediction.task is None
    assert not list((w.s.repo.directory/'prediction-sessions').glob('session-*'))


def test_runtime_capability_and_export_snapshot(app,real_window,tmp_path):
    w,a=real_window
    wait(app,lambda:bool(w.s.capabilities.results))
    assert w.s.capabilities.reason(default_parameters())==''
    assert w.s.capabilities.results['libsvtav1']
    w.apply();target=tmp_path/'out';target.mkdir();w.panel.output_path.setText(str(target));w.panel.output_mode.setCurrentIndex(1)
    result=w.s.enqueue([a.id]);assert result['added']==1
    w.panel.output_mode.setCurrentIndex(0)
    assert w.s.jobs[0].output==str(target)
    assert w.s.enqueue([a.id],config={'type':'target_size','ratio':50},allow_duplicate=True)['failed']==1


def test_real_gui_streaming_seek_and_cleanup(app,real_window,tmp_path):
    w,a=real_window
    # Longer isolated copy: first frame must arrive while the real encoder still runs.
    longer=tmp_path/'longer.mkv'
    subprocess.run([FF,'-v','error','-stream_loop','4','-i',a.path,'-t','55','-c','copy',str(longer)],check=True,timeout=20)
    b=w.s.add(MediaAsset.from_path(str(longer)));b.status='已分析';w.s.selection.current=b.id;w.refresh_panel()
    w.panel.controls['preset'].setCurrentText('slow')
    frames=[]
    w.refinement.player.widget.videoSink().videoFrameChanged.connect(lambda f:frames.append(time.monotonic()) if f.isValid() else None)
    w.panel.apply_button.click();preview=w.refinement.preview
    wait(app,lambda:bool(frames) or preview.task is None,60)
    assert frames,w.panel.preview.text()
    assert not preview.complete,'stream must show before full encoding completes'
    dialog=Comparison(b,w.s.session(b.id),w,preview=preview);dialog.show()
    right=[];dialog.right.widget.videoSink().videoFrameChanged.connect(lambda f:right.append(dialog.offset) if f.isValid() else None)
    try:
        wait(app,lambda:bool(right),60)
        dialog.slider.setValue(5000);dialog.seek(5000)
        wait(app,lambda:5000 in right,60)
        assert abs(dialog.left.player.position()-(dialog.offset+dialog.right.player.position()))<1000
        dialog.pause();assert not dialog.want_play
    finally:dialog.close();dialog.deleteLater();app.processEvents()
    assert preview.task is None
    wait(app,lambda:not list((w.s.repo.directory/'preview-sessions').glob('session-*')))
    w.panel.controls['encoder'].setCurrentText('libx265');w.panel.apply_button.click()
    assert preview.task is None and 'H.264 SDR' in w.panel.preview.text()


def test_quick_preview_replacement_and_tool_failure(app,real_window):
    w,a=real_window;w.apply();old=w.refinement.preview.generation
    w.panel.controls['quality'].setValue(29)
    assert w.refinement.preview.generation>old and w.refinement.preview.task is None
    w.s.settings.ffprobe='missing-preview-tool';w.apply()
    wait(app,lambda:w.refinement.preview.task is None)
    assert '失败' in w.panel.preview.text()
    assert not w.s.jobs
