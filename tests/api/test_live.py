import unittest
from assethub_backend.http import app
class Live(unittest.TestCase):
    def test_visible(self):
        def row(i,t):
            return dict(id=i,type=t,shots=[dict(live_key='abc')])
        a,b=row(1,'image'),row(2,'video')
        self.assertNotIn('live_photo',app.live_pairs([a])[0])
        self.assertNotIn('live_photo',app.live_pairs([a,b,row(3,'video')])[0])
        self.assertEqual(app.live_pairs([a,b])[0]['live_photo']['peer'],2)
        self.assertEqual(b['live_photo']['role'],'motion')
