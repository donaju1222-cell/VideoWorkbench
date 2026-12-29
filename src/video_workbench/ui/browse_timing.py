"""Opt-in per-request timing; no filenames, IDs, media or database content."""
import json,sys,threading
from collections import deque
from pathlib import Path
from time import perf_counter,thread_time
from PySide6.QtCore import QObject,QTimer
from video_workbench.infrastructure.lifecycle import BoundedLog


class BrowseTiming(QObject):
    def __init__(self,window):
        super().__init__(window);self.window=window;self.pending={};self.last=perf_counter();self.last_cpu=thread_time()
        self.samples=deque(maxlen=16);self.stopped=threading.Event();self.main_thread=threading.get_ident()
        self.watcher=threading.Thread(target=self.watch,name='BrowseTiming',daemon=True);self.watcher.start()
        self.log=BoundedLog(window.s.repo.directory/'browse-performance.jsonl',256*1024)
        self.timer=QTimer(self);self.timer.setInterval(10);self.timer.timeout.connect(self.tick);self.timer.start()
        from PySide6.QtWidgets import QApplication
        QApplication.instance().aboutToQuit.connect(self.close)
        for proxy in (window.wall_proxy,window.list_proxy,window.screening.proxy):
            proxy.busy_changed.connect(lambda busy,p=proxy:self.changed(p,busy))
            if proxy.busy:self.changed(proxy,True)

    def tick(self):
        now=perf_counter();previous=self.last;self.last=now;cpu=thread_time();cpu_ms=(cpu-self.last_cpu)*1000;self.last_cpu=cpu
        if now-previous>.25:
            samples=list(self.samples);self.samples.clear()
            self.record({'event':'gui-heartbeat-gap','gap_ms':(now-previous)*1000,'main_cpu_ms':cpu_ms,'pending_requests':len(self.pending),'python_samples':samples})
        for stats in self.pending.values():stats['max_heartbeat_gap_ms']=max(stats['max_heartbeat_gap_ms'],(now-max(previous,stats['started']))*1000)

    def changed(self,proxy,busy):
        if busy:
            self.pending[proxy]={'started':perf_counter(),'max_heartbeat_gap_ms':0}
            return
        stats=self.pending.pop(proxy,None)
        if stats is None:return
        now=perf_counter();stats['max_heartbeat_gap_ms']=max(stats['max_heartbeat_gap_ms'],(now-max(self.last,stats['started']))*1000)
        stats.update(event='browse-settled',elapsed_ms=(now-stats.pop('started'))*1000,assets=len(self.window.s.assets),rows=proxy.rowCount(),request=proxy._generation,active=proxy is self.window.proxy)
        self.record(stats)

    def record(self,stats):
        try:self.log.write((json.dumps(stats)+'\n').encode('utf8'))
        except OSError:self.close()

    def watch(self):
        # Opt-in, bounded, no Qt calls or file writes from this diagnostic thread.
        while not self.stopped.wait(.25):
            if perf_counter()-self.last<.25:continue
            frame=sys._current_frames().get(self.main_thread);stack=[]
            while frame and len(stack)<10:
                stack.append([Path(frame.f_code.co_filename).name,frame.f_code.co_name,frame.f_lineno]);frame=frame.f_back
            self.samples.append(stack)

    def close(self):
        self.timer.stop();self.pending.clear();self.stopped.set()
        if self.watcher is not threading.current_thread():self.watcher.join(.3)
