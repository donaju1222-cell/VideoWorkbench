import pytest
from video_workbench.adapters.compression import command
from video_workbench.domain.models import default_parameters


def test_source_and_existing_output_never_accepted(tmp_path):
    src = tmp_path / 'source.mp4'
    src.write_bytes(b'original')
    with pytest.raises(ValueError):
        command('ab-av1', src, src, default_parameters())
    assert src.read_bytes() == b'original'


def test_applied_parameter_mapping(tmp_path):
    src = tmp_path / 'source.mkv'
    src.touch()
    p = default_parameters()
    p.update(container='mkv', resolution='1280x720', fps='30', audio='移除', subtitles='移除')
    args = command('ab-av1', src, tmp_path / 'new.mkv', {'type': 'fixed', 'parameters': p})
    assert '--verify' in args and '--overwrite-input' not in args
    assert 'an' in args and 'sn' in args
    assert "scale='min(iw,1280)':'min(ih,720)':force_original_aspect_ratio=decrease:force_divisible_by=2,fps=30" in args


def test_unimplemented_size_is_not_silently_quality_mode(tmp_path):
    src = tmp_path / 'source.mkv'
    src.touch()
    with pytest.raises(ValueError, match='目标体积'):
        command('ab-av1', src, tmp_path / 'new.mkv', {'type': 'target_size', 'ratio': 50})
