import unittest
from assethub_backend.analysis import keyframes
from assethub_backend.providers import bailian
class Lens(unittest.TestCase):
    def test_dedup(self):
        a=bytes(range(192))
        self.assertTrue(keyframes.duplicate(a,bytes(x+16 for x in a)))
        self.assertFalse(keyframes.duplicate(a,a[::-1]))
    def test_box(self):
        f={'画面主体':['手','包装盒'],'商品品牌':['匡威']}
        bailian.refine(f)
        self.assertNotIn('商品品牌',f)
        self.assertEqual(f['包装品牌'],['匡威'])
        self.assertEqual(bailian.brands(['Louis Vuitton','lv','Converse']),['路易威登','匡威'])
