from pathlib import Path
import os,json,sqlite3,queue,threading,time

def data_directory(channel='dev',base=None):
    if channel not in ('dev','release'):raise ValueError('Unknown channel')
    return (base or Path(os.environ.get('LOCALAPPDATA',Path.home()))) / ('VideoWorkbenchDev' if channel=='dev' else 'VideoWorkbench')

class AtomicWrite:
    def __init__(self,ops):self.ops=ops;self.done=threading.Event();self.error=None

class Repository:
    """One ordered writer; JSON snapshots are immutable across the thread boundary."""
    def __init__(self,directory:Path):
        directory.mkdir(parents=True,exist_ok=True)
        from video_workbench.infrastructure.workspace_lease import WorkspaceLease
        self.lease=WorkspaceLease(directory)
        self.directory=directory;self.path=directory/'workspace.sqlite3'
        self.connection=sqlite3.connect(self.path);self.error=None;self.metrics={'writes':0,'write_seconds':0.0,'sql_seconds':0.0,'commit_seconds':0.0}
        version=self.connection.execute('PRAGMA user_version').fetchone()[0]
        if version>2:raise RuntimeError('数据库版本高于应用版本，请使用新版本程序')
        if version==1:
            backup=sqlite3.connect(directory/'workspace.v1-backup.sqlite3');self.connection.backup(backup);backup.close()
        self.connection.execute('PRAGMA journal_mode=WAL')
        with self.connection:
            self.connection.execute('CREATE TABLE IF NOT EXISTS records(kind TEXT,id TEXT,data TEXT NOT NULL,PRIMARY KEY(kind,id))')
            self.connection.execute('PRAGMA user_version=2')
        self.operations=queue.Queue();self.writer=threading.Thread(target=self._write,daemon=True);self.writer.start()
    def _write(self):
        con=sqlite3.connect(self.path);con.execute('PRAGMA synchronous=NORMAL')
        empty=object();pending=empty
        while True:
            op=self.operations.get() if pending is empty else pending;pending=empty
            if isinstance(op,AtomicWrite):
                start=time.perf_counter();sql_end=None
                try:
                    if self.error:raise RuntimeError(self.error)
                    with con:
                        for kind,key,data in op.ops:
                            self._apply(con,kind,key,data)
                        sql_end=time.perf_counter()
                except Exception as exc:op.error=str(exc)
                finally:
                    end=time.perf_counter();self.metrics['writes']+=len(op.ops);self.metrics['write_seconds']+=end-start
                    if sql_end is not None:self.metrics['sql_seconds']+=sql_end-start;self.metrics['commit_seconds']+=end-sql_end
                    op.done.set();self.operations.task_done()
                continue
            if op is None:self.operations.task_done();break
            batch=[op]
            while len(batch)<200:
                try:
                    next_op=self.operations.get_nowait()
                    if next_op is None:self.operations.task_done();self.operations.put(None);break
                    if isinstance(next_op,AtomicWrite):pending=next_op;break
                    batch.append(next_op)
                except queue.Empty:break
            start=time.perf_counter();sql_end=None
            try:
                with con:
                    for kind,key,data in batch:
                        self._apply(con,kind,key,data)
                    sql_end=time.perf_counter()
            except Exception as exc:self.error=str(exc)
            finally:
                end=time.perf_counter()
                if sql_end is not None:self.metrics['sql_seconds']+=sql_end-start;self.metrics['commit_seconds']+=end-sql_end
                self.metrics['writes']+=len(batch);self.metrics['write_seconds']+=time.perf_counter()-start
                for _ in batch:self.operations.task_done()
        con.close()
    def _apply(self,con,kind,key,data):
        if data is None:con.execute('DELETE FROM records WHERE kind=? AND id=?',(kind,key))
        else:con.execute('INSERT OR REPLACE INTO records VALUES(?,?,?)',(kind,key,data))
    def atomic(self,operations):
        ticket=AtomicWrite([(kind,key,None if value is None else json.dumps(value,ensure_ascii=False)) for kind,key,value in operations]);self.operations.put(ticket);return ticket
    def save(self,kind,key,data):self.operations.put((kind,key,json.dumps(data,ensure_ascii=False)))
    def delete(self,kind,key):self.operations.put((kind,key,None))
    def flush(self):
        self.operations.join()
        if self.error:raise RuntimeError('数据库写入失败：'+self.error)
    def all(self,kind):
        self.flush()
        return [json.loads(x[0]) for x in self.connection.execute('SELECT data FROM records WHERE kind=? ORDER BY rowid',(kind,))]
    def close(self):
        try:self.flush()
        finally:
            self.operations.put(None);self.writer.join();self.connection.close();self.lease.close()
