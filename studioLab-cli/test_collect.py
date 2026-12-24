import unittest
from unittest.mock import patch
import assethub

class CollectTest(unittest.TestCase):
    def test_mixed(self):
        def preview(opts):
            self.assertEqual(opts.command,'preview')
            if opts.id==2:raise ValueError('failed')
            return {'path':'C:\\test #1.jpg'}
        rows=[dict(id=1,type='video',status='ok',link='[v](<//server/v>)',frames=[dict(seconds=0)]),
              dict(id=2,status='no_shared_source'),dict(id=3,status='unavailable')]
        with patch.object(assethub,'request',side_effect=preview),patch.object(assethub,'show_original',side_effect=PermissionError):
            result=assethub.collect_items({'items':rows},True)
        self.assertEqual(rows[0]['access'],'unreadable')
        self.assertIn('preview_error',rows[1])
        self.assertNotIn('preview',rows[2])
        blocks=list(assethub.markdown(result))
        self.assertIn('C:/test%20%231.jpg',blocks[0])
        self.assertIn('0s',blocks[0])
        self.assertIn('no_shared_source',blocks[1])
    def test_not_checked(self):
        with patch.object(assethub,'show_original') as show,patch.object(assethub,'request',return_value={'path':'image.jpg'}):
            items=assethub.collect_items({'items':[dict(id=4,status='ok')]},False)['items']
            self.assertEqual(items[0]['access'],'not_checked')
            show.assert_not_called()
