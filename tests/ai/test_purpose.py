import json, unittest
from assethub_backend.providers import bailian

class PurposeTest(unittest.TestCase):
    def test_packing(self):
        frames=[{'帧':i,'画面主体':['纸箱'],'素材用途':[s]} for i,s in enumerate(['装箱','开箱','包装展示','未知'],1)]
        raw=json.dumps({'choices':[{'message':{'content':json.dumps({'镜头':frames})}}]})
        obj=bailian.decode(raw,4)
        self.assertEqual(obj['rows'],[])
        self.assertEqual([s['fields'].get('素材用途') for s in obj['shots']],[['装箱'],['开箱'],['包装展示'],None])
