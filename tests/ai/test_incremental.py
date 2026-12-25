import unittest
from unittest.mock import patch
import tempfile
from pathlib import Path
from assethub_backend.queue import batches as b


class Incremental(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)/'store'
        self.root.mkdir()
        for p in (patch.object(b.s,'ROOT',Path(temp.name)),
                  patch.object(b,'folder',side_effect=lambda path,storage:self.root/path)):
            p.start()
            self.addCleanup(p.stop)
        b.s.init()
        b.init()

    def scan(self,cap=100,quick=True,state='ready',preview=False):
        rid=b.create('',cap,0,quick=quick,preview=preview)
        with b.db() as c:
            run=c.execute('select * from runs where id=?',(rid,)).fetchone()
        while True:
            with b.db() as c:
                if not c.execute('select 1 from dirs where run=?',(rid,)).fetchone():break
            b.scan(run)
        with b.db() as c:
            c.execute('update items set state=? where run=?',(state,rid))
            c.execute("update runs set status='done' where id=?",(rid,))
            count=c.execute('select cached_dirs from runs where id=?',(rid,)).fetchone()[0]
            return count,[r[0] for r in c.execute('select path from items where run=?',(rid,))]

    def test_nested_and_replaced(self):
        sub=self.root/'batch'/'product'
        sub.mkdir(parents=True)
        path=sub/'a.jpg'
        path.write_bytes(b'test')
        self.assertEqual(self.scan(),(0,['batch/product/a.jpg']))
        with patch.object(b,'directory_entries',wraps=b.directory_entries) as listing:
            self.assertEqual(self.scan(),(1,[]))
            self.assertEqual([call.args[1] for call in listing.call_args_list],[''])
        (self.root/'batch'/'new').mkdir()
        (self.root/'batch'/'new'/'b.jpg').touch()
        self.assertEqual(self.scan(),(1,[]))
        path.write_bytes(b'updated')
        self.assertEqual(self.scan(quick=False),(0,['batch/new/b.jpg','batch/product/a.jpg']))

    def test_new_batch_after_long_interval(self):
        old=self.root/'a'
        old.mkdir()
        (old/'a.jpg').touch()
        self.scan()
        with b.db() as c:c.execute("UPDATE runs SET started=0")
        self.assertEqual(self.scan(),(1,[]))
        (old/'b.jpg').touch()
        new=self.root/'z'
        new.mkdir()
        (new/'late.jpg').touch()
        self.assertEqual(self.scan(cap=1),(1,['z/late.jpg']))
        self.assertIn('a/b.jpg',self.scan(quick=False)[1])

    def test_limit_retry_and_preview(self):
        for name in ('a','b'):(self.root/(name+'.jpg')).touch()
        self.assertEqual(self.scan(cap=1),(0,['a.jpg']))
        self.assertEqual(self.scan(state='failed'),(0,['b.jpg']))
        self.assertEqual(self.scan(preview=True,state='reviewed'),(0,['b.jpg']))
        self.assertEqual(self.scan(),(0,[]))
        self.assertEqual(self.scan(quick=False),(0,['b.jpg']))

    def test_resume_at_10001(self):
        files=[(f'batch/{i:05}.jpg',1,1,str(self.root/f'batch/{i:05}.jpg'))
               for i in range(1,10003)]
        with patch.object(b,'directory_entries',side_effect=lambda folder,path:
                          (files,[]) if path else ([],['batch'])) as listing:
            first=self.scan(cap=10000)[1]
            self.assertEqual(len(first),10000)
            self.assertEqual(first[-1],'batch/10000.jpg')
            self.assertEqual(self.scan(cap=10000)[1],['batch/10001.jpg','batch/10002.jpg'])
            self.assertEqual([call.args[1] for call in listing.call_args_list],['','batch',''])

    def test_checkpoint_uses_pending_files_and_requeues_cancelled(self):
        batch=self.root/'batch'
        batch.mkdir()
        for name in ('a','b','c'):(batch/(name+'.jpg')).touch()
        self.assertEqual(self.scan(cap=1,state='cancelled')[1],['batch/a.jpg'])
        with patch.object(b,'directory_entries',wraps=b.directory_entries) as listing:
            self.assertEqual(self.scan(cap=2)[1],['batch/a.jpg','batch/b.jpg'])
            self.assertEqual([call.args[1] for call in listing.call_args_list],[''])
        self.assertEqual(self.scan(cap=1)[1],['batch/c.jpg'])
        self.assertEqual(self.scan()[1],[])
