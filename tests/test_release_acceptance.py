"""Release regressions for cache removal and pending business state."""
from pathlib import Path
from copy import deepcopy
from dataclasses import asdict
from test_gui import app,window,add,wait_until
from PySide6.QtWidgets import QMessageBox
from video_workbench.domain.models import MediaAsset

def test_manual_cache_clear_preserves_recycled_offline_and_business(window,tmp_path,monkeypatch,app):
    w=window;w.scheduler.stop();w.stop_hover()
    recycled=add(w,tmp_path,'recycled.mp4');offline=add(w,tmp_path,'offline.mp4');other_path=tmp_path/'notes.txt';other_path.write_text('private fixture');other=w.s.add(MediaAsset.from_path(str(other_path)))
    w.s.enqueue([recycled.id],config={'quality':20});wait_until(app,lambda:not w.s.families.busy and not w.background.pending)
    recycled.status='已回收';recycled.error='retained recycle fact';offline.status='源文件离线';offline.error='retained offline fact'
    cache=w.background.tools.cache;cache.mkdir(exist_ok=True);files=[cache/('1'*64+'.jpg'),cache/('2'*64+'.json'),cache/('3'*64+'.thumb-v2.jpg')]
    for p in files:p.write_bytes(b'private cache fixture')
    kept=cache/'unrelated.txt';kept.write_text('keep');recycled.thumbnail=str(files[0]);offline.thumbnail=str(files[2]);w.s.save('asset',recycled);w.s.save('asset',offline);w.s.repo.flush()
    jobs=deepcopy(w.s.repo.all('job'));families=deepcopy(w.s.families.data);source=[p.read_bytes() for p in (Path(recycled.path),Path(offline.path),other_path)]
    monkeypatch.setattr(QMessageBox,'question',lambda *a,**k:QMessageBox.StandardButton.Yes)
    w.cache();w.s.repo.flush()
    assert recycled.status=='已回收' and recycled.error=='retained recycle fact'
    assert offline.status=='源文件离线' and offline.error=='retained offline fact'
    assert other.status=='已索引' and not recycled.thumbnail and not offline.thumbnail
    assert all(not p.exists() for p in files) and kept.read_text()=='keep'
    assert w.s.repo.all('job')==jobs and w.s.families.data==families
    assert source==[p.read_bytes() for p in (Path(recycled.path),Path(offline.path),other_path)]
    assert '文件失效' in w.model.values[recycled.id][7]

def test_reorder_and_cancel_during_binding_persist_after_ack(window,tmp_path,app):
    ids=[add(window,tmp_path,f'pending{n}.mp4').id for n in range(3)]
    assert window.s.enqueue(ids,config={'quality':21})['added']==3
    target=window.s.jobs[-1];window.s.queue_service.reorder([target.id],0);window.s.queue_service.cancel([target.id])
    wait_until(app,lambda:not window.s.families.busy);window.s.repo.flush()
    persisted={j['id']:j for j in window.s.repo.all('job')}
    assert persisted[target.id]['status']=='已取消' and persisted[target.id]['priority']==0
    assert [j['id'] for j in sorted(persisted.values(),key=lambda j:j['priority'])]==[j.id for j in window.s.jobs]
