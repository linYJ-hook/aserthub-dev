import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException
from assethub_backend.queue import job_service as s


class QueueTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name)
        (root/'inbox').mkdir()
        m=patch.object(s,'ROOT',root)
        m.start()
        self.addCleanup(m.stop)
        s.init()
        self.path=root/'inbox/42.json'
        self.submit()

    def submit(self):
        self.path.write_text(json.dumps({'ref':42}))
        s.receive(self.path)

    def test_repeat(self):
        self.assertTrue(s.once(lambda job:'done'))
        self.submit()
        self.assertFalse(s.once())
        self.assertEqual(s.status(42)['status'],'done')
        self.assertIsNone(s.retry(42))

    def test_recovery(self):
        with closing(s.connect()) as db, db:
            db.execute("UPDATE jobs SET status='running'")
        s.init()
        self.assertEqual(s.status(42)['status'],'queued')
        s.once(lambda job:'protected')
        self.assertEqual(s.status(42)['status'],'protected')

    def test_backoff(self):
        with patch('assethub_backend.queue.job_service.time.time',return_value=100):
            s.once(lambda job:'waiting')
            self.assertEqual(s.status(42)['due'],105)
            self.assertFalse(s.once())
        with patch('assethub_backend.queue.job_service.time.time',return_value=106):
            s.once(lambda job:'done')
            self.assertEqual(s.status(42)['attempts'],2)

    def test_manual_retry(self):
        with patch.object(s,'RETRY',(0,0,0)):
            for _ in range(4):
                s.once(lambda job:'waiting')
            self.assertEqual(s.status(42)['status'],'failed')
            self.assertFalse(s.once())
            s.retry(42)
            self.assertEqual(s.status(42)['attempts'],0)
            s.once(lambda job:'stale')
            self.assertEqual(s.status(42)['status'],'stale')
