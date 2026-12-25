import unittest
from unittest.mock import patch
from fastapi import HTTPException
from pydantic import ValidationError
from assethub_backend.http import app
from test_style_lookup import asset,product

class SelectionTest(unittest.TestCase):
    def setUp(self):
        self.rows=[asset(1,product()),asset(2,product()),asset(3,product(color='红色')),
                   asset(4,product(),source='other'),asset(5,product(),source=None),
                   asset(6,product(cut='')),asset(7,product(),product())]
        def catalog(ref=0,mode=''):
            return [a for a in self.rows if not ref or str(a['id']) in str(ref).split(':')]
        p=patch.object(app,'catalog',side_effect=catalog)
        p.start()
        self.addCleanup(p.stop)
    def ids(self,**kw):
        result=app.search_assets(app.Search(**kw))
        return result['total'],[i['id'] for i in result['items']]
    def test_levels(self):
        self.assertEqual(self.ids(distinct='product'),(6,[1,3,4,5,6,7]))
        self.assertEqual(self.ids(distinct='style'),(5,[1,4,5,6,7]))
        self.assertEqual(self.ids(distinct='file',exclude='1,2',limit=2,offset=1),(5,[4,5]))
    def test_continue(self):
        self.assertEqual(self.ids(distinct='style',exclude='2',limit=1),(4,[4]))
        self.assertEqual(self.ids(distinct='product',exclude='2',limit=1),(5,[3]))
        self.assertEqual(self.ids(exclude='1,1,2',limit=1),(5,[3]))
    @patch('assethub_backend.search.selection.native.trial',return_value=True)
    @patch('assethub_backend.search.selection.vector_scores',side_effect=lambda seed,rows:{r['id']:.94 for r in rows if abs(seed['id']-r['id'])==1})
    def test_visual_distinct(self,scores,trial):
        def plain(color):
            return dict(category='上装',item='背心',color=color,print_type='无印花')
        self.rows=[asset(1,plain('黑色')),asset(2,plain('红色')),asset(3,plain('红色')),
                   asset(4,plain('红色'),source='other'),asset(5,plain(None),source='other')]
        self.assertEqual(self.ids(distinct='style')[1],[1,3,4])
        self.assertEqual(self.ids(distinct='product')[1],[1,2,4,5])
        self.assertEqual(self.ids(distinct='style',exclude='2')[1],[4])
        trial.return_value=False
        self.assertEqual(self.ids(distinct='style')[0],5)
    def test_malformed(self):
        for s in ['0','-1','2,,3','2;','2147483648']:
            with self.assertRaises((ValidationError,HTTPException)):self.ids(exclude=s)
    def test_collect(self):
        rows=[dict(id=1,status='ok',type='image',filename='鞋 #1[2].jpg',path=app.SHARE+'\\\\鞋 #1[2].jpg'),
              dict(id=9,status='unavailable',path=None)]
        with patch.object(app,'shared_paths',return_value=rows):
            items=app.collect('1,9,1')['items']
            self.assertEqual(len(items),2)
            self.assertIn('%23',items[0]['link'])
            self.assertNotIn('link',items[1])
            self.assertIn('frames',items[0])
    def test_ranked(self):
        for a in self.rows:a['revision']='r'
        pts=[dict(id=i,score=1-i/10,frame=1,revision='r') for i in (1,2,3,4)]
        with patch.object(app,'rank_vectors',return_value=dict(points=pts)):
            self.assertEqual(self.ids(semantic='demo',distinct='style',limit=1),(2,[1]))
            self.assertEqual(self.ids(semantic='demo',distinct='style',exclude='1'),(1,[4]))
    def test_style_lookup(self):
        self.assertEqual(self.ids(same_style=1,exclude='2',limit=1)[1],[3])
    def test_keep_conflicting_styles(self):
        self.rows[1]['shots'][0]['products'][0]['fit']='修身'
        if 'fit' in app.STYLE_OPTIONAL:
            self.assertIn(2,self.ids(distinct='style')[1])
    def test_file_dedup(self):
        self.rows.extend(self.rows[:2])
        self.assertEqual(self.ids(distinct='file')[0],7)
