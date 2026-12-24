import unittest,tempfile
from unittest.mock import patch
from pathlib import Path
import merch

class Check(unittest.TestCase):
    def test_denied_not_cached(self):
        with tempfile.TemporaryDirectory() as d, patch.object(merch.b.billing,'reserve'),patch.object(merch.b.billing,'record'),patch.object(merch.b,'send',return_value=b'{"choices":[{"finish_reason":"stop","message":{"content":"{\\"decision\\":\\"reject\\"}"}}]}'):
            self.assertEqual(merch.check(Path(d),b'\xff\xd8\xff')['decision'],'reject')
            self.assertEqual(list(Path(d).iterdir()),[])
    def test_invalid(self):
        with self.assertRaises(merch.b.InvalidResponse):merch.clean({})
    def test_items(self):
        row=dict(item='T恤',shade='浅紫色',print_text='Homecoming')
        r=merch.clean(dict(decision='allow',purpose='商品展示',products=[row]))
        self.assertEqual(r['products'][0]['color'],'紫色')
        self.assertEqual(r['products'][0]['print_text'],'HOMECOMING')
        self.assertFalse(merch.clean(dict(decision='allow',purpose='尺码表',products=[row]))['products'])
