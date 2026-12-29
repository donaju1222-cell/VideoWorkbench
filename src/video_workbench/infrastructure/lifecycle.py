"""Conservative ownership registry. Never scans media/output roots for garbage."""
import json, os, time, uuid, threading, shutil, hashlib
from pathlib import Path
import psutil

def reparse(path):
    try:return bool(path.lstat().st_file_attributes & 1024)
    except FileNotFoundError:return False

class RegistryLock:
    def __init__(self,manager):
        self.manager=manager;self.local=threading.RLock();self.depth=0
        import win32event
        self.handle=win32event.CreateMutex(None,False,'Local\\VideoWorkbenchLifecycle-'+hashlib.sha256(str(manager.root).lower().encode()).hexdigest())
    def __enter__(self):
        import win32event
        self.local.acquire()
        if self.depth==0:
            result=win32event.WaitForSingleObject(self.handle,5000)
            if result not in (0,128):self.local.release();raise TimeoutError('Lifecycle registry busy')
            try:
                if self.manager.file.exists():self.manager.entries=json.loads(self.manager.file.read_text(encoding='utf8'))
            except Exception:
                win32event.ReleaseMutex(self.handle);self.local.release();raise
        self.depth+=1;return self
    def __exit__(self,*args):
        import win32event
        self.depth-=1
        if not self.depth:win32event.ReleaseMutex(self.handle)
        self.local.release()

