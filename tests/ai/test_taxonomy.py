import unittest
from assethub_backend.taxonomy import resolve as r
from assethub_backend.taxonomy import snapshot as s


class Rules(unittest.TestCase):
    def test_aliases(self):
        for name in ('Ｔ 恤', 't-SHiRT', 'T恤衫'):
            self.assertEqual(r.canonical_item(name), 'T恤')
        self.assertEqual(r.canonical_item('短袖'), '')
        self.assertEqual(r.canonical_item('连帽衫'), '卫衣')

    def test_reject_conflicting_versions(self):
        with self.assertRaises(ValueError):
            r.resolve_item('T恤', version='missing')
        with self.assertRaises(ValueError):
            r.lookup(cursor=-1)


class Published(unittest.TestCase):
    def setUp(self):
        if not r.summary()['available']:
            self.skipTest('Run offline import for release tests')

    def test_release(self):
        self.assertEqual(r.summary()['categories'], 14606)
        self.assertEqual(r.lookup()['total'], 26)
        self.assertEqual(r.lookup('卫衣')['total'], 2)
        self.assertEqual(r.lookup('筋膜枪')['items'][0]['gid'], s.CATEGORY + 'hb-3-11-8-1-2')
        self.assertEqual(r.resolve_item('围巾')['category_gid'], s.CATEGORY + 'aa-2-26')
        self.assertEqual(r.resolve_item('夹克')['category_gid'], s.CATEGORY + 'aa-1-10-2')
        self.assertEqual(r.resolve_item('套装')['category_gid'], s.CATEGORY + 'aa-1-11')
        self.assertIsNone(r.resolve_item('未知小物')['category_gid'])
        self.assertIsNone(r.resolve_item('包')['category_gid'])
        self.assertEqual(r.resolve_item('卫衣', {'neckline':'连帽'})['category_gid'], s.CATEGORY + 'aa-1-13-13')
        self.assertEqual(r.resolve_item('卫衣')['classification_status'], 'parent')

    def test_attributes(self):
        item = r.resolve_item('T恤', dict(color='红色', sleeve='短袖', print_type='格纹'))
        self.assertEqual(len(item['attributes']), 2)
        self.assertEqual(len(item['ancestor_gids']), 4)
        self.assertEqual(r.attributes(item['category_gid'])['total'], 15)
        self.assertEqual(r.resolve_item('蓝牙耳机')['attributes'], [])

    def test_shared_budget(self):
        result = r.context(['背心', '卫衣', '运动鞋', '眼镜', '包']*3, [s.CATEGORY+'aa-1-13-8']*3)
        self.assertTrue(result['truncated'])
        self.assertLessEqual(len(result['choices']), 8)
        self.assertLessEqual(len(result['text']), 1600)
        self.assertLessEqual(len(result['category_text']), 800)
        self.assertIsNone(r.choice_gid(result, 1, 1, '卫衣'))
        self.assertIsNone(r.choice_gid(result, 0, True, '背心'))
        self.assertIsNone(r.choice_gid(result, 0, 9, '背心'))
        self.assertIsNone(r.choice_gid(result, 0, 1, '背心', parent_gid=s.CATEGORY+'el'))
        self.assertTrue(r.choice_gid(result, 0, 1, '背心').startswith(s.CATEGORY+'aa'))
        self.assertEqual(r.context(['筋膜枪'])['text'], '')

    def test_immutable_index_and_pages(self):
        import sqlite3
        with s.reader(r.dictionary_version()) as db:
            self.assertEqual(db.execute('PRAGMA query_only').fetchone()[0], 1)
            with self.assertRaises(sqlite3.OperationalError):
                db.execute("UPDATE metadata SET version=version WHERE 0")
        first = r.lookup(limit=5)
        second = r.lookup(cursor=first['next_cursor'], limit=5, version=first['version'])
        self.assertFalse({x['gid'] for x in first['items']} & {x['gid'] for x in second['items']})
        self.assertEqual(r.lookup('背心', parent_gid=s.CATEGORY+'aa-1-13')['total'], 1)
        self.assertEqual(r.lookup('背心', parent_gid=s.CATEGORY+'el')['total'], 0)
        self.assertEqual(r.resolve_item('背心', trusted_parent_gid=s.CATEGORY+'aa-1-13')['category_gid'],
                         s.CATEGORY+'aa-1-13-9')
        self.assertEqual(r.resolve_item('背心', trusted_parent_gid=s.CATEGORY+'el')['reason'], 'conflict')
        self.assertIsNone(r.resolve_item('背心', {'trusted_parent_gid':s.CATEGORY+'aa-1-13'})['category_gid'])
        self.assertEqual(r.category_name(s.CATEGORY+'aa-1-13-8'), 'T 恤')
        self.assertEqual(r.resolve_item('耳机配件')['category_gid'], s.CATEGORY+'el-2-1-2')
        self.assertNotEqual(r.resolve_item('咖啡机配件')['category_gid'], r.resolve_item('咖啡机')['category_gid'])

