import hashlib
import io
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from PIL import Image
from assethub_backend.ingest import ingress
from assethub_backend.media import media_contract as mc
from assethub_backend.queue import batches


class PreviewScan(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.media = root / 'media'
        self.source = root / 'source'
        self.media.mkdir()
        self.source.mkdir()
        for obj, name, value in (
            (ingress.native, 'MEDIA', self.media), (batches.s, 'ROOT', root),
            (mc, 'REGISTRY', root / 'test.db'),
        ):
            change = patch.object(obj, name, value)
            change.start()
            self.addCleanup(change.stop)

    def test_limits_and_redacted_error(self):
        for header, limit in [(b'heic', '512'), (b'heix', '512'), (b'mif1', '512'), (b'avif', '256')]:
            error = subprocess.CalledProcessError(1, ['magick'], stderr=b'cache resources exhausted private_path')
            with patch.object(mc.subprocess, 'run', side_effect=error) as render:
                with self.assertRaises(mc.PreviewError) as caught:
                    mc.canonical(b'1234ftyp' + header, upload=True)
                args = render.call_args.args[0]
                self.assertEqual(args[args.index('memory') + 1], limit + 'MiB')
                self.assertIn(limit + ' MiB', str(caught.exception))
                self.assertNotIn('private_path', str(caught.exception))

    def test_configured_cache_limit(self):
        with patch.dict(mc.os.environ, AH_HEIC_CACHE_MIB='384'), patch.object(mc.subprocess, 'run', side_effect=subprocess.CalledProcessError(1, ['magick'], stderr=b'cache resources exhausted')):
            with self.assertRaisesRegex(mc.PreviewError, '384 MiB'):
                mc.canonical(b'1234ftypheic', upload=True)

    def test_heic_grid_fallback(self):
        error=subprocess.CalledProcessError(1,['magick'],stderr=b'cache resources exhausted')
        probe=SimpleNamespace(stderr=b'Tile Grid: hevc\nxstack:default ->\nVideo: wrapped_avframe, yuv, 6048x8064, q=2')
        output=SimpleNamespace(stdout=b'\xff\xd8image')
        raw=b'1234ftypheic'+bytes(2048)
        with patch.object(mc.subprocess,'run',side_effect=[error,probe,output]) as run:
            self.assertEqual(mc.canonical(raw,upload=True),output.stdout)
            cmd=run.call_args.args[0]
            self.assertIn('576x768',cmd)
            self.assertNotIn('0:v:0',cmd)
        with patch.object(mc.subprocess,'run',side_effect=[error,SimpleNamespace(stderr=b'one tile')]):
            with self.assertRaises(mc.PreviewError):mc.canonical(raw,upload=True)

    def test_scan_records_errors_and_does_not_publish(self):
        batches.s.init(recover=False)
        batches.init()
        data = io.BytesIO()
        Image.new('RGB', (32, 32)).save(data, 'JPEG')
        (self.source / 'a.jpg').write_bytes(data.getvalue())
        (self.source / 'b.HEIC').write_bytes(b'1234ftypheic')
        (self.source / 'c.mp4').write_bytes(b'video')
        def render(args, **kw):
            if 'heic:-[0]' in args:
                raise subprocess.CalledProcessError(1, args, stderr=b'cache resources exhausted')
            return SimpleNamespace(stdout=data.getvalue())

        with patch.object(batches.directories, 'root', return_value=self.source), \
                patch.object(batches.share, 'check_mount'), patch.object(batches.native, 'db') as catalog, \
                patch.object(ingress, 'upload') as upload, patch.object(batches.s.merch, 'review') as review, \
                patch.object(ingress, 'prepare_video', side_effect=subprocess.TimeoutExpired('ffmpeg', 25)), \
                patch.object(mc.subprocess, 'run', side_effect=render):
            catalog.return_value.__enter__.return_value.fetchone.return_value = None
            rid = batches.create('', 10, 0, preview=True)
            batches.walk_dirs(rid)
            with batches.db() as db:
                ids = db.execute('SELECT id FROM items WHERE run=?', (rid,)).fetchall()
            for item in ids:
                batches.handle(item['id'])
            upload.assert_not_called()
            review.assert_not_called()
            with batches.db() as db:
                rows = {r['path']: r for r in db.execute('SELECT * FROM items WHERE run=?', (rid,))}
            self.assertEqual(rows['a.jpg']['state'], 'reviewed')
            self.assertEqual(rows['a.jpg']['digest'], hashlib.sha256(data.getvalue()).hexdigest())
            self.assertEqual(rows['b.HEIC']['state'], 'failed')
            self.assertIn('512 MiB', rows['b.HEIC']['error'])
            self.assertIn('视频处理超时', rows['c.mp4']['error'])
            self.assertEqual(list(self.media.iterdir()), [])

    def test_upload_same_error_before_admission(self):
        source = SimpleNamespace(filename='test.heic', file=io.BytesIO(b'1234ftypheic'))
        with patch.object(mc.subprocess, 'run', side_effect=subprocess.TimeoutExpired('magick', 12)):
            with self.assertRaises(HTTPException) as caught:
                ingress.upload(source, lambda _: self.fail('unexpected admission'))
        self.assertEqual(caught.exception.status_code, 422)
        self.assertIn('HEIC 解码超时', caught.exception.detail)
        self.assertEqual(list(self.media.iterdir()), [])
