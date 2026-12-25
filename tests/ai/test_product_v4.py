import unittest,tempfile,json
from pathlib import Path
from assethub_backend.analysis import merch
from assethub_backend.operations import ingest_events as ev
class ProductV4(unittest.TestCase):
    def test_measured_shoes(self):
        raw=dict(decision='allow',purpose='尺码表',prop='测量尺',size_grid=False,products=[dict(item='板鞋',color='白色',accent='黑色',brand='LV',upper_height='低帮',outsole='黑色')])
        d=merch.clean(raw)
        self.assertEqual(d['purpose'],'商品展示')
        self.assertEqual(d['products'][0]['label_brand'],'路易威登')
        self.assertEqual(d['products'][0]['shoe_type'],'板鞋')
        self.assertEqual(d['photo']['辅助道具'],'测量尺')
        chart=merch.clean(dict(raw,size_grid=True,prop='无道具'))
        self.assertEqual(chart['decision'],'reject')
        self.assertEqual(chart['reason'],'size_chart')
    def test_old_size_chart_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'cached.json'
            path.write_text(json.dumps(dict(decision='allow',purpose='尺码表')))
            self.assertEqual(merch.cached_review(path)['decision'],'reject')
    def test_not_shoes(self):
        p=merch.clean(dict(decision='allow',purpose=['商品展示'],products=[dict(item='T恤',toe='圆头',color='黑色',accent='黑色')]))['products'][0]
        self.assertNotIn('toe',p)
        self.assertNotIn('accent',p)
        f={}
        merch.validate([p],f)
        self.assertEqual(f['标签校验'],['待补充'])
    def test_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            with ev.trace(root,0,'admission','a'):ev.event('decision','allow')
            with self.assertRaises(ValueError):
                with ev.trace(root,13,'analysis','a'):raise ValueError('private')
            events=ev.history(root,13)
            self.assertEqual(len(events),5)
            self.assertNotIn('private',str(events))
            self.assertEqual(events[-1]['status'],'failed')
            self.assertFalse(ev.history(root,14))
