import unittest
from assethub_backend.http.app import describe, dictionary, Search, clauses, match


class OutfitTest(unittest.TestCase):
    def setUp(self):
        self.tax=dictionary()
        self.q=Search(wear=['item=衬衣,color=白色','item=牛仔裤,color=蓝色'],shot='全身')

    def hits(self,links):
        asset=describe(dict(id=3,title='demo',tags=[],links=links,shots=[
            dict(n=1,seconds=0,fields={'景别':['全身']}),
            dict(n=2,seconds=3,fields={'景别':['半身']})]),self.tax)
        return match(asset,self.q,self.tax,clauses(self.q,self.tax))

    def test_same(self):
        hits=self.hits([['衬衫','白色',1,1],['牛仔裤','浅蓝色',1,1]])
        self.assertEqual([f['seconds'] for f in hits],[0])

    def test_people(self):
        self.assertFalse(self.hits([['衬衫','白色',1,1],['牛仔裤','蓝色',2,1]]))

    def test_frame(self):
        self.assertFalse(self.hits([['衬衫','白色',1,1],['牛仔裤','蓝色',1,2]]))

    def test_wrong_material(self):
        self.q=Search(item='牛仔裤',material='针织面料')
        self.assertFalse(self.hits([['毛衣','白色',1,1,{'材质':'针织面料'}],['牛仔裤','蓝色',1,1]]))

    def test_duplicate(self):
        self.q=Search(wear=['item=衬衫','item=衬衫'])
        self.assertFalse(self.hits([['衬衫','白色',1,1]]))
