from unittest import TestCase
from unittest.mock import patch
from assethub_backend.http import app

class Structures(TestCase):
    def setUp(self):
        self.p=dict(category='上装',item='背心',strap='挂脖',depth='深V',shaping='收腰',closure='前拉链',lacing='前交叉绑带',tails='有垂带',print_type='无印花')
    def test_plain(self):
        self.assertTrue(app.same_design(self.p,dict(self.p,cut='修身款',color='黑色')))
        for key in app.DESIGN['plain']['背心']:
            other=self.p.copy()
            other.pop(key)
            self.assertFalse(app.same_design(self.p,other))
        self.assertFalse(app.same_design(self.p,dict(self.p,tails='无垂带')))
        self.assertFalse(app.same_design(self.p,dict(self.p,print_text='ABC')))
        self.assertIsNone(app.style_fields(dict(self.p,item='T恤')))
    def test_detail(self):
        data=dict(id=2,shots=[dict(n=1,fields={'细节部位':['拉链']})],links=[],title='',tags=[])
        with patch.object(app,'catalog',return_value=[data]):
            self.assertEqual(app.search_assets(app.Search(detail='拉链'))['total'],1)
            self.assertEqual(app.search_assets(app.Search(detail='拉链',item='背心'))['total'],0)
