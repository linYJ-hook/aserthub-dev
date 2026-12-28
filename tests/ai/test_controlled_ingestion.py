import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from assethub_backend.analysis import merch
from assethub_backend.providers import bailian as b


def admit(*products, **fields):
    return merch.clean(dict(decision='allow', purpose='商品展示', products=list(products), **fields))


class ControlledIngestion(unittest.TestCase):
    def test_unknown_keeps_general_attributes_only(self):
        item = dict(item='样例新设备', color='黑色', sleeve='短袖', brand='Ｎｉｋｅ',
                    category_gid='forged', classification_status='classified', arbitrary=True)
        record = admit(item, style='英伦', background='白底')
        p, = record['products']
        self.assertEqual(p['classification_status'], 'pending')
        self.assertEqual(p['raw_item'], item['item'])
        self.assertEqual(p['color'], '黑色')
        self.assertEqual(p['label_brand'], '耐克')
        self.assertFalse(p.get('category_gid'))
        self.assertFalse(set(p) & {'item', 'sleeve', 'arbitrary'})
        self.assertFalse(record['style'])
        with tempfile.TemporaryDirectory() as d:
            job = dict(preview_sha='a'*64, admission=record, dictionary_version=record['dictionary_version'])
            result = merch.labels(Path(d), job)
            self.assertNotIn('尺码表', result['tags'])
            self.assertEqual(result['shots'][0]['products'], [p])

    def test_unboxing_without_specific_action(self):
        record=merch.clean(dict(decision='allow',purpose='开箱',products=[]))
        result=merch.labels(Path('.'),dict(preview_sha='a'*64,admission=record,**merch.norm.stamp()))
        merch.norm.validate_labels(result)
        self.assertEqual(result['shots'][0]['fields']['素材用途'],['开箱'])
        self.assertNotIn('镜头用途',result['shots'][0]['fields'])

    def test_fields(self):
        p, = admit(dict(item='衬衣', sleeve='漂亮', color='黑色', length='长款'))['products']
        self.assertEqual(p['item'], '衬衫')
        self.assertEqual(p['field_reasons']['sleeve'], 'invalid_enum')
        self.assertEqual(p['field_reasons']['length'], 'not_applicable')
        self.assertEqual(p['field_reasons']['neckline'], 'not_visible')
        self.assertNotIn('length', p)
        self.assertEqual(admit(dict(item='箱包'))['products'][0]['category'], '箱包')

    def test_roles_and_sets(self):
        a, b = dict(item='样例新设备', color='黑色'), dict(item='衬衫', color='蓝色')
        self.assertEqual(admit(a,b)['decision'], 'reject')
        self.assertEqual(admit(a,dict(a,color='蓝色'),same_style=True,intentional_set=False)['composition'], '同款双色')
        self.assertEqual(admit(a,dict(a,item='另一设备',color='蓝色'),same_style=True,intentional_set=False)['decision'], 'reject')
        bundle, = admit(a,b,intentional_set=True)['products']
        self.assertEqual(len(bundle['components']), 2)
        self.assertNotIn('color',bundle)
        self.assertIsNone(bundle['category_gid'])
        main, = admit(dict(a,role='main',share_pct=80),dict(b,role='incidental',position='edge',share_pct=20),
                      intentional_set=False)['products']
        self.assertEqual(main['raw_item'], a['item'])

    def test_version_and_cache_only(self):
        with tempfile.TemporaryDirectory() as d, patch.object(b, 'send') as send, patch.object(b.billing,'reserve') as reserve:
            with self.assertRaises(ValueError):
                merch.labels(Path(d), dict(preview_sha='a'*64, dictionary_version='stale'))
            with self.assertRaises(PermissionError):
                b.embed(Path(d), b'query', 'text', cache_only=True)
            send.assert_not_called()
            reserve.assert_not_called()

    def test_video(self):
        frame = {'帧':1, '人物':[{'服饰':[{'单品':'样例新设备','颜色':'蓝色','领型':'圆领'}]}],
                 '场景':['秘密新值'], '镜头用途':['穿搭展示']}
        raw = json.dumps({'choices':[{'message':{'content':json.dumps({'镜头':[frame]})}}]})
        result = b.decode(raw)
        self.assertNotIn('秘密新值',result['tags'])
        p, = result['shots'][0]['wearables']
        self.assertEqual((p['person'], p['color']), (1, '蓝色'))
        self.assertNotIn('neckline', p)

    def test_round_trip_set_shoe_detail_and_forgery(self):
        from assethub_backend.taxonomy import normalize
        from copy import deepcopy
        records=[
            admit(dict(item='背心',depth='深V',strap='挂脖',closure='前拉链',shaping='收腰')),
            admit(dict(item='板鞋',brand='Nike',upper='白色',quantity='一双')),
            admit(dict(item='样例新设备',color='黑色'),dict(item='短裤',color='蓝色'),intentional_set=True),
            admit(dict(item='T恤',color='白色'),dict(item='T恤',color='蓝色'),intentional_set=False,same_style=True),
            merch.clean(dict(decision='allow',purpose='细节展示',details=['拉链'],products=[])),
        ]
        with tempfile.TemporaryDirectory() as d:
            for record in records:
                job=dict(preview_sha='b'*64,admission=record)
                result=merch.labels(Path(d), job)
                normalize.validate_labels(result)
                forged=deepcopy(result)
                forged['shots'][0]['fields']['风格']=['未发布风格']
                with self.assertRaises(ValueError):
                    normalize.validate_labels(forged)
                if result['shots'][0]['products']:
                    result['shots'][0]['products'][0]['category_gid']='forged'
                    with self.assertRaises(ValueError):
                        normalize.validate_labels(result)

    def test_writeback_history_and_manual(self):
        from assethub_backend.index import writeback
        from assethub_backend.taxonomy import normalize
        with tempfile.TemporaryDirectory() as d, patch.object(writeback.native,'db') as db, patch.object(
                writeback.native,'event'), patch.object(writeback.native,'files') as files:
            preview=Path(d)/'test.jpg'
            writeback.Image.new('RGB',(8,8)).save(preview)
            files.return_value=dict(preview=preview)
            record=admit(dict(item='样例新设备',color='黑色'))
            obj=merch.labels(Path(d),dict(preview_sha='e'*64,admission=record))
            job=dict(ref=18,stored='test',revision='test',shared=True,tags=[],objects=obj,**normalize.stamp())
            cursor=db.return_value.__enter__.return_value
            row=dict(digest='test',revision='test',state='processing',kind='image',ext='jpg')
            cursor.fetchone.return_value=dict(row,doc=json.dumps(dict(source='人工校对')))
            self.assertEqual(writeback.process_record(job)['status'],'protected')
            cursor.fetchone.return_value=dict(row,doc=json.dumps(dict(source='旧版',shots=[{'n':1}])))
            self.assertEqual(writeback.process_record(job)['status'],'done')
            saved=json.loads(cursor.execute.call_args.args[1][0])
            self.assertEqual(saved['classification_history'][0]['shots'],[{'n':1}])
            self.assertEqual(saved['dictionary_version'],record['dictionary_version'])
            self.assertEqual(saved['shots'][0]['products'][0]['color'],'黑色')

class HistoricalPreview(unittest.TestCase):
    def test_skip_protected_and_report_conflicts(self):
        from assethub_backend.maintenance.audit_taxonomy import preview
        row=dict(id=1,revision='r',deleted=True,state='ready',doc=None)
        self.assertEqual(preview(row,'v')['status'],'deleted')
        row.update(deleted=None,doc=json.dumps(dict(source='人工校对')))
        self.assertEqual(preview(row,'v')['status'],'manual')
        raw=dict(item='衬衫',category_gid='previous')
        row.update(doc=json.dumps(dict(shots=[dict(n=1,products=[raw])])))
        with patch('assethub_backend.maintenance.audit_taxonomy.resolve_item',
                   return_value=dict(category_gid='different',reason='direct')):
            self.assertEqual(preview(row,'v')['objects'][0]['status'],'conflict')
        self.assertEqual(raw['category_gid'],'previous')
