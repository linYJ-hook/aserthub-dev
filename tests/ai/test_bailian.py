import tempfile,unittest,json
from unittest.mock import patch
from pathlib import Path
from assethub_backend.providers import bailian as b

class BailianTests(unittest.TestCase):
    def setUp(self):
        opts=patch.multiple(b,ENGINE='bailian',KEY='test',REGION='cn-beijing',SPACE='',CONSENT=True)
        opts.start()
        self.addCleanup(opts.stop)
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)

    def test_credentials(self):
        self.assertEqual(b.host(),'dashscope.aliyuncs.com')
        with patch.object(b,'KEY',''),patch.object(b,'send') as send:
            self.assertRaises(b.ConfigurationError,b.embed,self.root,b'x','text')
            send.assert_not_called()
        with patch.object(b,'SPACE','bad.example.com'):
            self.assertRaises(b.ConfigurationError,b.engine)

    def test_embedding(self):
        for kind,value in [('image',bytes([255,216,2])),('text',b'blue')]:
            with patch.object(b,'send',return_value=json.dumps(dict(output=dict(embeddings=[dict(embedding=[1]*1024)]),usage=dict(input_tokens=12,image_tokens=45)))) as send:
                self.assertEqual(len(b.embed(self.root,value,kind)[0]),1024)
                self.assertIsNone(b.embed(self.root,value,kind)[1])
                send.assert_called_once()
                body,path=send.call_args.args
                self.assertEqual(body['model'],'qwen3-vl-embedding')
                self.assertEqual(body['parameters']['dimension'],1024)
                self.assertIn(kind,body['input']['contents'][0])
                self.assertEqual(path,b.VECTOR_PATH)

    def test_dimensions(self):
        with patch.object(b,'send',return_value=json.dumps(dict(output=dict(embeddings=[dict(embedding=[1]*2560)])))):
            self.assertRaises(b.InvalidResponse,b.embed,self.root,b'blue','text')
