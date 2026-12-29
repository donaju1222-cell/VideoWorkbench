"""Review/static role and relative-time adapter tests without media changes."""
from types import SimpleNamespace
import pytest
from video_workbench.ui.review_static import labels_for,build_request,ReviewStatic

@pytest.mark.parametrize('parents,expected',[((None,'a'),('左侧父版本','右侧子版本')),(('b',None),('左侧子版本','右侧父版本')),(('p','p'),('左侧同父版本','右侧同父版本')),((None,None),('左侧版本 A','右侧版本 B'))])
def test_labels_do_not_guess_from_screen_position(parents,expected):
    labels,note=labels_for([{'id':'a','parent_version_id':parents[0]},{'id':'b','parent_version_id':parents[1]}])
    assert labels==expected and note

def snap(tmp_path,monkeypatch):
    from video_workbench.application.families import file_identity
    versions=[]
    for key in ('a','b'):
        p=tmp_path/(key+'.test');p.write_bytes(b'test');versions.append({'id':key,'path':str(p),'identity':file_identity(p)})
    return {'versions':versions,'infos':[{'duration':9,'streams':[{'codec_type':'video','index':0,'start_time':'5.25','duration':'8'}]},{'duration':9,'streams':[{'codec_type':'video','index':2,'start_time':'0.18','duration':'8.5'}]}],'duration':8.25,'position':.5,'context_token':'frozen-review'}

def test_distinct_presentation_origins_are_not_copied_into_relative_offsets(tmp_path,monkeypatch):
    s=snap(tmp_path,monkeypatch);request=build_request(s)
    assert request.position==.5 and request.reference_start==request.target_start==0
    assert request.reference_end==request.target_end==8
    assert request.reference.stable_id=='a' and request.target.stable_id=='b' and request.target.stream_index==2
    assert not request.same_view and request.selection=='display' and request.context_token=='frozen-review'

@pytest.mark.parametrize('position',[-1,8,999,float('nan')])
def test_invalid_relative_time_is_not_clamped(tmp_path,monkeypatch,position):
    s=snap(tmp_path,monkeypatch);s['position']=position
    with pytest.raises(ValueError):build_request(s)

def test_changed_or_missing_file_refuses_snapshot(tmp_path,monkeypatch):
    s=snap(tmp_path,monkeypatch);p=tmp_path/'a.test';p.write_bytes(b'changed identity')
    with pytest.raises(ValueError):build_request(s)
    p.unlink()
    with pytest.raises(OSError):build_request(s)

def test_missing_origin_is_not_guessed(tmp_path,monkeypatch):
    s=snap(tmp_path,monkeypatch);del s['infos'][0]['streams'][0]['start_time']
    with pytest.raises(ValueError):build_request(s)


def test_finished_restores_notice_and_never_mutates_review():
    messages=[];restored=[];focus=[];adapter=object.__new__(ReviewStatic)
    dialog=SimpleNamespace(invalidated=False,identities_valid=lambda:True)
    adapter.dialog=dialog;adapter.valid=lambda _:True;adapter.restore=lambda snap:restored.append(snap)
    adapter.w=SimpleNamespace(_closed=False,_close_requested=False,compare='current-view',message=SimpleNamespace(setText=messages.append),keys=SimpleNamespace(focus_view=focus.append))
    snap={'message':'original review notice'};adapter.finished(dialog,snap)
    assert adapter.dialog is None and messages==['original review notice'] and restored==[snap] and focus==['current-view']
    adapter.valid=lambda _:False;adapter.dialog=dialog;adapter.finished(dialog,snap)
    assert len(restored)==1 and '未恢复旧播放' in messages[-1]
