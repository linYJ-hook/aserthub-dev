"""Run explicitly in a disposable process. Temporary SQL tables, no remote inference."""
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
import pymysql, tempfile, io, subprocess, re, socket
from unittest.mock import Mock
from PIL import Image
from assethub_backend.catalog import native
from assethub_backend.ingest import ingress
from assethub_backend.queue import job_service as s
from assethub_backend.index import vectors as v
from assethub_backend.queue import celery_tasks as t
from assethub_backend.media import filmstrip
def blocked(*a,**kw):raise AssertionError('network disabled')
socket.create_connection=blocked
cn=pymysql.connect(user='root',unix_socket='/run/mysqld/mysqld.sock',database='assethub_native',cursorclass=pymysql.cursors.DictCursor,charset='utf8mb4')
with cn.cursor() as cur:
    for table in ('asset','asset_source','changes'):
        cur.execute(f'CREATE TEMPORARY TABLE qa_{table} LIKE {table}')
@contextmanager
def isolated(*,readonly=False):
    with cn.cursor() as c:
        execute=c.execute
        c.execute=lambda sql,*a:execute(re.sub(r'\b(asset_source|asset|changes)\b',r'qa_\1',sql),*a)
        yield c
    cn.commit()
native.db=isolated
t.broker=Mock()
t.enqueue=Mock()
s.sf.ENGINE='bailian'
s.sf.engine=lambda:'bailian'
s.sf.analyse=lambda *a:dict(tags=['测试'],shots=[dict(n=1,fields={'素材用途':['商品展示']},seconds=0,sampling=2)],rows=[])
s.merch.labels=lambda *a:None
s.merch.finish=lambda r,j,x:x
v.qdrant=Mock()
s.sf.embed=lambda *a:([1.0]*1024,None)
with tempfile.TemporaryDirectory() as td:
    root=Path(td)
    s.ROOT=t.ROOT=root
    s.mc.REGISTRY=root/'registry.db'
    filmstrip.ROOT=root/'frames'
    native.MEDIA=s.STORE=v.STORE=filmstrip.STORE=root/'media'
    native.MEDIA.mkdir()
    s.init()
    from assethub_backend.queue import batches as b
    b.init()
    b.ROOT=root/'share'
    sub=b.ROOT/'set'
    sub.mkdir(parents=True)
    b.share.check_mount=lambda:None
    s.merch.check=lambda *a:{'decision':'allow'}
    Image.new('RGB',(960,720),'blue').save(sub/'a.jpg')
    (sub/'b.jpg').write_bytes((sub/'a.jpg').read_bytes())
    (sub/'c.txt').write_text('skip')
    (sub/'ignore.jpg').symlink_to(sub/'a.jpg')
    for invalid in ['../x','set/../','/etc','set/ignore.jpg','set\\other']:
        try:b.folder(invalid)
        except (ValueError,OSError):pass
        else:raise AssertionError(invalid)
    rid=b.create('set',20,2)
    b.walk_dirs(rid)
    assert b.report()['counts']=={'pending':2}
    b.action(rid,'pause')
    b.handle(1)
    assert b.report()['counts']=={'pending':2}
    b.action(rid,'resume')
    saved=b.perform
    b.perform=Mock(side_effect=OSError())
    b.handle(1)
    assert b.report()['counts']['retry']==1
    with b.db() as c:c.execute('update items set due=0')
    b.perform=saved
    b.handle(1)
    ref=b.report()['items'][0]['ref']
    assert ref and not (native.MEDIA/str(ref)/'original.jpg').exists()
    # Simulate a worker dying after catalog commit and before checkpoint.
    with b.db() as c:c.execute("update items set state='reading',ref=NULL where id=1")
    b.handle(1)
    assert b.report()['items'][0]['ref']==ref
    b.handle(2)
    assert len(native.catalog(ref,'sources')['sources'])==2
    s.outbox();t.analyse.run(ref);t.vector.run(ref)
    with b.db() as c:b.sync(c,rid)
    assert b.report()['counts']=={'ready':1,'duplicate':1},b.report()
    rid=b.create('set',20,2)
    b.walk_dirs(rid)
    with b.db() as c:b.sync(c,rid)
    assert b.report()['run']['skips']==2 and b.report()['counts']=={}
    Image.new('RGB',(960,720),'red').save(sub/'b.jpg')
    rid=b.create('set',20,1)
    b.walk_dirs(rid)
    assert b.report()['run']['skips']==1
    b.handle(3)
    assert len(native.catalog())==2
    assert len(native.catalog(ref,'paths')[0]['bindings'])==1
    b.action(rid,'cancel')
    print('PASS paths, scan, pause, retry, restart, dedup, changed source, incremental skip, cancel')
cn.close()
