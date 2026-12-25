from unittest import TestCase
from assethub_backend.analysis import merch

class MerchStructure(TestCase):
    def test_detail(self):
        d=merch.clean(dict(decision='allow',purpose='细节展示',details=['拉链','不明'],products=[dict(item='连衣裙')]))
        self.assertEqual(d['products'],[])
        self.assertEqual(d['details'],['拉链'])
    def test_structure(self):
        d=merch.clean(dict(decision='allow',purpose='商品展示',products=[dict(item='背心',depth='深V',closure='前拉链',shaping='收腰',strap='挂脖',tails='unknown')]))
        p=merch.products(d)[0]
        self.assertEqual(p['cut'],'挂脖深V拉链收腰背心')
        self.assertNotIn('tails',p)
