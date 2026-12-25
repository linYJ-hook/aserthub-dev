from assethub_backend.storage import runtime_paths as runtime
import unittest
import json
from assethub_backend.providers import bailian as sf
from test_vision import response
from pathlib import Path
import tempfile
import subprocess


def person(*items):
    return {'服饰':[{'单品':kind,'颜色':color} for kind,color in items]}


def example(frames):
    return sf.decode(response({'镜头':[{'帧':i,'场景':['室内'],'人物':p}
                                for i,p in enumerate(frames,1)]}),len(frames))


def fixtures():
    white=('衬衫','白色')
    blue=('牛仔裤','蓝色')
    return [example([[person(white,blue)]]),example([[person(white),person(blue)]]),
            example([[person(white)],[person(blue)]]),example([[person(('牛仔裤','未知'),('鞋子','黑色'))]])]


class ObjectTest(unittest.TestCase):
    def test_cached_pipeline(self):
        from unittest.mock import patch
        from assethub_backend.queue import job_service as service
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            img=root/'demo.jpg'
            subprocess.run([runtime.CONVERT,'-size','160x180','xc:gray',str(img)],check=True)
            writes=[]
            def bridge(job):
                if 'tags' in job:
                    writes.append(job)
                    return {'status':'done'}
                return {'status':'preview','semantic':True,'path':str(img)}
            obj={'镜头':[{'帧':1,'人物':[person(('牛仔裤','黑色'))]}]}
            with patch.multiple(service,ROOT=root,STORE=root,bridge=bridge),patch.multiple(
                    sf,ENGINE='bailian',CONSENT=True,KEY='test',MODEL='test/demo'),patch.object(
                    sf,'send',return_value=response(obj)) as send:
                for _ in range(2):
                    self.assertEqual(service.process({'ref':120,'stored':'test','fields':[1]}),'done')
                send.assert_called_once()
                for job in writes:
                    self.assertEqual(job['objects']['rows'],[['牛仔裤','黑色',1,1]])
                    self.assertEqual(job['semantic'],['牛仔裤','黑色'])

    def test_objects(self):
        same, separate, frames, unknown=fixtures()
        self.assertEqual(same['rows'],[['衬衫','白色',1,1],['牛仔裤','蓝色',1,1]])
        self.assertEqual(separate['rows'][1][2:], [2,1])
        self.assertEqual(frames['rows'][1][2:], [1,2])
        self.assertEqual(unknown['rows'][0][1],'')
        self.assertNotIn('未知',unknown['tags'])

    def test_invalid(self):
        for obj in [{'镜头':[{'帧':2}]},{'镜头':[{'帧':1,'人物':[person(('鞋子','黑色<script>'))]}]},
                    {'镜头':[{'帧':1},{'帧':1}]},{'镜头':[]}]:
            with self.assertRaises(sf.InvalidResponse):
                sf.decode(response(obj))

    def test_times(self):
        from assethub_backend.analysis import keyframes
        with tempfile.TemporaryDirectory() as td:
            video=Path(td)/'test.mp4'
            subprocess.run(['ffmpeg','-loglevel','error','-f','lavfi','-i','color=red:s=128x128:d=2',
                '-f','lavfi','-i','color=blue:s=128x128:d=2','-filter_complex','[0:v][1:v]concat=n=2:v=1:a=0',str(video)],check=True)
            self.assertEqual([int(p.stem)/2 for p in keyframes.extract(video,Path(td))],[0,2])
