import unittest
from assethub_backend.http import app
class TestCatalogV4(unittest.TestCase):
    def test_filters(self):
        q=app.Search(label_brand='LV',accent='白色',upper_height='低帮',prop='测量尺')
        rows=app.clauses(q,app.dictionary())
        self.assertEqual(rows,[dict(label_brand='路易威登',accent='白色',upper_height='低帮')])
        self.assertFalse(app.dress([dict(label_brand='路易威登',accent='白色'),dict(upper_height='低帮')],rows))
