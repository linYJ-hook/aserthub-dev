import unittest,json
from assethub_backend.analysis import merch
from assethub_backend.analysis import foreground
from assethub_backend.providers import bailian as b
def parse(data,n=1):
    text='\x60\x60\x60JSON\n'+json.dumps(data)+'\n\x60\x60\x60'
    return b.decode(json.dumps({'choices':[{'message':{'content':text}}]}),n)

class Robust(unittest.TestCase):
    def test_collage(self):
        result=parse([{'镜头':[{'帧':1,'商品品牌':'alo yoga','场景':'室内'},{'帧':2,'商品品牌':['Nike'],'场景':['室外']}]}])
        self.assertEqual(len(result['shots']),1)
        self.assertEqual(result['shots'][0]['fields']['商品品牌'],['ALO','耐克'])
    def test_mixed_actions(self):
        f=parse({'镜头':{'帧':'1','包装状态':'拆封中','镜头用途':['取出商品']}})['shots'][0]['fields']
        self.assertEqual(f['镜头用途'],['拆封','取出商品'])
        self.assertEqual(f['素材用途'],['开箱'])
    def test_unsafe_and_duplicate(self):
        for payload in [{'镜头':[{'帧':1,'场景':'<img>'}]},{'镜头':[{'帧':1,'场景':'室内'},{'帧':1,'场景':'室外'}]}]:
            with self.assertRaises(b.InvalidResponse):parse(payload,2)
    def test_product_logo(self):
        self.assertEqual(merch.clean(dict(decision='allow',purpose='商品展示',products=[dict(item='运动鞋',brand='Converse')]))['brands'],{'商品品牌':['匡威']})
        self.assertEqual(merch.clean(dict(decision='reject',products=[{}])),dict(decision='reject'))
    def test_colors(self):
        self.assertEqual(foreground.reconcile(dict(color='黑色',category='上装'),dict(rgb=(20,23,40),sat=.5,hue=231,value=40,support=.9))['color'],'蓝色')
        self.assertEqual(foreground.reconcile(dict(color='米色',category='鞋履'),dict(rgb=(220,221,222),sat=.009,hue=210,value=222,support=.9))['color'],'白色')
