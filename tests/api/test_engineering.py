from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch, MagicMock
from types import SimpleNamespace
import io
from assethub_backend.http import app
from assethub_backend.ingest import ingress
from assethub_backend.storage import resources_local as resources
from test_style_lookup import asset,product


class Engineering(TestCase):
    def test_pool_limit_rollback_and_reconnect(self):
        with patch.object(resources,'connect',side_effect=MagicMock) as connect:
            pool=resources.make_pool(1,.01)
            self.addCleanup(pool.dispose)
            with patch.object(resources,'pool',pool):
                with self.assertRaises(ValueError):
                    with resources.db():
                        with self.assertRaises(resources.pymysql.OperationalError):
                            with resources.db():pass
                        raise ValueError()
                self.assertEqual(pool.checkedin(),1)
                with resources.db():pass
                self.assertEqual(connect.call_count,1)
                raw=pool.connect()
                raw.dbapi_connection.ping.side_effect=OSError()
                raw.close()
                with resources.db():pass
                self.assertEqual(connect.call_count,2)

    def test_overlapping_reads_only(self):
        from threading import Event
        from concurrent.futures import ThreadPoolExecutor,Future
        waiting=Event()
        class Observed(Future):
            def result(self,*a,**kw):
                waiting.set()
                return super().result(*a,**kw)
        def render(q):
            self.assertTrue(waiting.wait(3))
            return {'items':[]}
        with patch.object(app,'Future',Observed),patch.object(app,'render',side_effect=render) as fn:
            with ThreadPoolExecutor(2) as threads:
                self.assertEqual(list(threads.map(app.search,[app.Search(),app.Search()])),[{'items':[]}]*2)
            self.assertEqual(fn.call_count,1)
            app.search(app.Search())
            self.assertEqual(fn.call_count,2)
            self.assertFalse(app._inflight)

    def test_all_invalid_page_and_ties(self):
        def point(i):
            return dict(id=i,frame=1,revision='r',score=.9)
        def catalog(ref,mode=''):
            return [dict(asset(int(i),product()),revision='r') for i in str(ref).split(':')]
        pages=[dict(points=[],has_more=True),dict(points=[point(8),point(5)],has_more=True),
               dict(points=[point(2),point(5)],has_more=False)]
        with patch.object(app,'rank_vectors',side_effect=pages) as ai,patch.object(app,'catalog',side_effect=catalog):
            page=app.search_assets(app.Search(similar=999,limit=1))
            self.assertEqual([c.args[0]['offset'] for c in ai.call_args_list],[0,100,200])
            self.assertEqual((page['total'],page['items'][0]['id']),(3,2))

    def test_concurrent_duplicate_calls_admission_once(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        cursor=MagicMock(lastrowid=17)
        data=io.BytesIO()
        ingress.Image.new('RGB',(48,48)).save(data,format='JPEG')
        admit=MagicMock(return_value={'decision':'allow'})
        barrier=Barrier(2)
        def submit(i):
            file=SimpleNamespace(file=io.BytesIO(data.getvalue()),filename='example.jpg')
            barrier.wait(5)
            return ingress.upload(file,admit)['status']
        def lookup(c,kind,key):
            if (root/'17').exists():
                return dict(id=17,doc='{}',digest=ingress.hashlib.sha256(data.getvalue()).hexdigest())
        with TemporaryDirectory() as tmp,patch.object(ingress.native,'MEDIA',Path(tmp)), \
                patch.object(ingress.native,'db') as db,patch.object(ingress.native,'event'), \
                patch.object(ingress,'existing',side_effect=lookup), \
                patch.object(ingress.mc,'canonical',return_value=data.getvalue()):
            root=Path(tmp)
            db.return_value.__enter__.return_value=cursor
            with ThreadPoolExecutor(2) as threads:
                self.assertEqual(sorted(threads.map(submit,[1,2])),['duplicate','queued'])
            self.assertEqual(admit.call_count,1)

    def test_commit_interrupted_and_recovered(self):
        cursor=MagicMock(lastrowid=17)
        cursor.fetchone.return_value=None
        active=False
        fail=True
        @contextmanager
        def db():
            nonlocal active
            active=True
            try:
                yield cursor
                if fail and (root/'17').exists():raise OSError('commit')
            finally:active=False
        def admit(*_):
            self.assertFalse(active)
            return dict(decision='allow')
        data=io.BytesIO()
        ingress.Image.new('RGB',(48,48)).save(data,format='JPEG')
        file=SimpleNamespace(file=io.BytesIO(data.getvalue()),filename='example.jpg')
        with TemporaryDirectory() as tmp,patch.object(ingress.native,'MEDIA',Path(tmp)), \
                patch.object(ingress.native,'db',db),patch.object(ingress.native,'event'), \
                patch.object(ingress.mc,'canonical',return_value=data.getvalue()):
            root=Path(tmp)
            with self.assertRaises(OSError):ingress.upload(file,admit)
            fail=False
            ingress.recover()
            ingress.recover()
            self.assertFalse((root/'17').exists())
            self.assertEqual(next((root/'.recovery').glob('*/original.jpg')).read_bytes(),data.getvalue())

    def test_shared_image_keeps_only_previews(self):
        import sys
        cursor=MagicMock(lastrowid=17)
        cursor.fetchone.return_value=None
        data=io.BytesIO()
        ingress.Image.new('RGB',(48,48)).save(data,format='JPEG')
        file=SimpleNamespace(file=io.BytesIO(data.getvalue()),filename='example.jpg')
        shared={'path':'batch/example.jpg','item':1}
        with TemporaryDirectory() as tmp,patch.object(ingress.native,'MEDIA',Path(tmp)), \
                patch.object(ingress.native,'db') as db,patch.object(ingress.native,'event'), \
                patch.object(ingress,'attach') as attach, \
                patch.dict(sys.modules,{'assethub_backend.index.writeback':SimpleNamespace(live_key=lambda _:None)}), \
                patch.object(ingress.mc,'canonical',return_value=data.getvalue()):
            db.return_value.__enter__.return_value=cursor
            result=ingress.upload(file,lambda *_:dict(decision='allow'),shared)
            self.assertEqual(result['status'],'queued')
            self.assertEqual({p.name for p in (Path(tmp)/'17').iterdir()},{'preview.jpg','thumb.jpg'})
            self.assertEqual(attach.call_args.args[3]['path'],'batch/example.jpg')

    def test_upload_route_calls_in_process_admission(self):
        from assethub_backend.http import operations
        cursor=MagicMock(lastrowid=19)
        cursor.fetchone.return_value=None
        data=io.BytesIO()
        ingress.Image.new('RGB',(48,48)).save(data,format='JPEG')
        raw=data.getvalue()
        file=SimpleNamespace(file=io.BytesIO(raw),filename='example.jpg')
        upload=next(route.endpoint for route in app.api.routes
                    if getattr(route,'path',None)=='/upload' and 'POST' in route.methods)
        with TemporaryDirectory() as tmp,patch.object(ingress.native,'MEDIA',Path(tmp)), \
                patch.object(ingress.native,'db') as db,patch.object(ingress.native,'event'), \
                patch.object(ingress.mc,'canonical',return_value=raw), \
                patch.object(operations.inference,'admit',return_value={'decision':'allow'}) as admit:
            db.return_value.__enter__.return_value=cursor
            self.assertEqual(upload(file),{'id':19,'status':'queued'})
            admit.assert_called_once_with(raw)
            self.assertTrue((Path(tmp)/'19'/'preview.jpg').is_file())
            self.assertTrue(any('SET pending=' in call.args[0] for call in cursor.execute.call_args_list))

    def test_recover_committed(self):
        with TemporaryDirectory() as tmp,patch.object(ingress.native,'MEDIA',Path(tmp)),patch.object(ingress.native,'db') as db:
            root=Path(tmp)
            (root/'11').mkdir()
            (root/'.publishing').mkdir()
            marker=root/'.publishing'/('a'*64+'-11-'+'b'*64+'.pending')
            marker.touch()
            db.return_value.__enter__.return_value.fetchone.return_value={'digest':'b'*64}
            ingress.recover()
            self.assertTrue((root/'11').is_dir())
            self.assertFalse(marker.exists())
