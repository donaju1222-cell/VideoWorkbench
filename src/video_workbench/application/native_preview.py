"""Completed native range encodes. No HLS producer or player synchronization loop."""
import json, subprocess, tempfile, uuid, shutil, threading, time
from pathlib import Path
from collections import OrderedDict
from copy import deepcopy
from PySide6.QtCore import QObject, Signal, QTimer
from video_workbench.adapters.vidcoder import native_request

class Preview(QObject):
    ready=Signal(str,int)
    message=Signal(str)
    invalidated=Signal()
    failed=Signal()
    def __init__(self,s,parent=None):
        super().__init__(parent);self.s=s;self.generation=0;self.identity=None;self.directory=None;self.complete=False;self.data={};self.pending=False;self.preparing=set();self.reference_process=None
        self.source_reads={};self.source_probes=set()
        self.segments=OrderedDict();self.cache_key=None;self.submitted=False;self.max_bytes=500*1024**2
        self.timer=QTimer(self);self.timer.setInterval(400);self.timer.timeout.connect(self.poll)
    def cleanup(self,directory):
        def remove_retired():
            from video_workbench.infrastructure.media_reads import busy as reading
            for attempt in range(70):
                if not Path(directory).exists():return
                if not self.s.lifecycle.used(Path(directory)) and self.s.lifecycle.remove(directory,confirmed=True):return
                if attempt>=9 and not reading(directory):return
                time.sleep(.5)
        threading.Thread(target=remove_retired,daemon=True).start()
    def release_source(self,generation):
        guard=self.source_reads.pop(generation,None)
        if guard is not None:guard.__exit__(None,None,None)
    def cancel(self,keep_cache=True):
        source_generation=self.generation;source_complete=self.complete
        cached={str(e['directory']) for e in self.segments.values()}
        self.generation+=1;self.timer.stop();self.complete=False;self.invalidated.emit();
        if self.reference_process:self.reference_process.clean();self.reference_process=None
        identity=self.identity;directory=self.directory;submitted=self.submitted;self.identity=None;self.directory=None;self.submitted=False
        if not keep_cache:
            for entry in self.segments.values():self.cleanup(entry['directory'])
            self.segments.clear();self.cache_key=None
        if keep_cache:self.trim()
        if source_complete or not identity:
            if source_generation not in self.source_probes:self.release_source(source_generation)
        if identity and str(directory) not in cached:
            if not submitted:
                if source_generation not in self.source_probes:self.release_source(source_generation)
                if directory:self.cleanup(directory)
                return
            def retired(reply):
                # Native acknowledgement precedes any cleanup; busy cancellation keeps diagnostics.
                if reply.get('state')=='Interrupted' and source_generation in self.source_reads:
                    self.message.emit('宿主中断不能证明读取结束，保留来源保护和诊断目录');return
                if reply.get('state') in ('Succeeded','Failed','Canceled','Interrupted'):
                    self.release_source(source_generation)
                    if directory and str(directory) not in self.preparing:self.cleanup(directory)
                elif reply.get('state') in ('CancelPending','Scanning','Queued','Encoding','Paused'):
                    QTimer.singleShot(500,lambda:self.s.host.async_call({'Op':'query','Id':identity},retired))
            self.s.host.async_call({'Op':'cancel','Id':identity},retired)
    def signature(self,asset,params):
        path=Path(asset.path).resolve();st=path.stat()
        result=(str(path).lower(),st.st_size,st.st_mtime_ns,json.dumps(params,sort_keys=True,ensure_ascii=False))
        lookup=getattr(self.s,'preview_identity',None);expected=lookup(asset) if lookup else None
        return result+(json.dumps(expected,sort_keys=True),) if expected is not None else result
    def valid(self,entry):
        try:
            st=Path(entry['output']).stat()
            from video_workbench.application.families import file_identity
            expected=entry['data'].get('output_identity')
            return st.st_size>0 and (st.st_size,st.st_mtime_ns)==entry['stamp'] and (expected is None or file_identity(entry['output'])==expected)
        except (OSError,ValueError):return False
    def current_valid(self,asset,params):
        try:return self.complete and self.signature(asset,params)==self.cache_key and self.identity in self.segments and self.valid(self.segments[self.identity])
        except (OSError,ValueError):return False
    def trim(self):
        while sum(e['stamp'][0] for e in self.segments.values())>self.max_bytes:
            victim=next((k for k in self.segments if k!=self.identity),None)
            if victim is None:break  # Never evict the displayed segment, even if it alone exceeds budget.
            self.cleanup(self.segments.pop(victim)['directory'])
    def start(self,asset,params,position=0):
        params=deepcopy(params)
        guard=None
        try:
            if len(self.source_reads)>=8:raise ValueError('仍有未确认退出的来源读取，请等待宿主确认')
            qualifier=getattr(self.s,'source_read',None)
            guard=qualifier(asset,'preview') if qualifier else None
            if guard is not None:guard.__enter__()
            key=self.signature(asset,params)
        except (OSError,ValueError) as exc:
            if guard is not None:guard.__exit__(None,None,None)
            self.cancel();self.error(str(exc));return
        self.cancel();self.cache_key=key
        generation=self.generation
        if guard is not None:self.source_reads[generation]=guard
        self.asset=asset;self.params=params;self.complete=False;self.pending=True
        for identity,entry in list(reversed(self.segments.items())):
            if not self.valid(entry):self.segments.pop(identity);self.cleanup(entry['directory']);continue
            if entry['key']!=key:continue
            data=entry['data']
            if data['start']<=position/1000<data['end']:
                self.identity=identity;self.directory=entry['directory'];self.output=entry['output'];self.data=deepcopy(data);self.offset=round(data['start']*1000)
                self.data['play_from']=position/1000-data['start'];self.pending=False;self.complete=True  # FIFO: revisiting does not change generation order
                self.release_source(generation);self.message.emit('复用本次会话已完成片段；无需重新编码。');self.ready.emit(str(self.output),self.offset);return
        if not params or not params.get('native_profile'):
            self.release_source(generation);self.message.emit('请先选择 VidCoder 原生预设并应用参数');self.failed.emit();return
        if params['native_profile'].get('VideoEncodeRateType')==0:
            self.message.emit('目标大小模式的短片预算不同于全片，暂不提供误导性画质预览；可正式编码，或改用固定质量/平均码率预览。');self.release_source(generation);self.failed.emit();return
        cache=self.s.repo.directory/'native-preview';cache.mkdir(exist_ok=True)
        if shutil.disk_usage(cache).free < 1024**3+256*1024**2:
            self.error('预览目录 '+str(cache)+' 所在盘空间不足（至少预留 1.25 GiB）；已阻止启动，避免原生低磁盘自动暂停。');return
        self.started=time.monotonic()
        self.directory=Path(tempfile.mkdtemp(prefix='.workbench-preview-',dir=cache));self.identity=uuid.uuid4().hex
        try:self.s.lifecycle.register(self.directory,'preview')
        except Exception as exc:self.error('生命周期登记失败，未提交编码，目录保留：'+str(exc));return
        directory=self.directory;identity=self.identity
        self.message.emit('正在扫描并编码真实片段，临时目录：'+str(directory))
        def probe():
            cmd=[self.s.settings.ffprobe,'-v','error','-show_streams','-show_format','-of','json',asset.path]
            p=subprocess.run(cmd,capture_output=True,timeout=30,creationflags=subprocess.CREATE_NO_WINDOW)
            if p.returncode:raise ValueError(p.stderr.decode('utf8','replace')[-500:])
            return json.loads(p.stdout)
        self.source_probes.add(generation)
        def probed(info):
            self.source_probes.discard(generation)
            if generation!=self.generation:self.release_source(generation);return
            if info.get('error'):self.error(info['error']);return
            duration=float(info['format']['duration']);start=max(0,min(position/1000,max(0,duration-.1)));end=min(duration,start+8)
            self.data={'source':asset.path,'start':start,'end':end,'duration':duration,'streams':info['streams']}
            self.offset=round(start*1000);self.output=directory/('preview.'+params.get('container','mp4'))
            self.submitted=True
            self.s.host.async_call(native_request(identity,asset.path,self.output,params,start,end),lambda r:self.reply(r,generation))
        self.s.host.work(probe,probed)
    def poll(self):
        if self.pending or not self.identity:return
        self.pending=True;g=self.generation
        self.s.host.async_call({'Op':'query','Id':self.identity},lambda r:self.reply(r,g))
    def error(self,text):
        self.timer.stop();self.pending=False
        if not self.submitted:self.release_source(self.generation)
        self.message.emit('预览未完成：'+text);self.failed.emit()
    def reply(self,result,g):
        if g!=self.generation:return
        self.pending=False
        state=result.get('state')
        if not state:self.error(result.get('error','宿主没有返回状态'));return
        if state=='Interrupted' and g in self.source_reads:self.error('宿主中断不能证明读取结束，保留来源保护');return
        if state in ('Failed','Canceled','Interrupted'):self.release_source(g);self.error(result.get('error') or state);return
        if state=='Uncertain':self.error(result.get('error') or state);return
        if state!='Succeeded':
            self.message.emit(('VidCoder 已暂停：请检查输出盘空间；可停止预览，不会自动强制恢复。' if state=='Paused' else 'VidCoder 真实片段：'+state)+f' · 已等待 {time.monotonic()-self.started:.1f} 秒');self.timer.start();return
        self.release_source(g)  # Native terminal acknowledgement ends source consumption.
        if not self.output.is_file() or self.output.stat().st_size==0:self.error('成功任务缺少有效输出文件');return
        self.timer.stop();self.pending=True
        output=self.output;self.preparing.add(str(output.parent))
        def probe_output():
            from video_workbench.infrastructure.media_reads import reading
            from video_workbench.application.families import file_identity
            with reading([output],'preview-verify-'+uuid.uuid4().hex):
                expected=file_identity(output)
                p=subprocess.run([self.s.settings.ffprobe,'-v','error','-show_streams','-of','json',str(output)],capture_output=True,timeout=15,creationflags=subprocess.CREATE_NO_WINDOW)
                if p.returncode:raise ValueError('预览输出方向探测失败')
                info=json.loads(p.stdout);info['_output_identity']=expected;return info
        def finished(info):
            self.preparing.discard(str(output.parent))
            if g!=self.generation:self.cleanup(output.parent);return
            if info.get('error'):self.error(info['error']);return
            if not any(x.get('codec_type')=='video' for x in info.get('streams',[])):self.error('预览输出缺少有效视频流');return
            self.data['output_identity']=info['_output_identity']
            self.data['external_streams']=info['streams']
            self.finish_output(result)
        self.s.host.work(probe_output,finished)
    def finish_output(self,result):
        self.release_source(self.generation)
        self.timer.stop();self.pending=False;self.complete=True
        self.data.update(path=str(self.output),ready_seconds=round(time.monotonic()-self.started,3),native_result=result.get('nativeResult'))
        stamp=self.output.stat();self.data['play_from']=0
        self.segments[self.identity]={'key':self.cache_key,'generated':time.time(),'directory':self.directory,'output':self.output,'data':deepcopy(self.data),'stamp':(stamp.st_size,stamp.st_mtime_ns)};self.trim()
        self.message.emit('真实片段已生成；播放器直接读取原片时间范围，静音对比。VFR、滤镜及改帧率不保证逐帧一致。')
        self.ready.emit(str(self.output),self.offset)

