import unittest, tempfile, subprocess, sqlite3
from pathlib import Path
from unittest.mock import patch
from assethub_backend.operations import billing
from assethub_backend.analysis import keyframes

class CostTests(unittest.TestCase):
    def test_meter(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)
            with patch.object(billing,'DAY',20000):
                k=billing.reserve(p,9,'test',1)
                with self.assertRaises(billing.BudgetLimit):
                    billing.reserve(p,10,'test',1)
                billing.record(p,k,dict(prompt_tokens=800,completion_tokens=200))
                db=sqlite3.connect(p/'usage.db')
                self.assertEqual(db.execute('SELECT micros FROM calls').fetchone()[0],960)
                db.close()
            with patch.object(billing,'MONTH',20000), self.assertRaises(billing.BudgetLimit):
                billing.reserve(p,10,'test',1)

    def test_frames(self):
        with tempfile.TemporaryDirectory() as td:
            video=Path(td)/'scenes.mp4'
            subprocess.run(['ffmpeg','-loglevel','error','-f','lavfi','-i','color=blue:d=5:s=320x240','-f','lavfi','-i','color=yellow:d=1:s=320x240','-filter_complex','concat=n=2:v=1:a=0',str(video)],check=True)
            paths=keyframes.extract(video,Path(td))
            self.assertGreaterEqual(len(paths),2)
            self.assertEqual(len(paths),2)
