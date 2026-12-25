import unittest
from unittest.mock import patch
from assethub_backend.http import app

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
        with patch.object(app,'catalog',side_effect=lambda ref=0: [a for a in self.catalog if not ref or a['id']==ref]),patch.object(app,'rank_vectors',side_effect=AssertionError):
            return app.search_assets(app.Search(**(dict(same_style=1)|opts)))
    def test_flat_lay(self):
        p=dict(item='背心',category='上装',cut='斜肩褶皱',color='黑色',strap='单肩',
               sleeve='无袖',palette='纯色',print_type='无印花')
        q=dict(item='背心',category='上装',cut='修身款',color='棕色',
               sleeve='无袖',palette='纯色')
        self.catalog=[asset(1,p),asset(2,q),asset(3,q,source='other'),
                      asset(4,dict(q,strap='挂脖')),asset(5,dict(q,print_text='ABC')),
                      asset(6,dict(q,cut='抹胸褶皱',strap='无肩带')),asset(7,q)]
        for row in self.catalog:
            row['shots'][0]['fields']={'展示方式':['平铺'],'人物出现':['无人物'],
                '商品完整度':['完整'],'背景类型':['白底']}
        with patch('assethub_backend.search.grouping.silhouette',side_effect=lambda i,r:(15 if i!=7 else 240,1)):
            self.assertEqual([a['id'] for a in self.run_query()['items']],[2])
            self.assertIn(1,[a['id'] for a in self.run_query(same_style=2)['items']])
        with patch('assethub_backend.search.grouping.silhouette',side_effect=FileNotFoundError):
            self.assertEqual(self.run_query()['total'],0)

    def test_normalized_outline(self):
        from assethub_backend.search import grouping
        from PIL import Image,ImageDraw
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp,patch.object(grouping.runtime_paths,'MEDIA',Path(tmp)):
            for i,box,tone in [(1,(25,25,130,145),30),(2,(45,40,133,140),230)]:
                im=Image.new('L',(192,192),255)
                a,b,c,d=box
                ImageDraw.Draw(im).polygon([(a,b),(c,b+40),(c,d),(a,d)],fill=tone)
                (Path(tmp)/str(i)).mkdir()
                im.save(Path(tmp)/str(i)/'thumb.jpg')
            masks=[grouping.silhouette(i,'test') for i in (1,2)]
            self.assertGreater(grouping.shape_score(*masks),.88)
            self.assertEqual(grouping.shape_score(masks[0],(masks[0][0],.2)),0)

    def test_style_facets(self):
        from assethub_backend.catalog.search_index import style_family
        for name in ('挂脖修身款','挂脖深V收腰连体衣','挂脖针织背心'):
            self.assertEqual(style_family(product(cut=name)),'挂脖')
        for name in ('抹胸短款','抹胸褶皱上衣'):
            self.assertEqual(style_family(product(cut=name)),'抹胸')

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


class VectorStyle(unittest.TestCase):
    def test_existing_vectors(self):
        from assethub_backend.search import grouping
        p=dict(item='牛仔裤',category='裤装',color='蓝色')
        q=dict(p,color='黑色')
        a,b=asset(1,p),asset(2,q)
        a['revision']=b['revision']='current'
        self.assertTrue(grouping.strict_match(a,p,b,q,.94))
        self.assertFalse(grouping.strict_match(a,p,b,dict(q,item='短裤'),.96))
        self.assertFalse(grouping.strict_match(a,p,b,dict(q,print_text='ABC'),.95))
        self.assertFalse(grouping.strict_match(a,p,b,q,.3))
        self.assertFalse(grouping.strict_match(a,p,asset(3,p,q),q,.94))
        with patch('assethub_backend.storage.resources_local.local_request') as connection:
            response=connection.return_value
            response.status=200
            response.data=b'{"result":{"payload":{"revision":"old"}}}'
            self.assertEqual(grouping.vector_scores(a,[b]),{})
            connection.side_effect=OSError()
            self.assertEqual(grouping.vector_scores(a,[b]),{})
