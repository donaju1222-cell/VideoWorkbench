from __future__ import annotations
from dataclasses import dataclass, field, asdict
from enum import Enum
from copy import deepcopy
from pathlib import Path
import os
import uuid
import time


def uid() -> str:
    return uuid.uuid4().hex


def normalize(path: str) -> str:
    return os.path.normcase(os.path.abspath(os.path.expanduser(path)))


class PreviewState(str, Enum):
    DIRTY = '参数待应用'
    UNAVAILABLE = '压缩预览功能尚未接入'
    RENDERING = '渲染中'
    READY = '预览就绪'
    FAILED = '预览失败'


@dataclass
class MediaMetadata:
    duration: float = 0
    width: int = 0
    height: int = 0
    fps: float = 0
    codec: str = ''
    bitrate: int = 0
    streams: list = field(default_factory=list)
    color: dict = field(default_factory=dict)


@dataclass
class MediaAsset:
    path: str
    size: int
    mtime: int
    id: str = field(default_factory=uid)
    metadata: dict = field(default_factory=dict)
    thumbnail: str = ''
    status: str = '待分析'
    error: str = ''
    kind: str = 'video'
    created: float = 0
    imported: float = field(default_factory=time.time)
    identity: dict = field(default_factory=dict)

    @classmethod
    def from_path(cls, path: str) -> MediaAsset:
        p = Path(normalize(path))
        stat = p.stat()
        from video_workbench.domain.classifier import classify,is_ambiguous
        kind = classify(str(p))
        return cls(str(p), stat.st_size, stat.st_mtime_ns, kind=kind, created=stat.st_ctime, identity={'size':stat.st_size,'mtime_ns':stat.st_mtime_ns,'device':stat.st_dev,'file_id':stat.st_ino,'created_ns':stat.st_ctime_ns}, status='待分析' if kind in ('video','image') or is_ambiguous(str(p)) else '已索引')


@dataclass
class SidecarAsset:
    path: str
    kind: str
    candidates: list[str] = field(default_factory=list)
    id: str = field(default_factory=uid)


@dataclass
class Workspace:
    asset_ids: list[str] = field(default_factory=list)
    view: int = 0


@dataclass
class ScanSession:
    roots: list[str]
    id: str = field(default_factory=uid)
    discovered: int = 0
    errors: list[str] = field(default_factory=list)
    status: str = '扫描中'
    elapsed: float = 0.0


@dataclass
class FolderBatch:
    root: str
    id: str = field(default_factory=uid)
    asset_ids: list[str] = field(default_factory=list)
    selected_ids: list[str] = field(default_factory=list)
    status: str = '扫描中'
    strategy: dict = field(default_factory=lambda: {'type': 'quality', 'encoder': 'libx264', 'preset': 'medium', 'min_vmaf': 88, 'max_encoded_percent': 80})
    discovered: int = 0
    failures: int = 0
    order: int = 0


@dataclass
class SelectionState:
    current: str | None = None
    locked: str | None = None
    selected: list[str] = field(default_factory=list)

    def click(self, asset_id: str) -> None:
        self.current = asset_id
        self.locked = None if self.locked == asset_id else asset_id


def default_parameters() -> dict:
    return {'encoder': 'libx264', 'quality': 23, 'preset': 'medium',
            'resolution': '原始', 'fps': '原始', 'container': 'mp4',
            'audio': '保留', 'subtitles': '保留'}


@dataclass
class EditSession:
    asset_id: str
    draft: dict = field(default_factory=default_parameters)
    applied: dict | None = None
    version: int = 0
    preview_version: int | None = None
    preview_state: str = PreviewState.DIRTY.value
    preview_path: str = ''
    error: str = ''
    position: int = 0

    def change(self, parameters: dict) -> None:
        if self.draft != parameters:
            self.draft = deepcopy(parameters)
            self.version += 1
            self.preview_state = PreviewState.DIRTY.value
            self.preview_path = ''

    def apply(self, available: bool = False) -> int:
        self.version += 1
        self.applied = deepcopy(self.draft)
        self.preview_version = None
        self.preview_path = ''
        self.preview_state = (PreviewState.RENDERING if available else PreviewState.UNAVAILABLE).value
        return self.version

    def accept_preview(self, version: int, path: str = '', error: str = '') -> bool:
        if version != self.version or self.preview_state != PreviewState.RENDERING.value:
            return False
        self.preview_version = version
        self.preview_path = path
        self.error = error
        self.preview_state = (PreviewState.FAILED if error else PreviewState.READY).value
        return True


@dataclass
class CompressionProfile:
    name: str
    config: dict
    kind: str = 'fixed'
    id: str = field(default_factory=uid)
    default: bool = False


@dataclass
class CompressionJob:
    asset_id: str
    source: str
    config: dict
    id: str = field(default_factory=uid)
    status: str = '等待压缩引擎'
    error: str = ''
    priority: int = 0
    source_path: str = ''
    fingerprint: str = ''
    output: str = ''
    created: float = field(default_factory=time.time)
    batch_id: str = ''
    output_verified: bool = False


@dataclass
class AppSettings:
    output: str = ''
    cache: str = ''
    ffmpeg: str = 'ffmpeg'
    ffprobe: str = 'ffprobe'
    everything: str = 'es'
    indexed_roots: list[str] = field(default_factory=list)
    scan_backend: str = 'native'
    hover_delay: int = 300
    muted: bool = True
    workers: int = 2
    appearance: str = 'system'
    unattended: bool = False
    recent: list[str] = field(default_factory=list)
    ratios: dict = field(default_factory=dict)
    view: int = 0
    grid: int = 4
    batch_parameters: dict = field(default_factory=default_parameters)
    filters: dict = field(default_factory=dict)
    bottom_mode: int = 1
    ui_preferences: dict = field(default_factory=dict)
    strategy: dict = field(default_factory=lambda: {'type': 'quality', 'encoder': 'libx264', 'preset': 'medium', 'min_vmaf': 88, 'max_encoded_percent': 80})

