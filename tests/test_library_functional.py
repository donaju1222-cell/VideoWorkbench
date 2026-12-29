"""Restored product contracts: useful preflight checks without lifetime FS locks."""
from test_library_product import library,app,wait,imported
from pathlib import Path
from copy import deepcopy
import os,pytest
from video_workbench.domain.models import MediaAsset
from video_workbench.infrastructure.source_read import SourceRead,validate_identity
from video_workbench.adapters.file_operations import FileOperationService
from video_workbench.application.auto_configs import DAILY,SHARED

def test_cached_hardlink_read_is_not_globally_forbidden(library):
    _,_,s,_,root,files=library
    a=s.add(MediaAsset.from_path(str(files[0])));alias=root/'alias.txt';os.link(files[0],alias)
    with s.source_read(a,'test'):assert alias.read_bytes()==files[0].read_bytes()

@pytest.mark.parametrize('shared',[False,True])
def test_quality_and_shared_use_current_identity(library,shared):
    app,repo,s,bg,root,files=library;p=root/'source.mp4';p.write_bytes(b'private fixture');a=s.add(MediaAsset.from_path(str(p)))
    cfg=deepcopy(SHARED if shared else DAILY);b=s.workflow.create('private',[a.id],cfg)
    if shared:s.workflow.set_references(b,[a.id])
    r=s.workflow.submit(b);assert r['added']==1,r
    j=s.jobs[-1];assert j.config['_read_identity']==a.identity and j.asset_id==a.id
    assert j.config['_backend']==('ab-shared-v1' if shared else 'ab-auto-v1')
    wait(app,lambda:not s.families.busy)
    if shared:
        frozen=s.encoding.shared.get(j.config['_shared_id']) if hasattr(s,'encoding') else repo.all('shared_search')[0]
        assert frozen['frozen']['members'][0]['read_identity']==a.identity

def test_final_shell_check_rejects_changed_file_without_mutation(library):
    _,_,s,_,root,files=library;p=files[0];a=s.add(MediaAsset.from_path(str(p)));replacement=p.with_suffix('.new');replacement.write_bytes(p.read_bytes());st=p.stat();os.utime(replacement,ns=(st.st_atime_ns,st.st_mtime_ns));replacement.replace(p)
    with pytest.raises(ValueError,match='文件已变化'):
        FileOperationService().execute('rename',str(p),str(root/'should-not-exist.txt'),expected_identity=a.identity)
    assert p.is_file() and not (root/'should-not-exist.txt').exists()

def test_batch_deactivation_keeps_other_active_records_and_history(library):
    app,repo,s,bg,root,files=library;imported(library,[root]);ids=list(s.assets);before=repo.connection.execute('select count(*) from files').fetchone()[0]
    ticket=repo.atomic([('library_deactivate_batch','test',ids[:10])]);wait(app,ticket.done.is_set);assert not ticket.error
    assert len(repo.all('asset'))==len(ids)-10 and repo.connection.execute('select count(*) from files').fetchone()[0]==before

def test_batch_deactivation_failure_rolls_back_all_members(library):
    app,repo,s,bg,root,files=library;imported(library,[root]);ids=list(s.assets)
    repo.connection.execute("CREATE TRIGGER fail_clear BEFORE DELETE ON active_files WHEN old.id='"+ids[1]+"' BEGIN SELECT RAISE(ABORT,'private injected failure'); END");repo.connection.commit()
    ticket=repo.atomic([('library_deactivate_batch','test',ids)]);wait(app,ticket.done.is_set);assert ticket.error
    assert len(repo.all('asset'))==len(ids)
