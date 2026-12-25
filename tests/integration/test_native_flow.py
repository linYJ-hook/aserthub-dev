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
    Image.new('RGB',(960,720),'blue').save(root/'a.jpg')
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=duration=2:size=320x240:rate=6','-c:v','libx264',str(root/'a.mp4')],check=True)
    for name in ['a.jpg','a.mp4']:
        raw=(root/name).read_bytes()
        def put(ai):return ingress.upload(SimpleNamespace(file=io.BytesIO(raw),filename=name),ai)
        if name.endswith('jpg'):
            try:put(lambda *a:{'decision':'deny'})
            except ingress.HTTPException as e:assert e.status_code==422
            else:raise AssertionError()
            assert not native.catalog()
        r=put(lambda *a:{'decision':'allow'})
        ref=r['id']
        assert put(blocked)==dict(id=ref,status='duplicate')
        s.outbox()
        t.analyse.run(ref)
        with s.connect() as db:
            j=dict(db.execute('select status,detail from jobs where ref=?',(ref,)).fetchone())
            assert j['status']=='done',j
        t.vector.run(ref)
        with s.connect() as db:
            j=dict(db.execute('select status,detail from vectors where ref=?',(ref,)).fetchone())
            assert j['status']=='ready',j
        assert '测试' in native.catalog(ref)[0]['tags']
        assert v.qdrant.called
        v.qdrant.reset_mock()
        from assethub_backend.ingest import bind_source as source
        source.ROOT=root
        source.check_mount=lambda:None
        for _ in range(2):source.bind(ref,name)
        assert len(native.catalog(ref,'sources')['sources'])==2
        if name.endswith('jpg'):Image.new('RGB',(960,720),'red').save(root/name)
        else:(root/name).write_bytes(b'changed')
        try:source.bind(ref,name)
        except (ValueError,OSError,ingress.HTTPException):pass
        else:raise AssertionError('changed source')
        print(name,'ok',ref)
cn.close()
