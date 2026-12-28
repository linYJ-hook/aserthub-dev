import unittest

from assethub_backend.analysis import merch
from assethub_backend.taxonomy import normalize as norm, resolve as r, snapshot as s


class JointClassification(unittest.TestCase):
    def setUp(self):
        if not r.summary()['available']:
            self.skipTest('Needs published taxonomy')

    def test_every_local_item_roundtrips(self):
        for item in norm.CATEGORY:
            with self.subTest(item=item):
                p = norm.product(dict(item=item, color='黑色', cut='未命名款式'))
                self.assertEqual(p, norm.product(p, replay=True))
                self.assertEqual(p['item'], item)
                self.assertNotEqual(p['reason'], 'unmapped')
                if p['category_gid']:
                    self.assertEqual(p['ancestor_gids'][-1], p['category_gid'])
                    self.assertTrue(p['taxonomy_detail']['path'])

    def test_shoes(self):
        p = norm.product(dict(item='运动鞋', shoe_type='板鞋', usage='日常', upper_height='低帮',
                              toe='圆头', fastening='系带', color='黑色', outsole='白色'))
        self.assertEqual(p['category_gid'], s.CATEGORY+'aa-8-8')
        self.assertEqual(p['classification_status'], 'classified')
        self.assertEqual(p['outsole'], '白色')
        self.assertEqual(len(p['attributes']), 5)
        self.assertEqual(p['taxonomy_detail']['name_en'], 'Sneakers')
        self.assertEqual(p, norm.product(p, replay=True))
        self.assertEqual(r.resolve_item('运动鞋', {'color':'黑色'})['classification_status'], 'parent')
        self.assertEqual(r.resolve_item('篮球鞋', {'shoe_type':'板鞋'})['reason'], 'conflict')
        self.assertEqual(r.resolve_item('运动鞋', {'shoe_type':'跑鞋'})['category_gid'], s.CATEGORY+'aa-8-1')

    def test_branches(self):
        cases = [
            ('短裤', dict(material='牛仔布'), 'aa-1-14-5'),
            ('上衣', dict(cut='T恤'), 'aa-1-13-8'),
            ('夹克', dict(cut='飞行员夹克'), 'aa-1-10-2-2'),
            ('裙子', dict(cut='半身裙'), 'aa-1-15'),
            ('背心', dict(sleeve='无袖', closure='前拉链'), 'aa-1-10-6'),
            ('运动裤', dict(fit='收脚', waistband='松紧腰'), 'aa-1-1-1-1'),
            ('帽子', dict(cut='渔夫帽'), 'aa-2-17-5'),
            ('包', dict(cut='斜挎包'), 'aa-5-4-7'),
            ('首饰', dict(cut='项链'), 'aa-6-8'),
            ('咖啡机', dict(cut='冷萃咖啡机'), 'hg-11-7-4-7'),
            ('耳机', dict(cut='入耳式耳机'), 'el-2-2-7-1-3'),
        ]
        for item, facts, code in cases:
            with self.subTest(item=item):
                p = norm.product(dict(item=item, **facts))
                self.assertEqual(p['category_gid'], s.CATEGORY+code)
                self.assertEqual(p, norm.product(p, replay=True))

    def test_conflict_and_unknown(self):
        p = r.resolve_item('长裤', dict(fit='阔腿', material='牛仔布', length='长款'))
        self.assertEqual(p['reason'], 'conflict')
        self.assertEqual(p['category_gid'], s.CATEGORY+'aa-1-12')
        self.assertEqual(r.resolve_item('帽子', dict(cut='飞行员夹克'))['category_gid'], s.CATEGORY+'aa-2-17')
        self.assertIsNone(r.resolve_item('未注册新类目', dict(cut='飞行员夹克'))['category_gid'])
        self.assertFalse(r.resolve_item('T恤', dict(fastening='系带'))['attributes'])

    def test_bundle(self):
        parts = [norm.product(dict(item='卫衣', neckline='连帽')),
                 norm.product(dict(item='短裤', material='牛仔布'))]
        bundle = merch.bundle(parts)
        self.assertEqual(bundle['category_gid'], s.CATEGORY+'aa-1-11')
        self.assertEqual(len(bundle['components']), 2)
        self.assertEqual(merch.replay_items([bundle]), [bundle])
