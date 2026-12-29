"""Narrow queue routing tests; no real task creation or media operations."""
from types import SimpleNamespace
import pytest
from video_workbench.ui.main_window import MainWindow
from video_workbench.ui.automatic import AutoWorkspace
from video_workbench.ui.local_keys import LocalKeys
from PySide6.QtCore import Qt

class ReachedBusiness(Exception):pass

@pytest.mark.parametrize('view',[0,1,4])
def test_manual_enqueue_uses_valid_current_only(view):
    a=SimpleNamespace(id='visible',kind='video');old=SimpleNamespace(id='hidden',kind='video');calls=[];messages=[]
    def enqueue(ids,**kwargs):calls.append(ids);raise ReachedBusiness()
    w=SimpleNamespace(mode=SimpleNamespace(currentIndex=lambda:0),view_index=view,current=lambda:old,compression_asset=lambda:None,message=messages.append,s=SimpleNamespace(transient={},enqueue=enqueue))
    MainWindow.enqueue(w);assert messages and not calls
    w.compression_asset=lambda:a
    with pytest.raises(ReachedBusiness):MainWindow.enqueue(w)
    assert calls==[['visible']]

@pytest.mark.parametrize('remove,existing,expected',[(False,False,True),(False,True,False),(True,True,True),(True,False,False)])
def test_current_membership_routes_same_existing_business(remove,existing,expected):
    batch=SimpleNamespace(id='queue',asset_ids=['current'] if existing else []);a=SimpleNamespace(id='current',path='video.mp4');calls=[];done=[]
    def change(b,ids,remove=False):calls.append((b.id,ids,remove))
    def action(fn):fn(batch);return True
    w=SimpleNamespace(current_member_reason=lambda _: '',current=lambda:batch,current_asset=lambda:a,action=action,s=SimpleNamespace(workflow=SimpleNamespace(change_members=change)),member_feedback=lambda _:None,member_operation_finished=SimpleNamespace(emit=lambda *a:done.append(a)))
    assert AutoWorkspace.change_current_member(w,remove)
    assert bool(calls)==expected and done==[('current','queue')]
    if calls:assert calls==[('queue',['current'],remove)]

def test_member_rejection_does_not_emit_focus_success():
    w=SimpleNamespace(current_member_reason=lambda _:'blocked',member_feedback=lambda _:None)
    assert AutoWorkspace.change_current_member(w) is False

def test_only_two_new_keys_and_scene_claims():
    assert LocalKeys.names[Qt.Key.Key_Equal]=='=' and LocalKeys.names[Qt.Key.Key_Minus]=='-'
    for view in (0,1,4):
        w=SimpleNamespace(feature_group=0,view_index=view,mode=SimpleNamespace(currentIndex=lambda:1))
        assert MainWindow.claim_key(w,'=') and MainWindow.claim_key(w,'-')
        w.mode.currentIndex=lambda:0;assert not MainWindow.claim_key(w,'=')
    for view in (2,3):
        w=SimpleNamespace(feature_group=int(view==3),view_index=view,mode=SimpleNamespace(currentIndex=lambda:1))
        assert not MainWindow.claim_key(w,'-')


@pytest.mark.parametrize('remove',[False,True])
def test_other_active_task_preserves_existing_membership_rules(remove):
    a=SimpleNamespace(id='unsubmitted');batch=SimpleNamespace(status='等待确认')
    workflow=SimpleNamespace(data=lambda _: {},jobs=lambda _:[SimpleNamespace(asset_id='other')],busy=lambda _:True)
    w=SimpleNamespace(current=lambda:batch,current_asset=lambda:a,s=SimpleNamespace(edits=SimpleNamespace(busy=False),workflow=workflow))
    reason=AutoWorkspace.current_member_reason(w,remove)
    # Existing add permits an unsubmitted member; prepare-remove retains busy protection.
    assert bool(reason)==remove
