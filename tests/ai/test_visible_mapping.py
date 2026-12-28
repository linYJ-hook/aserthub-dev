import unittest

from assethub_backend.analysis import merch
from assethub_backend.taxonomy import normalize as n, resolve, snapshot


def admit(*rows, **kwargs):
    return merch.clean(dict(dict(decision="allow", purpose="商品展示", products=list(rows)), **kwargs))


class Visibility(unittest.TestCase):
    def test_view_required(self):
        shoe = dict(item='运动鞋', outsole='白色', outsole_visible=True, accent='白色')
        side = admit(shoe, angle='侧面')['products'][0]
        self.assertNotIn('outsole', side)
        self.assertEqual(side['accent'], '白色')
        self.assertEqual(side['field_reasons']['outsole'], 'not_visible')
        detail = admit(shoe, purpose='细节展示', details=['鞋底'])['observations'][0]
        self.assertEqual(detail['outsole'], '白色')
        self.assertNotIn('outsole', n.observation(dict(shoe, outsole_visible=False), sole_detail=True))
        cached = admit(shoe)
        cached['products'][0]['outsole']='白色'
        self.assertNotIn('outsole',merch.validate_review(cached)['products'][0])

    def test_hidden_and_invalid(self):
        for item in ['T恤','腰带','手机壳','卡包','香水']:
            p=n.observation(dict(item=item, color='白色',hidden=['color'],accent='黑与白',usage='未识别'))
            self.assertNotIn('color',p)
            self.assertEqual(p['field_reasons']['usage'],'unrecognized')
            self.assertEqual(p['rejected_values'], dict(accent='黑与白'))
            self.assertEqual(p,n.product(p,replay=True))
        p=n.observation(dict(item='T恤', color='13812345678'))
        self.assertNotIn('rejected_values',p)

    def test_packaging(self):
        for item in ['耳机','腰带','口红','卡包','运动鞋','相机']:
            p=admit(dict(item=item,role='peer'),dict(item=item+'包装盒',role='peer',brand='ABC'),
                    intentional_set=True)
            self.assertEqual(len(p['products']),1)
            self.assertNotIn('components',p['products'][0])
            self.assertNotIn('label_brand',p['products'][0])
            self.assertEqual(p['brands']['包装品牌'],['ABC'])
        self.assertEqual(admit(dict(item='背心'),dict(item='手提包'),dict(item='钱包',role='packaging'))['decision'],'reject')
        self.assertEqual(len(admit(dict(item='卫衣'),dict(item='长裤'),intentional_set=True)['products'][0]['components']),2)
        goods,boxes=merch.separate_packaging([dict(item='包装盒',standalone=True),dict(item='丝带')])
        self.assertFalse(boxes)
        self.assertEqual(len(goods),2)

    def test_official(self):
        if not resolve.summary()['available']:
            self.skipTest('Needs published taxonomy')
        for name in ('百褶裙','高腰百褶裙','半身裙','裙子'):
            p=n.product(dict(item=name,cut='百褶短裙',color='白色'))
            self.assertEqual(p['category_gid'],snapshot.CATEGORY+'aa-1-15')
            self.assertEqual(set(p['visible_features']),{'短裙','百褶裙'})
            self.assertEqual(p,n.product(p,replay=True))
        case=n.product(dict(item='手机壳',brand='ABC',visible_features=['翻盖','单针扣']))
        self.assertEqual(case['classification_status'],'parent')
        self.assertEqual(case['visible_features'],['翻盖'])
        self.assertEqual(case['category'],'数码')
        perfume=admit(dict(item='香水瓶'),dict(item='香水包装盒'),intentional_set=True)['products'][0]
        self.assertEqual(perfume['category_gid'],snapshot.CATEGORY+'hb-3-2-8')
        self.assertNotIn('components',perfume)
        self.assertEqual(n.product(dict(item='斜挎包',visible_features=['肩带','斜挎带']))['attributes'],[])
