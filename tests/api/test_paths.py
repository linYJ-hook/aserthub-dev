import unittest
from unittest.mock import patch
from assethub_backend.http import app

class Paths(unittest.TestCase):
    @patch.object(app,'catalog')
    def test_order_and_selection(self,c):
        def source(i,name):return dict(source_id=i,relative_path=name,file_size=42,sha256='a'*64)
        c.return_value=[dict(id=7,type='image',bindings=[source(10,'目录/a.jpg'),source(11,'目录/b.jpg')]),
                        dict(id=8,type='video',bindings=[])]
        items=app.paths('8,7,9,7')['items']
        c.assert_called_once_with('8:7:9','paths')
        self.assertEqual([x['status'] for x in items],['no_shared_source','ok','unavailable','ok'])
        self.assertEqual(items[1]['source_id'],10)
        self.assertEqual(app.path(7,11)['filename'],'b.jpg')
        with self.assertRaises(app.HTTPException):app.path(7,12)
    @patch.object(app,'catalog')
    def test_bad_paths(self,c):
        for name in ('../a.jpg','dir/../a.jpg','file.exe','d:/a.jpg','/absolute.jpg','dir\\a.jpg','CON.jpg'):
            c.return_value=[dict(id=1,bindings=[dict(source_id=1,relative_path=name)])]
            with self.assertRaises(app.HTTPException):app.path(1)
    def test_limits(self):
        for ids in ('0','1,-2','1,,2',','.join(['1']*101)):
            with self.assertRaises(app.HTTPException):app.paths(ids)
        with self.assertRaises(app.HTTPException):app.paths('1,2',3)
