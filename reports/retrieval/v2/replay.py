"""Windows synthetic replay. Only newly launched, loopback-only instances, no embeddings or production config."""
from pathlib import Path
from unittest.mock import patch
from contextlib import ExitStack
from concurrent.futures import ThreadPoolExecutor
import argparse, json, os, secrets, socket, subprocess, sys, tempfile, time, statistics, threading
from itertools import product

ROOT=Path(__file__).resolve().parents[3]
ITEMS='衬衫 牛仔裤 背心 西装 卫衣 短裤 运动鞋 连衣裙 夹克 毛衣 帽子 半身裙'.split()
COLORS='黑色 白色 蓝色 红色 黄色'.split()
CASES=list(product(ITEMS,COLORS))
HOST='127.0.0.1'

def ports():
    with ExitStack() as stack:
        sockets=[stack.enter_context(socket.socket()) for _ in range(3)]
        for s in sockets:s.bind((HOST,0))
        return [s.getsockname()[1] for s in sockets]

def launch(args):
    with tempfile.TemporaryDirectory(prefix='assethub-replay-') as directory:
        isolated(args,Path(directory))
        if os.name=='nt':time.sleep(1)

def isolated(args,work):
    print('Isolated work directory',work,flush=True)
    my,http,grpc=ports()
    password=secrets.token_hex(18)
    init=work/'init.sql'
    init.write_text(f"ALTER USER 'root'@'localhost' IDENTIFIED BY '{password}';\nCREATE DATABASE replay;\n")
    opts=[args.mysql,'--no-defaults','--datadir='+str(work/'db'),'--console','--secure-file-priv=NULL','--skip-log-bin']
    env=dict(os.environ,LOCALAPPDATA=str(work),STUDIOLAB_VISION='local',DASHSCOPE_API_KEY='',STUDIOLAB_SEND_PREVIEWS='no',
             QDRANT__SERVICE__HOST=HOST,QDRANT__SERVICE__HTTP_PORT=str(http),QDRANT__SERVICE__GRPC_PORT=str(grpc),
             QDRANT__TELEMETRY_DISABLED='true',REPLAY_PASSWORD=password,REPLAY_PORTS=f'{my},{http}')
    dest=work/'AssetHub'/'assethub-ingest'/'ai'
    dest.mkdir(parents=True)
    (dest/'redis-password').write_text('replay-only')
    cfg=work/'AssetHub'/'assethub-native.json'
    cfg.write_text(json.dumps(dict(host=HOST,port=my,user='root',password=password,database='replay')))
    with ExitStack() as stack:
        log=stack.enter_context((work/'services.log').open('wb'))
        io=dict(cwd=work,stdout=log,stderr=log,env=env,creationflags=subprocess.CREATE_NO_WINDOW)
        subprocess.run(opts+['--initialize-insecure'],check=True,**io)
        for command,port in [(opts+['--no-monitor','--mysqlx=0','--bind-address='+HOST,f'--port={my}','--init-file='+str(init)],my),
                             ([args.qdrant,'--disable-telemetry'],http)]:
            proc=subprocess.Popen(command,**io)
            stack.callback(proc.wait,timeout=10)
            stack.callback(proc.terminate)
            for _ in range(200):
                if proc.poll() is not None:raise RuntimeError('See services.log')
                try:
                    with socket.create_connection((HOST,port),timeout=.2):break
                except OSError:time.sleep(.1)
            else:raise TimeoutError()
        result={}
        for name,path in [('baseline',args.baseline),('labels',args.baseline),('dual',ROOT),('rollback',args.baseline)]:
            env['PYTHONPATH']=str(path.resolve()/'src')
            if name=='labels':
                subprocess.run([sys.executable,'-B','-X','utf8',__file__,'--worker','normalize'],cwd=work,
                               env=dict(env,PYTHONPATH=str(ROOT/'src')),check=True)
            subprocess.run([sys.executable,'-B','-X','utf8',__file__,'--worker',name],cwd=work,env=env,check=True)
            result[name]=json.loads((work/(name+'.json')).read_text())
        assert [v['exact'] for v in result['baseline']['cases']]==[v['exact'] for v in result['rollback']['cases']]
        args.out.write_text(json.dumps(result,ensure_ascii=False,indent=1),encoding='utf-8')

def vector(i):
    return [float(k==i) for k in range(1024)]

