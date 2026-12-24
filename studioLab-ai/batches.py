"""Resumable directory scans. The broker carries only durable item IDs."""
import base64,json,os,sys,sqlite3,time,tempfile,stat
from contextlib import closing,contextmanager
from types import SimpleNamespace
from pathlib import Path
from fastapi import HTTPException
import service as s
sys.path.append('/srv/assethub/studioLab-api')
import ingress,native,shared_original as share,provenance
ROOT=share.ROOT
FORMATS=ingress.IMAGES|ingress.VIDEO

@contextmanager
def db():
    with closing(s.connect()) as c,c:
        c.execute('PRAGMA busy_timeout=15000')
        yield c

def init():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS runs(id INTEGER PRIMARY KEY,folder TEXT,cap INTEGER,workers INTEGER,status TEXT,started REAL,ended REAL,skips INTEGER DEFAULT 0,error TEXT DEFAULT '',cut INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS dirs(id INTEGER PRIMARY KEY,run INTEGER,path TEXT,UNIQUE(run,path));
        CREATE TABLE IF NOT EXISTS items(id INTEGER PRIMARY KEY,run INTEGER,path TEXT,size INTEGER,mtime INTEGER,key TEXT,state TEXT,tries INTEGER DEFAULT 0,due REAL DEFAULT 0,ref INTEGER,error TEXT DEFAULT '',updated REAL,UNIQUE(run,path));
        CREATE INDEX IF NOT EXISTS item_state ON items(run,state,due);
        CREATE INDEX IF NOT EXISTS fingerprint ON items(path,size,mtime,state);
        CREATE INDEX IF NOT EXISTS last_path ON items(path,id);
        CREATE TABLE IF NOT EXISTS import_log(id INTEGER PRIMARY KEY,item INTEGER,at REAL,state TEXT,detail TEXT);
        CREATE INDEX IF NOT EXISTS item_log ON import_log(item);
        """)

def folder(path):
    share.check_mount()
    if not isinstance(path,str) or len(path)>1024:raise ValueError('目录无效')
    p=ROOT
    if not path:return p
    for name in path.split('/'):
        if name in ('','.','..') or any(ch in name for ch in (chr(92),':',chr(0))) or name.endswith((' ','.')):raise ValueError('请填写素材根目录下的相对路径')
        p=p/name
        if not stat.S_ISDIR(p.lstat().st_mode):raise ValueError('不可读取链接或文件')
    return p

def create(path,cap,workers,manifest=None):
    if type(cap)!=int or not 1<=cap<=10000 or type(workers)!=int or not 1<=workers<=4:raise ValueError('批量或并发数超出限制')
    if manifest is None:folder(path)
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        if c.execute("SELECT 1 FROM runs WHERE status NOT IN ('done','cancelled')").fetchone():raise ValueError('已有任务，请先完成或结束该任务')
        rid=c.execute("INSERT INTO runs(folder,cap,workers,status,started) VALUES(?,?,?,'running',?)",(path,cap,workers,time.time())).lastrowid
        if manifest is None:c.execute('INSERT INTO dirs(run,path) VALUES(?,?)',(rid,path))
        else:
            assert len(manifest)==cap
            c.executemany("INSERT INTO items(run,path,size,mtime,key,state,updated) VALUES(?,?,?,?,?,'pending',?)",[(rid,*r,time.time()) for r in manifest])
        return rid

def scan(run):
    rid=run['id']
    with db() as c:
        d=c.execute('SELECT * FROM dirs WHERE run=? ORDER BY id LIMIT 1',(rid,)).fetchone()
        left=run['cap']-c.execute('SELECT count(*) FROM items WHERE run=?',(rid,)).fetchone()[0]
    if not d:return
    path=d['path']
    files=[];dirs=[]
    with os.scandir(folder(path)) as stream:
        for entry in sorted(stream,key=lambda e:e.name):
            if entry.name.startswith('.') or entry.is_symlink():continue
            rel=(path+'/' if path else '')+entry.name
            if entry.is_dir(follow_symlinks=False):dirs.append((rid,rel))
            elif Path(rel).suffix[1:].lower() in FORMATS and entry.is_file(follow_symlinks=False):
                st=entry.stat(follow_symlinks=False)
                files.append((rel,st.st_size,st.st_mtime_ns))
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        if not c.execute("SELECT 1 FROM runs WHERE id=? AND status='running'",(rid,)).fetchone():return
        c.execute('DELETE FROM dirs WHERE id=?',(d['id'],))
        c.executemany('INSERT OR IGNORE INTO dirs(run,path) VALUES(?,?)',dirs)
        skipped=0
        for rel,size,mtime in files:
            if c.execute("SELECT 1 FROM items WHERE path=? AND size=? AND mtime=? AND state IN ('ready','duplicate','rejected') AND id=(SELECT max(id) FROM items WHERE path=?)",(rel,size,mtime,rel)).fetchone():
                skipped+=1;continue
            if not left:break
            c.execute("INSERT INTO items(run,path,size,mtime,state,updated) VALUES(?,?,?,?,'pending',?)",(rid,rel,size,mtime,time.time()))
            left-=1
        c.execute("UPDATE runs SET skips=skips+?,cut=?,error='' WHERE id=?",(skipped,int(not left),rid))
        if not left:c.execute('DELETE FROM dirs WHERE run=?',(rid,))

def mark(c,i,state,detail='',ref=None,due=0):
    now=time.time()
    c.execute('UPDATE items SET state=?,error=?,ref=coalesce(?,ref),due=?,updated=? WHERE id=?',(state,detail,ref,due,now,i))
    c.execute('INSERT INTO import_log(item,at,state,detail) VALUES(?,?,?,?)',(i,now,state,detail))

def perform(row):
    i=row['id'];p=row['path']
    # A committed catalog change may precede the SQLite checkpoint on a worker crash.
    with native.db() as c:
        c.execute("SELECT asset_id FROM changes WHERE action=%s ORDER BY seq DESC LIMIT 1",('import:'+str(i),))
        existing=c.fetchone()
        if existing:return dict(id=existing['asset_id'],status='queued')
    folder(str(Path(p).parent) if '/' in p else '')
    if row['size']>(ingress.LIMIT if Path(p).suffix[1:].lower() in ingress.VIDEO else 64*1024**2):
        raise HTTPException(413,'文件过大')
    def admit(_,body):
        with s.ev.trace(s.ROOT,-i,'admission'):
            return s.merch.check(s.ROOT,base64.b64decode(body['jpeg']),-i)
    with tempfile.TemporaryFile() as buf:
        before=(ROOT/p).lstat()
        if (before.st_size,before.st_mtime_ns)!=(row['size'],row['mtime']):raise HTTPException(409,'Source changed')
        digest,size,mtime=share.read_verified(ROOT,p,dest=buf)
        if size!=row['size'] or (ROOT/p).lstat().st_mtime_ns!=row['mtime']:raise HTTPException(409,'Source changed')
        buf.seek(0)
        src=dict(path=p,mtime=mtime,item=i,expected=row['key'],meta=provenance.provenance(ROOT,p))
        return ingress.upload(SimpleNamespace(filename=Path(p).name,file=buf),admit,src)

def handle(i):
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        row=c.execute("""SELECT i.* FROM items i JOIN runs r ON r.id=i.run WHERE i.id=? AND r.status='running'
            AND i.state IN ('pending','retry','reading') AND i.due<=?""",(i,time.time())).fetchone()
        if not row:return
        n=row['tries']+1
        mark(c,i,'reading')
        c.execute('UPDATE items SET tries=? WHERE id=?',(n,i))
    try:
        result=perform(row)
    except Exception as exc:
        reason=type(exc).__name__
        if exc.args and type(exc.args[0])==int:reason+=' ('+str(exc.args[0])+')'
        retry=n<=3
        due=time.time()+(5,20,60)[min(n-1,2)]
        state='failed'
        if isinstance(exc,s.billing.BudgetLimit):
            retry=True;due=s.billing.next_day()
        if isinstance(exc,HTTPException):
            reason=str(exc.detail)[:120]
            if '预检未通过' in reason:state='rejected'
            if exc.status_code in (413,415,422) or reason=='Source changed':retry=False
        with db() as c:
            if isinstance(exc,s.billing.BudgetLimit):c.execute('UPDATE items SET tries=tries-1 WHERE id=?',(i,))
            mark(c,i,'retry' if retry else state,reason,due=due if retry else 0)
        return
    with db() as c:
        if result['status']=='duplicate':
            mark(c,i,'duplicate',ref=result['id'])
        else:mark(c,i,'analysis',ref=result['id'])

def sync(c,rid):
    for row in c.execute("""SELECT i.*,j.status js,j.detail jd,v.status vs,v.detail vd
        FROM items i LEFT JOIN jobs j ON j.ref=i.ref LEFT JOIN vectors v ON v.ref=i.ref
        WHERE i.run=? AND i.state IN ('analysis','index')""",(rid,)).fetchall():
        a,b=row['js'],row['vs']
        state='analysis';detail=row['jd'] or ''
        if a in ('failed','stale','denied'):state='failed'
        elif a in ('done','protected'):
            state='ready' if b=='ready' else 'failed' if b in ('failed','removed','stale') else 'index'
            detail=row['vd'] or ''
        if state!=row['state'] or detail!=row['error']:mark(c,row['id'],state,detail)
    if not c.execute("SELECT 1 FROM dirs WHERE run=? UNION ALL SELECT 1 FROM items WHERE run=? AND state NOT IN ('ready','duplicate','failed','rejected') LIMIT 1",(rid,rid)).fetchone():
        c.execute("UPDATE runs SET status='done',ended=? WHERE id=? AND status='running'",(time.time(),rid))

def schedule():
    import celery_tasks as t
    with db() as c:
        run=c.execute("SELECT * FROM runs WHERE status='running'").fetchone()
        for cancelled in c.execute("SELECT DISTINCT i.run FROM items i JOIN runs r ON r.id=i.run WHERE r.status='cancelled' AND i.state IN ('analysis','index','reading','retry')").fetchall():
            old=cancelled[0]
            sync(c,old)
            for item in c.execute("SELECT id FROM items WHERE run=? AND state IN ('reading','retry')",(old,)).fetchall():
                with t.lock('import-'+str(item[0])) as free:
                    if free:mark(c,item[0],'cancelled')
        if not run:return
        rid=run['id']
        sync(c,rid)
        scanning=c.execute('SELECT 1 FROM dirs WHERE run=? LIMIT 1',(rid,)).fetchone()
        rows=c.execute("""SELECT id FROM items WHERE run=? AND state IN ('reading','pending','retry') AND due<=?
                ORDER BY state='reading' DESC,id LIMIT ?""",(rid,time.time(),run['workers'])).fetchall()
    if scanning and t.broker().set('scan:'+str(rid),1,nx=True,ex=60):t.walk.apply_async(args=[rid],queue='importer')
    for r in rows:
        i=r['id']
        with t.lock('import-'+str(i)) as acquired:
            if acquired and t.broker().set('item:'+str(i),1,nx=True,ex=60):
                t.import_one.apply_async(args=[i],queue='importer')

def walk_dirs(rid):
    deadline=time.time()+8
    while time.time()<deadline:
        with db() as c:
            run=c.execute("SELECT * FROM runs WHERE id=? AND status='running'",(rid,)).fetchone()
            if not run or not c.execute('SELECT 1 FROM dirs WHERE run=?',(rid,)).fetchone():return
        try:scan(run)
        except (OSError,ValueError) as exc:
            with db() as c:c.execute("UPDATE runs SET status='paused',error=? WHERE id=? AND status='running'",('目录读取失败 '+type(exc).__name__,rid))
            return

def action(rid,op):
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        if op in ('pause','resume','cancel'):
            state={'pause':'paused','resume':'running','cancel':'cancelled'}[op]
            c.execute("UPDATE runs SET status=?,ended=?,error='' WHERE id=? AND status IN ('paused','running')",(state,time.time() if op=='cancel' else None,rid))
            if op=='cancel':
                c.execute("UPDATE items SET state='cancelled' WHERE run=? AND state IN ('pending','retry')",(rid,))
                c.execute("DELETE FROM dirs WHERE run=?",(rid,))
        elif op=='retry':
            if c.execute("SELECT 1 FROM runs WHERE id<>? AND status IN ('running','paused')",(rid,)).fetchone():raise ValueError('已有其他批次在执行')
            for item in c.execute("SELECT * FROM items WHERE run=? AND state='failed'",(rid,)).fetchall():
                if item['ref']:
                    c.execute("""UPDATE jobs SET payload=json_set(payload,'$.compact',1)
                      WHERE ref=? AND status='failed' AND detail='InvalidResponse'""",(item['ref'],))
                    for table in ['jobs','vectors']:
                        if c.execute(f"UPDATE {table} SET status='queued',attempts=0,due=0,detail='' WHERE ref=? AND status='failed'",(item['ref'],)).rowcount:
                            mark(c,item['id'],'analysis');break
                else:
                    mark(c,item['id'],'pending')
                    c.execute('UPDATE items SET tries=0 WHERE id=?',(item['id'],))
            c.execute("UPDATE runs SET status='running',ended=NULL WHERE id=? AND status<>'cancelled'",(rid,))
        else:raise ValueError('无效操作')

def report(rid=0,offset=0,errors=False):
    with db() as c:
        runs=[dict(r) for r in c.execute('SELECT * FROM runs ORDER BY id DESC LIMIT 100')]
        if not runs:return dict(runs=[])
        rid=rid or runs[0]['id']
        r=c.execute('SELECT * FROM runs WHERE id=?',(rid,)).fetchone()
        if not r:raise ValueError('找不到批次')
        if r['status']=='cancelled':sync(c,rid)
        counts=dict(c.execute('SELECT state,count(*) FROM items WHERE run=? GROUP BY state',(rid,)))
        dirs=c.execute('SELECT count(*) FROM dirs WHERE run=?',(rid,)).fetchone()[0]
        items=[dict(x) for x in c.execute("""SELECT i.id,i.path,i.size,i.state,i.tries,i.ref,i.error,i.updated,i.due,
            j.attempts analyses,v.attempts indexes,v.points FROM items i LEFT JOIN jobs j ON j.ref=i.ref
            LEFT JOIN vectors v ON v.ref=i.ref WHERE i.run=? AND (?=0 OR i.error!='')
            ORDER BY i.id LIMIT 51 OFFSET ?""",(rid,int(errors),offset))]
        calls=[]
        if (s.ROOT/'usage.db').exists():
            c.execute("ATTACH DATABASE ? AS usage",('file:'+str(s.ROOT/'usage.db')+'?mode=ro',))
            calls=[dict(x) for x in c.execute("""SELECT model,calls.state,count(*) n,sum(micros) micros,sum(inputs) inputs,sum(outputs) outputs
                FROM usage.calls WHERE ref IN (SELECT -id FROM items WHERE run=? UNION SELECT ref FROM items WHERE run=? AND state!='duplicate')
                AND strftime('%s',created)>=CAST(? AS TEXT) GROUP BY model,calls.state""",(rid,rid,int(r['started'])))]
        return dict(runs=runs,run=dict(r),counts=counts,dirs=dirs,items=items[:50],more=len(items)>50,calls=calls)

def request(data):
    try:
        op=data.get('op','list')
        rid=int(data.get('id',0))
        if op=='create':
            if data.get('confirmed') is not True:raise ValueError('需要确认云分析及费用')
            rid=create(data['folder'],data['limit'],data['workers'])
        elif op!='list':action(rid,op)
        return report(rid,max(0,int(data.get('offset',0))),bool(data.get('errors')))
    except (KeyError,TypeError,ValueError,OSError) as e:return dict(error=str(e) if isinstance(e,ValueError) else '请检查目录、挂载及参数')
