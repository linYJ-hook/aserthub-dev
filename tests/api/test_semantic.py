import unittest
from unittest.mock import patch
from assethub_backend.http import app

def asset(i):
    return dict(id=i,type='image',title='shoe',tags=['运动鞋'],links=[],revision='r',shots=[
        dict(n=1,fields={'拍摄角度':['俯拍']}),dict(n=2,fields={'拍摄角度':['侧面']})])

class Ranked(unittest.TestCase):
    def test_filters_first(self):
        with patch.object(app,'catalog',return_value=[asset(1),asset(2)]),patch.object(app,'rank_vectors',return_value=dict(points=[dict(id=1,frame=2,revision='r',score=0.3),dict(id=2,frame=2,revision='r',score=0.9)])) as ai:
            result=app.search(app.Search(semantic='鞋子',angle='侧面',limit=1))
            self.assertIn({'key':'angle','match':{'value':'侧面'}},ai.call_args.args[0]['filter']['must'])
            self.assertEqual(result['total'],2)
            self.assertEqual(result['items'][0]['id'],2)
            self.assertEqual(len(result['items'][0]['frames']),1)
    def test_reference(self):
        with patch.object(app,'catalog',return_value=[asset(1),asset(2)]),patch.object(app,'rank_vectors',return_value=dict(points=[dict(id=2,frame=1,revision='r',score=0.7)])) as ai:
            result=app.search(app.Search(similar=1))
            self.assertIn({'key':'asset_id','match':{'value':1}},ai.call_args.args[0]['filter']['must_not'])
            self.assertEqual(result['total'],1)
            with patch.object(app,'catalog',return_value=[]),self.assertRaises(app.HTTPException):app.search(app.Search(similar=91))
            with self.assertRaises(app.HTTPException):app.search(app.Search(similar=1,semantic='a'))
    def test_no_cloud_exact(self):
        with patch.object(app,'catalog',return_value=[asset(1)]),patch.object(app,'rank_vectors') as ai:
            self.assertEqual(app.search(app.Search(angle='侧面'))['total'],1)
            ai.assert_not_called()
