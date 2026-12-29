"""Single-clock mpv comparison. All IPC writes and process waits stay off Qt thread."""
import json, subprocess, uuid, threading, time, queue
from fractions import Fraction
from pathlib import Path
from PySide6.QtCore import QObject,Signal,Qt,QEvent
from PySide6.QtWidgets import QWidget
from video_workbench.adapters.vidcoder import tool

def source_range(data):
    path=data['source']
    return f"edl://%{len(path.encode('utf8'))}%{path},{data['start']},{data['end']-data['start']}"

from video_workbench.adapters.video_geometry import display_geometry, comparison_graph


class MpvPlayback(QObject):
    started=Signal()
    mute_changed=Signal(bool)
    volume_changed=Signal(int)
    audio_observed=Signal(str,object,int)
    key_pressed=Signal(str,int)
    selection_ready=Signal(str)
    choice=Signal(str,str)
    error=Signal(str);position=Signal(float);ended=Signal();presented=Signal()
    def __init__(self,s,parent=None):
        super().__init__(parent);self.s=s;self.widget=QWidget();self.widget.setAttribute(Qt.WidgetAttribute.WA_NativeWindow);self.widget.setMinimumSize(160,100)
        self.play_when_visible=False;self.muted=False;self.volume=70;self.audio_pending={};self.audio_observed.connect(self.apply_audio_event)
        self.source_read=None
        self.proc=None;self.pipe=None;self.handle=None;self.token=0;self.want_pause=False;self.commands=None;self.initial_seek=0;self.actual_pause=None;self.last_position=None;self.eof=False;self.selection_token='';self.widget.installEventFilter(self)
    def eventFilter(self,watched,event):
        # Windows --wid may deliver clicks to the Qt native parent, not mpv's child.
        # Forward normalized coordinates; Lua uses actual OSD pixels/letterbox margins.
        if watched is self.widget:
            if event.type()==QEvent.Type.Hide:self.pause()
            elif event.type()==QEvent.Type.Show and self.play_when_visible and self.proc:self.play()
        if watched is self.widget and self.selection_token and event.type()==QEvent.Type.MouseButtonRelease and event.button()==Qt.MouseButton.LeftButton:
            p=event.position();w=self.widget.width();h=self.widget.height()
            if w>0 and h>0:self.send(['script-message','review-pointer',str(p.x()/w),str(p.y()/h),self.selection_token])
            return True
        return super().eventFilter(watched,event)
    def load_pair(self,data,path,selection=None):
        self.release();self.selection_token=selection or '';self.token+=1;token=self.token;exe=tool('mpv',self.s)
        if not exe:self.error.emit('mpv 缺失');return
        pipe=r'\\.\pipe\workbench-mpv-'+uuid.uuid4().hex;self.pipe=pipe
        try:
            left=next(x for x in data['streams'] if x.get('codec_type')=='video')
            right=next(x for x in data['external_streams'] if x.get('codec_type')=='video')
            graph=comparison_graph(left,right)
        except (KeyError,StopIteration,ValueError) as exc:
            self.error.emit('比较缺少有效方向信息，请重新生成预览：'+str(exc));return
        # EDL supplies local 0..duration timestamps and maps seeks to original start+t.
        args=[exe,'--video-rotate=no','--no-config','--pause=yes','--idle=yes','--keep-open=yes','--aid=1' if data.get('audio_side',0)==0 else '--aid=no','--mute='+('yes' if self.muted else 'no'),'--volume='+str(self.volume),'--force-window=yes','--wid='+str(int(self.widget.winId())),'--input-ipc-server='+pipe,'--external-file='+path,'--lavfi-complex='+graph,source_range(data)]
        args[-1:-1]=['--audio-file-auto=no','--audio-display=no']
        if data.get('audio_side',0)==1:
            # Track IDs assigned in main-then-external order. Never fall back to the other side.
            audios=sum(x.get('codec_type')=='audio' for x in data['streams'])
            right_audio=any(x.get('codec_type')=='audio' for x in data.get('external_streams',[]))
            args[-1:-1]=['--aid='+str(audios+1)] if right_audio else ['--aid=no']
        elif not any(x.get('codec_type')=='audio' for x in data['streams']):args[-1:-1]=['--aid=no']
        args[-1:-1]=['--script='+str(Path(__file__).with_name('review_choice.lua'))]
        if selection:
            args[-1:-1]=['--osc=no','--input-default-bindings=no','--script-opts=review_choice-pair_token='+selection]
        self.audio_pending={'mute':self.muted,'volume':self.volume}
        if self.widget.isVisible():self.started.emit()
        else:self.want_pause=True;self.play_when_visible=True
        guard=None
        try:
            qualifier=getattr(self.s,'comparison_read',None)
            guard=qualifier(data,path) if qualifier else None
            if guard is not None:guard.__enter__()
            proc=subprocess.Popen(args,creationflags=subprocess.CREATE_NO_WINDOW,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        except Exception as exc:
            if guard is not None:guard.__exit__(None,None,None)
            self.error.emit('比较来源校验/启动失败：'+str(exc));return
        self.source_read=guard;self.proc=proc;commands=queue.Queue();self.commands=commands
        def read():
            import win32file
            handle=None
            try:
                for _ in range(100):
                    if token!=self.token:return
                    try:handle=win32file.CreateFile(pipe,0xC0000000,0,None,3,0,None);break
                    except Exception:time.sleep(.05)
                if handle is None:raise RuntimeError('mpv IPC 未就绪')
                if token!=self.token:return
                self.handle=handle
                def write():
                    writer=None
                    try:
                        # Synchronous Windows pipe handles serialize reads/writes. Use a
                        # separate mpv client, with request/response on this worker only.
                        writer=win32file.CreateFile(pipe,0xC0000000,0,None,3,0,None);sequence=0;pending=b''
                        while True:
                            command=commands.get()
                            if command is None:return
                            sequence+=1
                            win32file.WriteFile(writer,(json.dumps({'command':command,'async':True,'request_id':sequence})+'\n').encode())
                            answered=False
                            while not answered:
                                pending+=win32file.ReadFile(writer,65536)[1]
                                while b'\n' in pending:
                                    line,pending=pending.split(b'\n',1);reply=json.loads(line)
                                    if reply.get('request_id')==sequence:
                                        answered=True
                                        if reply.get('error')!='success' and token==self.token:self.error.emit('mpv命令失败：'+str(reply.get('error')))
                    except Exception as exc:
                        if token==self.token:self.error.emit('mpv控制连接失败：'+str(exc))
                    finally:
                        if writer:
                            try:writer.Close()
                            except Exception:pass
                threading.Thread(target=write,daemon=True).start()
                # Observation connection never receives control writes while ReadFile is blocked.
                for command in (['observe_property',1,'time-pos'],['observe_property',2,'eof-reached'],['observe_property',3,'pause'],['observe_property',4,'mute'],['observe_property',5,'volume']):win32file.WriteFile(handle,(json.dumps({'command':command})+'\n').encode())
                commands.put(['set_property','pause',self.want_pause]);buf=b''
                while token==self.token:
                    buf+=win32file.ReadFile(handle,65536)[1]
                    while b'\n' in buf:
                        line,buf=buf.split(b'\n',1);d=json.loads(line)
                        if token!=self.token:return
                        if d.get('event')=='client-message':
                            message=d.get('args',[])
                            if len(message)==2 and message[0]=='workbench-key' and message[1] in ('1','2','Left','Right','Up','Down','Space','M','Escape','F11'):self.key_pressed.emit(message[1],token)
                            if selection and len(message)==3 and message[0]=='review-choice' and message[1] in ('left','right') and message[2]==selection:self.choice.emit(message[1],message[2])
                        if d.get('event')=='playback-restart':
                            self.presented.emit()
                            if selection:self.selection_ready.emit(selection)
                        if d.get('event')=='file-loaded' and self.initial_seek:
                            commands.put(['seek',self.initial_seek,'absolute+exact']);self.initial_seek=0
                        if d.get('event')=='property-change':
                            if d.get('name') in ('mute','volume'):self.audio_observed.emit(d['name'],d.get('data'),token)
                            if d.get('name')=='time-pos' and isinstance(d.get('data'),(int,float)):
                                if self.initial_seek:commands.put(['seek',self.initial_seek,'absolute+exact']);self.initial_seek=0
                                self.last_position=d['data'];self.position.emit(d['data'])
                            if d.get('name')=='pause':self.actual_pause=d.get('data')
                            if d.get('name')=='eof-reached':
                                self.eof=bool(d.get('data'))
                                if self.eof:self.ended.emit()
                        if d.get('error') not in (None,'success'):self.error.emit(str(d['error']))
            except Exception as exc:
                if token==self.token:self.error.emit(str(exc))
            finally:
                commands.put(None)
                if handle:
                    try:handle.Close()
                    except Exception:pass
        threading.Thread(target=read,daemon=True).start()
    def apply_audio_event(self,name,value,token):
        if token!=self.token:return
        if name in self.audio_pending:
            if value!=self.audio_pending[name]:return
            self.audio_pending.pop(name,None)
        if name=='mute' and isinstance(value,bool) and value!=self.muted:
            self.muted=value;self.mute_changed.emit(value)
        elif name=='volume' and isinstance(value,(float,int)):
            value=max(0,min(100,round(value)))
            if value!=self.volume:self.volume=value;self.volume_changed.emit(value)
    def set_muted(self,value):
        value=bool(value)
        if self.muted!=value:
            self.muted=value
            if self.proc:self.audio_pending['mute']=value
            self.send(['set_property','mute',value])
    def set_volume(self,value):
        value=max(0,min(100,int(value)))
        if self.volume!=value:
            self.volume=value
            if self.proc:self.audio_pending['volume']=value
            self.send(['set_property','volume',value])
    def send(self,command):
        if self.commands:self.commands.put(command)
    def play(self):
        if not self.widget.isVisible():self.play_when_visible=True;self.want_pause=True;self.send(['set_property','pause',True]);return
        self.play_when_visible=False
        if self.proc:self.started.emit()
        self.want_pause=False
        if self.eof:self.send(['seek',0,'absolute+exact'])
        self.send(['set_property','pause',False])
    def pause(self):self.play_when_visible=False;self.want_pause=True;self.send(['set_property','pause',True])
    def toggle(self):
        self.play() if self.want_pause else self.pause()
    def seek(self,seconds):
        if self.handle:self.send(['seek',seconds,'absolute+exact'])
        else:self.initial_seek=seconds
    def seek_relative(self,seconds):
        if self.proc and self.handle:self.send(['seek',seconds,'relative+exact'])
    def step(self):self.send(['frame-step'])
    def release(self):
        self.play_when_visible=False
        self.selection_token='';self.token+=1;proc=self.proc;commands=self.commands;self.proc=None;self.commands=None;self.handle=None;self.initial_seek=0;self.actual_pause=None;self.last_position=None;self.eof=False
        guard,self.source_read=self.source_read,None
        if not proc:
            if guard is not None:guard.__exit__(None,None,None)
            return
        if guard is not None:
            if not hasattr(self.s,'source_read_retirements'):self.s.source_read_retirements={}
            finished=threading.Event();self.s.source_read_retirements[guard]=(proc,finished)
        if commands:commands.put(['quit'])
        def retire():
            try:proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                proc.terminate()
                try:proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    if guard is not None:proc.wait()
            finally:
                if guard is not None and proc.poll() is not None:
                    guard.__exit__(None,None,None);self.s.source_read_retirements.pop(guard,None)
                elif guard is not None:
                    try:self.error.emit('比较进程未确认退出，来源读取保护继续保留')
                    except RuntimeError:pass
                if guard is not None:finished.set()
        threading.Thread(target=retire,daemon=True).start()


def reap_source_retirements(service):
    # Only recheck failed retirements after their worker has finished. No GUI wait.
    pending=getattr(service,'source_read_retirements',{})
    for guard,(proc,finished) in list(pending.items()):
        if finished.is_set() and proc.poll() is not None:
            guard.__exit__(None,None,None);pending.pop(guard,None)
