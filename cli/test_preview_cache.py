import hashlib, os, time, tempfile, unittest
from unittest.mock import patch
import assethub

class TestPreviewCache(unittest.TestCase):
    def test_expiry(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ,LOCALAPPDATA=root,XDG_CACHE_HOME=root):
            folder=assethub.cache_dir()
            folder.mkdir(parents=True)
            tag=hashlib.sha256(b'test').hexdigest()
            old=time.time()-8*86400
            expired=folder/('asset-12-preview-'+tag+'.jpg')
            keep=[folder/('asset-0-board-'+tag+'.jpg'),folder/('asset-12-download-'+tag+'.jpg'),folder/'photo.jpg',folder/('asset-14-preview-'+tag+'.jpg'),folder.parent/expired.name]
            for p in [expired,*keep]:
                p.write_bytes(b'modified' if p==keep[3] else b'test')
                if p!=keep[0]:os.utime(p,(old,old))
            self.assertEqual(assethub.clean_cache()['removed'],1)
            self.assertFalse(expired.exists())
            self.assertTrue(all(p.exists() for p in keep))
            self.assertEqual(assethub.clean_cache()['removed'],0)
