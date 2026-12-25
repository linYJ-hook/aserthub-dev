import json
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from assethub_backend.operations import throughput as limits
from assethub_backend.queue import batches
from assethub_backend.operations import preferences
from assethub_backend.queue import job_service as service


class ThroughputTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        for module,name,value in ((limits,'AI',self.root),(service,'ROOT',self.root),
                                  (preferences,'FILE',self.root/'analysis.json'),(preferences,'AI',self.root)):
            replacement=patch.object(module,name,value)
            replacement.start()
            self.addCleanup(replacement.stop)

    def test_live_pool(self):
        for size in (4,1,3):
            preferences.FILE.write_text(json.dumps({'importer':size}))
            peaks=[]
            def task(i):
                with limits.slot('importer'):
                    peaks.append(limits.active['importer'])
                    time.sleep(.04)
            with ThreadPoolExecutor(8) as pool:list(pool.map(task,range(8)))
            self.assertEqual(max(peaks),size)
        for invalid in [0,-1,9,True,'3']:
            with self.assertRaises(ValueError):limits.validate({'analysis':invalid})

    def test_shared_rate(self):
        a=limits.clock_db()
        b=limits.clock_db()
        self.addCleanup(a.close)
        self.addCleanup(b.close)
        with a:self.assertEqual(limits.reserve(a,100,60),0)
        with b:self.assertEqual(limits.reserve(b,100,60),1)
        with b:self.assertEqual(limits.reserve(b,101,60),0)
        with a:self.assertEqual(limits.reserve(a,102,1),59)
        with a:self.assertEqual(limits.reserve(a,161,1),0)
        limits.cooldown(30)
        self.assertGreater(limits.usage()['cooldown'],25)

    def test_local_batch(self):
        service.init(recover=False)
        batches.init()
        base=self.root/'photos'
        for batch in ('old','new'):
            folder=base/batch/'images'
            folder.mkdir(parents=True)
            for n in range(10):(folder/f'{n}.jpg').write_bytes(bytes([n]))
        with patch.object(batches.directories,'root',return_value=base),patch.object(batches.share,'check_mount'):
            rid=batches.create('new',50,0,preview=True)
            batches.walk_dirs(rid)
        result=batches.report(rid)
        self.assertEqual(result['monitor']['queues']['importer']['waiting'],10)
        self.assertTrue(all(item['path'].startswith('new/') for item in result['items']))
        with batches.db() as db:
            db.execute('UPDATE runs SET started=? WHERE id=?',(time.time()-30,rid))
            for item in result['items'][:5]:batches.mark(db,item['id'],'reviewed')
        result=batches.report(rid)
        self.assertEqual(result['monitor']['queues']['importer']['speed'],5)
        self.assertAlmostEqual(result['eta'],30,delta=2)

    def test_preferences(self):
        config=dict(mode='local',region='cn-beijing',day=1,month=2,importer=6,analysis=2,index=4,rpm=35)
        with patch.object(preferences,'reload'):preferences.settings(config)
        self.assertEqual(limits.limits(),dict(importer=6,analysis=2,index=4,rpm=35))
        self.assertEqual(batches.capacity(dict(workers=0)),6)
        self.assertEqual(batches.capacity(dict(workers=2)),2)
        self.assertEqual(batches.capacity(dict(workers=8)),6)

    def test_cloud_backoff(self):
        from assethub_backend.providers import bailian
        with patch.object(bailian,'engine',return_value='bailian'),patch.object(bailian,'host',return_value='localhost'),patch.object(bailian.http.client,'HTTPSConnection') as client:
            response=client.return_value.getresponse.return_value
            response.status=429
            response.getheader.return_value='23'
            with self.assertRaises(bailian.TemporaryFailure):bailian.send({})
            self.assertGreaterEqual(limits.usage()['cooldown'],22)
            self.assertEqual(limits.usage()['calls'],1)
