import unittest
from assethub_backend.http import app
from assethub_backend.media import filmstrip
from unittest.mock import patch
from fastapi import HTTPException
class Review(unittest.TestCase):
    def test_safe_compact(self):
        a=dict(id=3,type='video',download_url='secret',preview_url='preview',frames=[dict(n=2,seconds=4,fields={'商品构成':['单品']})])
        with patch.object(app,'search_assets',return_value={'items':[a]}):
            item=app.render(app.Search())['items'][0]
            self.assertNotIn('download_url',item)
            self.assertEqual(item['frames'][0]['composition'],'单品')
    def test_time(self):
        for t in (-1,float('nan'),float('inf'),86401):
            with self.assertRaises(ValueError):filmstrip.grab({},t)
        with self.assertRaises(FileNotFoundError):filmstrip.clip(dict(video='/tmp/original.mp4'))
    def test_no_fallback(self):
        with patch.object(app,'catalog',return_value=[dict(type='video',shots=[])]),patch.object(app,'file') as file:
            with self.assertRaises(HTTPException):app.preview(1,frame=12)
            with self.assertRaises(HTTPException):app.preview(1,frame=2,at=0)
            file.assert_not_called()
