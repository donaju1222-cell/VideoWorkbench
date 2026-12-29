"""Reusable static frame matching; no QWidget, mpv, family, or repository dependency."""
from dataclasses import dataclass,field
from fractions import Fraction
from concurrent.futures import ThreadPoolExecutor,CancelledError
import math,threading,time,uuid
from video_workbench.adapters.frame_decode import Processes,FrameDecoder,Locator
from video_workbench.infrastructure.media_reads import reading,identity,key

@dataclass(frozen=True)
class MediaFile:
    path:str
    stable_id:str=''
    expected_identity:dict|None=None
    stream_index:int|None=None
    full_identity:dict|None=None

@dataclass(frozen=True)
class CompareRequest:
    reference:MediaFile
    target:MediaFile
    position:float
    reference_start:float=0
    target_start:float=0
    reference_end:float|None=None
    target_end:float|None=None
    search_radius:float=.35
    same_view:bool=False
    target_locator:Locator|None=None
    context_token:str=''
    selection:str='nearest'
    direction:int=0

@dataclass
class Job:
    generation:int
    cancel_event:threading.Event=field(default_factory=threading.Event)
    future:object=None
    def cancel(self):
        self.cancel_event.set()
        if self.future:self.future.cancel()


def ncc(target,candidate):
    n=len(target);sa=sum(target);sb=sum(candidate);aa=sum(x*x for x in target)-sa*sa/n;bb=sum(x*x for x in candidate)-sb*sb/n
    if min(aa,bb)<=0:return -1.
    return max(-1.,min(1.,(sum(a*b for a,b in zip(target,candidate))-sa*sb/n)/math.sqrt(aa*bb)))

