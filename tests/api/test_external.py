from assethub_backend.storage import runtime_paths as runtime
import unittest, subprocess, asyncio
from unittest.mock import patch
from assethub_backend.http import app

class External(unittest.TestCase):
    def test_formats(self):
        for fmt in ('png','jpeg','webp'):
            raw=subprocess.check_output([runtime.CONVERT,'-size','1024x512','xc:red',fmt+':-'])
            normalized=app.base64.b64decode(app.normalize_reference(raw))
            identify=[runtime.CONVERT,'identify'] if runtime.WINDOWS else ['identify']
            self.assertEqual(subprocess.check_output(identify+['-format','%wx%h','jpg:-'],input=normalized),b'768x384')
        for data in (b'',b'/etc/passwd',b'\xff\xd8\xffcorrupt'):
            with self.assertRaises(app.HTTPException):app.normalize_reference(data)

    def test_incompatible(self):
        with self.assertRaises(app.HTTPException):
            asyncio.run(app.by_image(None,app.Search(similar=1)))

    def test_filter(self):
        assets=[dict(id=i,type='image',title='shoe',tags=[],links=[],revision='r',shots=[
            dict(n=1,fields={'拍摄角度':[v]})]) for i,v in [(1,'俯拍'),(2,'侧面')]]
        with patch.object(app,'catalog',return_value=assets),patch.object(app,'rank_vectors',return_value=dict(points=[dict(id=2,revision='r',frame=1,score=0.9)],cache_hit=True)) as ai:
            result=app.search_assets(app.Search(angle='侧面'),'image')
            self.assertTrue(result['cache_hit'])
            self.assertIn({'key':'angle','match':{'value':'侧面'}},ai.call_args.args[0]['filter']['must'])
            self.assertEqual(result['items'][0]['id'],2)
            self.assertNotIn('image',result['items'][0])
            ai.assert_called_once()
            ai.return_value={'points':[],'cache_hit':None}
            self.assertIsNone(app.search_assets(app.Search(type='video'),'image')['cache_hit'])
