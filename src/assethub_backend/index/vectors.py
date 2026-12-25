"""Durable, opt-in indexing. No historical discovery."""
import base64, hashlib, http.client, json, os, subprocess, tempfile, time, logging
from contextlib import closing
from pathlib import Path
from assethub_backend.providers import bailian as sf
from assethub_backend.media import filmstrip
from assethub_backend.search import grouping
from assethub_backend.operations import ingest_events as ev
from assethub_backend.operations import billing
from assethub_backend.analysis import keyframes
from assethub_backend.media import media_contract as mc

from assethub_backend.catalog.native import catalog as read_catalog, MEDIA as STORE
BASE='/collections/'+sf.COLLECTION+'/points'
log=logging.getLogger('uvicorn.error')

from assethub_backend.storage.resources_local import local_request

def qdrant(route,body,method='POST'):
    res=local_request(6333,method,BASE+route,json.dumps(body).encode(),{'Content-Type':'application/json'})
    if res.status!=200:raise RuntimeError('Qdrant '+str(res.status))
    return json.loads(res.data)['result']

def catalog(ref,mode='index'):
    return read_catalog(ref,mode)

def media(path,extension):
    p=Path(path).resolve(strict=True)
    if not p.is_relative_to(STORE) or p.suffix.lower()!=extension:
        raise ValueError('invalid preview')
    return p

def init(db,recover=True):
    if getattr(db,'mysql',False):
        if recover:db.execute("UPDATE vectors SET status='queued' WHERE status='running'")
        return
    db.execute("""CREATE TABLE IF NOT EXISTS vectors(
        ref INTEGER PRIMARY KEY, status TEXT NOT NULL, attempts INTEGER DEFAULT 0,
        due REAL DEFAULT 0, detail TEXT DEFAULT '', updated REAL NOT NULL,
        revision TEXT DEFAULT '', points INTEGER DEFAULT 0)""")
    if 'metadata_hash' not in [r[1] for r in db.execute('PRAGMA table_info(vectors)')]:
        db.execute("ALTER TABLE vectors ADD COLUMN metadata_hash TEXT NOT NULL DEFAULT ''")
    if recover:db.execute("UPDATE vectors SET status='queued' WHERE status='running'")

def enqueue(db,ref):
    db.execute("INSERT OR IGNORE INTO vectors(ref,status,updated) VALUES (?,'queued',?)",(ref,time.time()))

def purge(ref):
    qdrant('/delete?wait=true',{'filter':{'must':[{'key':'asset_id','match':{'value':ref}}]}})

def records(root,a):
    ref=a['id']
    result=[]
    metadata=mc.frame_payloads(a)
    with tempfile.TemporaryDirectory() as td:
        frames=[]
        if a.get('video'):
            args=(media(a['video'],'.mp4'),Path(td))
            from assethub_backend.analysis.frame_stage import reuse
            frames=reuse(root,a)
            if not frames:
                frames=keyframes.extract(*args,legacy=False) if any(s.get('sampling')==2 for s in a['shots']) else keyframes.extract(*args)
        if frames and a.get('video') and filmstrip.sampled(a):
            try:
                filmstrip.save(a,frames)
                ev.event('keyframes','ready',count=len(frames))
            except Exception as exc:
                ev.event('keyframes','failed',error=type(exc).__name__)
                log.warning('review ref=%s error=%s',ref,type(exc).__name__)
        if not frames:
            frames=[media(a['preview'],'.jpg')]
        shots={s['n']:s for s in a['shots']}
        for n,path in enumerate(frames,1):
            shot=shots.get(n,{})
            img=base64.b64decode(sf.preview(path))
            visual,_=sf.embed(root,img,'image',ref)
            payload=dict(asset_id=ref,frame=n,seconds=shot.get('seconds'),type=a['type'],model=sf.EMBED,
                         revision=a['revision'],trashed=False,**metadata.get(n,{}))
            if a.get('video') and path.stem.isdigit():
                payload['seconds']=int(path.stem)/2
            result.append(dict(id=ref*1000+n,payload=payload,vector=dict(visual=visual)))
    return result

def index(root,ref,previous):
    rows=catalog(ref)
    if not rows or rows[0]['type'] not in ('image','video'):
        purge(ref)
        return 'removed',previous,0
    a=rows[0]
    if a['id']!=ref or (previous and previous!=a['revision']):
        purge(ref)
        return 'stale',previous,0
    if not a.get('preview'): raise FileNotFoundError()
    points=records(root,a)
    check=catalog(ref)
    if not check or check[0]['revision']!=a['revision']:
        purge(ref)
        return 'removed',a['revision'],0
    qdrant('?wait=true',{'points':points},'PUT')
    if len(points)<8:
        qdrant('/delete?wait=true',{'points':[ref*1000+i for i in range(len(points)+1,9)]})
    from assethub_backend.analysis.frame_stage import release
    release(root,a)
    return 'ready',a['revision'],len(points)

