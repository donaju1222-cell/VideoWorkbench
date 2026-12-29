"""Integration test uses generated local fixtures; no user videos needed."""
import json
import time
from pathlib import Path
from dataclasses import asdict
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from video_workbench.domain.models import MediaAsset,EditSession
from video_workbench.adapters.media import MediaTools
from video_workbench.adapters.playback import QtPlayback
from video_workbench.ui.comparison import Comparison
from video_workbench.ui.main_window import MainWindow
from video_workbench.infrastructure.storage import Repository
from video_workbench.application.workbench import Workbench

root=Path(__file__).resolve().parents[1]
output=root/'test-output';app=QApplication([]);results={};tools=MediaTools(output/'media-cache')
for name in ['h264.mp4','hevc.mp4','av1.mkv']:
    asset=MediaAsset.from_path(str(output/'media'/name));meta=tools.probe(asset);thumb=tools.thumbnail(asset)
    player=QtPlayback();frames=[];errors=[];player.player.videoSink().videoFrameChanged.connect(lambda f:frames.append(f.startTime()) if f.isValid() else None);player.error.connect(errors.append)
    player.widget.show();player.load(asset.path);player.play();end=time.monotonic()+8
    while time.monotonic()<end and len(frames)<5 and not errors:QTest.qWait(30)
    results[name]={'metadata':asdict(meta),'thumbnail':Path(thumb).exists(),'decoded_frames':len(frames),'errors':errors}
    player.stop();player.widget.close();player.deleteLater();app.processEvents()
    assert frames and not errors,results[name]
a=MediaAsset.from_path(str(output/'media'/'h264.mp4'));dialog=Comparison(a,EditSession(a.id),reference=str(output/'media'/'hevc.mp4'));dialog.resize(1000,600);dialog.show();QTest.qWait(700);dialog.pause();dialog.seek(1000);QTest.qWait(300)
results['sync']={'left_ms':dialog.left.player.position(),'right_ms':dialog.right.player.position(),'delta_ms':abs(dialog.left.player.position()-dialog.right.player.position()),'strict_frame_alignment':False}
assert results['sync']['delta_ms']<=100
QTest.keyClick(dialog, __import__('PySide6.QtCore',fromlist=['Qt']).Qt.Key.Key_Escape);app.processEvents();assert not dialog.isVisible()
repo=Repository(output/'visual-state');service=Workbench(repo);service.settings.appearance='dark'
for name in ['h264.mp4','hevc.mp4','av1.mkv']:
    a=service.add(MediaAsset.from_path(str(output/'media'/name)));a.metadata=asdict(tools.probe(a));a.thumbnail=tools.thumbnail(a);a.status='分析完成';service.save('asset',a)
window=MainWindow(service);window.resize(1440,920);window.show();QTest.qWait(500);window.click(window.proxy.index(0,0));window.grab().save(str(output/'workbench.png'));window.close();repo.close()
(output/'media-results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps({k:{x:v for x,v in value.items() if x!='metadata'} for k,value in results.items()},ensure_ascii=False,indent=2))
