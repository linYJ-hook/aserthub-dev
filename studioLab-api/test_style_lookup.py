import unittest
from unittest.mock import patch
import app

def product(**kw):
    return dict(dict(item='T恤',category='上装',color='黑色',print_type='文字印花',
        print_text='A B',placement='胸前居中',cut='圆领短袖T恤',fit='宽松'),**kw)

def asset(i,*items,source='s'):
    return dict(id=i,type='image',title='',tags=[],links=[],clues={source:'清单目录'} if source else [],
                shots=[dict(n=1,fields={},products=list(items))])

class TestStyle(unittest.TestCase):
    def setUp(self):
        self.seed=asset(1,product())
        self.other=asset(2,product(color='红色',print_text='a  b'))
        self.catalog=[self.seed,self.other,asset(3,product(),source='different'),asset(4,product(),source=None)]
    def run_query(self,**opts):
        with patch.object(app,'catalog',side_effect=lambda ref=0: [a for a in self.catalog if not ref or a['id']==ref]),patch.object(app,'ai',side_effect=AssertionError):
            return app.search_assets(app.Search(**(dict(same_style=1)|opts)))
    def test_dynamic(self):
        self.assertEqual([a['id'] for a in self.run_query()['items']],[2])
        self.other['shots'][0]['products'][0]['cut']='V领短袖T恤'
        self.assertEqual(self.run_query()['total'],0)
    def test_conflicts(self):
        for k in app.STYLE_FIELDS+('fit',):
            self.catalog=[self.seed,asset(2,product(**{k:'不同'}))]
            self.assertEqual(self.run_query()['total'],0)
        for k in app.STYLE_FIELDS:
            self.catalog=[self.seed,asset(2,product(**{k:''}))]
            self.assertEqual(self.run_query()['total'],0)
    def test_collage(self):
        self.catalog.append(asset(5,product(color='黄色'),product(color='蓝色',print_text='OTHER')))
        self.assertEqual(self.run_query(same_style=5)['relation']['status'],'select_product')
        self.assertEqual(self.run_query(same_style=5,product_index=1)['total'],2)
        self.assertEqual(self.run_query(color='蓝色')['total'],0)
        result=self.run_query(color='黄色')['items'][0]['frames'][0]
        self.assertEqual(len(result['matched_products']),1)
        self.assertEqual(len(result['products']),2)
        self.assertEqual(self.run_query(offset=1,limit=1)['items'][0]['id'],5)
    def test_missing(self):
        self.catalog.extend([asset(6),asset(7,product(print_text=''))])
        for n,reason in [(4,'no_source_evidence'),(6,'no_products'),(7,'insufficient_tags')]:
            self.assertEqual(self.run_query(same_style=n)['relation']['status'],reason)
        with self.assertRaises(app.HTTPException) as error:self.run_query(same_style=99)
        self.assertEqual(error.exception.status_code,404)
    def test_no_incompatible_modes(self):
        for opts in [dict(semantic='衣服'),dict(similar=2),dict(related=2),dict(scope='outfit'),dict(wear=['item=T恤']),dict(product_index=2),dict(same_style=None,product_index=1)]:
            with self.assertRaises(app.HTTPException):self.run_query(**opts)
