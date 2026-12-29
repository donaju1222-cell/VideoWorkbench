from pathlib import Path
from threading import Event
from typing import Callable, Iterable
import os
import subprocess
from video_workbench.domain.models import normalize

VIDEO = {'.mp4', '.mkv', '.mov', '.avi', '.webm', '.m4v', '.ts', '.mts', '.wmv', '.flv', '.mpeg', '.mpg'}
AUDIO = {'.aac', '.m4a', '.wav', '.flac', '.mp3', '.ac3', '.opus', '.ogg'}
SUBTITLE = {'.srt', '.ass', '.ssa', '.vtt', '.sub', '.idx'}
MEDIA = VIDEO | AUDIO | SUBTITLE

def within(path: str, root: str) -> bool:
    try:
        return os.path.commonpath([normalize(path), normalize(root)]) == normalize(root)
    except ValueError:
        return False

class NativeDiscovery:
    def __init__(self, excluded: list[str] = (), all_files: bool = False, directory_excluded: list[str] = ()):
        self.all_files = all_files
        self.excluded = [normalize(p) for p in excluded if p]
        # Output trees are excluded from recursive discovery, not explicit file selection.
        # Cache/application data remain hard exclusions even for explicitly selected files.
        self.directory_excluded = [normalize(p) for p in directory_excluded if p]

    def discover(self, roots: list[str], cancel: Event, error: Callable[[str], None]) -> Iterable[str]:
        seen = set()
        explicit = {normalize(p) for p in roots}
        stack = list(reversed(roots))
        while stack and not cancel.is_set():
            raw = stack.pop()
            try:
                p = Path(raw)
                if p.is_symlink() or (hasattr(p, 'is_junction') and p.is_junction()):
                    if normalize(raw) in explicit:error(f'跳过链接路径：{raw}')
                    continue
                path = normalize(raw)
                if path in seen:
                    if path in explicit:error(f'跳过同一扫描中的重复路径：{raw}')
                    continue
                if any(within(path, x) for x in self.excluded):
                    if path in explicit:error(f'跳过应用数据或缓存目录内的路径：{raw}')
                    continue
                if any(within(path, x) for x in self.directory_excluded) and not (path in explicit and p.is_file()):
                    if path in explicit:error(f'跳过导出目录的递归扫描：{raw}；如需导入已完成结果，请使用添加文件选择具体文件')
                    continue
                seen.add(path)
                if p.is_file():
                    if self.all_files or p.suffix.lower() in MEDIA:
                        yield path
                elif p.is_dir():
                    with os.scandir(path) as entries:
                        for entry in entries:
                            if cancel.is_set():
                                break
                            if not entry.is_symlink() and not (getattr(entry.stat(follow_symlinks=False), 'st_file_attributes', 0) & 0x400):
                                stack.append(entry.path)
                else:
                    error(f'路径不可用：{raw}')
            except OSError as exc:
                error(f'{raw}: {exc}')

class EverythingDiscovery:
    """ES IPC adapter; only query roots explicitly confirmed indexed in settings."""
    def __init__(self, executable: str, indexed_roots: list[str], fallback: NativeDiscovery):
        self.executable, self.indexed_roots, self.fallback = executable, indexed_roots, fallback

    def discover(self, roots: list[str], cancel: Event, error: Callable[[str], None]) -> Iterable[str]:
        for root in roots:
            if cancel.is_set():
                return
            try:
                if not Path(root).is_dir() or not any(within(root, x) for x in self.indexed_roots):
                    raise RuntimeError('目标目录未确认已索引')
                result = subprocess.run([self.executable, '-utf8', '-timeout', '3000', '-path', normalize(root)], capture_output=True, timeout=6, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
                if result.returncode:
                    raise RuntimeError(f'Everything IPC error {result.returncode}')
                paths = result.stdout.decode('utf-8-sig').splitlines()
                if not paths:
                    raise RuntimeError('索引返回空结果，改用原生扫描确认')
                seen = set()
                for path in paths:
                    if cancel.is_set():
                        return
                    if not within(path, root) or any(within(path, x) for x in [*self.fallback.excluded,*self.fallback.directory_excluded]):
                        continue
                    p = Path(path)
                    if any(x.is_symlink() or (hasattr(x, 'is_junction') and x.is_junction()) for x in [p, *p.parents]):
                        continue
                    key = normalize(path)
                    if key not in seen and p.is_file() and (self.fallback.all_files or p.suffix.lower() in MEDIA):
                        seen.add(key)
                        yield key
            except (OSError, RuntimeError, subprocess.SubprocessError, UnicodeError) as exc:
                error(f'Everything 回退原生扫描：{exc}')
                yield from self.fallback.discover([root], cancel, error)
