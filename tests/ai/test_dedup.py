from assethub_backend.storage import runtime_paths as runtime
import unittest, tempfile, base64, subprocess, hashlib
from pathlib import Path
from unittest.mock import patch
from assethub_backend.media import media_contract as m
from assethub_backend.providers import bailian as b

class Dedup(unittest.TestCase):
    def test_identity(self):
        with tempfile.TemporaryDirectory() as td,patch.object(m,'REGISTRY',Path(td)/'test.db'):
            root=Path(td)
            def sample(comment,color):
                return subprocess.check_output([runtime.CONVERT,'-size','960x900','xc:'+color,'-set','comment',comment,'png:-'])
            a,b2,c=sample('a','blue'),sample('b','blue'),sample('a','red')
            self.assertNotEqual(a,b2)
            pre=m.canonical(a)
            self.assertEqual(pre,m.canonical(b2))
            self.assertNotEqual(pre,m.canonical(c))
            target=root/'pre.jpg'
            target.touch()
            m.install_preview(pre,target)
            self.assertEqual(pre,base64.b64decode(b.preview(target)))
            digest=hashlib.sha256(pre).hexdigest()
            self.assertEqual(b.embedding_file(root,pre,'image').stem,digest)
            self.assertNotEqual(b.embedding_file(root,pre,'image'),b.embedding_file(root,pre,'text'))
