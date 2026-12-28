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
    def test_set_keeps_one_product_and_matches_components_individually(self):
        import json
        from unittest.mock import MagicMock
        from assethub_backend.catalog import search_index
        parts=self.raw['shots'][0]['products']
        product=dict(item='套装',category='套装',components=parts)
        self.raw=dict(self.raw,shots=[dict(n=1,fields={},products=[product])])
        self.assertFalse(self.find(item='T恤',color='黄色'))
        self.assertTrue(self.find(item='套装'))
        self.assertTrue(self.find(query='def'))
        frame=self.find(item='短裤',color='黄色')[0]['frames'][0]
        self.assertEqual(frame['products'],[product])
        self.assertEqual(frame['matched_products'],[product])
        self.assertEqual(frame_payloads(self.raw)[1]['products'],[product,*parts])
        cursor=MagicMock()
        cursor.fetchone.return_value=dict(doc=json.dumps(self.raw),kind='image',duration=None,ext='jpg')
        search_index.update(cursor,12)
        inserts={call.args[0].split()[2]:call.args[1] for call in cursor.executemany.call_args_list}
        self.assertEqual(inserts['asset_shot'][0][-1],1)
        attrs=[json.loads(row[-1]) for row in inserts['asset_object']]
        self.assertEqual([(p['单品'],p.get('颜色')) for p in attrs],[('套装',None),('T恤','黑色'),('短裤','黄色')])

    def test_keywords(self):
        self.assertTrue(self.find(query='abc'))
        self.assertTrue(self.find(scope='product'))