def once(connect,root,target=None):
    with closing(connect()) as db:
        with db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT * FROM vectors WHERE status IN ('queued','retry') AND due<=? AND (? IS NULL OR ref=?) ORDER BY due,ref LIMIT 1",(time.time(),target,target)).fetchone()
            if not row:return False
            ref=row['ref']
            n=row['attempts']+1
            db.execute("UPDATE vectors SET status='running',updated=? WHERE ref=?",(time.time(),ref))
        due,detail,revision,count=0,'',row['revision'],0
        try:
            with ev.trace(root,ref,'index',attempt=n):
                status,revision,count=index(root,ref,revision)
                ev.event('qdrant',status,points=count)
        except billing.BudgetLimit:
            status,detail,due='retry','BudgetLimit',billing.next_day()
            n-=1
        except Exception as e:
            detail=type(e).__name__
            log.warning('vector ref=%s error=%s',ref,detail)
            status='failed'
            if n<=3 and not isinstance(e,(sf.InvalidResponse,sf.RejectedRequest,sf.ConfigurationError)):
                status,due='retry',time.time()+(5,20,60)[n-1]
        with db:
            with ev.trace(root,ref,'index_result'):
                ev.event('vector_job',status,attempt=n,error=detail,next_attempt=due)
            db.execute("UPDATE vectors SET metadata_hash='',status=?,attempts=?,due=?,detail=?,revision=?,points=?,updated=? WHERE ref=?",
                (status,n,due,detail,revision,count,time.time(),ref))
    return True

def reconcile(connect):
    assets=[]
    with closing(connect()) as db:
        rows=db.execute("SELECT ref,revision,status,points,metadata_hash FROM vectors WHERE status IN ('ready','removed') AND revision!=''").fetchall()
        if not rows:return
        for pos in range(0,len(rows),100):
            chunk=rows[pos:pos+100]
            live={a['id']:a for a in catalog(':'.join(str(r['ref']) for r in chunk),'batch')}
            assets.extend(live.values())
            for r in chunk:
                ref=r['ref']
                a=live.get(ref)
                unchanged=a and a['revision']==r['revision']
                if r['status']=='ready' and not unchanged:
                    purge(ref)
                    with db:db.execute("UPDATE vectors SET status='removed',points=0,updated=? WHERE ref=?",(time.time(),ref))
                elif r['status']=='removed' and unchanged:
                    with db:db.execute("UPDATE vectors SET status='queued',attempts=0,due=0,updated=? WHERE ref=?",(time.time(),ref))
                elif unchanged:
                    sync_payload(db,r,a)
    grouping.build(assets)

def sync_payload(db,row,a):
    frames=mc.frame_payloads(a)
    digest=mc.metadata_digest(frames)
    if digest==row['metadata_hash']:return
    for n in range(1,row['points']+1):
        data=frames.get(n,dict(tags=a['tags'],orientation=None,garments=[],people=[],**{k:[] for k in mc.FRAME}))
        qdrant('/payload?wait=true',dict(points=[row['ref']*1000+n],payload=data))
    with db: db.execute('UPDATE vectors SET metadata_hash=? WHERE ref=?',(digest,row['ref']))

def rank(root,request):
    filters=request['filter']
    usage=None
    if request['similar']:
        ref=request['similar']
        pid=ref*1000+request['frame']
        hits=qdrant('',dict(ids=[pid],with_vector=False,with_payload=True))
        if not hits or not valid(hits[0],{str(ref):request['revision']}):
            raise LookupError('Reference unavailable')
        vector=pid  # Query by point ID without shipping the embedding twice.
    else:
        kind='image' if request.get('image') else 'text'
        value=base64.b64decode(request['image'],validate=True) if kind=='image' else request['semantic'].encode()
        # A cold query without candidates must not incur a cloud charge.
        if not sf.embedding_file(root,value,kind).exists() and not qdrant('/count',dict(filter=filters,exact=True))['count']:
            return dict(points=[],cache_hit=None)
        vector,usage=sf.embed(root,value,kind)
    body=dict(query=vector,using='visual',limit=request['limit'],offset=request['offset'],
              with_payload=['asset_id','frame','revision','trashed','model'],filter=filters)
    points=[]
    raw=qdrant('/query',body)['points']
    for hit in raw:
        p=hit['payload']
        if valid(hit,{str(p['asset_id']):p.get('revision')}):
            points.append(dict(id=p['asset_id'],frame=p['frame'],revision=p['revision'],score=round(hit['score'],6)))
    return dict(points=points,cache_hit=usage is None,has_more=len(raw)==request["limit"])

def valid(hit,revisions):
    p=hit['payload']
    return (not p.get('trashed') and p.get('model')==sf.EMBED and p.get('revision')
            and p['revision']==revisions.get(str(p['asset_id'])) and hit['id']==p['asset_id']*1000+p['frame'])
