import unittest
from assethub_backend.analysis import foreground as fg
from unittest.mock import patch

class Colors(unittest.TestCase):
    def test_border_and_logo(self):
        def image(bg,cloth):
            return bytes(v for y in range(fg.N) for x in range(fg.N) for v in
                ((240,240,240) if 35<x<75 and 46<y<56 else cloth if 20<x<90 and 15<y<96 else bg))
        white=(255,255,255)
        with patch('assethub_backend.analysis.foreground.subprocess.run') as cmd:
            cmd.return_value.stdout=image(white,(152,94,91))
            self.assertEqual(fg.sample(b'')['rgb'],(152,94,91))
            cmd.return_value.stdout=image((240,50,25),white)
            self.assertEqual(fg.sample(b''),{})
    def test_guards(self):
        p=dict(color='绿色',category='上装')
        stats=dict(hue=35,sat=.44,value=120,rgb=(120,98,68),support=.92)
        self.assertEqual(fg.reconcile(p,stats)['color'],'棕色')
        self.assertEqual(fg.reconcile(p,dict(stats,support=.4)),p)
        self.assertEqual(fg.reconcile(dict(p,pattern='拼色'),stats)['color'],'绿色')
        self.assertEqual(fg.evaluate([p,p],'商品展示',b'')[0],[p,p])
        self.assertEqual(fg.evaluate([p],'穿搭展示',b'')[0],[p])
    def test_cream(self):
        p=dict(color='白色',category='上装')
        stats=dict(hue=45,sat=.05,value=232,rgb=(232,229,220),support=.9)
        self.assertEqual(fg.reconcile(p,stats)['color'],'米色')
        self.assertEqual(fg.reconcile(p,dict(stats,sat=.01)),p)
