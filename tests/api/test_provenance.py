import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from assethub_backend.ingest.provenance import provenance
from assethub_backend.http.app import Search,search_assets
from assethub_backend.media.media_contract import frame_payloads,payload_filter,dictionary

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
    def test_partitioned_manifests(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            base=root/'product'
            images=base/'images'
            images.mkdir(parents=True)
            def write(name,item,file):
                (base/name).write_text(json.dumps(dict(item_id=item,manifest=[
                    dict(file='images/'+file,bytes=12)])))
            (base/'info.json').write_text('{')
            write('info1.json',123,'001.jpg')
            write('info2.json',123,'002.jpg')
            a=provenance(root,'product/images/001.jpg',12)
            b=provenance(images,'002.jpg',12,[root])
            self.assertEqual(b['manifest_file'],'info2.json')
            self.assertEqual(a['manifest_key'],b['manifest_key'])
            self.assertFalse(provenance(images,'002.jpg',12))
            self.assertFalse(provenance(base,'images/002.jpg',13))
            write('export.json',456,'003.jpg')
            self.assertNotEqual(a['manifest_key'],provenance(base,'images/003.jpg')['manifest_key'])
            write('info3.json',456,'002.jpg')
            self.assertEqual(provenance(images,'002.jpg',12,[root]),{'manifest_conflict':True})

    def test_one_index_per_batch(self):
        from assethub_backend.ingest.shared_original import read_verified
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for i in range(100):
                (root/f'part-{i}.json').write_text(json.dumps(dict(item_id=i,
                    manifest=[dict(file=f'images/{i}.jpg')])))
            with patch('assethub_backend.ingest.provenance.read_verified',wraps=read_verified) as read:
                for i in range(100):
                    self.assertEqual(provenance(root,f'images/{i}.jpg',batch=1)['source_product_id'],str(i))
                self.assertEqual(read.call_count,100)
                (root/'part-0.json').write_text('{}')
                self.assertFalse(provenance(root,'images/0.jpg',batch=2))

    def test_related(self):
        items=[dict(id=i,type='video',title='箱',tags=[],links=[],clues={k:'清单目录'},shots=[
            dict(n=1,fields={'素材用途':['装箱']}),dict(n=2,fields={'素材用途':['开箱']})])
            for i,k in enumerate(['a','a','b'],1)]
        with patch('assethub_backend.http.app.catalog',side_effect=lambda ref=0:items[ref-1:ref] if ref else items):
            result=search_assets(Search(related=1,purpose='装箱'))['items']
            self.assertEqual([a['id'] for a in result],[2])
            self.assertEqual([s['n'] for s in result[0]['frames']],[1])
            self.assertNotIn('clues',result[0])
            self.assertEqual(search_assets(Search(related=3))['total'],0)
        self.assertEqual(frame_payloads(items[0])[1]['purpose'],['装箱'])
        self.assertIn({'key':'purpose','match':{'value':'开箱'}},payload_filter(Search(purpose='开箱'),[],dictionary())['must'])
