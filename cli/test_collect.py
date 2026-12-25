import os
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
    def test_original_uses_registered_root(self):
        item=dict(root=r'\\192.168.110.24\E\素材',path=r'\\192.168.110.24\e\素材\batch\item.jpg')
        with patch.dict(os.environ,{},clear=True):
            self.assertEqual(assethub.original_path(item),item['path'])
            for path in (r'\\192.168.110.24\e\素材-bad\item.jpg',
                         r'\\192.168.110.24\e\素材\..\item.jpg',
                         r'\\192.168.110.24\e\素材\CON.jpg'):
                with self.assertRaises(ValueError):
                    assethub.original_path(dict(item,path=path))
        with patch.dict(os.environ,{'ASSETHUB_SHARE_ROOT':r'\\other\assets'}):
            with self.assertRaises(ValueError):
                assethub.original_path(item)

    def test_not_checked(self):
        with patch.object(assethub,'show_original') as show,patch.object(assethub,'request',return_value={'path':'image.jpg'}):
            items=assethub.collect_items({'items':[dict(id=4,status='ok')]},False)['items']
            self.assertEqual(items[0]['access'],'not_checked')
            show.assert_not_called()