class FrameCompareService:
    def __init__(self,ffmpeg,ffprobe):
        self.ffmpeg=ffmpeg;self.ffprobe=ffprobe;self.pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix='C2-frame');self.lock=threading.RLock();self.generation=0;self.job=None;self.closed=False;self.latest_result=None
    def submit(self,request):
        with self.lock:
            if self.closed:raise RuntimeError('Frame service closed')
            if self.job:self.job.cancel()
            self.generation+=1;job=Job(self.generation);self.job=job;self.latest_result=None;job.future=self.pool.submit(self._run,request,job);return job
    def _run(self,request,job):
        start=time.perf_counter();runner=Processes(job.cancel_event)
        try:
            if not all(math.isfinite(x) for x in (request.position,request.reference_start,request.target_start,request.search_radius)):raise ValueError('非有限时间参数')
            if min(request.position,request.reference_start,request.target_start)<0 or not 0<request.search_radius<=.75:raise ValueError('无效时间或搜索窗口')
            from contextlib import ExitStack
            with ExitStack() as leases:
                from video_workbench.infrastructure.source_read import SourceRead
                for spec in (request.reference,request.target):
                    if spec.full_identity is not None:leases.enter_context(SourceRead(spec.path,spec.full_identity))
                identities=leases.enter_context(reading([request.reference.path,request.target.path],'c2-'+uuid.uuid4().hex))
                for spec in (request.reference,request.target):
                    if spec.expected_identity is not None and spec.expected_identity!=identities[key(spec.path)]:raise ValueError('请求文件身份已变化')
                decoder=FrameDecoder(self.ffmpeg,self.ffprobe,runner);ref=decoder.probe(request.reference.path,request.reference.stream_index);target=decoder.probe(request.target.path,request.target.stream_index)
                probe_done=time.perf_counter()
                target_begin=target['start']+Fraction(str(request.target_start));reference_begin=ref['start']+Fraction(str(request.reference_start))
                target_end=target['start']+(Fraction(str(request.target_end)) if request.target_end is not None else target['duration'])
                reference_end=ref['start']+(Fraction(str(request.reference_end)) if request.reference_end is not None else ref['duration'])
                if not target_begin<target_end<=target['start']+target['duration'] or not reference_begin<reference_end<=ref['start']+ref['duration']:raise ValueError('无效片段边界')
                wanted=target_begin+Fraction(str(request.position))
                if wanted>=target_end:raise ValueError('目标时间超出视频范围')
                if request.selection not in ('nearest','display') or request.direction not in (-1,0,1):raise ValueError('无效选帧规则')
                locator=request.target_locator
                if locator is not None and request.target.expected_identity is None:raise ValueError('指定真实帧必须同时提供文件身份')
                if request.direction:
                    if locator is None:raise ValueError('逐帧需要当前真实帧定位')
                    locator=decoder.neighbor(target,locator,request.direction,target_begin,target_end)
                    wanted=locator.seconds
                if locator is not None:
                    candidates=decoder.window(target,max(target_begin,wanted-Fraction(1,10)),min(target_end,wanted+Fraction(1,10)))
                    selected=next((f for f in candidates if f.locator.seconds==locator.seconds and f.locator.stream_index==locator.stream_index and f.locator.seconds<target_end),None)
                    if selected is None:raise ValueError('指定帧定位不属于请求目标窗口')
                elif request.selection=='display':selected=decoder.displayed(target,wanted,target_begin,target_end)
                else:
                    candidates=decoder.window(target,max(target_begin,wanted-Fraction(1,10)),min(target_end,wanted+Fraction(1,10)))
                    candidates=[f for f in candidates if f.locator.seconds<target_end]
                    if not candidates:raise ValueError('目标合法区间内没有显示帧')
                    selected=min(candidates,key=lambda f:(abs(f.locator.seconds-wanted),f.locator.seconds))
                local=selected.locator.seconds-target['start']-Fraction(str(request.target_start))
                expected=ref['start']+Fraction(str(request.reference_start))+local
                radius=Fraction(str(request.search_radius));references=decoder.window(ref,max(reference_begin,expected-radius),min(reference_end,expected+radius))
                references=[f for f in references if f.locator.seconds<reference_end]
                if not references:raise ValueError('参考合法区间内没有候选帧')
                match_start=time.perf_counter()
                ranked=sorted([(ncc(selected.pixels,f.pixels),f) for f in references],key=lambda x:(-x[0],abs(x[1].locator.seconds-expected)))
                best,frame=ranked[0];second=ranked[1][0] if len(ranked)>1 else None;margin=best-second if second is not None else 0
                mean=sum(selected.pixels)/len(selected.pixels)
                sd=math.sqrt(sum((x-mean)**2 for x in selected.pixels)/len(selected.pixels))
                notes=['内容匹配不证明编码来源；滤镜混合或插帧不能完全排除。']
                reliable=request.same_view and best>=.985 and margin>=.003 and sd>=4
                state='high-content-match' if reliable else 'approximate' if best>=.9 else 'unreliable'
                if not request.same_view:notes.append('有效内容/裁剪关系未确认。')
                if margin<.003 or sd<4:notes.append('静止、重复或相邻帧歧义；无法唯一对应。')
                match_done=time.perf_counter()
                frames={}
                for role,media,low,spec in [('reference',ref,frame,request.reference),('target',target,selected,request.target)]:
                    full,dimensions=decoder.full(media,low.locator);dw,dh,_=media['geometry']
                    frames[role]={'identity':identities[key(spec.path)],'stable_id':spec.stable_id,'locator':full.locator,'png':full.pixels,'pixel_size':dimensions,'display_size':(dw,dh),'stream':media['stream'],'orientation_applied':True,'sar_resampled':False,'color_note':'FFmpeg default PNG RGB conversion; HDR/10bit fidelity not calibrated'}
                runner.check()
                if any(identity(p)!=value for p,value in identities.items()):raise ValueError('解码期间文件身份变化')
                result={'frames':frames,'match':{'state':state,'selection':request.selection,'best_ncc':best,'runner_up_ncc':second,'margin':margin,'delta_seconds':float(frame.locator.seconds-expected),'expected_reference_seconds':str(expected),'target_local_seconds':str(local),'notes':notes,'candidates':[{'locator':f.locator,'ncc':score} for score,f in ranked]},'context_token':request.context_token,'generation':job.generation,'seconds':time.perf_counter()-start,'process_seconds':runner.seconds,'timings':{'probe':probe_done-start,'low_decode':match_start-probe_done,'ncc_and_classification':match_done-match_start,'full_frames':time.perf_counter()-match_done},'process_ids':tuple(runner.pids)}
                with self.lock:
                    runner.check()
                    if self.closed or self.generation!=job.generation:raise CancelledError('过期比较结果')
                    self.latest_result=result
                return result
        finally:runner.close()
    def is_current(self,result):
        with self.lock:return not self.closed and self.job is not None and not self.job.cancel_event.is_set() and result['generation']==self.generation
    def close(self,wait=False):
        with self.lock:
            self.closed=True;self.generation+=1;self.latest_result=None
            if self.job:self.job.cancel()
            self.job=None
        # GUI callers use wait=False. Tests/background shutdown may explicitly wait.
        self.pool.shutdown(wait=wait,cancel_futures=True)
