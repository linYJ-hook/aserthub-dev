import hashlib,unittest,tempfile,asyncio
from pathlib import Path
from unittest.mock import patch
from fastapi import HTTPException
from assethub_backend.ingest import shared_original as s
class Source(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        (self.root/'鞋子').mkdir()
        (self.root/'鞋子/正面.jpg').write_bytes(b'test')
        self.row=dict(relative_path='鞋子/正面.jpg',storage_id=1,asset_key='x',current_key='x',status='available',file_size=4,sha256=hashlib.sha256(b'test').hexdigest())
        self.meta=dict(ext='jpg',binding=self.row)
    def test_paths(self):
        link=self.root/'link'
        try:
            link.symlink_to(self.root/'鞋子',target_is_directory=True)
        except OSError as exc:
            if getattr(exc,'winerror',None)!=1314:raise
            # A directory junction exercises the same reparse-point guard without elevation.
            import _winapi
            _winapi.CreateJunction(str(self.root/'鞋子'),str(link))
            self.assertTrue(link.is_junction())
        for f in ['../file','/etc/passwd','link/正面.jpg','C:/file','a/b:stream','a/../b']:
            with self.assertRaises((ValueError,OSError)): s.read_verified(self.root,f)
    def test_response(self):
        async def read(r):
            return b''.join([c async for c in r.body_iterator])
        with patch.object(s,'ROOT',self.root),patch.object(s,'check_mount'):
            r=s.original(12,self.meta)
            self.assertEqual(r.headers['content-length'],'4')
            self.assertEqual(asyncio.run(read(r)),b'test')
            (self.root/'鞋子/正面.jpg').write_bytes(b'fake')
            with self.assertRaises(HTTPException) as e: s.original(12,self.meta)
            self.assertEqual(e.exception.status_code,409)
            self.row['relative_path']='missing'
            with self.assertRaises(HTTPException) as e: s.original(12,self.meta)
            self.assertEqual(e.exception.status_code,503)
