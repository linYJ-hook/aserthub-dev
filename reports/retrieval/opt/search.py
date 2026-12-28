"""Windows synthetic A/B. Service startup follows ../v2/replay.py."""
import argparse
from contextlib import ExitStack
import json
import math
import os
from pathlib import Path
import random
import secrets
import socket
import statistics
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[3]
HOST='127.0.0.1'

def ports():
    with ExitStack() as stack:
        sockets=[stack.enter_context(socket.socket()) for _ in range(3)]
        for s in sockets:s.bind((HOST,0))
        return [s.getsockname()[1] for s in sockets]

def launch(args):
    with tempfile.TemporaryDirectory(prefix='assethub-replay-') as directory:
        isolated(args,Path(directory))
        time.sleep(1)

def isolated(args,work):
    print('Isolated work directory',work,flush=True)
    my,http,grpc=ports()
    password=secrets.token_hex(18)
    init=work/'init.sql'
    init.write_text(f"ALTER USER 'root'@'localhost' IDENTIFIED BY '{password}';\nCREATE DATABASE replay;\n")
    opts=[args.mysql,'--no-defaults','--datadir='+str(work/'db'),'--console','--secure-file-priv=NULL','--skip-log-bin']
    env=dict(os.environ,ASSETHUB_TAXONOMY_DIR=str(work/'taxonomy'),LOCALAPPDATA=str(work),STUDIOLAB_VISION='local',DASHSCOPE_API_KEY='',STUDIOLAB_SEND_PREVIEWS='no',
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

        env['PYTHONPATH'] = str(args.source / 'src')
        subprocess.run([sys.executable, '-B', '-X', 'utf8', __file__, '--worker'],
                       cwd=work, env=env, check=True)
        args.results[args.name] = json.loads((work/'results.json').read_text())


def fixtures():
    def image(*objects, bg='室内背景', display='悬挂'):
        fields = dict(背景类型=[bg], 展示方式=[display])
        return dict(shots=[dict(n=1, fields=fields, products=list(objects))],
                    tags=[bg, display], links=[])

    def jacket(color='白色', material='牛仔布'):
        return dict(item='夹克', color=color, material=material)

    def shirt(color='黑色', pattern='格纹'):
        return dict(item='衬衫', color=color, pattern=pattern)

    def video(*objects):
        return dict(人物=[dict(服饰=list(objects))])

    def shoe(brand, model, kind='板鞋', color='黑色'):
        return dict(单品='运动鞋', 颜色=color, 单品品牌=brand, 鞋款=kind, 鞋帮高度='低帮', 商品型号=model)

    return {
        1: image(jacket()),
        2: image(jacket(material='棉')),
        3: image(jacket('蓝色'), shirt('白色')),
        4: image(dict(item='夹克', color='白色')),
        5: image(shirt(), bg='白底', display='平铺'),
        6: image(shirt(), display='平铺'),
        7: image(shirt(), bg='白底'),
        8: image(shirt(), bg='白底', display='平铺'),  # deleted
        9: image(shirt(), bg='白底', display='平铺'),  # SQL only
        10: image(shirt(), bg='白底', display='平铺'),  # queued
        11: image(shirt(), bg='白底', display='平铺'),  # revision mismatch in vector only
        12: image(shirt(pattern='条纹'), bg='白底', display='平铺'),
        13: image(shirt('白色'), jacket('黑色'), bg='白底', display='平铺'),
        14: image(shirt(pattern='条纹'), shirt('白色')),
        15: image(shirt('蓝色'), bg='白底', display='平铺'),
        20: video(shoe('OFF-WHITE','OW-101')),
        21: video(shoe('361°','RN-202')),
        22: video(shoe('3M','AA-303')),
        23: video(shoe('H&M','HM-404')),
        24: video(shoe('G-STAR','GS-505')),
        25: video(shoe('OFF-WHITE','OW-102','跑鞋'), shoe('3M','BB-606',color='白色')),
        26: video(dict(单品='运动鞋', 颜色='黑色')),
        27: dict(镜头用途=['商品展示'], 商品构成='单品', 商品=[shoe('G-STAR','GS-707')]),
        28: dict(镜头用途=['细节展示'], 商品=[shoe('PUMA','PM-808','跑鞋')]),
    }


# Frozen judgements, independent of normalization, SQL and vector results.
TESTS = [
    ('phrase', dict(query='白色牛仔外套'), [1]),
    ('phrase', dict(query='黑色格纹衬衫'), [5,6,7,9,11]),
    ('phrase', dict(query='白底平铺的黑色衬衫'), [5,9,11,12]),
    ('control', dict(item='夹克', color='白色', material='牛仔布'), [1]),
    ('control', dict(item='衬衫', color='黑色', pattern='格纹'), [5,6,7,9,11]),
    ('control', dict(item='衬衫', color='黑色', background='白底', display='平铺'), [5,9,11,12]),
    ('brand', dict(label_brand='OFF-WHITE'), [20,25]),
    ('brand', dict(label_brand='361°'), [21]),
    ('brand', dict(label_brand='3M'), [22,25]),
    ('brand', dict(label_brand='H&M'), [23]),
    ('brand', dict(label_brand='G-STAR'), [24,27]),
    ('shoe', dict(item='运动鞋', shoe_type='板鞋', upper_height='低帮'), [20,21,22,23,24,25,27]),
    ('shoe', dict(label_brand='OFF-WHITE', shoe_type='板鞋'), [20]),
    ('shoe', dict(label_brand='3M', shoe_type='板鞋', color='黑色'), [22]),
    ('model', dict(model_number='OW-101'), [20]),
    ('model', dict(model_number='GS-707'), [27]),
    ('negative', dict(model_number='BB-606', label_brand='OFF-WHITE'), []),
    ('negative', dict(label_brand='3M', shoe_type='跑鞋'), []),
    ('detail', dict(label_brand='PUMA'), [28]),
    ('negative', dict(scope='product', label_brand='PUMA'), []),
    ('negative', dict(item='夹克', color='绿色'), []),
]


def run():
    my, http = map(int, os.environ['REPLAY_PORTS'].split(','))
    assert min(my,http)>10000 and Path.cwd()==Path(os.environ['LOCALAPPDATA'])
    cfg = json.loads(Path('AssetHub/assethub-native.json').read_text())
    assert cfg==dict(host=HOST,port=my,user='root',password=os.environ['REPLAY_PASSWORD'],database='replay')

    def guard(event, args):
        if event=='socket.connect' and args[1] not in ((HOST,my),(HOST,http)):
            raise PermissionError('Unexpected connection')
    sys.addaudithook(guard)
    from assethub_backend.catalog import native, search_index
    from assethub_backend.http import app
    from assethub_backend.index import vectors
    from assethub_backend.providers import bailian
    from assethub_backend.storage.resources_local import local_request
    from assethub_backend.taxonomy.snapshot import dictionary_version
    from assethub_backend.taxonomy.normalize import validate_labels
    from pydantic import ValidationError

    source = Path(os.environ['PYTHONPATH']).resolve()
    for module in (app, native, bailian, vectors, search_index):
        assert Path(module.__file__).resolve().is_relative_to(source)
    vectors.local_request = lambda port, *a: local_request(http,*a)
    vectors.BASE = '/collections/replay/points'
    vector = [1.] + [0.]*1023
    vectors.sf.embedding_file = lambda *a: Path(__file__)
    vectors.sf.embed = lambda *a, **kw: (vector, None)
    app.rank_vectors = lambda req: vectors.rank(Path.cwd(), req)
    body = {'vectors':{'visual':{'size':1024,'distance':'Cosine'}}}
    response = local_request(http,'PUT','/collections/replay',json.dumps(body).encode(),
                             {'Content-Type':'application/json'})
    assert response.status == 200
    points, rejected, decoded = [], [], {}
    with native.db() as c:
        for stmt in (source/'assethub_backend/maintenance/schema.sql').read_text().split(';'):
            if stmt.strip():
                c.execute(stmt)
        for ref, raw in fixtures().items():
            kind = 'video' if ref>=20 else 'image'
            if kind == 'video':
                client = dict(choices=[dict(message=dict(content=json.dumps(dict(镜头=[raw]))))])
                try:
                    result = bailian.decode(json.dumps(client).encode())
                except bailian.InvalidResponse:
                    rejected.append(ref)
                    continue
                validate_labels(result)
                doc = dict(shots=result['shots'], tags=result['tags'], links=result['rows'])
                decoded[ref] = [{k:p[k] for k in ('item','color','shoe_type','upper_height','label_brand','model_number') if k in p}
                                for shot in doc['shots'] for key in ('products','wearables','observations') for p in shot.get(key,[])]
            else:
                doc = raw
            doc.update(title='fixture', clues={})
            rev = f'{ref:064x}'
            c.execute("INSERT INTO asset(id,kind,ext,revision,digest,doc,deleted,state) "
                      "VALUES(%s,%s,%s,%s,%s,%s,IF(%s,NOW(),NULL),%s)",
                      (ref, kind, 'mp4' if ref>=20 else 'jpg', rev, rev, native.dump(doc),
                       ref==8, 'queued' if ref==10 else 'ready'))
            search_index.update(c,ref)
            if ref!=9:
                payload = dict(asset_id=ref, type=kind, frame=1, model=vectors.sf.EMBED,
                               revision=rev if ref!=11 else '0'*64, trashed=False)
                points.append(dict(id=ref*1000+1, vector=dict(visual=vector), payload=payload))
    vectors.qdrant('?wait=true',dict(points=points),'PUT')

    def check(i):
        group, query, gold = TESTS[i]
        record = dict(group=group, query=query, gold=gold, exact=[], reference=[])
        try:
            req = app.Search(mode='auto', limit=50, **{'scope':'any', **query})
        except ValidationError as exc:
            if not all(e['type']=='extra_forbidden' for e in exc.errors()):
                raise
            return dict(record, unsupported=True), None
        start = time.perf_counter()
        result = app.search_assets(req)
        elapsed = (time.perf_counter()-start)*1000
        record.update(exact=sorted(r['id'] for r in result['items']),
                      reference=sorted(r['id'] for r in result.get('references',[])),
                      degraded=result.get('degraded',[]))
        ids = record['exact']+record['reference']
        assert len(ids)==len(set(ids)) and not {8,10}.intersection(ids)
        return record, elapsed

    cases = [check(i)[0] for i in range(len(TESTS))]
    order = list(range(len(TESTS)))*10
    random.Random(42).shuffle(order)
    times, common = [], []
    for i in order:
        record, elapsed = check(i)
        assert record == cases[i]
        if elapsed is not None:
            times.append(elapsed)
            if 'model_number' not in record['query']:
                common.append(elapsed)

    def metrics(rows):
        relevant = sum(len(r['gold']) for r in rows)
        hits = sum(len(r['exact']) for r in rows)
        tp = sum(len(set(r['gold']).intersection(r['exact'])) for r in rows)
        return dict(tp=tp, fp=hits-tp, fn=relevant-tp,
                    precision=round(tp/hits,4) if hits else None,
                    recall=round(tp/relevant,4) if relevant else None)

    def latency(values):
        return dict(n=len(values), p50_ms=round(statistics.median(values),3),
                    p95_ms=round(sorted(values)[math.ceil(.95*len(values))-1],3))

    scores = {g:metrics([r for r in cases if r['group']==g]) for g in sorted({r['group'] for r in cases})}
    summary = dict(total=metrics(cases), common=metrics([r for r in cases if 'model_number' not in r['query']]),
                   common_latency=latency(common), supported_latency=latency(times),
                   unsupported=sum(bool(r.get('unsupported')) for r in cases), rejected=rejected,
                   fixtures=len(fixtures()), dictionary=dictionary_version(), groups=scores)
    print(summary, flush=True)
    Path('results.json').write_text(json.dumps(dict(summary=summary, decoded=decoded, cases=cases)))


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--worker',action='store_true')
    parser.add_argument('--mysql',default='mysqld.exe')
    parser.add_argument('--qdrant',default=os.path.expandvars('%LOCALAPPDATA%/AssetHub/qdrant/qdrant.exe'))
    parser.add_argument('--baseline',type=Path,default=ROOT.parent/'v2-audit/pre-opt')
    args = parser.parse_args()
    if args.worker:
        run()
    else:
        args.results = {}
        for args.name, args.source in [('before',args.baseline.resolve()),('after',ROOT)]:
            launch(args)
        Path(__file__).with_name('search.json').write_text(
            json.dumps(args.results, ensure_ascii=False, indent=2)+'\n',encoding='utf8')