def run(name):
    my,http=map(int,os.environ['REPLAY_PORTS'].split(','))
    assert min(my,http)>10000 and Path.cwd()==Path(os.environ['LOCALAPPDATA'])
    cfg=json.loads(Path('AssetHub/assethub-native.json').read_text())
    assert cfg==dict(host=HOST,port=my,user='root',password=os.environ['REPLAY_PASSWORD'],database='replay')
    def guard(event,args):
        if event=='socket.connect' and args[1] not in ((HOST,my),(HOST,http)):
            raise PermissionError('Unexpected connection')
    sys.addaudithook(guard)
    from assethub_backend.catalog import native,search_index
    from assethub_backend.http import app
    from assethub_backend.index import vectors
    from assethub_backend.storage.resources_local import local_request
    sf=vectors.sf
    vectors.local_request=lambda port,*a:local_request(http,*a)
    vectors.BASE='/collections/replay/points'
    texts={' '.join(c):i for i,c in enumerate(CASES)}
    sf.embedding_file=lambda *a:Path(__file__)
    sf.embed=lambda root,value,kind,**kw:(vector(texts[value.decode()]),None)
    app.rank_vectors=lambda req:vectors.rank(Path.cwd(),req)
    if name=='normalize':
        from assethub_backend.taxonomy.normalize import product as normalize
        Path('normalized.json').write_text(json.dumps({k:normalize(p) for k,p in json.loads(Path('raw.json').read_text()).items()}))
        return
    raw={}
    normalized=json.loads(Path('normalized.json').read_text()) if name=='labels' else {}
    if name=='baseline':
        response=local_request(http,'PUT','/collections/replay',json.dumps({'vectors':{'visual':{'size':1024,'distance':'Cosine'}}}).encode(),{'Content-Type':'application/json'})
        assert response.status==200,response.data
        with native.db() as c:
            for stmt in (ROOT/'src/assethub_backend/maintenance/schema.sql').read_text().split(';'):
                if stmt.strip():c.execute(stmt)
    if name!='dual':
        points=[]
        with native.db() as c:
            for i,(item,color) in enumerate(CASES):
                for j in range(6):
                    ref=10*i+j+1
                    rev=f'{ref:064x}'
                    # Known positives: indexed, SQL-only, missing color, alias. Contradiction and tombstone are negatives.
                    p=dict(item=item,color=color)
                    if j==2:p.pop('color')
                    if j==3:p['color']='绿色'
                    if j==4:p['item']={'衬衫':'Shirt','牛仔裤':'Jeans','卫衣':'Hoodie','运动鞋':'Sneakers','夹克':'牛仔外套'}.get(item,item)
                    raw[str(ref)]=p.copy()
                    if normalized:
                        p=normalized[str(ref)]
                    else:
                        p['item']=sf.standard('单品',p['item']) or p['item']
                    kind='video' if i%4==0 else 'image'
                    shot=dict(n=1,seconds=2 if kind=='video' else None,fields={},products=[p])
                    doc=dict(shots=[shot],title='fixture',tags=[],links=[],clues={})
                    c.execute("REPLACE INTO asset(id,kind,ext,revision,digest,doc,deleted) VALUES(%s,%s,%s,%s,%s,%s,IF(%s,NOW(),NULL))",
                              (ref,kind,'mp4' if kind=='video' else 'jpg',rev,rev,native.dump(doc),j==5))
                    search_index.update(c,ref)
                    if j!=1 and name=='baseline':
                        points.append(dict(id=ref*1000+1,vector=dict(visual=vector(i)),
                                           payload=dict(asset_id=ref,type=kind,frame=1,model=sf.EMBED,revision=rev,trashed=False)))
        if points:Path('raw.json').write_text(json.dumps(raw))
        if points:vectors.qdrant('?wait=true',dict(points=points),'PUT')
    if name=='dual':
        import sqlite3
        from assethub_backend.taxonomy.normalize import product as normalize
        from assethub_backend.analysis.merch import bundle
        from assethub_backend.maintenance.audit_vectors import audit
        # Labels-only used the baseline projection. Rebuild only this synthetic DB with v2.
        with native.db() as c:
            c.execute('SELECT id FROM asset WHERE deleted IS NULL ORDER BY id')
            for row in c.fetchall():search_index.update(c,row['id'])
        # Actual JSON_CONTAINS + projection tests against the published category and value.
        obj=normalize(dict(item='衬衫',color='黑色'))
        assert obj['category_gid'] and obj['attributes'], 'Active taxonomy required'
        attr=obj['attributes'][0]
        pair=attr['attribute_gid']+'='+attr['value_gid']
        def exact(**kwargs):
            return app.search_assets(app.Search(mode='exact',**kwargs))['items']
        hits=exact(category_gid=obj['category_gid'],attributes=[pair])
        assert {a['id'] for a in hits}=={1,2,5},hits
        assert not exact(category_gid=obj['category_gid'],color='白色',attributes=[pair])
        assert exact(category_gid=obj['ancestor_gids'][0],descendants=True)
        assert not bundle([normalize(dict(item='耳机')),normalize(dict(item='耳机配件'))])['category_gid']
        assert bundle([obj,normalize(dict(item='短裤'))])['category_gid']
        # Real orphaned points must be audited but never automatically repaired.
        with native.db() as c:
            c.execute('CREATE TABLE ah_task_vectors(ref INT,revision CHAR(64),status VARCHAR(20),points INT)')
        counts=audit()['counts']
        assert counts['missing_task']==300 and counts['invisible_asset']==60,counts
        with sqlite3.connect(':memory:') as db:
            db.row_factory=sqlite3.Row
            vectors.init(db)
            a=native.catalog(1)[0]
            db.execute("INSERT INTO vectors(ref,status,revision,points,updated) VALUES(1,'ready',?,1,0)",(a['revision'],))
            row=db.execute('SELECT * FROM vectors').fetchone()
            vectors.sync_payload(db,row,a)
            digest=db.execute('SELECT metadata_hash FROM vectors').fetchone()[0]
            assert digest
            vectors.sync_payload(db,dict(row,revision='obsolete'),dict(a,tags=['stale']))
            payload=vectors.qdrant('',dict(ids=[1001],with_payload=True))[0]['payload']
            assert payload['projection_hash']==digest and 'stale' not in payload['tags']
        # Collapse the visible scope while Qdrant still has all its points.
        with native.db() as c:
            c.execute("UPDATE asset SET state='queued' WHERE deleted IS NULL")
        with patch.object(app,'rank_vectors',side_effect=AssertionError()):
            assert app.search_assets(app.Search(mode='auto',item='衬衫'))['status']=='empty_scope'
        with native.db() as c:
            c.execute("UPDATE asset SET state='ready' WHERE state='queued'")
        print('PASS taxonomy SQL, bundle, orphan audit, payload CAS, empty scope',flush=True)
    timing=threading.local()
    def instrument(label,fn):
        def wrapper(*a,**kw):
            before=time.perf_counter()
            try:return fn(*a,**kw)
            finally:
                timing.data[label]+=time.perf_counter()-before
                timing.data[label+'_calls']+=1
        return wrapper
    app.catalog=instrument('catalog',app.catalog)
    app.rank_vectors=instrument('vector',app.rank_vectors)
    def query(i):
        item,color=CASES[i]
        opts=dict(mode='auto') if name=='dual' else {}
        q=app.Search(item=item,color=color,scope='product',limit=50,**opts)
        timing.data=dict(vector=0,catalog=0,vector_calls=0,catalog_calls=0)
        start=time.perf_counter()
        result=app.search_assets(q)
        elapsed=(time.perf_counter()-start)*1000
        exact=[r['id'] for r in result['items']]
        refs=[r['id'] for r in result.get('references',[])]
        gold=[i*10+j for j in (1,2,3,5)]
        assert not result.get('degraded'),result
        assert set(exact)<=set(gold) and not set(refs).intersection([i*10+4,i*10+6])
        if name=='dual':
            assert gold[2] in refs and gold[2] not in exact and gold[1] in exact,(i,exact,refs)
        sources={str(r['id']):r.get('sources',['mysql']) for r in result['items']+result.get('references',[])}
        assert len(set(exact+refs))==len(exact+refs)
        return dict(query=[item,color],gold=gold,exact=exact,reference=refs,ms=round(elapsed,3),
                    sources=sources,**{k:round(v*1000,3) if not k.endswith('_calls') else v for k,v in timing.data.items()})
    cases=[query(i) for i in range(len(CASES))]
    summary={'model_calls':0,'strict_recall50':statistics.mean(len(x['exact'])/4 for x in cases),
             'precision10':statistics.mean(len(set(x['exact'][:10])&set(x['gold']))/len(x['exact'][:10]) for x in cases),
             'missing_to_reference':sum(x['gold'][2] in x['reference'] for x in cases)}
    for workers in (1,4,8):
        with ThreadPoolExecutor(workers) as pool:
            start=time.perf_counter()
            runs=list(pool.map(query,range(len(CASES))))
            times=sorted(r['ms'] for r in runs)
            if workers==1:
                summary['serial_means']={k:round(statistics.mean(r[k] for r in runs),3)
                                         for k in ['catalog','vector','catalog_calls','vector_calls']}
            summary[str(workers)]=dict(p50=round(statistics.median(times),2),p95=times[56],
                                       qps=round(len(times)/(time.perf_counter()-start),1))
    print(name,summary,flush=True)
    Path(name+'.json').write_text(json.dumps(dict(summary=summary,cases=cases)))

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--worker')
    parser.add_argument('--mysql',default='mysqld.exe')
    parser.add_argument('--qdrant')
    parser.add_argument('--baseline',type=Path)
    parser.add_argument('--out',type=Path,default=Path(__file__).with_name('metrics.json'))
    args=parser.parse_args()
    if args.worker:run(args.worker)
    elif args.baseline and args.qdrant:launch(args)
    else:parser.error('Specify --baseline frozen_source_root --qdrant absolute_exe_path')
