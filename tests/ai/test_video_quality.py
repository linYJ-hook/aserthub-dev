"""Offline FFmpeg fixtures for the model input path."""
import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image
from assethub_backend.analysis import scenes, frame_stage, keyframes
from assethub_backend.index import vectors
from assethub_backend.providers import bailian


class VideoQuality(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        folder = self.root/'12'
        folder.mkdir()
        self.proxy = folder/'proxy.mp4'
        self.original = folder/'original.mov'
        for path,color in [(self.proxy,'blue'),(self.original,'red')]:
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i',
                            f'color={color}:s=1280x720:d=1:r=24',str(path)],check=True)
        self.digest = hashlib.sha256(self.original.read_bytes()).hexdigest()

    def test_local_only_and_proxy_fallback(self):
        self.assertIsNone(scenes.local_original(self.proxy,self.root,13,self.digest))
        self.assertIsNone(scenes.local_original(self.proxy,self.root,12,'0'*64))
        src = scenes.local_original(self.proxy,self.root,12,self.digest)
        self.assertEqual(src,self.original)
        with patch.dict(os.environ,AH_VIDEO_FRAME_SIDE='1024'):
            paths = keyframes.extract(self.proxy,self.root,legacy=False,rerender=True,original=src)
        with Image.open(paths[0]) as im:
            self.assertEqual(im.size,(1024,576))
            self.assertGreater(im.getpixel((0,0))[0],200)
        self.original.unlink()
        self.assertIsNone(scenes.local_original(self.proxy,self.root,12,self.digest))
        with patch.dict(os.environ,AH_VIDEO_FRAME_SIDE='bad'):
            path, = scenes.render(self.proxy,self.root,[0],original=src)
        with Image.open(path) as im:
            self.assertEqual(im.size,(768,432))
            self.assertGreater(im.getpixel((0,0))[2],200)

    def test_model_inputs_and_corrupt_stage_replay(self):
        paths = scenes.render(self.proxy,self.root,[0,4],original=self.original,side=1024)
        response = json.dumps(dict(choices=[dict(message=dict(content=json.dumps(
            dict(镜头=[dict(帧=i,镜头用途=['包装展示']) for i in (1,2)]))))]))
        with patch.dict(os.environ,AH_VIDEO_FRAME_SIDE='1024'), patch.object(
                bailian,'engine',return_value='bailian'), patch.object(bailian,'send',return_value=response) as send, patch.object(
                bailian.billing,'reserve'), patch.object(bailian.billing,'record'):
            labels = bailian.analyse(None,self.root/'test.tags',frames=paths)
        parts = send.call_args.args[0]['messages'][0]['content'][:-1]
        inputs = [base64.b64decode(p['image_url']['url'].split(',')[1]) for p in parts]
        self.assertEqual(inputs,[p.read_bytes() for p in paths])
        labels['shots'][0]['frame_source_digest'] = self.digest
        a = dict(id=12,revision='a'*64,shots=labels['shots'],type='video',
                 video=str(self.proxy),links=[],tags=[])
        frame_stage.retain(self.root,dict(a,ref=12),paths)
        staged = frame_stage.reuse(self.root,a)
        with patch.object(vectors,'STORE',self.root), patch.object(vectors.filmstrip,'save'), patch.object(
                bailian,'embed',return_value=([1]*1024,None)) as embed, patch.dict(os.environ,AH_VIDEO_FRAME_SIDE='768'):
            with patch.object(scenes,'render',side_effect=AssertionError):
                vectors.records(self.root,a)
            staged[0].write_bytes(b'corrupt')
            self.assertFalse(frame_stage.reuse(self.root,a))
            vectors.records(self.root,a)
            self.assertEqual([c.args[1] for c in embed.call_args_list],inputs*2)
            self.original.unlink()
            with self.assertRaisesRegex(ValueError,'digest mismatch'):
                vectors.records(self.root,a)
            self.assertEqual(embed.call_count,4)

    def test_no_filename_trust(self):
        path, = scenes.render(self.proxy,self.root,[0])
        with patch.object(bailian.mc,'canonical',return_value=b'normalized') as normalize:
            bailian.preview(path)
            normalize.assert_called_once()
            Image.new('RGB',(64,64)).save(path,exif=b'Exif\0\0metadata')
            self.assertEqual(base64.b64decode(bailian.preview(path,generated=True)),b'normalized')