class Lifecycle:
    def __init__(self,root):
        self.root=Path(root).resolve();self.lock=threading.RLock();self.process=psutil.Process();self.owner=[os.getpid(),self.process.create_time()]
        self.file=self.root/'lifecycle.json';self.entries={};self.notes=[];self.protected_keys=set();self.lock=RegistryLock(self)
        try:
            with self.lock:pass
        except FileNotFoundError:pass
        except Exception:self.notes.append('Registry unreadable; existing data not adopted')
    def save(self):
        temp=self.root/('lifecycle-'+uuid.uuid4().hex+'.new')
        try:
            temp.write_text(json.dumps(self.entries,ensure_ascii=False),encoding='utf8')
            for attempt,delay in enumerate((.05,.15,.3,0)):
                try:temp.replace(self.file);return
                except OSError as exc:
                    if getattr(exc,'winerror',None) not in (5,32,33) or attempt==3:raise
                    time.sleep(delay)
        except Exception as exc:
            try:BoundedLog(self.root/'lifecycle-errors.log').write((json.dumps({'time':time.time(),'pid':os.getpid(),'thread':threading.get_ident(),'operation':'atomic-replace','error':str(exc)})+'\n').encode())
            except Exception:pass
            raise
        finally:
            try:temp.unlink(missing_ok=True)
            except OSError:pass
    def register(self,path,kind,**extra):
        path=Path(path).resolve();key=str(path)
        with self.lock:
            token=uuid.uuid4().hex
            entry=dict(path=key,kind=kind,owner=self.owner,token=token,state='active',time=time.time(),**extra)
            if path.is_dir():(path/'.workbench-owner.json').write_text(json.dumps({'root':str(self.root),'token':token,'kind':kind}),encoding='utf8')
            self.entries[key]=entry;self.save()
        return path
    def state(self,path,state):
        with self.lock:
            e=self.entries.get(str(Path(path).resolve()))
            if e:e['state']=state;e['time']=time.time();self.save()
    def host_active(self):
        # Pipe presence is conservative: busy/unresponsive host must also block reclamation.
        if os.name!='nt':return True
        import ctypes
        key=hashlib.sha256(str(self.root/'vidcoder-host').lower().encode()).hexdigest()[:24]
        ctypes.set_last_error(0)
        dll=ctypes.WinDLL('kernel32',use_last_error=True)
        ok=dll.WaitNamedPipeW('\\\\.\\pipe\\VidCoderWorkbench.'+key,0)
        return bool(ok) or ctypes.get_last_error()!=2
    def owner_alive(self,e):
        try:return abs(psutil.Process(e['owner'][0]).create_time()-e['owner'][1])<.01
        except psutil.NoSuchProcess:return False
        except Exception:return True
    def used(self,path):
        from video_workbench.infrastructure.media_reads import busy
        if busy(path):return True
        # Includes orphan mpv/ffmpeg/CLI/native workers. Access-denied => no deletion.
        key=str(path).lower()
        try:
            for p in psutil.process_iter(['pid','cmdline','name']):
                if p.pid==os.getpid():continue
                name=(p.info['name'] or '').lower()
                if 'vidcoderworker' in name:return True
                cmd=p.info['cmdline']
                if not cmd and name in ('mpv.exe','ffmpeg.exe','vidcoder.exe','vidcodercli.exe'):return True
                if cmd and any(key in str(arg).lower() for arg in cmd):return True
            return False
        except (psutil.Error,OSError):return True
    def safe(self,e):
        p=Path(e['path']);kind=e['kind']
        if not p.exists():return True
        if p.is_symlink() or reparse(p):return False
        if kind in ('preview','encode'):
            prefix='.workbench-preview-' if kind=='preview' else '.workbench-encode-'
            if not p.name.startswith(prefix):return False
            if kind=='preview' and p.parent!=self.root/'native-preview':return False
            if kind=='encode' and str(p.parent)!=e.get('output_root'):return False
            try:
                m=json.loads((p/'.workbench-owner.json').read_text());return m=={'root':str(self.root),'token':e['token'],'kind':kind} and not any(x.is_symlink() or reparse(x) for x in p.rglob('*'))
            except Exception:return False
        if kind=='cachetmp':return p.parent==Path(e['parent']) and p.name==e['filename'] and len(p.name.split('.')[0])==64 and p.name.endswith(('.tmp','.tmp.jpg'))
        return kind=='ipc' and p.parent==self.root/'vidcoder-host'/'ipc' and p.name==e.get('filename')
    def remove(self,path,confirmed=False):
        from video_workbench.infrastructure.media_reads import mutation,ReadBusy
        try:
            with mutation([path]):return self._remove(path,confirmed)
        except ReadBusy:return False
    def _remove(self,path,confirmed=False):
        key=str(Path(path).resolve())
        with self.lock:
            e=self.entries.get(key)
            if not e or not self.safe(e):return False
            if not confirmed and (self.owner_alive(e) or self.host_active() or self.used(Path(key))):return False
            try:
                p=Path(key)
                if p.is_dir():
                    # Preserve ownership evidence if a busy file prevents deletion.
                    for child in p.iterdir():
                        if child.name=='.workbench-owner.json':continue
                        if child.is_dir():shutil.rmtree(child)
                        else:child.unlink()
                    (p/'.workbench-owner.json').unlink();p.rmdir()
                else:p.unlink(missing_ok=True)
                self.entries.pop(key,None);self.save();return True
            except OSError:return False
    def recover(self):
        try:
            with self.lock:
                for key,e in list(self.entries.items()):
                    if e['kind'] in ('cache','log'):continue
                    if e['kind']=='encode' and e.get('state') not in ('completed','canceled'):
                        self.notes.append('Retained encoding for recovery/diagnosis: '+key);continue
                    if not self.remove(key):self.notes.append('Retained active/uncertain: '+key)
            preview=self.root/'native-preview';ipc=self.root/'vidcoder-host'/'ipc'
            unknown=sum(str(p.resolve()) not in self.entries for p in preview.glob('.workbench-preview-*')) if preview.exists() else 0
            unknown_ipc=sum(str(p.resolve()) not in self.entries for p in ipc.iterdir() if p.is_file()) if ipc.exists() else 0
            if unknown or unknown_ipc:self.notes.append(f'Unknown legacy files retained: preview directories={unknown}, IPC files={unknown_ipc}')
            self.evict_logs()
            self.notes=self.notes[-100:]
            # Human-visible bounded report, no database writes.
            (self.root/'lifecycle-status.json').write_text(json.dumps({'time':time.time(),'retained':self.notes[-100:]},ensure_ascii=False),encoding='utf8')
        except Exception:pass
    def touch_cache(self,path):
        with self.lock:
            e=self.entries.get(str(Path(path).resolve()))
            if e and e['kind']=='cache':e['time']=time.time();self.save()
    def cache(self,path):
        p=Path(path).resolve()
        if not p.is_file():return
        self.protected_keys.add(p.name.split('.')[0])
        with self.lock:
            old=self.entries.get(str(p))
            # Register only files actually created by us; arbitrary cache files are never adopted.
            if old:old.update(time=time.time(),size=p.stat().st_size,stamp=p.stat().st_mtime_ns)
            else:self.entries[str(p)]=dict(path=str(p),kind='cache',time=time.time(),parent=str(p.parent),size=p.stat().st_size,stamp=p.stat().st_mtime_ns)
            self.save()
    def evict_cache(self,max_bytes=512*1024**2,days=30):
        with self.lock:
            entries=sorted((e for e in self.entries.values() if e['kind']=='cache'),key=lambda e:e['time'],reverse=True);total=0
            for e in entries:
                p=Path(e['path'])
                if p.name.split('.')[0] in self.protected_keys:continue
                total+=e.get('size',0)
                if total<=max_bytes and time.time()-e['time']<days*86400:continue
                try:
                    if (not p.exists() or (p.stat().st_size==e['size'] and p.stat().st_mtime_ns==e.get('stamp'))) and p.parent==Path(e['parent']) and not p.is_symlink() and not reparse(p.parent) and len(p.name.split('.')[0])==64 and p.suffix in ('.jpg','.json'):
                        p.unlink(missing_ok=True);self.entries.pop(str(p),None)
                except OSError:pass
            self.save()
    def track_log(self,path):
        p=Path(path).resolve()
        if p.parent!=self.root/'encoding-logs':return
        with self.lock:
            self.entries[str(p)]={'path':str(p),'kind':'log','time':time.time(),'state':'active','owner':self.owner};self.save()
    def evict_logs(self):
        with self.lock:
            for key,e in list(self.entries.items()):
                if e['kind']!='log' or time.time()-e['time']<30*86400:continue
                if self.owner_alive(e) and e.get('state')!='closed':continue
                p=Path(key)
                if p.parent!=self.root/'encoding-logs' or self.used(p):continue
                try:
                    for f in [p]+[Path(str(p)+'.'+str(i)) for i in (1,2,3)]:
                        if not f.is_symlink():f.unlink(missing_ok=True)
                    self.entries.pop(key,None)
                except OSError:pass
            self.save()
    def periodic(self):
        def loop():
            while True:
                time.sleep(3600)
                try:self.recover();self.evict_cache();self.evict_logs()
                except Exception:pass
        threading.Thread(target=loop,daemon=True).start()

