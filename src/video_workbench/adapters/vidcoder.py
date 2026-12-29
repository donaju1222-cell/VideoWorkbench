"""Local dependency discovery and asynchronous calls to the complete VidCoder host."""
import hashlib, json, os, subprocess, sys, uuid, threading, time
from video_workbench.infrastructure.lifecycle import BoundedLog
from pathlib import Path
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal


def tool_root():
    return Path(sys.executable).parent/'tools' if getattr(sys,'frozen',False) else Path(__file__).resolve().parents[3]/'tools'


def tool(name, workspace=None):
    names={'vidcoder':'vidcoder-taskflow-delivery/VidCoder.exe','mpv':'mpv/mpv.exe','ab_av1':'ab-av1.exe','ffmpeg':'ffmpeg.exe','ffprobe':'ffprobe.exe'}
    value=workspace.settings.ui_preferences.get(name,'') if workspace else ''
    path=Path(value) if value else tool_root()/names[name]
    return str(path) if path.is_file() else ''


class Reply(QObject):
    done=Signal(object)


class Call(QRunnable):
    def __init__(self,fn):super().__init__();self.fn=fn;self.signals=Reply()
    def run(self):
        try:r=self.fn()
        except Exception as exc:
            import traceback
            r={'error':str(exc),'traceback':traceback.format_exc()}
        try:self.signals.done.emit(r)
        except RuntimeError:pass  # Qt receiver already destroyed during application shutdown; work is finished.


