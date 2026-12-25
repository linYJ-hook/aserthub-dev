import unittest
from assethub_backend.http import app
from assethub_backend.media.media_contract import frame_payloads,payload_filter
from unittest.mock import patch

class Products(unittest.TestCase):
    raw=dict(id=12,type='image',title='demo',tags=[],links=[],shots=[
        dict(n=1,fields={},products=[dict(item='T恤',color='黑色',print_text='ABC'),
        dict(item='短裤',color='黄色',print_text='DEF')])])
    def find(self,**q):
        with patch.object(app,'catalog',return_value=[self.raw]):
            return app.search_assets(app.Search(**q))['items']
    def test_joint(self):
        self.assertFalse(self.find(item='T恤',color='黄色'))
        self.assertFalse(self.find(item='T恤',print_text='def'))
        self.assertFalse(self.find(item='T恤',scope='outfit'))
        self.assertFalse(self.find(wear=['item=T恤']))
        self.assertEqual(self.find(item='T恤',print_text='abc')[0]['frames'][0]['matched_products'][0]['color'],'黑色')
    def test_payload(self):
        self.assertEqual(len(frame_payloads(self.raw)[1]['products']),2)
        tax=app.dictionary()
        q=app.Search(scope='product',item='短裤',color='黄色')
        f=payload_filter(q,app.clauses(q,tax),tax)
        self.assertEqual(f['must'][0]['nested']['key'],'products')
    def test_keywords(self):
        self.assertTrue(self.find(query='abc'))
        self.assertTrue(self.find(scope='product'))
