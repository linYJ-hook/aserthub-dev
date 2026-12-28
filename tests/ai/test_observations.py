import json
from pathlib import Path
import unittest
from assethub_backend.analysis import merch
from assethub_backend.taxonomy import normalize as norm
from assethub_backend.index.writeback import composition
from assethub_backend.providers import bailian
from assethub_backend.media.media_contract import frame_payloads


def decode(frame):
    response={'choices':[{'message':{'content':json.dumps({'镜头':[frame]})}}]}
    result=bailian.decode(json.dumps(response))
    norm.validate_labels(result)
    return result


class Observations(unittest.TestCase):
    def test_entities(self):
        for value in ['H&M','G-STAR','3M','OFF-WHITE','361°']:
            frame=decode(dict(商品品牌=[value,'<script>'],镜头用途=['商品展示']))['shots'][0]
            self.assertEqual(frame['fields']['商品品牌'],[value])
            self.assertEqual(frame['field_reasons']['商品品牌'],'invalid_entity')
        self.assertEqual(norm.brands(['361','NIKE','off white']),['361°','耐克','OFF-WHITE'])
        self.assertFalse(norm.brands(['55555555555','138.1234.5678','http://host','..','--']))
        for invalid in ('138 1234 5678','138-1234-5678','token-5','+123456789','12345678','../1','-','X'*60):
            self.assertFalse(norm.model_number(invalid))

    def test_shoe_per_person(self):
        item=dict(单品='运动鞋',单品品牌='ＮＩＫＥ',商品型号='aj1',鞋款='板鞋',鞋帮高度='低帮',颜色='黑色',trusted=True)
        result=decode(dict(人物=[dict(服饰=[item])],镜头用途=['上脚展示']))
        shot=result['shots'][0]
        self.assertEqual(composition(shot),'人物穿搭')
        p=shot['wearables'][0]
        self.assertEqual((p['label_brand'],p['model_number'],p['shoe_type']),('耐克','AJ1','板鞋'))
        self.assertFalse('trusted' in p or 'products' in shot)
        self.assertNotIn('AJ1',result['tags'])
        payload=frame_payloads(dict(id=1,shots=[shot],links=result['rows']))[1]
        self.assertEqual(payload['garments'],[p])
        self.assertFalse(payload['has_products'])

    def test_video_brand_not_inherited(self):
        result=decode(dict(包装品牌=['Nike'],商品=[dict(单品='衬衫',商品型号='Ａ１')],镜头用途=['商品展示']))
        p=result['shots'][0]['products'][0]
        self.assertNotIn('label_brand',p)
        self.assertEqual(p['model_number'],'A1')
        self.assertEqual(composition(result['shots'][0]),'单品')

    def test_partial_evidence(self):
        for purpose in ['细节展示','开箱']:
            record=merch.clean(dict(decision='allow',purpose=purpose,products=[dict(item='运动鞋',brand='3M',model_number='574')]))
            labels=merch.labels(Path('.'),dict(preview_sha='a'*64,admission=record))
            norm.validate_labels(labels)
            shot=labels['shots'][0]
            self.assertNotEqual(composition(shot),'单品')
            self.assertFalse(shot['products'])
            self.assertEqual(shot['observations'][0]['model_number'],'574')
            shot['observations'][0]['trusted']=True
            with self.assertRaises(ValueError):norm.validate_labels(labels)

    def test_product_admission(self):
        for purpose in ('上脚展示','穿搭展示'):
            self.assertEqual(merch.clean(dict(decision='allow',purpose=purpose,products=[dict(item='运动鞋')]))['decision'],'reject')
        self.assertEqual(merch.clean(dict(decision='allow',purpose='细节展示',products=[dict(item='鞋子')]*3))['decision'],'reject')
