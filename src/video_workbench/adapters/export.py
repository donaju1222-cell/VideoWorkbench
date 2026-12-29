"""Windows native publication. No shell overwrite flags or delete fallback."""
import ctypes
from pathlib import Path
import uuid


def publish(staged, directory, stem, suffix, receipt=None):
    move = ctypes.WinDLL('kernel32', use_last_error=True).MoveFileExW
    move.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32]
    move.restype = ctypes.c_int
    for n in range(10000):
        target = Path(directory) / (stem + (f' ({n})' if n else '') + suffix)
        if receipt:
            import json
            receipt_path,publication_id,identity=receipt
            p=Path(receipt_path);temp=p.with_suffix('.new')
            temp.write_text(json.dumps({'publication_id':publication_id,'target':str(target),'identity':identity}),encoding='utf8');temp.replace(p)
        if move(str(staged), str(target), 8):
            return str(target)
        error = ctypes.get_last_error()
        if error not in (80, 183):
            raise ctypes.WinError(error)
    raise FileExistsError('输出名称冲突过多')


def replace_original(source, result,*,expected_source=None,expected_result=None):
    from video_workbench.infrastructure.media_reads import mutation
    from video_workbench.infrastructure.source_read import validate_identity
    with mutation([source,result]):
        if expected_source:validate_identity(source,expected_source)
        if expected_result:validate_identity(result,expected_result)
        return _replace_original(source,result)

def _replace_original(source, result):
    """Explicit opt-in only. Keep the original in a unique backup directory."""
    source, result = Path(source), Path(result)
    if source.is_symlink() or result.is_symlink():raise ValueError('拒绝替换链接文件')
    if source.stat().st_nlink != 1 or result.stat().st_nlink != 1:raise ValueError('拒绝替换多重硬链接文件')
    source, result = source.resolve(), result.resolve()
    if source == result or source.suffix.lower() != result.suffix.lower():
        raise ValueError('替换要求不同文件且容器扩展名相同')
    if source.anchor != result.anchor:
        raise ValueError('原生替换要求同一卷；请先使用原目录导出')
    backup_dir = source.parent / ('.workbench-backup-' + uuid.uuid4().hex)
    backup_dir.mkdir()
    backup = backup_dir / source.name
    fn = ctypes.WinDLL('kernel32', use_last_error=True).ReplaceFileW
    fn.argtypes = [ctypes.c_wchar_p]*3 + [ctypes.c_uint32, ctypes.c_void_p, ctypes.c_void_p]
    fn.restype = ctypes.c_int
    if not fn(str(source), str(result), str(backup), 0, None, None):
        error = ctypes.get_last_error()
        raise OSError(f'Windows 替换失败 {error}；保留所有文件，请核查 {source}、{result}、{backup}')
    return str(backup)
