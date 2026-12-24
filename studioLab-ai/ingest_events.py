"""Local append-only ingest events. No image bytes, prompt, remote response or credentials."""
from contextvars import ContextVar
from contextlib import closing,contextmanager
from pathlib import Path
from datetime import datetime, timezone
import sqlite3,time,json,uuid,logging,traceback
ctx=ContextVar('ingest',default=None)
VERSION='catalog-4'

def connect(root):
    db=sqlite3.connect(Path(root)/'ingest-events.db',timeout=8)
    db.execute('CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY,at TEXT,run TEXT,ref INTEGER,digest TEXT,batch TEXT,stage TEXT,status TEXT,ms INTEGER,info TEXT)')
    db.execute('CREATE INDEX IF NOT EXISTS event_asset ON events(ref,id)')
    db.execute('CREATE INDEX IF NOT EXISTS event_hash ON events(digest,id)')
    return db

def event(stage,status='ok',**info):
    state=ctx.get()
    if not state:return
    root,run,ref,digest,batch,start=state
    try:
        with closing(connect(root)) as db,db:
            db.execute('INSERT INTO events(at,run,ref,digest,batch,stage,status,ms,info) VALUES(?,?,?,?,?,?,?,?,?)',
                (datetime.now(timezone.utc).isoformat(timespec='milliseconds'),run,ref,digest,batch,stage,status,int(1000*(time.monotonic()-start)),json.dumps(dict(version=VERSION,**info),ensure_ascii=False)))
    except (OSError,sqlite3.Error,TypeError):
        logging.getLogger('uvicorn.error').exception('ingest event write failed: %s',stage)

@contextmanager
def trace(root,ref,stage,digest='',batch='',**info):
    tok=ctx.set((root,uuid.uuid4().hex,ref,digest or '',batch,time.monotonic()))
    try:
        event(stage,'started',**info)
        yield
    except Exception as ex:
        frame=traceback.extract_tb(ex.__traceback__)[-1]
        event(stage,'failed',error=type(ex).__name__,location=f'{Path(frame.filename).name}:{frame.lineno}')
        raise
    else:event(stage,'finished')
    finally:ctx.reset(tok)

def history(root,ref,limit=500):
    path=Path(root)/'ingest-events.db'
    if not path.exists():return []
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
        db.row_factory=sqlite3.Row
        rows=db.execute("""SELECT id,at,run,ref,batch,stage,status,ms,info FROM events
            WHERE ref=? OR (ref=0 AND digest IN (SELECT digest FROM events WHERE ref=? AND digest<>''))
            ORDER BY id DESC LIMIT ?""",(ref,ref,limit)).fetchall()
    return [dict(dict(r),info=json.loads(r['info'])) for r in reversed(rows)]
