from pathlib import Path
from dataclasses import asdict
import hashlib
import json
import subprocess
import time
from threading import Lock
from fractions import Fraction
from video_workbench.domain.models import MediaAsset, MediaMetadata

class MediaTools:
    def __init__(self, cache: Path, ffprobe: str = 'ffprobe', ffmpeg: str = 'ffmpeg', lifecycle=None):
        self.lifecycle=lifecycle
        self.cache, self.ffprobe, self.ffmpeg = cache, ffprobe, ffmpeg
        self.metrics={"process_calls":0,"process_seconds":0.0};self.metrics_lock=Lock()
        cache.mkdir(parents=True, exist_ok=True)

    def key(self, asset: MediaAsset) -> str:
        if asset.identity:return hashlib.sha256(json.dumps(['file-v1',asset.path,asset.identity],sort_keys=True).encode()).hexdigest()
        return hashlib.sha256(f'{asset.path}|{asset.size}|{asset.mtime}'.encode()).hexdigest()

    def run(self, args: list[str]) -> bytes:
        start=time.perf_counter()
        try:
            result = subprocess.run(args, capture_output=True, timeout=30, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except FileNotFoundError as exc:
            raise FileNotFoundError(f'分析工具不可用：{args[0]}。请在设置中心检查 FFmpeg / FFprobe 路径。') from exc
        finally:
            with self.metrics_lock:
                self.metrics['process_calls']+=1;self.metrics['process_seconds']+=time.perf_counter()-start
        if result.returncode:
            raise RuntimeError(result.stderr.decode('utf8', errors='replace')[-2000:])
        return result.stdout

    def probe(self, asset: MediaAsset, *, allow_nonvideo=False) -> MediaMetadata:
        cache = self.cache / (self.key(asset) + '.json')
        if cache.exists():
            try:
                if self.lifecycle:self.lifecycle.touch_cache(cache)
                cached=MediaMetadata(**json.loads(cache.read_text(encoding='utf8')))
                if not allow_nonvideo and cached.streams and not any(s.get('codec_type')=='video' and not s.get('disposition',{}).get('attached_pic') for s in cached.streams):raise RuntimeError('未发现视频轨道')
                return cached
            except (ValueError, TypeError):
                pass
        raw = json.loads(self.run([self.ffprobe, '-v', 'error', '-show_format', '-show_streams', '-of', 'json', asset.path]))
        streams = raw.get('streams', [])
        video = next((s for s in streams if s.get('codec_type') == 'video' and not s.get('disposition', {}).get('attached_pic')), {})
        if not video and not allow_nonvideo:
            raise RuntimeError('未发现视频轨道')
        try:
            fps = float(Fraction(video.get('avg_frame_rate', '0')))
        except (ValueError, ZeroDivisionError):
            fps = 0
        fmt = raw.get('format', {})
        primary=video or next((s for s in streams if s.get('codec_type')=='audio'),{})
        meta = MediaMetadata(float(fmt.get('duration', 0)), video.get('width', 0), video.get('height', 0), fps, primary.get('codec_name', ''), int(fmt.get('bit_rate', 0)), streams, {k: video[k] for k in ('color_space', 'color_transfer', 'color_primaries', 'pix_fmt', 'side_data_list') if k in video})
        tmp = cache.with_suffix('.tmp')
        if self.lifecycle:self.lifecycle.register(tmp,'cachetmp',parent=str(tmp.parent.resolve()),filename=tmp.name)
        tmp.write_text(json.dumps(asdict(meta)), encoding='utf8')
        tmp.replace(cache)
        if self.lifecycle:self.lifecycle.remove(tmp,confirmed=True)
        if self.lifecycle:self.lifecycle.cache(cache)
        return meta

    @staticmethod
    def near_black(image):
        from PySide6.QtCore import Qt
        if image.isNull():raise ValueError('缩略图解码失败')
        small=image.scaled(64,36,Qt.AspectRatioMode.KeepAspectRatio)
        count=small.width()*small.height();black=0;total=0
        for y in range(small.height()):
            for x in range(small.width()):
                c=small.pixelColor(x,y);luma=(54*c.red()+183*c.green()+19*c.blue())/256
                total+=luma;black+=luma<=12
        return count>0 and black/count>=.995 and total/count<6
    def thumbnail(self, asset: MediaAsset, force=False) -> str:
        from PySide6.QtGui import QImageReader
        import shutil
        output=self.cache/(self.key(asset)+'.thumb-v2.jpg')
        if output.exists() and not force:
            if QImageReader(str(output)).read().isNull():raise ValueError('缩略图缓存解码失败；可对选中素材重新生成')
            if self.lifecycle:self.lifecycle.touch_cache(output)
            return str(output)
        if shutil.disk_usage(self.cache).free<512*1024**2:raise OSError(28,'No space left on device: thumbnail cache reserve')
        metadata=asset.metadata if asset.metadata.get('duration') else asdict(self.probe(asset))
        duration=float(metadata.get('duration') or 0)
        if not duration>0:raise ValueError('无法确认有效时长，未生成封面')
        fps=float(metadata.get('fps') or 0)
        end=max(0,duration-(min(duration,1/fps+.001) if fps>0 else min(.25,duration*.1)))
        positions=list(dict.fromkeys(min(end,max(0,t)) for t in (min(duration*.15,10),duration*.5,duration*.75)))
        temp=output.with_suffix('.candidate.jpg');fallback=output.with_suffix('.fallback.jpg')
        for path in (temp,fallback):
            if self.lifecycle:self.lifecycle.register(path,'cachetmp',parent=str(path.parent.resolve()),filename=path.name)
        selected=False;first_black=False
        try:
            for position in positions:
                temp.unlink(missing_ok=True)
                self.run([self.ffmpeg,'-v','error','-nostdin','-y','-ss',str(position),'-i',asset.path,'-frames:v','1','-vf','scale=320:-2',str(temp)])
                image=QImageReader(str(temp)).read()
                if image.isNull():raise ValueError('候选缩略图提取或解码失败，未保存错误缓存')
                if not self.near_black(image):temp.replace(output);selected=True;break
                if not first_black:
                    import shutil
                    shutil.copyfile(temp,fallback);first_black=True
            if not selected:
                if not first_black:raise ValueError('无有效候选缩略图')
                # All candidates truly near black: use a real decoded frame, never a synthetic image.
                fallback.replace(output)
            if self.lifecycle:self.lifecycle.cache(output)
            return str(output)
        finally:
            for path in (temp,fallback):
                if self.lifecycle:self.lifecycle.remove(path,confirmed=True)
                else:path.unlink(missing_ok=True)
