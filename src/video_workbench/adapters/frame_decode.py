"""Windowed FFmpeg frame decoding. No Qt, player, database or output video."""
from dataclasses import dataclass
from fractions import Fraction
from concurrent.futures import CancelledError
import json,math,re,struct,subprocess,time
from video_workbench.adapters.video_geometry import display_geometry

class NoFrames(ValueError):pass
class NoNeighbor(ValueError):pass

@dataclass(frozen=True)
class Locator:
    pts:int
    time_base:Fraction
    window_index:int
    stream_index:int
    window_start:Fraction=Fraction(0)
    @property
    def seconds(self):return self.pts*self.time_base

@dataclass(frozen=True)
class DecodedFrame:
    locator:Locator
    pixels:bytes

class Processes:
    """Only this task's children; Windows closes Job on abnormal parent exit."""
    def __init__(self,cancel,timeout=25):
        import win32job
        self.cancel=cancel;self.timeout=timeout;self.started=time.monotonic();self.pids=[];self.seconds=0.;self.job=win32job.CreateJobObject(None,'')
        info=win32job.QueryInformationJobObject(self.job,win32job.JobObjectExtendedLimitInformation)
        info['BasicLimitInformation']['LimitFlags']|=win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        win32job.SetInformationJobObject(self.job,win32job.JobObjectExtendedLimitInformation,info)
    def check(self):
        if self.cancel.is_set():raise CancelledError('静态比较已取消或被新请求替代')
        if time.monotonic()-self.started>self.timeout:raise TimeoutError('静态提帧任务超时')
    def run(self,args,max_bytes=160*1024**2):
        import win32job,win32api,win32con
        self.check();start=time.monotonic();p=subprocess.Popen([str(a) for a in args],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW);self.pids.append(p.pid)
        try:
            handle=win32api.OpenProcess(win32con.PROCESS_SET_QUOTA|win32con.PROCESS_TERMINATE,False,p.pid)
            try:win32job.AssignProcessToJobObject(self.job,handle)
            finally:handle.Close()
            while True:
                self.check()
                if time.monotonic()-start>self.timeout:raise TimeoutError('静态提帧子进程超时')
                try:stdout,stderr=p.communicate(timeout=.05);break
                except subprocess.TimeoutExpired:pass
            if len(stdout)>max_bytes:raise ValueError('解码数据超出任务预算')
            if p.returncode:raise RuntimeError(stderr.decode('utf8','replace')[-1200:])
            return stdout,stderr.decode('utf8','replace')
        finally:
            if p.poll() is None:
                p.terminate()
                try:p.wait(timeout=1)
                except subprocess.TimeoutExpired:p.kill();p.wait(timeout=2)
            p.stdout.close();p.stderr.close();self.seconds+=time.monotonic()-start
    def close(self):
        if self.job:self.job.Close();self.job=None