class Synthetic(unittest.TestCase):
    def setUp(self):
        import sqlite3
        from assethub_backend.maintenance import import_taxonomy as importer
        self.imp = importer
        self.sqlite3 = sqlite3
        self.tree = {
            'a': dict(parent_id=None, name='家居', full_name='家居', level=0, attributes=[]),
            'b': dict(parent_id='a', name='床', full_name='家居 > 床', level=1, attributes=[
                dict(id='c', name='表面色', handle='surface-color', extended=True)])}
        self.english = {'a':'Home', 'b':'Home > Bed'}
        self.attrs = {'c':dict(name='颜色', handle='color',
                              extended_attributes=[dict(name='表面色', handle='surface-color')],
                              values=[dict(id='v', handle='color__red', name='红')])}
        self.mapping = {'attributes':{'color':['color',{'红色':'red'}]}}

    def build(self):
        db = self.sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        self.imp.index(db, self.tree, self.english, self.attrs, self.mapping)
        return db

    def test_extension_shares_values(self):
        db = self.build()
        self.assertEqual(db.execute('SELECT count(*) FROM ancestry').fetchone(), (3,))
        self.assertEqual(db.execute('SELECT gid,handle,enabled FROM applicability').fetchone(),
                         ('c','surface-color',0))
        self.assertEqual(db.execute('SELECT count(*) FROM option').fetchone(), (1,))

    def test_invalid_reference(self):
        self.tree['b']['attributes'][0]['id'] = 'bad'
        with self.assertRaises(ValueError):
            self.build()

    def test_unrecognized_value(self):
        self.mapping['attributes']['color'][1]['红色'] = 'bad'
        with self.assertRaises(ValueError):
            self.build()

    def test_bilingual_orphans_and_cycles(self):
        for parent in ('b','a','missing'):
            self.tree['a']['parent_id'] = parent
            with self.assertRaises(ValueError):
                self.build()
        self.tree['a']['parent_id'] = None
        self.tree['b']['level'] = 2
        with self.assertRaises(ValueError):
            self.build()
        self.tree['b']['level'] = 1
        self.english['b'] = 'Office > Bed'
        with self.assertRaises(ValueError):
            self.build()
        with self.assertRaises(ValueError):
            self.imp.unique([{'id':'1'}, {'id':'1'}])

    def test_bad_hash_cannot_activate(self):
        import tempfile
        from unittest.mock import patch
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp, patch.object(s, 'HOME', Path(tmp)):
            self.assertFalse(r.summary()['available'])
            self.assertEqual(r.resolve_item('夹克')['reason'], 'snapshot_unavailable')
            home = Path(tmp)
            (home/'active').write_text('old')
            folder = home/s.VERSION
            folder.mkdir()
            (folder/'index.sqlite').write_bytes(b'bad')
            (folder/'manifest.json').write_text('{"version":"'+s.VERSION+'","checksum":"bad"}')
            with self.assertRaises(ValueError):
                self.imp.activate(s.VERSION)
            self.assertEqual((home/'active').read_text(), 'old')
            with self.assertRaises(ValueError):
                r.dictionary_version()

    def test_two_version_rollback(self):
        import hashlib
        import json
        import tempfile
        from unittest.mock import patch
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp, patch.object(s, 'HOME', Path(tmp)):
            for version in ('old', 'new'):
                folder = Path(tmp) / version
                folder.mkdir()
                db = self.build()
                db.execute('UPDATE metadata SET version=?', (version,))
                db.commit()
                path = folder/'index.sqlite'
                dest = self.sqlite3.connect(path)
                try:
                    db.backup(dest)
                finally:
                    dest.close()
                (folder/'manifest.json').write_text(json.dumps(dict(
                    version=version, mapping={}, wardrobe={}, checksum=hashlib.sha256(path.read_bytes()).hexdigest()
                )))
                with patch.object(s, 'VERSION', version):
                    self.imp.activate(version)
                    self.assertEqual(r.summary()['version'], version)
            report = self.imp.compare(Path(tmp)/'old', Path(tmp)/'new')
            self.assertEqual(report['category']['retired'], [])
            with patch.object(s, 'VERSION', 'old'):
                with self.assertRaises(ValueError):
                    r.lookup()
                self.imp.activate('old')
                self.assertEqual(r.lookup('Bed')['items'][0]['gid'], 'b')
                with self.assertRaises(ValueError):
                    r.lookup(version='new')