class HostClient(QObject):
    def __init__(self,s,parent=None):
        super().__init__(parent);self.s=s;self.root=s.repo.directory/'vidcoder-host';self.ipc=self.root/'ipc';self.ipc.mkdir(parents=True,exist_ok=True)
        self.pool=QThreadPool(self);self.pool.setMaxThreadCount(1);self.calls=[];self.host=None;self.logs=[];self.protocol=None
        self.env=os.environ.copy();self.env.update(WORKBENCH_HOST_ROOT=str(self.root.resolve()),WORKBENCH_HOST_KEY=hashlib.sha256(str(self.root.resolve()).lower().encode()).hexdigest()[:24],VIDCODER_LAB_HIDDEN='1',DOTNET_ROOT=str(tool_root()/'dotnet'),DOTNET_ROOT_X64=str(tool_root()/'dotnet'))
    def start(self):
        exe=tool('vidcoder',self.s)
        if not exe:raise RuntimeError('VidCoder 宿主缺失；检查 tools/vidcoder 或设置中的 vidcoder 路径')
        # Isolated named pipe identifies the workspace host; reconnect before starting another instance.
        import win32file
        pipe='\\\\.\\pipe\\VidCoderWorkbench.'+self.env['WORKBENCH_HOST_KEY']
        try:
            h=win32file.CreateFile(pipe,0xC0000000,0,None,3,0,None);h.Close();return
        except Exception:pass
        if self.host and self.host.poll() is None:return
        # No host connected/running here: safe to rotate the externally written errors log.
        try:BoundedLog(self.root/'host-errors.log').rotate()
        except OSError:pass
        log=BoundedLog(self.root/'process.log');self.logs.append(log)
        startup=subprocess.STARTUPINFO();startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW;startup.wShowWindow=0
        self.host=subprocess.Popen([exe],startupinfo=startup,cwd=str(Path(exe).parent),env=self.env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
        owned=self.host
        def drain():
            try:
                while True:
                    line=os.read(owned.stdout.fileno(),65536)
                    if not line:break
                    try:log.write(line)
                    except (OSError,TimeoutError):pass
            except OSError:pass
        threading.Thread(target=drain,daemon=True).start()
        def keep_hidden():
            # Only this client's isolated host PID; never touch installed VidCoder windows.
            import win32gui,win32process,ctypes
            hide_window=ctypes.WinDLL('user32',use_last_error=True).ShowWindowAsync
            hide_window.argtypes=[ctypes.c_void_p,ctypes.c_int];hide_window.restype=ctypes.c_int
            errors=BoundedLog(self.root/'host-errors.log');last_rotation=0
            while owned.poll() is None:
                if time.monotonic()-last_rotation>5:
                    try:errors.rotate()
                    except OSError:pass  # An active native writer holds a Windows sharing lock.
                    last_rotation=time.monotonic()
                def hide(hwnd,_):
                    if win32process.GetWindowThreadProcessId(hwnd)[1]==owned.pid and win32gui.IsWindowVisible(hwnd):hide_window(hwnd,0)
                win32gui.EnumWindows(hide,None);time.sleep(.2)
        threading.Thread(target=keep_hidden,daemon=True).start()
    def invoke(self,request):
        if request.get('Op')=='submit':
            if self.protocol is None:self.invoke({'Op':'catalog'})
            if 'taskflow-v2' not in (self.protocol or ''):return {'id':request.get('Id'),'state':'Failed','error':'当前连接的是旧原生宿主，拒绝新编码以保护输出路径。请等待旧任务结束并正常退出旧宿主，再启动本版本。'}
        self.start();name=uuid.uuid4().hex;req=self.ipc/(name+'.request.json');res=self.ipc/(name+'.response.json')
        for path in (req,res):self.s.lifecycle.register(path,'ipc',filename=path.name)
        req.write_text(json.dumps(request,ensure_ascii=False),encoding='utf8')
        exe=Path(tool('vidcoder',self.s)).with_name('VidCoderCLI.exe')
        for attempt,delay in enumerate((.1,.3,.6,0)):
            try:
                p=subprocess.run([str(exe),'lab',str(req),str(res)],env=self.env,cwd=exe.parent,capture_output=True,timeout=45,creationflags=subprocess.CREATE_NO_WINDOW);break
            except OSError as exc:
                # Retry only CreateProcess sharing/access failures: no child was launched.
                if getattr(exc,'winerror',None) not in (5,32,33) or attempt==3:raise
                time.sleep(delay)
        if not res.exists():raise RuntimeError('VidCoder 接口未返回结果：'+(p.stdout+p.stderr).decode('utf8','replace')[-1200:])
        result=json.loads(res.read_text(encoding='utf8'))
        if request.get('Op')=='catalog':self.protocol=result.get('version')
        if request.get('Op') in ('query','cancel') and self.protocol and 'taskflow-v2' not in self.protocol:result['legacy_host']=True
        # CLI returned and response consumed: host has completed this protocol operation.
        for path in (req,res):
            try:self.s.lifecycle.remove(path,confirmed=True)
            except Exception as exc:
                result['maintenance_warning']='IPC消费完成，但清理记录失败：'+str(exc)
                try:BoundedLog(self.root/'maintenance-errors.log').write((result['maintenance_warning']+'\n').encode())
                except OSError:pass
        return result
    def async_call(self,request,callback):self.work(lambda:self.invoke(request),callback)
    def work(self,fn,callback):
        call=Call(fn);self.calls.append(call)
        def done(result):
            try:BoundedLog(self.root/'client.log').write((json.dumps(result,ensure_ascii=False,default=str)+'\n').encode('utf8'))
            except OSError:pass
            try:callback(result)
            finally:
                if call in self.calls:self.calls.remove(call)
        call.signals.done.connect(done);self.pool.start(call)
    def close(self):
        # Queue shutdown after cancellation acknowledgements; busy host refuses shutdown safely.
        self.async_call({'Op':'shutdown'},lambda _:None)
        self.pool.waitForDone(5000)


def native_request(identity,source,destination,config,start=None,end=None):
    p=config.get('parameters',config)
    profile=p.get('native_profile')
    if not profile:raise ValueError('请先选择 VidCoder 原生预设并应用参数，旧参数不能隐式转换执行')
    return {'Op':'submit','Id':identity,'Source':str(Path(source).resolve()),'Destination':str(Path(destination).resolve()),'Preset':p.get('native_preset','Fast 1080p30'),'Profile':profile,'Picker':p.get('native_picker',{}),'Start':start,'End':end}



