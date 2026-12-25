from assethub_backend.storage import runtime_paths as runtime
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from assethub_backend.providers import bailian as sf
from assethub_backend.queue import job_service as service


def response(obj):
    return json.dumps({'choices':[{'message':{'content':json.dumps(obj)}}]}).encode()


class VisionTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        opts=patch.multiple(sf,ENGINE='bailian',KEY='offline-placeholder',MODEL='test/vision',CONSENT=True)
        opts.start()
        self.addCleanup(opts.stop)

    def test_guard(self):
        with patch.object(sf,'CONSENT',False),self.assertRaises(sf.ConfigurationError):
            sf.engine()
        with patch.object(sf,'KEY',''),self.assertRaises(sf.ConfigurationError):
            sf.engine()
        with patch.object(sf,'ENGINE','local'),patch.object(sf,'send') as send:
            self.assertEqual(sf.analyse(None,None),[])
            send.assert_not_called()

    def test_schema(self):
        for bad in [{'场景':['<img>']},{'姓名':['某某']},{'服装':'衬衫'},{'颜色':[]},{'场景':['图,片']},{}]:
            with self.assertRaises(sf.InvalidResponse):
                sf.parse(response(bad))
        self.assertEqual(sf.parse(response({'服装':['风衣','风衣'],'景别':['全身']})),['全身','风衣'])

    def test_http(self):
        with patch.object(sf.throughput,'AI',self.root),patch('http.client.HTTPSConnection') as ctor:
            client=ctor.return_value
            for status,error in [(401,sf.RejectedRequest),(302,sf.RejectedRequest),(429,sf.TemporaryFailure),(503,sf.TemporaryFailure)]:
                client.getresponse.return_value.status=status
                with self.assertRaises(error):
                    sf.send({})
            args=client.request.call_args.args
            self.assertEqual(args[:2],('POST','/compatible-mode/v1/chat/completions'))
            self.assertEqual(args[3]['Authorization'],'Bearer offline-placeholder')

    def test_pipeline(self):
        import subprocess
        path=self.root/'pre.jpg'
        subprocess.run([runtime.CONVERT,'-size','120x160','xc:blue',str(path)],check=True)
        writes=[]
        def bridge(job):
            if 'tags' in job:
                writes.append(job)
                return {'status':'done'}
            return {'status':'preview','path':str(path),'semantic':True}
        job={'ref':100,'stored':'offline','fields':[1]}
        with patch.multiple(service,ROOT=self.root,STORE=self.root,bridge=bridge),patch.object(
                sf,'send',return_value=response({'场景':['街道'],'动作':['行走']})) as send:
            self.assertEqual(service.process(job),'done')
            self.assertEqual(service.process(job),'done')
            send.assert_called_once()
            parts=send.call_args.args[0]['messages'][0]['content']
            self.assertTrue(parts[0]['image_url']['url'].startswith('data:image/jpeg;base64,/9j/'))
            self.assertNotIn(str(path),str(parts))
            self.assertEqual(writes[0]['semantic'],['街道','行走'])
            service.process(dict(job,ref=101,fields=[]))
            send.assert_called_once()
            self.assertEqual(writes[-1]['semantic'],[])