class LogLock:
    def __init__(self,path):
        import win32event
        self.handle=win32event.CreateMutex(None,False,'Local\\VideoWorkbenchLog-'+hashlib.sha256(str(path.resolve()).lower().encode()).hexdigest())
    def __enter__(self):
        import win32event
        if win32event.WaitForSingleObject(self.handle,5000) not in (0,128):raise TimeoutError('Log writer busy')
    def __exit__(self,*args):
        import win32event
        win32event.ReleaseMutex(self.handle)

class BoundedLog:
    """Single writer; rotate only its own closed handles. 2MiB x 4 files."""
    def __init__(self,path,limit=2*1024**2):self.path=Path(path);self.limit=limit;self.lock=LogLock(self.path);self.path.parent.mkdir(parents=True,exist_ok=True)
    def rotate(self,extra=0):
        with self.lock:
            if self.path.exists() and self.path.stat().st_size+extra>self.limit:
                for i in (3,2,1):
                    src=Path(str(self.path)+('.'+str(i-1) if i>1 else ''));dst=Path(str(self.path)+'.'+str(i))
                    if src.exists():os.replace(src,dst)
    def write(self,data):
        with self.lock:
            self.rotate(len(data))
            with self.path.open('ab') as f:f.write(data[-self.limit:])
    def flush(self):pass
    def close(self):pass
