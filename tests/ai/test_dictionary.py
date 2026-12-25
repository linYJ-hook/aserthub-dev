import unittest
from test_objects import example,person
from assethub_backend.providers.bailian import TAX,OPTIONS


class DictionaryTests(unittest.TestCase):
    def item(self,**attrs):
        return example([[{'服饰':[attrs]}]])['rows'][0]

    def test_dictionary(self):
        for key,aliases in TAX['aliases'].items():
            for value in aliases.values():
                self.assertIn(value,OPTIONS[key]+(OPTIONS['细分色'] if key=='颜色' else []))
        for k in ('单品','细分色'):
            self.assertEqual(len(OPTIONS[k]),len(set(OPTIONS[k])))

    def test_aliases(self):
        self.assertEqual(self.item(单品='衬衣',颜色='白',袖长='长袖',领型='衬衫领',裤长='九分'),
                         ['衬衫','白色',1,1,{'领型':'翻领','袖长':'长袖'}])
        self.assertEqual(self.item(单品='牛仔裤',颜色='浅蓝',版型='直筒裤',材质='丹宁',领型='圆领'),
                         ['牛仔裤','蓝色',1,1,{'细分色':'浅蓝色','版型':'直筒','材质':'牛仔布'}])

    def test_unknown(self):
        self.assertEqual(self.item(单品='T恤',颜色='白色',细分色='藏蓝色',材质='未知'),['T恤','白色',1,1])
        self.assertEqual(self.item(单品='乐福鞋',颜色='未知',袖长='长袖'),['乐福鞋','',1,1])
