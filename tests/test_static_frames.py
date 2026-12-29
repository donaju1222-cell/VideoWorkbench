"""Small deterministic C2-A primitives; real media integration lives in phase-next-c2-a."""
from pathlib import Path
import pytest
from video_workbench.application.frame_match import ncc
from video_workbench.infrastructure.media_reads import reading,mutation,busy,active,ReadBusy
from video_workbench.adapters.file_operations import FileOperationService
from video_workbench.adapters.video_geometry import display_geometry

def test_ncc_handles_gain_and_flat_frames():
    a=bytes(range(100));b=bytes(2*x+10 for x in range(100))
    assert ncc(a,b)==pytest.approx(1)
    assert ncc(bytes([12])*100,bytes([12])*100)==-1

def test_reads_guard_ancestors_and_release_on_exception(tmp_path):
    p=tmp_path/'movie';p.write_bytes(b'x')
    with pytest.raises(ValueError):
        with reading([p],'test-read'):
            assert busy(tmp_path)
            with pytest.raises(ReadBusy):
                with mutation([tmp_path]):pass
            raise ValueError('decode failure')
    assert not busy(p) and 'test-read' not in active()

def test_mutation_prevents_new_reader_and_duplicate_owner_is_preserved(tmp_path):
    p=tmp_path/'movie';p.write_bytes(b'x')
    with mutation([p]):
        with pytest.raises(ReadBusy):
            with reading([p],'blocked'):pass
    with reading([p],'owner'):
        with pytest.raises(ValueError):
            with reading([p],'owner'):pass
        assert busy(p) and 'owner' in active()
    assert not busy(p)

def test_copy_remains_read_only_and_destructive_operations_are_blocked(tmp_path,monkeypatch):
    p=tmp_path/'movie';p.write_bytes(b'x');dest=tmp_path/'copy'
    backend=FileOperationService();monkeypatch.setattr(backend,'_execute',lambda *args:'backend')
    with reading([p],'copy-read'):
        assert backend.execute('copy',str(p),str(dest))=='backend'
        for operation in ('move','rename','recycle'):
            with pytest.raises(ReadBusy):backend.execute(operation,str(p),str(dest))

def test_shared_c1_display_geometry():
    assert display_geometry({'width':1920,'height':1080,'side_data_list':[{'rotation':-90}]})==(1080,1920,'transpose=clock,')
    assert display_geometry({'width':608,'height':1080,'sample_aspect_ratio':'1215:1216'})[:2]==(607.5,1080)