class FrameDecoder:
    def __init__(self,ffmpeg,ffprobe,processes,max_pixels=40_000_000):
        self.ffmpeg=ffmpeg;self.ffprobe=ffprobe;self.processes=processes;self.max_pixels=max_pixels
    def probe(self,path,stream_index=None):
        raw,_=self.processes.run([self.ffprobe,'-v','error','-show_streams','-show_format','-of','json',path],4*1024**2);info=json.loads(raw)
        videos=[s for s in info['streams'] if s.get('codec_type')=='video' and not s.get('disposition',{}).get('attached_pic')]
        if stream_index is None:
            if len(videos)!=1:raise ValueError('需要明确的视频流索引')
            stream=videos[0]
        else:stream=next((s for s in videos if s['index']==stream_index),None)
        if not stream:raise ValueError('指定视频流不存在')
        if stream['width']*stream['height']>self.max_pixels:raise ValueError('视频帧像素数超出任务预算')
        geometry=display_geometry(stream)
        if min(geometry[:2])<=0:raise ValueError('无效显示几何')
        if 'start_time' not in stream:raise ValueError('缺少视频展示起点，拒绝猜测时间轴')
        duration=stream.get('duration',info.get('format',{}).get('duration'))
        if duration is None:raise ValueError('缺少有效时长')
        return {'path':str(path),'stream':stream,'start':Fraction(stream['start_time']),'duration':Fraction(duration),'geometry':geometry}
    def _decode(self,media,begin,end,selection,full=False):
        # Input seek decodes from a preceding keyframe; copyts retains actual source PTS.
        start=media['start'];finish=start+media['duration'];begin=max(start,Fraction(begin));end=min(finish,Fraction(end))
        if end<=begin:raise ValueError('请求帧窗口超出有效区间')
        vf=selection+(',' if selection else '')+('showinfo' if full else 'scale=90:160,setsar=1,format=gray,showinfo')
        args=[self.ffmpeg,'-hide_banner','-nostdin','-v','info','-threads','2','-copyts','-seek_timestamp','1','-ss',f'{float(begin):.9f}','-t',f'{float(end-begin)+.1:.9f}','-i',media['path'],'-map',f"0:{media['stream']['index']}",'-an','-sn','-vf',vf,'-frames:v','1' if full else '129','-fps_mode','passthrough']
        args+=['-f','image2pipe','-vcodec','png','pipe:1'] if full else ['-f','rawvideo','pipe:1']
        raw,log=self.processes.run(args,160*1024**2 if full else 129*90*160)
        bases=re.findall(r'config in time_base:\s*(\d+/\d+)',log)
        records=re.findall(r'\bn:\s*(\d+)\s+pts:\s*(-?\d+)\s+pts_time:',log)
        if not bases:raise ValueError('缺少解码时间基')
        if not records:raise NoFrames('窗口未解码到真实显示帧')
        base=Fraction(bases[0]);locators=[Locator(int(pts),base,int(n),media['stream']['index'],begin) for n,pts in records]
        if any(b.seconds<=a.seconds for a,b in zip(locators,locators[1:])):raise ValueError('重复或非单调显示PTS，当前不支持精确定位')
        if full:
            if len(locators)!=1 or raw[:8]!=b'\x89PNG\r\n\x1a\n':raise ValueError('未取得单张完整PNG帧')
            width,height=struct.unpack('>II',raw[16:24])
            if width*height>self.max_pixels:raise ValueError('实际帧超过预算')
            return DecodedFrame(locators[0],raw),(width,height)
        if len(locators)>=129:raise ValueError('候选帧数超出128帧预算；未截断后冒充完整窗口')
        if len(raw)!=len(locators)*90*160:raise ValueError('解码帧与PTS数量不一致')
        return [DecodedFrame(loc,raw[i*14400:(i+1)*14400]) for i,loc in enumerate(locators)]
    def window(self,media,begin,end):
        begin=Fraction(begin);end=Fraction(end)
        if end-begin>2:raise ValueError('不允许隐式扫描全片；窗口上限2秒')
        return self._decode(media,begin,end,f'select=between(t\\,{float(begin):.9f}\\,{float(end):.9f})')
    def full(self,media,locator):
        begin=max(media['start'],locator.seconds-Fraction(1,10));end=min(media['start']+media['duration'],locator.seconds+Fraction(1,10))
        frame,dimensions=self._decode(media,begin,end,f'select=eq(pts\\,{locator.pts})',True)
        # Exact rational identity, rather than trusting -ss, rounded n/fps or PNG ordering.
        if frame.locator.seconds!=locator.seconds:raise ValueError('高清解码PTS与候选定位不一致')
        return DecodedFrame(locator,frame.pixels),dimensions
    def displayed(self,media,wanted,begin,end):
        # Only this explicit display-selection mode broadens its lookback; matching radius is unchanged.
        epsilon=Fraction(1,1000000)
        for span in (Fraction(1,10),Fraction(1,2),Fraction(2)):
            stop=min(end,wanted+epsilon)
            try:frames=self.window(media,max(begin,stop-span),stop)
            except NoFrames:continue
            valid=[f for f in frames if begin<=f.locator.seconds<end and f.locator.seconds<=wanted+epsilon]
            if valid:return max(valid,key=lambda f:f.locator.seconds)
        raise NoFrames('2秒回看范围内无法确定当前显示帧')
    def neighbor(self,media,locator,direction,begin=None,end=None):
        if direction not in (-1,1):raise ValueError('direction must be -1 or 1')
        begin=media['start'] if begin is None else begin
        end=media['start']+media['duration'] if end is None else end
        for span in (Fraction(1,5),Fraction(4,5),Fraction(2)):
            lo=max(begin,locator.seconds-span) if direction<0 else max(begin,locator.seconds)
            hi=min(end,locator.seconds+span) if direction>0 else min(end,locator.seconds)
            if hi<=lo:break
            try:frames=self.window(media,lo,hi)
            except NoFrames:continue
            valid=[f.locator for f in frames if begin<=f.locator.seconds<end and (f.locator.seconds-locator.seconds)*direction>0]
            if valid:return min(valid,key=lambda f:abs(f.seconds-locator.seconds))
            if (direction<0 and lo==begin) or (direction>0 and hi==end):break
        raise NoNeighbor('已到有效范围边界，或2秒内没有可定位的相邻显示帧')
