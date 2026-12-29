"""Current-format library. Durable files, ordered directory manifests, active membership.

The parent directory may contain an old workspace: it is never opened or migrated.
The generic Repository remains the ordered JSON business-record writer.
"""
from pathlib import Path
from dataclasses import asdict
import hashlib,json,sqlite3,time,os
from contextlib import contextmanager,closing
from video_workbench.infrastructure.storage import Repository
from video_workbench.domain.models import MediaAsset,normalize


def scope_key(roots,policy):
    return hashlib.sha256(json.dumps([list(dict.fromkeys(normalize(p) for p in roots)),policy],sort_keys=True).encode()).hexdigest()


class LibraryRepository(Repository):
    library=True
    def __init__(self,directory):
        # A new namespace is also the downgrade boundary: no automatic old-data reads.
        target=(Path(directory)/'library-v1').resolve()
        existing=target/'workspace.sqlite3'
        if existing.is_file() and existing.stat().st_size:
            # Reject copied legacy/non-library business data before any CREATE or migration.
            with closing(sqlite3.connect(f'{existing.as_uri()}?mode=ro',uri=True)) as check:
                tables={r[0] for r in check.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                marker=check.execute('SELECT version FROM library_format').fetchone() if 'library_format' in tables else None
                if marker and marker[0]!=1:raise ValueError('不支持的持久素材格式；未迁移或覆盖数据')
                if not marker and any(t in tables and check.execute('SELECT 1 FROM '+t+' LIMIT 1').fetchone() for t in ('records','files')):
                    raise ValueError('此目录不是当前持久素材格式；未读取业务数据或迁移，请使用新的空数据目录')
        super().__init__(target)
        with self.connection:
            self.connection.executescript("""
            CREATE TABLE IF NOT EXISTS library_format(version INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS files(id TEXT PRIMARY KEY,path TEXT NOT NULL,payload TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS files_path ON files(path);
            CREATE TABLE IF NOT EXISTS active_files(id TEXT PRIMARY KEY,ordinal REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS directories(scope TEXT PRIMARY KEY,observed REAL NOT NULL,count INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS directory_members(scope TEXT,ordinal INTEGER,id TEXT,PRIMARY KEY(scope,ordinal));
            CREATE INDEX IF NOT EXISTS directory_file ON directory_members(id);
            """)
        row=self.connection.execute('SELECT version FROM library_format').fetchone()
        if row and row[0]!=1:
            self.close();raise ValueError('不支持的持久素材格式；未迁移或覆盖数据')
        if not row:
            with self.connection:self.connection.execute('INSERT INTO library_format VALUES(1)')
        self._activation_batch=None
        self.cache_metrics={'hits':0,'misses':0,'restored':0,'observed_reuse':0,'reasons':{}}

    def _apply(self,con,kind,key,data):
        if kind=='asset':
            if data is None:con.execute('DELETE FROM active_files WHERE id=?',(key,))
            else:
                a=json.loads(data)
                con.execute('INSERT OR REPLACE INTO files VALUES(?,?,?)',(key,normalize(a['path']),data))
                con.execute('INSERT OR REPLACE INTO active_files VALUES(?,?)',(key,a['imported']))
        elif kind=='library_deactivate_batch':
            con.executemany('DELETE FROM active_files WHERE id=?',((k,) for k in json.loads(data)))
        elif kind=='library_activate':
            con.execute('INSERT OR REPLACE INTO active_files VALUES(?,?)',(key,json.loads(data)['ordinal']))
        elif kind=='library_activate_batch':
            con.executemany('INSERT OR REPLACE INTO active_files VALUES(?,?)',json.loads(data))
        elif kind=='library_snapshot':
            row=json.loads(data);ids=row['ids']
            con.execute('INSERT OR REPLACE INTO directories VALUES(?,?,?)',(key,time.time(),len(ids)))
            con.execute('DELETE FROM directory_members WHERE scope=?',(key,))
            con.executemany('INSERT INTO directory_members VALUES(?,?,?)',((key,n,k) for n,k in enumerate(ids)))
        elif kind=='library_invalidate':
            con.execute('DELETE FROM directory_members WHERE scope=?',(key,));con.execute('DELETE FROM directories WHERE scope=?',(key,))
        else:super()._apply(con,kind,key,data)

    def all(self,kind):
        if kind!='asset':return super().all(kind)
        self.flush()
        result=[]
        for key,path,payload,ordinal in self.connection.execute('SELECT f.id,f.path,f.payload,a.ordinal FROM active_files a JOIN files f ON f.id=a.id ORDER BY a.ordinal,a.rowid'):
            row=json.loads(payload);row.update(id=key,path=path,imported=ordinal);result.append(row)
        return result

    @contextmanager
    def admissions(self):
        if self._activation_batch is not None:raise RuntimeError('嵌套素材接收')
        self._activation_batch=[]
        try:yield
        finally:
            rows,self._activation_batch=self._activation_batch,None
            if rows:self.save('library_activate_batch','active',rows)
    def activate(self,a):
        if self._activation_batch is not None:self._activation_batch.append((a.id,a.imported))
        else:self.save('library_activate',a.id,{'ordinal':a.imported})
    def snapshot(self,key,ids):self.save('library_snapshot',key,{'ids':list(dict.fromkeys(ids))})
    def invalidate(self,key,reason):
        self.cache_metrics['reasons'][reason]=self.cache_metrics['reasons'].get(reason,0)+1
        self.save('library_invalidate',key,{})
        self.save('log',str(time.time_ns()),{'message':'目录清单回退扫描：'+reason,'scope':key})
    @contextmanager
    def reader(self):
        # Each import worker owns its read connection. Never share the GUI connection.
        con=sqlite3.connect(f'{self.path.as_uri()}?mode=ro',uri=True)
        try:yield con
        finally:con.close()
    def manifest(self,con,key):
        row=con.execute('SELECT observed,count FROM directories WHERE scope=?',(key,)).fetchone()
        if row is None:return None
        count=con.execute('SELECT count(*) FROM directory_members m JOIN files f ON m.id=f.id WHERE m.scope=?',(key,)).fetchone()[0]
        if count!=row[1]:raise ValueError('目录清单成员缺失')
        return {'observed':row[0],'count':count,'soft_expired':time.time()-row[0]>30*86400}
    @staticmethod
    def decoded(key,path,payload):
        row=json.loads(payload);row.update(id=key,path=path)
        a=MediaAsset(**row)
        if not isinstance(a.metadata,dict) or not isinstance(a.identity,dict):raise ValueError('文件观察字段损坏')
        # Discovery-batch ownership belongs to the old active import, never a historical listing.
        a.metadata.pop('_classification_batches',None)
        return a
    def pages(self,con,key,roots=None):
        allowed={normalize(p) for p in roots} if roots is not None else None
        cursor=con.execute('SELECT f.id,f.path,f.payload FROM directory_members m JOIN files f ON f.id=m.id WHERE m.scope=? ORDER BY m.ordinal',(key,))
        try:
            while True:
                rows=cursor.fetchmany(50)
                if not rows:break
                out=[]
                for record_id,path,payload in rows:
                    a=self.decoded(record_id,path,payload)
                    if allowed is not None:
                        parent=path
                        while parent not in allowed:
                            ancestor=os.path.dirname(parent)
                            if ancestor==parent:raise ValueError('目录清单成员超出请求范围')
                            parent=ancestor
                    if not Path(a.path).is_absolute() or not a.identity:raise ValueError('无效目录素材记录')
                    a._library_cached=True;out.append(a)
                yield out
        finally:cursor.close()
    def observe(self,con,path):
        a=MediaAsset.from_path(path)
        for record_id,observed_path,payload in con.execute('SELECT id,path,payload FROM files WHERE path=? ORDER BY rowid DESC',(normalize(path),)):
            try:old=self.decoded(record_id,observed_path,payload)
            except (ValueError,TypeError):continue
            if a.identity and old.identity==a.identity:
                old._library_cached=True;old._observed_now=True
                if old.status=='源文件离线':old.status='分析完成' if old.metadata else '待分析';old.error=''
                self.cache_metrics['observed_reuse']+=1;return old
        return a
