from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from test_gui import app,window,add,wait_until
from video_workbench.infrastructure.storage import Repository
from video_workbench.application.workbench import Workbench
from video_workbench.domain.models import MediaAsset
from video_workbench.ui.assets import AssetModel,AssetFilter
from video_workbench.ui.sort_options import DEFAULT_SORT,SORT_LABELS,sort_spec,sort_index

def ready(app,p):
 for _ in range(300):
  app.processEvents()
  if not p.busy:return
  QTest.qWait(10)
 assert not p.busy

def test_default_append_analysis_switch_and_restart(app,tmp_path):
 r=Repository(tmp_path/'db');s=Workbench(r,False)
 try:
  assets=[]
  for n in ('z.txt','a.txt','m.txt'):
   p=tmp_path/n;p.write_text(n);assets.append(s.add(MediaAsset.from_path(str(p))))
  m=AssetModel(s);p=AssetFilter();p.setSourceModel(m);p.sort_by_option(DEFAULT_SORT);ready(app,p)
  ids=lambda:[p.index(i,0).data(Qt.ItemDataRole.UserRole) for i in range(p.rowCount())]
  assert ids()==[a.id for a in assets]
  p.sort_by_option(0);ready(app,p);assert ids()==[assets[1].id,assets[2].id,assets[0].id]
  p.sort_by_option(DEFAULT_SORT);ready(app,p)
  assets[0].metadata={'duration':3};s.save('asset',assets[0]);m.refresh([assets[0].id]);ready(app,p)
  f=tmp_path/'0.txt';f.write_text('append');a=s.add(MediaAsset.from_path(str(f)));m.refresh();p.request_update();ready(app,p)
  assert ids()==[x.id for x in assets]+[a.id]
  p.stop_requests();expected=list(s.assets)
 finally:r.close()
 r=Repository(tmp_path/'db')
 try:assert list(Workbench(r,False).assets)==expected
 finally:r.close()

def test_persisted_sort_values_unchanged():
 assert SORT_LABELS[8]=='按文件夹排列' and SORT_LABELS[DEFAULT_SORT]=='默认'
 assert sort_spec(DEFAULT_SORT)==(-1,Qt.SortOrder.AscendingOrder)
 assert [sort_index(i) for i in range(9)]==list(range(9))


def test_admission_order_uses_arrival_not_construction(app,tmp_path):
 r=Repository(tmp_path/'admission');s=Workbench(r,False)
 try:
  p=tmp_path/'first.txt';p.write_text('1');first=MediaAsset.from_path(str(p));first.imported=900
  p=tmp_path/'second.txt';p.write_text('2');second=MediaAsset.from_path(str(p));second.imported=1
  s.add(first);s.add(second);assert first.imported<second.imported
  before=first.imported;s.add(MediaAsset.from_path(first.path));assert first.imported==before
  moved=tmp_path/'located.txt';moved.write_text('new');s.relocate(first.id,str(moved));assert s.assets[first.id].imported==before
  expected=list(s.assets)
 finally:r.close()
 r=Repository(tmp_path/'admission')
 try:assert list(Workbench(r,False).assets)==expected
 finally:r.close()


def test_default_in_six_views_and_workspace_context(window,tmp_path,app):
 w=window;assets=[add(w,tmp_path,n) for n in ('z.mp4','a.mp4','m.mp4')]
 w.sort_box.setCurrentIndex(DEFAULT_SORT)
 for work in (0,1):
  w.choose_work(work)
  for display in (0,1,2):
   w.choose_display(display);w.sort_box.setCurrentIndex(DEFAULT_SORT)
   wait_until(app,lambda:not w.proxy.busy)
   ids=[w.proxy.index(n,0).data(Qt.ItemDataRole.UserRole) for n in range(w.proxy.rowCount())]
   assert ids==[a.id for a in assets]
   for n,key in enumerate(ids):assert w.model.ids[w.proxy.mapToSource(w.proxy.index(n,0)).row()]==key
 w.choose_work(0);w.sort_box.setCurrentIndex(1);w.choose_work(1)
 assert w.sort_box.currentIndex()==DEFAULT_SORT
 w.choose_work(0);assert w.sort_box.currentIndex()==1


def test_legacy_ties_are_stable_after_sqlite_replace(app,tmp_path):
 from dataclasses import asdict
 r=Repository(tmp_path/'ties')
 for key in ('first','second','third'):
  a=MediaAsset(str(tmp_path/(key+'.txt')),1,1,id=key,kind='other',imported=42)
  r.save('asset',key,asdict(a))
 s=Workbench(r,False);assert list(s.assets)==['first','second','third']
 assert {a.imported for a in s.assets.values()}=={42}
 assert len(r.all('asset_order')[0]['ids'])==3
 s.save('asset',s.assets['first']);r.close()
 r=Repository(tmp_path/'ties')
 try:assert list(Workbench(r,False).assets)==['first','second','third']
 finally:r.close()
