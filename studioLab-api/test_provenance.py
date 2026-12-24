import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from provenance import provenance
from app import Search,search_assets
from media_contract import frame_payloads,payload_filter,dictionary

class OriginTest(unittest.TestCase):
    def test_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            folder=root/'微店/7780601953'
            folder.mkdir(parents=True)
            path='微店/7780601953/images/001.jpg'
            self.assertEqual(provenance(root,path),{})
            (folder/'info.json').write_text(json.dumps(dict(item_id=123,name='SAMBA',price='168.00',shop_id=5,source_url='https://weidian.com/test',manifest=[dict(file='images/001.jpg')])))
            source=provenance(root,path)
            self.assertEqual(source['source_name'],'SAMBA')
            self.assertEqual(source['source_product_id'],'123')
            self.assertEqual(source['source_type'],'weidian')
            self.assertEqual(provenance(root,path.replace('001','002')),{})
    def test_related(self):
        items=[dict(id=i,type='video',title='箱',tags=[],links=[],clues={k:'清单目录'},shots=[
            dict(n=1,fields={'素材用途':['装箱']}),dict(n=2,fields={'素材用途':['开箱']})])
            for i,k in enumerate(['a','a','b'],1)]
        with patch('app.catalog',side_effect=lambda ref=0:items[ref-1:ref] if ref else items):
            result=search_assets(Search(related=1,purpose='装箱'))['items']
            self.assertEqual([a['id'] for a in result],[2])
            self.assertEqual([s['n'] for s in result[0]['frames']],[1])
            self.assertNotIn('clues',result[0])
            self.assertEqual(search_assets(Search(related=3))['total'],0)
        self.assertEqual(frame_payloads(items[0])[1]['purpose'],['装箱'])
        self.assertIn({'key':'purpose','match':{'value':'开箱'}},payload_filter(Search(purpose='开箱'),[],dictionary())['must'])
