import unittest,tempfile,json
from unittest.mock import patch
from pathlib import Path
from assethub_backend.analysis import merch

class Check(unittest.TestCase):
    def test_denied_not_cached(self):
        with tempfile.TemporaryDirectory() as d, patch.object(merch.b.billing,'reserve'),patch.object(merch.b.billing,'record'),patch.object(merch.b,'send',return_value=b'{"choices":[{"finish_reason":"stop","message":{"content":"{\\"decision\\":\\"reject\\"}"}}]}'):
            self.assertEqual(merch.check(Path(d),b'\xff\xd8\xff')['decision'],'reject')
            self.assertEqual(list(Path(d).iterdir()),[])
    def test_invalid(self):
        with self.assertRaises(merch.b.InvalidResponse):merch.clean({})
    def test_items(self):
        row=dict(item='T恤',shade='浅紫色',print_text='Homecoming')
        r=merch.clean(dict(decision='allow',purpose='商品展示',products=[row]))
        self.assertEqual(r['products'][0]['color'],'紫色')
        self.assertEqual(r['products'][0]['print_text'],'HOMECOMING')
        self.assertFalse(merch.clean(dict(decision='allow',purpose='尺码表',products=[row]))['products'])

    def test_primary_share(self):
        def review(percent,role='incidental',**kwargs):
            rows=[dict(item='T恤',brand='Nike',position='edge',role=role,share_pct=100-percent),
                  dict(item='牛仔裤',role='main',share_pct=percent)]
            raw=dict(decision='allow',purpose='商品展示',products=rows,
                     product_brand=['Nike'],intentional_set=False)
            return merch.clean(raw|kwargs)
        for pct in (80,90):
            r=review(pct)
            self.assertEqual([p['item'] for p in r['products']],['牛仔裤'])
            self.assertNotIn('brands',r)
        for r in (review(79),review(95,'peer'),review(85,intentional_set=True),
                  review(90,intentional_set=None),review(90,products=[{},{}])):
            self.assertEqual(r['reason'],'multiple_products')

    def test_two_piece_set_and_count_limit(self):
        rows=[dict(item='T恤',role='peer',color='白色'),dict(item='短裤',role='peer',color='黑色',print_text='ABC')]
        raw=dict(decision='allow',purpose='商品展示',intentional_set=True,products=rows)
        result=merch.clean(raw)
        self.assertEqual([p['item'] for p in result['products']],['套装'])
        self.assertEqual(result['products'][0]['quantity'],'单件')
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            path=merch.cache(root,'a'*64)
            path.write_text(json.dumps(result))
            self.assertEqual(merch.cached_review(path),result)
            labels=merch.labels(root,dict(preview_sha='a'*64))
            self.assertIn('套装',labels['tags'])
            parts=labels['shots'][0]['products'][0]['components']
            self.assertEqual([(p['item'],p['color']) for p in parts],[('T恤','白色'),('短裤','黑色')])
            self.assertEqual(parts[1]['print_text'],'ABC')
            self.assertEqual(len(labels['shots'][0]['products']),1)
        for patch_data in [dict(intentional_set=False),dict(display='多图拼接'),dict(products=rows+[{}]),
                           dict(products=[rows[0],dict(rows[1],quantity='多件')])]:
            self.assertEqual(merch.clean(raw|patch_data)['reason'],'multiple_products')
        self.assertEqual(merch.clean(raw|dict(display='上身'))['reason'],'outfit')

    def test_two_colors_same_style(self):
        from assethub_backend.ingest import ingress
        a=dict(item='T恤',role='peer',color='白色',print_text='ABC')
        b=dict(a,color='黑色')
        raw=dict(decision='allow',purpose='商品展示',same_style=True,intentional_set=False,products=[a,b])
        result=merch.clean(raw)
        self.assertEqual([p['color'] for p in result['products']],['白色','黑色'])
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            path=merch.cache(root,'b'*64)
            path.write_text(json.dumps(result))
            self.assertEqual(merch.cached_review(path),result)
            labels=merch.labels(root,dict(preview_sha='b'*64))
            self.assertEqual(labels['shots'][0]['composition'],'同款双色')
            ingress.check_existing(labels)
        for changes in (dict(same_style=False),dict(products=[a,a]),dict(products=[a,b,a]),
                        dict(products=[a,dict(b,item='短裤')]),dict(products=[a,dict(b,print_text='XYZ')]),
                        dict(display='上身'),dict(display='多图拼接')):
            self.assertEqual(merch.clean(raw|changes)['decision'],'reject')

    def test_position_and_count_before_trimming(self):
        main=dict(item='短裤',role='main',share_pct=90)
        side=dict(item='T恤',role='incidental',share_pct=10)
        for extra in [[side],[dict(side,position='center')],[dict(side,position='edge',share_pct=5)]*2]:
            result=merch.clean(dict(decision='allow',purpose='商品展示',intentional_set=False,products=[main]+extra))
            self.assertEqual(result['reason'],'multiple_products')

    def test_outfit_and_quantity(self):
        raw=dict(decision='allow',purpose='商品展示',products=[dict(item='运动鞋',quantity='一双')])
        self.assertEqual(merch.clean(raw)['decision'],'allow')
        for key,value in [('purpose','穿搭展示'),('purpose','上脚展示'),('display','上身'),('shoot','试穿')]:
            self.assertEqual(merch.clean(raw|{key:value})['reason'],'outfit')
        raw['products'][0]['quantity']='多双'
        self.assertEqual(merch.clean(raw)['reason'],'multiple_products')

    def test_previous_admissions(self):
        with tempfile.TemporaryDirectory() as d,patch.object(merch.b,'engine',return_value='local-color-v1'):
            self.assertEqual(merch.review(Path(d),b'x')['decision'],'hold')
            path=Path(d)/'cached.json'
            for raw in [dict(purpose='穿搭展示'),dict(products=[{},{}]),dict(photo={'展示方式':'上身'})]:
                path.write_text(json.dumps(dict(decision='allow',**raw)))
                self.assertEqual(merch.cached_review(path)['decision'],'reject')
